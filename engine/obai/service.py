"""ApplicationService: the one place where business rules live.

The CLI, the HTTP API (and so the Electron shell) and the tests call these
methods. Writes take an expected project revision and a request ID.
Owner-only actions take an OwnerAuthority (see obai.authority).
"""
from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import shutil
from pathlib import Path
from typing import Any

import rdflib
import rdflib.compare

from . import __version__
from . import sources as S
from . import ownerkey
from .authority import AUTHORITY_FIXTURE, AUTHORITY_SIGNED
from .governance import GovernanceMixin
from .editing import EditingMixin
from .imports import ImportsMixin
from .provider import load_prompt
from .turtle import RDF_TYPE, XSD, Writer, iri, lit
from .util import (Clock, FixedClock, ObaiError, check_id, digest, dump_yaml, load_yaml, pretty_json, sha256_bytes,
                   sha256_file)

OWL = "http://www.w3.org/2002/07/owl#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
DCT = "http://purl.org/dc/terms/"

IDS_PATH = "src/ids.tsv"
APPROVALS_TSV = "src/approvals.tsv"
ONTOLOGY_OUT = "ontology/core.ttl"
SHAPES_OUT = "ontology/shapes.ttl"
QUALITY_OUT = "reports/quality.json"
DATA_ORIGIN = ("Synthetic fixture: original EN/FR text written for OntologyBuilder AI tests. "
               "Vocabulary candidates come from the recorded provider (hand-authored, not model output).")

GOV_PROPS = ["governanceStatus", "approvedBy", "approvalAuthority", "approvalDate", "approvalEvent",
             "evidenceSource", "proposalRevision", "introducedIn", "translationStatus", "designRevision"]


def _tsv(rows: list[dict], fields: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, delimiter="\t", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    return buf.getvalue().encode("utf-8")


def _read_tsv(store, rel: str) -> list[dict]:
    if not store.exists(rel):
        return []
    return list(csv.DictReader(io.StringIO(store.read_bytes(rel).decode("utf-8")), delimiter="\t"))


def _next_id(existing: list[str], prefix: str, width: int = 4) -> str:
    nums = [int(x.split("-")[-1]) for x in existing if re.match(rf"^{prefix}-\d+$", x)]
    return f"{prefix}-{(max(nums) + 1 if nums else 1):0{width}d}"


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class ApplicationService(GovernanceMixin, ImportsMixin, EditingMixin):
    def __init__(self, root: Path | str, clock: Clock | None = None):
        from .store import ProjectStore
        self.store = ProjectStore(Path(root))
        cfg = self.store.project()
        if int(cfg.get("schema_version", 0)) < 3:
            raise ObaiError("unsupported_construct",
                            f"{self.store.root} was made by OntologyBuilder 0.1.0–0.1.7 (project schema "
                            f"{cfg.get('schema_version')}); this version needs schema 3 (event chain). Recreate it.")
        self.clock = clock or (FixedClock() if cfg.get("fixture") else Clock())

    # ======================================================================
    # project
    # ======================================================================
    @staticmethod
    def init_project(root: Path | str, name: str, base_iri: str, owner: str = "Project owner",
                     fixture: bool = False, version: str = "0.1.0", id_prefix: str = "OB",
                     data_origin: str | None = None) -> dict:
        from .store import ProjectStore
        if not base_iri.endswith(("/", "#")):
            raise ObaiError("schema_validation", "base IRI must end with / or #")
        import uuid
        project_id = digest({"fixture": name})[:32] if fixture else uuid.uuid4().hex
        ProjectStore.create(Path(root), {
            "project_id": project_id, "name": name, "base_iri": base_iri, "owner": {"name": owner}, "fixture": bool(fixture),
            "version": version, "id_prefix": id_prefix, "languages": ["en", "fr"],
            "profile": "obai-local-test@1", "app_version": __version__,
            "data_origin": data_origin or "not declared"})
        return {"project": str(Path(root).resolve()), "fixture": bool(fixture), "revision": 0}

    def config(self) -> dict:
        return self.store.project()

    def mutate(self, command, request_id, expected_revision, fn):
        return self.store.mutate(command, request_id, expected_revision, fn)

    # ======================================================================
    # requirements
    # ======================================================================
    @staticmethod
    def _orsd_findings(orsd: dict) -> list[dict]:
        out = []
        consumer = orsd.get("consumer") or {}
        if not consumer.get("id") or not consumer.get("name"):
            out.append({"id": "ORSD-F-CONSUMER", "severity": "error",
                        "message": "The ORSD names no consumer; every mandatory use case needs one."})
        for uc in orsd.get("use_cases", []):
            if not uc.get("cqs"):
                out.append({"id": f"ORSD-F-{uc.get('id')}-CQ", "severity": "error",
                            "message": f"Use case {uc.get('id')} has no competency question."})
        return out

    # ======================================================================
    # sources
    # ======================================================================
    def register_source(self, path: str, *, title: str, rights: str, confidential: bool, authority: str,
                        request_id: str, expected_revision: int | None = None) -> dict:
        S.validate_rights(rights)
        p = Path(path).resolve()
        if not p.is_file():
            raise ObaiError("not_found", f"source file not found: {path}")
        if p.suffix.lower() not in (".md", ".markdown"):
            raise ObaiError("unsupported_construct", "increment A normalizes Markdown only")
        data = p.read_bytes()  # read-only; the source is registered in place and never modified
        sha = sha256_bytes(data)

        def fn(tx):
            rows = S.read_registry(self.store)
            same = [r for r in rows if r["origin"] == str(p)]
            if same and same[-1]["sha256"] == sha:
                return {"source": same[-1]["source_id"], "revision": int(same[-1]["revision"]), "status": "unchanged"}
            if same:
                sid, rev = same[-1]["source_id"], int(same[-1]["revision"]) + 1
            else:
                sid, rev = _next_id([r["source_id"] for r in rows], "SRC", 3), 1
            blocks = S.normalize_markdown(data)
            lang = "en+fr" if {b["language"] for b in blocks if b["kind"] == "paragraph"} >= {"en", "fr"} else "en"
            rows.append({"source_id": sid, "revision": rev, "title": title, "type": "file", "origin": str(p),
                         "sha256": sha, "language": lang, "rights": rights,
                         "confidential": "yes" if confidential else "no", "authority": authority,
                         "normalizer": S.NORMALIZER, "status": "registered"})
            tx.write(S.REGISTRY, S.registry_bytes(rows))
            # Normalized passages are private storage: never part of a public projection.
            tx.write(f"private/normalized/{sid}@{rev}.json", pretty_json({"source": sid, "revision": rev,
                                                                           "sha256": sha, "blocks": blocks}))
            return {"source": sid, "revision": rev, "status": "registered" if rev == 1 else "revised",
                    "blocks": len(blocks)}
        return self.mutate("source.register", request_id, expected_revision, fn)

    def sources(self) -> list[dict]:
        latest: dict[str, dict] = {}
        for r in S.read_registry(self.store):
            latest[r["source_id"]] = r
        return [latest[k] for k in sorted(latest)]

    def _blocks(self, sid: str, rev: int) -> list[dict]:
        data = self.store.read_yaml(f"private/normalized/{sid}@{rev}.json")
        if data is None:
            raise ObaiError("missing_dependency", f"normalized passages for {sid}@{rev} are missing")
        return data["blocks"]

    def available_sources(self) -> set[str]:
        """Registered sources whose file is present and unchanged (coverage is unknown otherwise)."""
        ok = set()
        for r in self.sources():
            p = Path(r["origin"])
            if p.is_file() and sha256_file(p) == r["sha256"]:
                ok.add(r["source_id"])
        return ok

    def corpus_digest(self) -> str:
        return digest([[r["source_id"], r["revision"], r["sha256"]] for r in self.sources()])

    def verify_anchor(self, anchor: dict) -> bool:
        row = next((r for r in S.read_registry(self.store)
                    if r["source_id"] == anchor["source"] and int(r["revision"]) == anchor["revision"]), None)
        return bool(row) and Path(row["origin"]).exists() and S.verify_anchor(Path(row["origin"]), anchor)

    # ======================================================================
    # design (ODS)
    # ======================================================================
    def submit_design(self, design: dict, *, parent: str | None = None, request_id: str,
                      expected_revision: int | None = None) -> dict:
        orsd = self.orsd()
        if orsd is None:
            raise ObaiError("missing_dependency", "save an ORSD before submitting a design")
        did = check_id(design.get("id"), "design id")
        for key in ("sections", "decisions", "trace"):
            if key not in design:
                raise ObaiError("schema_validation", f"design needs {key}")

        def fn(tx):
            existing = self.store.list("design/revisions", ".yaml")
            revs = [int(Path(p).stem.split("@")[1]) for p in existing if Path(p).stem.startswith(did + "@")]
            rev = max(revs) + 1 if revs else 1
            data = dict(design)
            data.update({"revision": rev, "parent": parent or (f"{did}@{rev - 1}" if rev > 1 else None),
                         "orsd": {"revision": orsd["revision"], "digest": digest(orsd)},
                         "corpus": {"digest": self.corpus_digest()}, "profile": self.config()["profile"],
                         "imports": self.lock_snapshot()})
            tx.write_yaml(f"design/revisions/{did}@{rev}.yaml", data)
            tx.write(f"design/revisions/{did}@{rev}.md", self._render_design(data))
            return {"design": did, "revision": rev, "digest": digest(data), "status": "in_review"}
        return self.mutate("design.submit", request_id, expected_revision, fn)

    @staticmethod
    def _render_design(d: dict) -> str:
        lines = [f"# {d['id']}@{d['revision']} — {d.get('title', {}).get('en', '')}",
                 f"# {d['id']}@{d['revision']} — {d.get('title', {}).get('fr', '')} {{lang=fr}}", "",
                 f"- ORSD revision: {d['orsd']['revision']} (`{d['orsd']['digest'][:12]}`)",
                 f"- Corpus snapshot: `{d['corpus']['digest'][:12]}`", f"- Profile: {d['profile']}",
                 f"- Parent: {d['parent'] or 'none'}", ""]
        for key, sec in d["sections"].items():
            lines.append(f"## {key} {{#{key}}}")
            if isinstance(sec, dict) and ("en" in sec or "fr" in sec):
                lines += [f"- **en**: {sec.get('en', '')}", f"- **fr**: {sec.get('fr', '')}"]
            else:
                lines.append("```yaml\n" + dump_yaml(sec).decode("utf-8") + "```")
            lines.append("")
        lines.append("## Decisions {#decisions}")
        for dec in d["decisions"]:
            lines.append(f"- **{dec['id']}** — {dec['text']['en']} / {dec['text']['fr']}")
        lines.append("\n## Trace {#trace}")
        for t in d["trace"]:
            lines.append(f"- {t['requirement']} → {t['decision']} → {t['cq']}")
        return "\n".join(lines) + "\n"

    def design_revisions(self) -> list[dict]:
        out = []
        events = self.valid_events()
        files = self.store.list("design/revisions", ".yaml")
        files.sort(key=lambda p: (Path(p).stem.split("@")[0], int(Path(p).stem.split("@")[1])))
        for p in files:
            d = self.store.read_yaml(p)
            dg = digest(d)
            approved = any(e["type"] == "design.approve" and e["design"]["digest"] == dg for e in events)
            out.append({"design": d["id"], "revision": d["revision"], "digest": dg,
                        "status": "approved" if approved else "in_review"})
        return out

    def approved_design(self) -> dict | None:
        approved = [d for d in self.design_revisions() if d["status"] == "approved"]
        return approved[-1] if approved else None

    def approve_design(self, design_id: str, revision: int, design_digest: str, authority=None, *,
                       signature: str | None = None, prev: str | None = None, rationale: str, request_id: str,
                       expected_revision: int | None = None) -> dict:
        """Owner decision over an exact design revision, which must build on the accepted ORSD."""
        self._guard(authority, signature)
        cur = next((d for d in self.design_revisions() if d["design"] == design_id and d["revision"] == revision), None)
        if cur is None:
            raise ObaiError("not_found", f"no design {design_id}@{revision}")
        if cur["digest"] != design_digest:
            raise ObaiError("conflict", "the design changed since it was shown; review the new digest",
                            {"shown": design_digest, "current": cur["digest"]})
        d = self.store.read_yaml(f"design/revisions/{design_id}@{revision}.yaml")
        acc = self.accepted_orsd()
        if acc is None or digest(acc) != d["orsd"]["digest"]:
            raise ObaiError("missing_dependency", "the design must build on the owner-accepted ORSD revision; "
                                                  "accept the ORSD first (or resubmit the design against it)")
        body = {"design": {"id": design_id, "revision": int(revision), "digest": design_digest}}
        res = self._record("design.approve", body, authority=authority, signature=signature, prev=prev,
                           rationale=rationale, request_id=request_id, expected_revision=expected_revision)
        return {**res, "design": f"{design_id}@{revision}", "status": "approved"}

    # ======================================================================
    # extraction and proposals
    # ======================================================================
    def run_extraction(self, provider, *, prompt_version: str = "term-extraction@1", request_id: str,
                       expected_revision: int | None = None) -> dict:
        prompt_text, prompt_hash = load_prompt(prompt_version)
        rows = self.sources()
        if not rows:
            raise ObaiError("missing_dependency", "register at least one source first")
        for r in rows:
            if S.is_restricted(r) and not provider.capabilities.get("local"):
                raise ObaiError("policy_denied", f"{r['source_id']} is restricted; only a local provider may read it")
        plan = {"provider": provider.describe(),
                "data_classes": sorted({f"{r['rights']}{'/confidential' if r['confidential'] == 'yes' else ''}"
                                        for r in rows})}

        def fn(tx):
            proposals = {p["id"]: p for p in self._load_proposals()}
            by_name = {p["revisions"][-1]["payload"]["name"]: p for p in proposals.values()}
            created, reused, revised, unresolved, inputs = [], [], [], [], []
            for r in rows:
                sid, rev = r["source_id"], int(r["revision"])
                for b in self._blocks(sid, rev):
                    if b["kind"] != "paragraph":
                        continue
                    anchor = S.anchor_for(sid, rev, r["sha256"], b)
                    inputs.append(f"{sid}@{rev}#{b['block']}:{b['text_sha256'][:12]}")
                    resp = provider.complete(prompt_version, prompt_text, {**b, "anchor": anchor})
                    for u in resp.get("unresolved", []):
                        unresolved.append({"anchor": anchor, "text": u["text"], "reason": u["reason"]})
                    for c in resp["candidates"]:
                        ev = {"anchor": anchor, "relation": c["relation"], "kind": "documented",
                              "quote_policy": "private-pointer" if S.is_restricted(r) else "quote-internal"}
                        payload = {k: c[k] for k in ("kind", "name", "labels", "definitions")}
                        if c.get("parent"):
                            payload["parent"] = c["parent"]
                        payload["translation"] = c.get("translation", {})
                        for ref in ("domain", "range"):
                            if c.get(ref):
                                target = by_name.get(c[ref])
                                if target is None:
                                    raise ObaiError("schema_validation", f"{c['name']} {ref} refers to unknown {c[ref]}")
                                payload[ref] = target["id"]
                        existing = by_name.get(c["name"])
                        if existing is None:
                            pid = _next_id(list(proposals), "P")
                            prop = {"id": pid, "group": "terms/core", "revisions": []}
                            self._add_revision(prop, payload, [ev], {"run": None, "confidence": c["confidence"],
                                                                     "rationale": c["rationale"]})
                            proposals[pid] = by_name[c["name"]] = prop
                            created.append(pid)
                        else:
                            last = existing["revisions"][-1]
                            evs = last["evidence"] if ev in last["evidence"] else last["evidence"] + [ev]
                            merged = {**last["payload"], **{k: v for k, v in payload.items()}}
                            if self._rev_hash(merged, evs) == last["hash"]:
                                reused.append(existing["id"])
                            elif existing["id"] in created or existing["id"] in revised:
                                # same run: extend the revision this run is creating
                                last["payload"], last["evidence"] = merged, evs
                                last["hash"] = self._rev_hash(merged, evs)
                            else:
                                self._add_revision(existing, merged, evs, {"run": None, "confidence": c["confidence"],
                                                                          "rationale": c["rationale"]})
                                revised.append(existing["id"])
            rid = _next_id([Path(p).stem for p in self.store.list("runs", ".yaml")], "RUN")
            touched = sorted(set(created + revised))
            for pid in touched:
                proposals[pid]["revisions"][-1]["origin"]["run"] = rid
                proposals[pid]["revisions"][-1]["hash"] = self._rev_hash(proposals[pid]["revisions"][-1]["payload"],
                                                                         proposals[pid]["revisions"][-1]["evidence"])
                tx.write_yaml(f"src/proposals/{pid}.yaml", proposals[pid])
            run = {"id": rid, "stage": "term-extraction", "prompt": {"version": prompt_version, "sha256": prompt_hash},
                   **plan, "inputs": inputs, "corpus_digest": self.corpus_digest(),
                   "outputs": {"created": created, "revised": revised, "reused": sorted(set(reused)),
                               "unresolved": unresolved},
                   "cost": {"amount": 0, "basis": "recorded provider, no model call"}}
            tx.write_yaml(f"runs/{rid}.yaml", run)
            return {"run": rid, "created": created, "revised": revised, "reused": sorted(set(reused)),
                    "unresolved": len(unresolved), "plan": plan}
        return self.mutate("extract.run", request_id, expected_revision, fn)

    @staticmethod
    def _rev_hash(payload: dict, evidence: list) -> str:
        return digest({"payload": payload, "evidence": sorted(evidence, key=lambda e: json.dumps(e, sort_keys=True))})

    def _add_revision(self, prop: dict, payload: dict, evidence: list, origin: dict) -> None:
        rev = len(prop["revisions"]) + 1
        prop["revisions"].append({"revision": rev, "payload": payload, "evidence": evidence, "origin": origin,
                                  "hash": self._rev_hash(payload, evidence)})

    def _load_proposals(self) -> list[dict]:
        return [self.store.read_yaml(p) for p in self.store.list("src/proposals", ".yaml")]

    def propose_term(self, payload: dict, *, evidence: list[dict] | None = None, group: str = "terms/core",
                     by: str = "caller", request_id: str, expected_revision: int | None = None) -> dict:
        """Author a proposal directly (owner, editor or agent). It stays proposed until the owner approves.

        payload: kind (class|object_property), name, labels, definitions, optional translation, parent,
        domain, range (proposal IDs or IRIs declared in a locked import).
        evidence: [{"source": "SRC-001", "block": n, "relation": "supports|contradicts|context"}].
        """
        for k in ("kind", "name", "labels", "definitions"):
            if k not in payload:
                raise ObaiError("schema_validation", f"a proposal needs {k}")
        if payload["kind"] not in ("class", "object_property"):
            raise ObaiError("unsupported_construct", "increment B proposes classes and object properties only")
        if not {"en"} <= set(payload["labels"]):
            raise ObaiError("schema_validation", "labels need at least en")
        rows = {r["source_id"]: r for r in self.sources()}
        evs = []
        for ev in evidence or []:
            r = rows.get(ev["source"])
            if r is None:
                raise ObaiError("not_found", f"no source {ev['source']}")
            block = next((b for b in self._blocks(r["source_id"], int(r["revision"])) if b["block"] == ev["block"]), None)
            if block is None:
                raise ObaiError("not_found", f"{ev['source']} has no block {ev['block']}")
            evs.append({"anchor": S.anchor_for(r["source_id"], int(r["revision"]), r["sha256"], block),
                        "relation": ev.get("relation", "supports"), "kind": "documented",
                        "quote_policy": "private-pointer" if S.is_restricted(r) else "quote-internal"})
        names = {p["revisions"][-1]["payload"]["name"] for p in self._load_proposals()}
        if payload["name"] in names:
            raise ObaiError("conflict", f"a proposal named {payload['name']} exists; revise it instead")

        def fn(tx):
            pid = _next_id([p["id"] for p in self._load_proposals()], "P")
            prop = {"id": pid, "group": group, "revisions": []}
            clean = {k: payload[k] for k in ("kind", "name", "labels", "definitions", "translation", "parent",
                                             "domain", "range") if payload.get(k) is not None}
            clean.setdefault("translation", {})
            self._add_revision(prop, clean, evs, {"manual": by})
            tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
            return {"proposal": pid, "revision": 1, "status": "proposed"}
        return self.mutate("proposal.add", request_id, expected_revision, fn)

    def revise_proposal(self, pid: str, changes: dict, *, by: str = "caller", request_id: str,
                        expected_revision: int | None = None) -> dict:
        """Propose a new revision (any caller may propose; only the owner approves)."""
        allowed = {"labels", "definitions", "translation", "domain", "range", "parent"}
        if not set(changes) <= allowed:
            raise ObaiError("unsupported_construct", f"increment A can revise only {sorted(allowed)}")
        check_id(pid, "proposal id")
        prop = self.store.read_yaml(f"src/proposals/{pid}.yaml")
        if prop is None:
            raise ObaiError("not_found", f"no proposal {pid}")

        def fn(tx):
            last = prop["revisions"][-1]
            payload = json.loads(json.dumps(last["payload"]))
            for k, v in changes.items():
                payload[k] = {**payload.get(k, {}), **v} if isinstance(v, dict) else v
            if self._rev_hash(payload, last["evidence"]) == last["hash"]:
                return {"proposal": pid, "revision": last["revision"], "status": "unchanged"}
            self._add_revision(prop, payload, last["evidence"], {"edit": by})
            tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
            return {"proposal": pid, "revision": prop["revisions"][-1]["revision"], "status": "proposed"}
        return self.mutate("proposal.revise", request_id, expected_revision, fn)

    # ======================================================================
    # review and approval
    # ======================================================================
    def proposal_states(self) -> list[dict]:
        approved: dict[str, dict] = {}
        for e in self.valid_events():
            if e["type"] == "proposal.approve":
                for m in e["members"]:
                    approved[m["proposal"]] = {**m, "event": e["id"], "reviewer": e["reviewer"], "time": e["time"]}
        minted = {r["proposal"]: r for r in self.ids()}
        out = []
        for p in self._load_proposals():
            last = p["revisions"][-1]
            a = approved.get(p["id"])
            if a is None:
                status = "proposed"
            elif a["revision"] == last["revision"]:
                status = "approved"
            else:
                status = "changed-after-approval"
            out.append({"proposal": p["id"], "group": p["group"], "name": last["payload"]["name"],
                        "kind": last["payload"]["kind"], "latest_revision": last["revision"], "latest_hash": last["hash"],
                        "approved_revision": a["revision"] if a else None, "status": status,
                        "term_id": minted.get(p["id"], {}).get("id"), "labels": last["payload"]["labels"]})
        return out

    def group_view(self, group: str) -> dict:
        """The frozen view an owner approves: pending members with exact revisions and hashes."""
        design = self.approved_design()
        members = [{"proposal": st["proposal"], "revision": st["latest_revision"], "hash": st["latest_hash"]}
                   for st in self.proposal_states() if st["group"] == group and st["status"] != "approved"]
        view = {"group": group, "design": design, "members": members, "mint": self.mint_plan(members)}
        view["approval_digest"] = digest({"group": group, "design": design["digest"] if design else None,
                                          "members": members, "mint": view["mint"]})
        return view

    def approve_group(self, group: str, members: list[dict], design_digest: str, authority=None, *,
                      signature: str | None = None, prev: str | None = None, rationale: str, request_id: str,
                      expected_revision: int | None = None) -> dict:
        """Owner decision over the exact members shown; the signed statement also fixes the minted IDs."""
        self._guard(authority, signature)
        design = self.approved_design()
        if design is None:
            raise ObaiError("missing_dependency", "approve a design revision before approving terms")
        if design["digest"] != design_digest:
            raise ObaiError("conflict", "approval was prepared against a different design revision")
        view = self.group_view(group)
        shown = self._members(members)
        if not shown:
            raise ObaiError("invalid_request", "no members to approve")
        if shown != view["members"]:
            changed = [m for m in view["members"] if m not in shown] + [m for m in shown if m not in view["members"]]
            raise ObaiError("conflict", "the group changed since it was shown; nothing was approved",
                            {"changed": changed})
        props = {p["id"]: p for p in self._load_proposals()}
        states = {s["proposal"]: s for s in self.proposal_states()}
        member_ids = {m["proposal"] for m in shown}
        external = self.declared_external_iris()
        for m in shown:
            payload = props[m["proposal"]]["revisions"][m["revision"] - 1]["payload"]
            for ref in ("domain", "range", "parent"):
                t = payload.get(ref)
                if not t:
                    continue
                if self._is_external_ref(t):
                    if t not in external:
                        raise ObaiError("missing_dependency", f"{m['proposal']} {ref} {t} is not declared in any "
                                                              "locked import")
                elif t not in member_ids and states[t]["approved_revision"] is None:
                    raise ObaiError("missing_dependency", f"{m['proposal']} {ref} {t} is not approved")
        body = {"group": group,
                "design": {"id": design["design"], "revision": design["revision"], "digest": design["digest"]},
                "members": shown, "minted": view["mint"]}

        def after(tx, event):
            ids = self.ids() + [{"id": m["id"], "kind": props[m["proposal"]]["revisions"][0]["payload"]["kind"],
                                 "proposal": m["proposal"], "first_version": m["first_version"]} for m in event["minted"]]
            tx.write(IDS_PATH, _tsv(ids, ["id", "kind", "proposal", "first_version"]))  # projection only
            return {"approved": [m["proposal"] for m in shown], "minted": event["minted"]}
        return self._record("proposal.approve", body, authority=authority, signature=signature, prev=prev,
                            rationale=rationale, request_id=request_id, expected_revision=expected_revision,
                            after=after)

    @staticmethod
    def _is_external_ref(ref: str) -> bool:
        return ref.startswith(("http://", "https://"))

    # ======================================================================
    # deterministic build
    # ======================================================================
    def _approved_terms(self) -> list[dict]:
        problems = self.event_problems()
        if problems:
            raise ObaiError("policy_denied", "approval events failed verification; build stopped", problems)
        events = self.events()
        props = {p["id"]: p for p in self._load_proposals()}
        minted = {r["proposal"]: r for r in self.ids()}
        approval: dict[str, tuple[dict, dict]] = {}
        for e in events:
            if e["type"] == "proposal.approve":
                for m in e["members"]:
                    approval[m["proposal"]] = (m, e)
        terms = []
        for pid in sorted(approval):
            m, e = approval[pid]
            rev = props[pid]["revisions"][m["revision"] - 1]
            if rev["hash"] != m["hash"]:
                raise ObaiError("conflict", f"{pid}@{m['revision']} no longer matches its approval hash")
            terms.append({"proposal": pid, "revision": m["revision"], "payload": rev["payload"],
                          "evidence": rev["evidence"], "event": e, "id": minted[pid]["id"],
                          "first_version": minted[pid]["first_version"]})
        return terms

    def term_iri(self, pid: str) -> str | None:
        row = next((r for r in self.ids() if r["proposal"] == pid), None)
        return self.config()["base_iri"] + row["id"] if row else None

    def build(self) -> dict:
        cfg = self.config()
        problems = self.event_problems()
        if problems:
            raise ObaiError("policy_denied", "approval events failed verification; build stopped", problems)
        design = self.approved_design()
        if design is None:
            raise ObaiError("missing_dependency", "no approved design revision")
        imp = self.import_problems()
        if imp:
            raise ObaiError("missing_dependency", "import lock problem; build stopped", imp)
        base, ver = cfg["base_iri"], cfg["version"]
        gov = base + "gov/"
        onto = base + "ontology/core"
        terms = self._approved_terms()
        iri_of = {t["proposal"]: base + t["id"] for t in terms}
        T: set[tuple] = set()
        add = lambda s, p, o: T.add((s, p, o))  # noqa: E731
        add(onto, RDF_TYPE, iri(OWL + "Ontology"))
        add(onto, OWL + "versionIRI", iri(f"{base}{ver}/core"))
        add(onto, OWL + "versionInfo", lit(ver))
        add(onto, RDFS + "label", lit(f"{cfg['name']} — core", "en"))
        add(onto, RDFS + "label", lit(f"{cfg['name']} — noyau", "fr"))
        add(onto, gov + "designRevision", lit(f"{design['design']}@{design['revision']} sha256:{design['digest']}"))
        for e in self.lock():
            add(onto, OWL + "imports", iri(e["version_iri"] or e["ontology_iri"]))
        add(SKOS + "definition", RDF_TYPE, iri(OWL + "AnnotationProperty"))  # OWL 2 DL: declare it
        for gp in GOV_PROPS:
            add(gov + gp, RDF_TYPE, iri(OWL + "AnnotationProperty"))
            add(gov + gp, RDFS + "label", lit(re.sub(r"(?<!^)([A-Z])", r" \1", gp).lower(), "en"))
        for t in terms:
            s, pl, e = base + t["id"], t["payload"], t["event"]
            add(s, RDF_TYPE, iri(OWL + ("Class" if pl["kind"] == "class" else "ObjectProperty")))
            add(s, RDFS + "isDefinedBy", iri(onto))
            for lang, text in pl["labels"].items():
                add(s, RDFS + "label", lit(text, lang))
            for lang, text in pl["definitions"].items():
                add(s, SKOS + "definition", lit(text, lang))
            parent_pred = RDFS + ("subClassOf" if pl["kind"] == "class" else "subPropertyOf")
            for ref, pred in (("domain", RDFS + "domain"), ("range", RDFS + "range"), ("parent", parent_pred)):
                if pl.get(ref):
                    target = pl[ref] if self._is_external_ref(pl[ref]) else iri_of.get(pl[ref])
                    if target is None:
                        raise ObaiError("missing_dependency", f"{t['proposal']} {ref} is not approved")
                    add(s, pred, iri(target))
            add(s, gov + "governanceStatus", lit("approved"))
            add(s, gov + "approvedBy", lit(e["reviewer"]["name"]))
            add(s, gov + "approvalAuthority", lit(e["reviewer"]["authority"]))
            add(s, gov + "approvalDate", lit(e["time"][:10], datatype=XSD + "date"))
            add(s, gov + "approvalEvent", lit(e["id"]))
            add(s, gov + "proposalRevision", lit(f"{t['proposal']}@{t['revision']}"))
            add(s, gov + "introducedIn", lit(t["first_version"]))
            for lang, st in sorted(pl.get("translation", {}).items()):
                add(s, gov + "translationStatus", lit(f"{lang}:{st}"))
            for ev in t["evidence"]:  # logical source IDs only: never paths or passages
                add(s, gov + "evidenceSource", lit(f"{ev['anchor']['source']}@{ev['anchor']['revision']}"))
        writer = Writer({"owl": OWL, "rdfs": RDFS, "skos": SKOS, "xsd": XSD, "gov": gov, "ob": base})
        ttl = writer.serialize(T, first_subject=onto)
        # Self-check: the canonical text parses back to an isomorphic graph.
        g1 = rdflib.Graph().parse(data=ttl.decode("utf-8"), format="turtle")
        g2 = rdflib.Graph()
        for s, p, o in T:
            g2.add((rdflib.URIRef(s), rdflib.URIRef(p),
                    rdflib.URIRef(o[1]) if o[0] == "iri" else
                    rdflib.Literal(o[1], lang=o[2] or None, datatype=rdflib.URIRef(o[3]) if o[3] else None)))
        if not rdflib.compare.isomorphic(g1, g2):
            raise ObaiError("conflict", "canonical Turtle does not round-trip; build stopped")
        _atomic_write(self.store.path(ONTOLOGY_OUT), ttl)
        from .quality import shapes_bytes
        _atomic_write(self.store.path(SHAPES_OUT), shapes_bytes(self, sorted(base + t["id"] for t in terms)))
        pending = [s for s in self.proposal_states() if s["status"] != "approved"]
        return {"ontology": ONTOLOGY_OUT, "graph_digest": sha256_bytes(ttl), "triples": len(T),
                "approved_terms": len(terms), "pending_excluded": [p["proposal"] for p in pending],
                "design": f"{design['design']}@{design['revision']}"}

    # ======================================================================
    # competency questions (exact oracle)
    # ======================================================================
    def _bindings(self, cq: dict) -> dict[str, str | None]:
        return {name: self.term_iri(pid) for name, pid in cq["bindings"].items()}

    @staticmethod
    def materialize(template: str, bindings: dict[str, str | None]) -> str | None:
        if any(v is None for v in bindings.values()):
            return None
        out = template
        for name, value in bindings.items():
            out = out.replace("{{" + name + "}}", f"<{value}>")
        return out

    def release_graph(self) -> str:
        """The graph the gate checks and the release ships: the built module plus locked imports."""
        return self.store.read_bytes(ONTOLOGY_OUT).decode("utf-8") + "".join(
            "\n" + t for t in self.locked_import_texts())

    def check(self, inject: str = "") -> dict:
        """Run the full quality gate. `inject` is extra Turtle for defect-injection tests only."""
        ttl = self.store.path(ONTOLOGY_OUT)
        if not ttl.exists():
            raise ObaiError("missing_dependency", "run obai build first")
        ontology = ttl.read_text(encoding="utf-8")
        registered = self.available_sources()
        acc = self.accepted_orsd()
        report = {"cqs": [], "ok": True, "orsd_findings": self._orsd_findings(acc or self.orsd() or {}),
                  "orsd_accepted": acc["revision"] if acc else None, "cq_status": self.cq_status()}
        if acc is None:
            report["ok"] = False
        design = self.approved_design()
        if acc is not None and design is not None:
            d = self.store.read_yaml(f"design/revisions/{design['design']}@{design['revision']}.yaml")
            if d["orsd"]["digest"] != digest(acc):
                report["design_orsd_mismatch"] = (f"the approved design {design['design']}@{design['revision']} builds on "
                                                  f"ORSD r{d['orsd']['revision']}, but the accepted ORSD is "
                                                  f"r{acc['revision']}; approve a design revision built on it")
                report["ok"] = False
        for st in report["cq_status"]:
            if st["accepted_revision"] is None:
                report["ok"] = False  # an unaccepted CQ cannot serve as a test oracle
        for content in self.accepted_cqs():
            cq, cid = content["cq"], content["id"]
            b = self._bindings(cq)
            query = self.materialize(content["query"], b)
            results = []
            for sc in cq["scenarios"]:
                missing = sorted((set(cq.get("requires_sources", [])) - registered) |
                                 set(sc.get("simulate_missing_sources", [])))
                if query is None:
                    res = {"status": "draft_stub", "rows": None, "detail": "a bound term is not approved yet"}
                elif missing:
                    res = {"status": "blocked_missing_data", "rows": None,
                           "detail": f"source coverage unknown: {', '.join(missing)} unavailable or changed; zero rows would not "
                                     f"establish zero dependencies"}
                else:
                    fx = self.materialize(content["fixtures"][sc["fixture"]], b)
                    res = run_oracle(ontology, fx, query, cq["oracle"], sc["expect"])
                ok = res["status"] == sc.get("expect_status", "passed")
                results.append({"scenario": sc["id"], "role": sc.get("role", "positive"),
                                "expected_status": sc.get("expect_status", "passed"), **res, "check_ok": ok})
                report["ok"] &= ok
            report["cqs"].append({"cq": cid, "revision": content["revision"], "query": query, "scenarios": results})
        from . import quality
        fixtures = []
        for content in self.accepted_cqs():
            b = self._bindings(content["cq"])
            for sc in content["cq"]["scenarios"]:
                if sc.get("fixture") and sc.get("role", "positive") == "positive" and \
                        sc.get("expect_status", "passed") == "passed" and None not in b.values():
                    fixtures.append(self.materialize(content["fixtures"][sc["fixture"]], b))
        terms = [self.config()["base_iri"] + r["id"] for r in self.ids()]
        graph = self.release_graph()
        gate = quality.run_gate(self, graph, terms, report, inject=inject, fixtures=fixtures,
                                import_problems=self.import_problems(),
                                baseline_results=self.baseline_query_results(graph + "\n" + inject))
        report["gate"] = gate
        report["ok"] = bool(report["ok"] and gate["ok"])
        _atomic_write(self.store.path(QUALITY_OUT), pretty_json(report))
        return report

    # ======================================================================
    # release bundle
    # ======================================================================
    def set_version(self, version: str, *, request_id: str, expected_revision: int | None = None) -> dict:
        """Set the version the next release will carry (must be newer than every existing release)."""
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ObaiError("schema_validation", "version must look like 1.2.3")
        if any(_version_key(v) >= _version_key(version) for v in self.releases()):
            raise ObaiError("conflict", f"version {version} is not newer than every existing release")

        def fn(tx):
            cfg = tx.read_yaml("project.yaml")
            old = cfg["version"]
            cfg["version"] = version
            tx.write_yaml("project.yaml", cfg)
            return {"version": version, "previous": old}
        return self.mutate("version.set", request_id, expected_revision, fn)

    def releases(self) -> list[str]:
        d = self.store.path("releases")
        vers = [p.name for p in d.iterdir() if p.is_dir() and (p / "manifest.json").exists()] if d.is_dir() else []
        return sorted(vers, key=_version_key)

    def parent_release(self, version: str) -> str | None:
        older = [v for v in self.releases() if _version_key(v) < _version_key(version)]
        return older[-1] if older else None

    def _check_descent(self, parent: str | None) -> None:
        """The event history must extend the one recorded by the previous release (no truncation/rewrite)."""
        if parent is None:
            return
        m = json.loads(self.store.read_bytes(f"releases/{parent}/manifest.json"))
        chain = m.get("event_chain") or {"head": "genesis", "length": 0}
        hs = self._event_hashes()
        n = chain["length"]
        if n and (len(hs) < n or hs[n - 1] != chain["head"]):
            raise ObaiError("conflict", f"the event history no longer contains the history released in {parent} "
                                        "(events removed or rewritten); release blocked", chain)

    def prepare_release(self) -> dict:
        cfg = self.config()
        version = cfg["version"]
        parent = self.parent_release(version)
        self._check_descent(parent)
        build = self.build()
        report = self.check()
        if not report["ok"]:
            raise ObaiError("conflict", "quality checks failed; release blocked", report)
        design = self.approved_design()
        orsd = self.accepted_orsd()
        staging = self.store.path(f"release-staging/{version}")
        shutil.rmtree(staging, ignore_errors=True)
        files: dict[str, bytes] = {"ontology/core.ttl": self.store.read_bytes(ONTOLOGY_OUT),
                                   "ontology/shapes.ttl": self.store.read_bytes(SHAPES_OUT)}
        for e in self.lock():
            files[e["file"]] = self.store.read_bytes(e["file"])
            for c in e.get("companions", []):
                files[c["file"]] = self.store.read_bytes(c["file"])
        if self.lock():
            files["catalog-v001.xml"] = self.catalog_xml()
        expected = {}
        accepted_cqs = self.accepted_cqs()
        for content in accepted_cqs:
            cq, cid = content["cq"], content["id"]
            b = self._bindings(cq)
            files[f"queries/{cid}.rq"] = self.materialize(content["query"], b).encode("utf-8")
            scen = []
            for sc in cq["scenarios"]:
                entry = {"scenario": sc["id"], "role": sc.get("role", "positive"),
                         "expect_status": sc.get("expect_status", "passed"), "expect": sc["expect"],
                         "question": cq["question"]}
                if sc.get("simulate_missing_sources"):
                    entry["fixture"] = None
                    entry["note"] = "absent-data case: no fixture; the answer is unknown, not zero"
                else:
                    entry["fixture"] = f"fixtures/{cid}/{sc['fixture']}"
                    files[entry["fixture"]] = self.materialize(content["fixtures"][sc["fixture"]], b).encode("utf-8")
                scen.append(entry)
            expected[cid] = {"oracle": cq["oracle"], "scenarios": scen}
            files[f"expected/{cid}.json"] = pretty_json(expected[cid])
        compat = None
        if parent:
            from .compat import compare
            compat = compare(self.store.path(f"releases/{parent}"), files["ontology/core.ttl"].decode("utf-8"),
                             cfg["base_iri"])
            files["compatibility.json"] = pretty_json(compat)
            note = self.store.path(f"docs/migrations/{version}.md")
            if compat["classification"] == "breaking":
                if not note.exists():
                    raise ObaiError("conflict", f"breaking changes since {parent}: write a consumer migration note in "
                                                f"docs/migrations/{version}.md before releasing", compat)
                files["MIGRATION.md"] = note.read_bytes()
        events = [e for e in self.events() if e["type"] != "owner.enroll"]
        authorities = sorted({e["reviewer"]["authority"] for e in events})
        key = self.owner_key()
        signed = [{"event": e["id"], "statement": self._event_statement(e).decode("utf-8"), "signature": e["signature"]}
                  for e in events if e["reviewer"]["authority"] == AUTHORITY_SIGNED]
        files["approvals/approvals.json"] = pretty_json({
            "owner_key": {k: key[k] for k in ("public_key", "fingerprint", "origin")} if key else None,
            "signed_approvals": signed,
            "unsigned_approvals": [{"event": e["id"], "authority": e["reviewer"]["authority"]}
                                   for e in events if e["reviewer"]["authority"] != AUTHORITY_SIGNED]})
        fixture_notice = ("Approvals in this bundle were made by the scripted fixture owner (test-fixture behavior), "
                          "not by a human decision.") if AUTHORITY_FIXTURE in authorities else None
        files["README.en.md"] = self._readme("en", version, build, fixture_notice).encode("utf-8")
        files["README.fr.md"] = self._readme("fr", version, build, fixture_notice).encode("utf-8")
        manifest = {
            "release": version, "project": cfg["name"], "project_schema": cfg["schema_version"],
            "ontology_iri": cfg["base_iri"] + "ontology/core", "version_iri": f"{cfg['base_iri']}{version}/core",
            "orsd": {"revision": orsd["revision"], "digest": digest(orsd)},
            "cqs": [{"id": c["id"], "revision": c["revision"], "digest": c["digest"]} for c in accepted_cqs],
            "event_chain": self.chain_head(),
            "compatibility": {"parent": parent, "classification": compat["classification"] if compat else "initial",
                              "changes": len(compat["changes"]) if compat else 0},
            "design": {"id": design["design"], "revision": design["revision"], "digest": design["digest"]},
            "graph_digest": build["graph_digest"], "parent_release": parent,
            "dependency_lock": {"imports": [{k: e[k] for k in ("id", "version", "role", "ontology_iri", "version_iri",
                                                                "file", "sha256", "license")} for e in self.lock()]},
            "approvals": {"events": [e["id"] for e in events], "authorities": authorities,
                          "owner_key_fingerprint": key["fingerprint"] if key else None, "signed": len(signed),
                          "approved_terms": build["approved_terms"], "notice": fixture_notice},
            "excluded": {"pending_proposals": build["pending_excluded"],
                         "restricted_sources": sorted(r["source_id"] for r in self.sources() if S.is_restricted(r))},
            "data_origin": cfg.get("data_origin", "not declared"),
            "quality": {"ok": report["ok"], "cqs": {c["cq"]: [s["scenario"] + ":" + s["status"] for s in c["scenarios"]]
                                                    for c in report["cqs"]},
                        "checks": {c["id"]: c["status"] for c in report["gate"]["checks"]},
                        "robot": report["gate"]["robot"]},
            "tools": {"obai": __version__, "python": platform.python_version(), "rdflib": rdflib.__version__,
                      "pyoxigraph": _pyox_version()},
            "status": "prepared-local (not published)",
        }
        file_list = [{"path": k, "sha256": sha256_bytes(v)} for k, v in sorted(files.items())]
        manifest["files"] = file_list
        files["manifest.json"] = pretty_json(manifest)
        sums = "".join(f"{sha256_bytes(v)}  {k}\n" for k, v in sorted(files.items()))
        files["SHA256SUMS"] = sums.encode("utf-8")
        self._leak_scan(files)
        for rel, data in files.items():
            _atomic_write(staging / rel, data)
        dest = self.store.path(f"releases/{version}")
        if dest.exists():
            if _tree_digest(dest) == _tree_digest(staging):
                shutil.rmtree(staging)
                return {"release": version, "path": str(dest), "status": "unchanged", "graph_digest": build["graph_digest"]}
            raise ObaiError("conflict", f"release {version} already exists with different content; bundles are immutable")
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staging, dest)
        return {"release": version, "path": str(dest), "status": "prepared", "graph_digest": build["graph_digest"],
                "files": len(files)}

    def _readme(self, lang: str, version: str, build: dict, notice: str | None) -> str:
        cfg = self.config()
        if lang == "fr":
            lines = [f"# {cfg['name']} — version {version}", "",
                     f"Origine des données : {cfg.get('data_origin_fr', cfg.get('data_origin', 'non déclarée'))}", "",
                     f"- Termes approuvés : {build['approved_terms']}",
                     f"- Empreinte du graphe : `{build['graph_digest']}`",
                     "- Vérifier : `obai release verify <dossier>`"]
            if notice:
                lines += ["", "**Approbations scriptées (comportement de jeu d'essai), pas une décision humaine.**"]
        else:
            lines = [f"# {cfg['name']} — release {version}", "", f"Data origin: {cfg.get('data_origin', 'not declared')}", "",
                     f"- Approved terms: {build['approved_terms']}", f"- Graph digest: `{build['graph_digest']}`",
                     "- Verify: `obai release verify <folder>`"]
            if notice:
                lines += ["", f"**{notice}**"]
        return "\n".join(lines) + "\n"

    def _leak_scan(self, files: dict[str, bytes]) -> None:
        forbidden: set[str] = {"/Users/", str(Path.home()), str(self.store.root)}
        for r in S.read_registry(self.store):
            forbidden.add(r["origin"])
            if S.is_restricted(r):
                for b in self._blocks(r["source_id"], int(r["revision"])):
                    if b["kind"] != "paragraph":
                        continue
                    forbidden.add(b["text"])
                    forbidden.update(t for t in re.findall(r"[A-Za-z0-9-]{12,}", b["text"]))
                    forbidden.update(s.strip() for s in re.split(r"[.;:]\s", b["text"]) if len(s.strip()) >= 24)
        hits = [{"file": name, "match": f[:40]} for name, data in files.items()
                for f in forbidden if f and f in data.decode("utf-8", "replace")]
        if hits:
            raise ObaiError("leak_detected", "restricted content or local paths found in the release staging", hits)

    # ======================================================================
    # status / coverage
    # ======================================================================
    def status(self) -> dict:
        from .index import ensure_index
        return ensure_index(self)


def _version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else x for x in re.split(r"[.-]", v))


def _pyox_version() -> str:
    import pyoxigraph
    return getattr(pyoxigraph, "__version__", "unknown")


def _tree_digest(root: Path) -> str:
    return digest(sorted([str(p.relative_to(root)), sha256_file(p)] for p in Path(root).rglob("*") if p.is_file()))


def run_oracle(ontology_ttl: str, fixture_ttl: str, query: str, oracle: dict, expect) -> dict:
    """Evaluate a CQ in pyoxigraph and compare with the exact expected answer.

    oracle.kind: rows (unordered set, or ordered when oracle.ordered), ask (boolean) or count
    (one numeric value, |actual - expected| <= expect.tolerance, default 0). For backward
    compatibility `expect` may be a bare row list.
    """
    import pyoxigraph as ox
    if isinstance(expect, list):
        expect = {"rows": expect}
    kind = oracle.get("kind", "rows")
    try:
        store = ox.Store()
        store.load(ontology_ttl.encode("utf-8"), ox.RdfFormat.TURTLE)
        store.load(fixture_ttl.encode("utf-8"), ox.RdfFormat.TURTLE)
        res = store.query(query)
        if kind == "ask":
            if not isinstance(res, ox.QueryBoolean):
                raise ValueError("an ASK oracle needs an ASK query")
            got = bool(res)
            same = got is bool(expect["boolean"])
            return {"status": "passed" if same else "failed", "rows": [[got]],
                    "detail": "exact match" if same else f"expected {expect['boolean']}, got {got}"}
        cols = oracle["columns"]
        rows = [[sol[c].value if sol[c] is not None else None for c in cols] for sol in res]
    except Exception as exc:  # noqa: BLE001 - reported as an execution error, never as pass/fail
        return {"status": "error", "rows": None, "detail": str(exc)}
    if kind == "count":
        try:
            got = float(rows[0][0]) if rows and rows[0][0] is not None else None
        except (TypeError, ValueError):
            return {"status": "error", "rows": rows, "detail": "count oracle: the value is not numeric"}
        tol = float(expect.get("tolerance", 0))
        same = got is not None and abs(got - float(expect["count"])) <= tol
        return {"status": "passed" if same else "failed", "rows": rows,
                "detail": "within tolerance" if same else f"expected {expect['count']}±{tol:g}, got {got}"}
    expected_rows = expect["rows"]
    if oracle.get("ordered"):
        same = rows == expected_rows
    else:
        same = sorted(map(tuple, rows)) == sorted(map(tuple, expected_rows))
    return {"status": "passed" if same else "failed", "rows": rows,
            "detail": "exact match" if same else f"expected {expected_rows}, got {rows}"}
