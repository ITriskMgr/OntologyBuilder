"""Read views for review (increment D): inbox paging, graph, tree, revision and release diffs.

All are read-only and return the snapshot revision they were computed on.
"""
from __future__ import annotations

import sqlite3

from .util import ObaiError, check_id

INBOX_SORTS = {"id": "id", "name": "name COLLATE NOCASE", "status": "status, id", "group": "grp, id"}
INBOX_MAX = 200


class ViewsMixin:
    # ------------------------------------------------------------------ inbox
    def inbox(self, *, status: str | None = None, group: str | None = None, kind: str | None = None,
              q: str | None = None, changes_requested: bool | None = None, sort: str = "id", offset: int = 0,
              limit: int = 50) -> dict:
        """Paged, filtered proposal list from the rebuildable index (no YAML parsing on this path)."""
        from .index import INDEX, fresh_index
        fresh_index(self)
        limit = max(1, min(int(limit), INBOX_MAX))
        offset = max(0, int(offset))
        where, args = [], []
        for col, val in (("status", status), ("grp", group), ("kind", kind)):
            if val:
                where.append(f"{col} = ?")
                args.append(val)
        if changes_requested is not None:
            where.append("changes_requested = ?")
            args.append(1 if changes_requested else 0)
        if q:
            where.append("(id LIKE ? OR name LIKE ? OR label_en LIKE ? OR label_fr LIKE ?)")
            like = f"%{q.strip()[:100]}%"
            args += [like] * 4
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        order = INBOX_SORTS.get(sort, "id")
        con = sqlite3.connect(self.store.path(INDEX))
        try:
            total = con.execute(f"SELECT COUNT(*) FROM proposals{clause}", args).fetchone()[0]
            cols = ["id", "grp", "name", "kind", "status", "latest_revision", "approved_revision", "term_id",
                    "label_en", "label_fr", "notes", "changes_requested", "recommended"]
            rows = con.execute(f"SELECT {', '.join(cols)} FROM proposals{clause} ORDER BY {order} LIMIT ? OFFSET ?",
                               args + [limit, offset]).fetchall()
            counts = dict(con.execute("SELECT status, COUNT(*) FROM proposals GROUP BY status").fetchall())
        finally:
            con.close()
        items = [dict(zip(cols, r)) for r in rows]
        for it in items:
            it["group"] = it.pop("grp")
            it["changes_requested"] = bool(it["changes_requested"])
            it["recommended"] = [x for x in (it["recommended"] or "").split(",") if x]
        return {"revision": self.store.revision(), "total": total, "offset": offset, "limit": limit,
                "items": items, "counts": counts}

    # ------------------------------------------------------------------ graph and tree
    def _payloads(self) -> dict[str, dict]:
        return {p["id"]: p for p in self._load_proposals()}

    def graph(self, *, scope: str = "preview", group: str | None = None, limit: int = 2000) -> dict:
        """Nodes and edges for the graph view. scope: approved (what a build would publish) or preview
        (approved plus pending proposals); rejected and superseded proposals are left out."""
        if scope not in ("approved", "preview"):
            raise ObaiError("schema_validation", "scope is approved or preview")
        props = self._payloads()
        keep = {"approved", "deprecated"} | ({"proposed", "changed-after-approval"} if scope == "preview" else set())
        states = [s for s in self.proposal_states() if s["status"] in keep and (group is None or s["group"] == group)]
        states = states[:limit]
        ids = {s["proposal"] for s in states}
        nodes, edges = [], []
        for s in states:
            p = props[s["proposal"]]
            rev = p["revisions"][-1] if scope == "preview" or s["approved_revision"] is None \
                else p["revisions"][s["approved_revision"] - 1]
            pl = rev["payload"]
            nodes.append({"id": s["proposal"], "term": s["term_id"], "kind": pl["kind"], "status": s["status"],
                          "label": pl["labels"], "name": pl["name"]})
            for ref, etype in (("parent", "subClassOf" if pl["kind"] == "class" else "subPropertyOf"),
                               ("domain", "domain"), ("range", "range")):
                t = pl.get(ref)
                if not t:
                    continue
                if t not in ids and not self._is_external_ref(t):
                    continue
                if self._is_external_ref(t) and not any(n["id"] == t for n in nodes):
                    nodes.append({"id": t, "term": None, "kind": "external", "status": "imported",
                                  "label": {"en": t.rsplit("/", 1)[-1].rsplit("#", 1)[-1]}, "name": t})
                edges.append({"from": s["proposal"], "to": t, "type": etype})
        return {"revision": self.store.revision(), "scope": scope, "nodes": nodes, "edges": edges,
                "truncated": len(states) >= limit}

    def tree(self, *, scope: str = "preview") -> dict:
        """Class hierarchy (subClassOf by parent), roots first; properties listed separately."""
        g = self.graph(scope=scope, limit=100000)
        kids: dict[str, list[str]] = {}
        parent_of = {}
        for e in g["edges"]:
            if e["type"] in ("subClassOf", "subPropertyOf"):
                kids.setdefault(e["to"], []).append(e["from"])
                parent_of[e["from"]] = e["to"]
        node = {n["id"]: n for n in g["nodes"]}

        def build(nid, seen):
            if nid in seen:  # a cycle is reported, not followed
                return {"id": nid, "cycle": True}
            n = node.get(nid, {"id": nid})
            return {"id": nid, "label": n.get("label"), "status": n.get("status"), "kind": n.get("kind"),
                    "term": n.get("term"),
                    "children": [build(c, seen | {nid}) for c in sorted(kids.get(nid, []))]}
        classes = [n for n in g["nodes"] if n["kind"] in ("class", "external")]
        props = [n for n in g["nodes"] if n["kind"] == "object_property"]
        roots = sorted(n["id"] for n in classes if n["id"] not in parent_of)
        return {"revision": g["revision"], "scope": scope, "classes": [build(r, set()) for r in roots],
                "properties": [build(p["id"], set()) for p in sorted(props, key=lambda x: x["id"])
                               if p["id"] not in parent_of]}

    # ------------------------------------------------------------------ diffs
    @staticmethod
    def _field_diff(a: dict, b: dict) -> list[dict]:
        out = []
        for k in sorted(set(a) | set(b)):
            va, vb = a.get(k), b.get(k)
            if isinstance(va, dict) or isinstance(vb, dict):
                va, vb = va or {}, vb or {}
                for sub in sorted(set(va) | set(vb)):
                    if va.get(sub) != vb.get(sub):
                        out.append({"field": f"{k}.{sub}", "before": va.get(sub), "after": vb.get(sub)})
            elif va != vb:
                out.append({"field": k, "before": va, "after": vb})
        return out

    def revision_diff(self, pid: str, a: int | None = None, b: int | None = None) -> dict:
        """Field-level diff between two revisions (default: approved or first → latest), with evidence changes."""
        check_id(pid, "proposal id")
        p = self.store.read_yaml(f"src/proposals/{pid}.yaml")
        if p is None:
            raise ObaiError("not_found", f"no proposal {pid}")
        st = self._state_of(pid)
        n = len(p["revisions"])
        a = a or st["approved_revision"] or 1
        b = b or n
        if not (1 <= a <= n and 1 <= b <= n):
            raise ObaiError("invalid_request", f"{pid} has revisions 1–{n}")
        ra, rb = p["revisions"][a - 1], p["revisions"][b - 1]
        ka = {(e["anchor"]["source"], e["anchor"]["text_sha256"], e["relation"]) for e in ra["evidence"]}
        kb = {(e["anchor"]["source"], e["anchor"]["text_sha256"], e["relation"]) for e in rb["evidence"]}
        return {"proposal": pid, "from": a, "to": b, "changes": self._field_diff(ra["payload"], rb["payload"]),
                "evidence_added": sorted(f"{s} {r}" for s, _, r in kb - ka),
                "evidence_removed": sorted(f"{s} {r}" for s, _, r in ka - kb),
                "origin": rb["origin"], "revision": self.store.revision()}

    def pending_diff(self) -> dict:
        """Every pending change against what is approved: new proposals and changed-after-approval ones."""
        out = []
        for s in self.proposal_states():
            if s["status"] == "changed-after-approval":
                out.append({"proposal": s["proposal"], "term": s["term_id"], "change": "changed",
                            **{k: v for k, v in self.revision_diff(s["proposal"]).items() if k in ("from", "to", "changes")}})
            elif s["status"] == "proposed":
                out.append({"proposal": s["proposal"], "term": None, "change": "new", "name": s["name"]})
        return {"revision": self.store.revision(), "pending": out}

    def release_diff(self, release: str | None = None) -> dict:
        """Asserted changes between a release bundle and the current build (ontology/core.ttl)."""
        from .compat import compare
        rels = sorted(p.name for p in self.store.path("releases").iterdir()) if self.store.path("releases").is_dir() else []
        if not rels:
            raise ObaiError("not_found", "no release yet")
        release = release or rels[-1]
        if release not in rels:
            raise ObaiError("not_found", f"no release {release}")
        if not self.store.exists("ontology/core.ttl"):
            raise ObaiError("missing_dependency", "build first")
        rep = compare(self.store.folder(f"releases/{release}"),
                      self.store.read_bytes("ontology/core.ttl").decode("utf-8"), self.config()["base_iri"])
        return {"release": release, "revision": self.store.revision(), **rep}
