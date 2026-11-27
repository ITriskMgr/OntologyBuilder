"""Rebuildable SQLite index under .obai/.

The index records the digest of its inputs. If the file is missing or its
inputs changed it is rebuilt from the project files; deleting .obai/ loses nothing.
"""
from __future__ import annotations

import json
import sqlite3

from .util import digest, sha256_bytes

INDEX = ".obai/index.sqlite"
INPUT_DIRS = ["requirements", "design/revisions", "sources", "src", "reviews", "runs", "imports"]


def inputs_digest(svc, stats: dict | None = None) -> str:
    """Fingerprint of the index inputs from file names, sizes and modification times (cheap enough to run on
    every inbox page with 50,000 proposals). Content integrity is the store's job (external-edit hashes)."""
    import hashlib
    h = hashlib.sha256()
    st = stats if stats is not None else _stats(svc)
    h.update("\n".join(f"{r}\0{v[0]}\0{v[1]}" for r, v in sorted(st.items())).encode())
    h.update(sha256_bytes(svc.store.read_bytes("project.yaml")).encode())
    return h.hexdigest()


def _stats(svc) -> dict[str, tuple[int, int]]:
    import os
    out: dict[str, tuple[int, int]] = {}
    root = str(svc.store.root)

    def walk(path: str, rel: str) -> None:
        with os.scandir(path) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    walk(e.path, rel + e.name + "/")
                elif e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False)
                    out[rel + e.name] = (st.st_size, st.st_mtime_ns)
    for d in INPUT_DIRS:
        p = os.path.join(root, d)
        if os.path.isdir(p):
            walk(p, d + "/")
    return out


def _row(s: dict) -> tuple:
    return (s["proposal"], s["group"], s["name"], s["kind"], s["status"], s["latest_revision"], s["approved_revision"],
            s["term_id"], s["labels"].get("en", ""), s["labels"].get("fr", ""), s.get("notes", 0),
            int(bool(s.get("changes_requested"))), ",".join(s.get("recommended", [])))


def fresh_index(svc) -> bool:
    """Bring the index up to date; returns True when it rebuilt fully.

    Unchanged inputs: nothing to do. Only proposal files and reviewer notes changed (the common case after an
    edit, a note or an import): those proposals' rows are recomputed in place. Anything else (an owner decision,
    a deletion, an older index): full rebuild."""
    path = svc.store.path(INDEX)
    now = _stats(svc)
    want = inputs_digest(svc, now)
    if not path.exists():
        rebuild(svc, want, now)
        return True
    con = sqlite3.connect(path)
    try:
        have = con.execute("SELECT value FROM meta WHERE key='inputs_digest'").fetchone()
        cols = {r[1] for r in con.execute("PRAGMA table_info(proposals)")}
        old = dict((r[0], (r[1], r[2])) for r in con.execute("SELECT rel, size, mtime FROM filestat"))
    except sqlite3.DatabaseError:
        have, cols, old = None, set(), None
    if have and have[0] == want and "label_en" in cols:
        con.close()
        return False
    changed = {r for r in set(now) | set(old or {}) if (old or {}).get(r) != now.get(r)}
    removed = {r for r in changed if r not in now}
    # project.yaml (the revision counter) changes on every write and does not affect proposal rows;
    # workbook export/import records do not either
    simple = old is not None and "label_en" in cols and not removed and all(
        r.startswith(("src/proposals/", "reviews/notes/", "reviews/exports/", "reviews/imports/")) for r in changed)
    if not simple:
        con.close()
        rebuild(svc, want, now)
        return True
    pids = set()
    for r in changed:
        if r.startswith("src/proposals/"):
            pids.add(r.rsplit("/", 1)[-1][:-5])
        else:
            n = svc.store.read_yaml(r) or {}
            if n.get("proposal"):
                pids.add(n["proposal"])
    ctx = svc._state_context()
    for pid in sorted(pids):
        p = svc.store.read_yaml(f"src/proposals/{pid}.yaml")
        if p is not None:
            con.execute("INSERT OR REPLACE INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", _row(svc._state_row(p, ctx)))
    con.executemany("INSERT OR REPLACE INTO filestat VALUES (?,?,?)",
                    [(r, now[r][0], now[r][1]) for r in changed])
    con.execute("UPDATE meta SET value=? WHERE key='inputs_digest'", (want,))
    con.commit()
    con.close()
    return False


def rebuild(svc, want: str | None = None, stats: dict | None = None) -> dict:
    path = svc.store.path(INDEX)
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name("index.sqlite.tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.executescript("""
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE proposals(id TEXT PRIMARY KEY, grp TEXT, name TEXT, kind TEXT, status TEXT,
                               latest_revision INT, approved_revision INT, term_id TEXT, label_en TEXT,
                               label_fr TEXT, notes INT, changes_requested INT, recommended TEXT);
        CREATE INDEX proposals_status ON proposals(status, id);
        CREATE INDEX proposals_grp ON proposals(grp, id);
        CREATE INDEX proposals_name ON proposals(name COLLATE NOCASE);
        CREATE TABLE sources(id TEXT PRIMARY KEY, revision INT, rights TEXT, confidential TEXT);
        CREATE TABLE events(id TEXT PRIMARY KEY, type TEXT, reviewer TEXT, authority TEXT);
        CREATE TABLE filestat(rel TEXT PRIMARY KEY, size INT, mtime INT);
    """)
    for s in svc.proposal_states():
        con.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", _row(s))
    for r in svc.sources():
        con.execute("INSERT INTO sources VALUES (?,?,?,?)", (r["source_id"], int(r["revision"]), r["rights"],
                                                             r["confidential"]))
    for e in svc.events():
        con.execute("INSERT INTO events VALUES (?,?,?,?)", (e["id"], e["type"], e["reviewer"]["name"],
                                                            e["reviewer"]["authority"]))
    stats = stats if stats is not None else _stats(svc)
    con.executemany("INSERT INTO filestat VALUES (?,?,?)", [(r, a, b) for r, (a, b) in stats.items()])
    con.execute("INSERT INTO meta VALUES ('inputs_digest', ?)", (want or inputs_digest(svc, stats),))
    con.commit()
    con.close()
    tmp.replace(path)
    return {"rebuilt": True}


def ensure_index(svc) -> dict:
    path = svc.store.path(INDEX)
    rebuilt = fresh_index(svc)
    want = inputs_digest(svc)
    con = sqlite3.connect(path)
    counts = dict(con.execute("SELECT status, COUNT(*) FROM proposals GROUP BY status").fetchall())
    terms = [r[0] for r in con.execute("SELECT term_id FROM proposals WHERE term_id IS NOT NULL ORDER BY term_id")]
    nsrc = con.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    nev = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    con.close()
    cfg = svc.config()
    design = svc.approved_design()
    designs = svc.design_revisions()
    orsd = svc.orsd()
    quality = svc.store.read_yaml("reports/quality.json")
    releases = sorted(p.name for p in svc.store.path("releases").iterdir()) if svc.store.path("releases").is_dir() else []
    cq_cov = []
    registered = svc.available_sources()
    accepted = {c["id"]: c for c in svc.accepted_cqs()}
    for cid in svc.cq_ids():
        content = accepted.get(cid) or svc._cq_content(cid, svc.cq_revisions(cid)[-1]["revision"])
        cq = content["cq"]
        need = cq.get("requires_sources", [])
        cq_cov.append({"cq": cq["id"], "revision": content["revision"], "accepted": cid in accepted,
                       "requires_sources": need,
                       "source_coverage": "complete" if set(need) <= registered else "unknown (missing: " +
                       ", ".join(sorted(set(need) - registered)) + ")"})
    steps = [
        {"step": "orsd", "done": orsd is not None},
        {"step": "orsd_accepted", "done": svc.accepted_orsd() is not None},
        {"step": "cqs_accepted", "done": bool(svc.cq_ids()) and all(c["accepted_revision"] for c in svc.cq_status())},
        {"step": "sources", "done": nsrc > 0},
        {"step": "design_submitted", "done": bool(designs)},
        {"step": "design_approved", "done": design is not None},
        {"step": "proposals", "done": sum(counts.values()) > 0},
        {"step": "terms_approved", "done": counts.get("approved", 0) > 0},
        {"step": "built", "done": svc.store.exists("ontology/core.ttl")},
        {"step": "checked", "done": bool(quality and quality.get("ok"))},
        {"step": "released", "done": bool(releases)},
    ]
    return {"project": cfg["name"], "revision": cfg["revision"], "fixture": bool(cfg.get("fixture")),
            "data_origin": cfg.get("data_origin"), "version": cfg["version"], "steps": steps,
            "proposals": counts, "terms": terms, "sources": nsrc, "events": nev,
            "design": design, "orsd_findings": svc._orsd_findings(orsd or {}), "cq_coverage": cq_cov,
            "quality_ok": quality.get("ok") if quality else None, "releases": releases,
            "owner_key": (lambda k: {"fingerprint": k["fingerprint"], "origin": k["origin"]} if k else None)(svc.owner_key()),
            "event_problems": svc.event_problems(), "event_chain": svc.chain_head(), "cq_status": svc.cq_status(),
            "orsd_revisions": svc.orsd_revisions(),
            "index": {"rebuilt": rebuilt, "inputs_digest": want}}


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True)
