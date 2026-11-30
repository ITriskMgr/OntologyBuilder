"""Consumer-side verification of a release bundle (needs only the bundle folder)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .service import run_oracle
from .util import ObaiError, inside, sha256_file


def _event_number(event_id) -> int | None:
    m = re.fullmatch(r"EV-(\d+)", str(event_id))
    return int(m.group(1)) if m else None


def _owner_keys(appr: dict) -> tuple[list[tuple[int, dict]], list[str]]:
    """[(event number it starts after, key)], oldest first. After a handover, each later key must be introduced by a
    statement that both the key before it and the new key signed; the last one must be the bundle's owner key."""
    from .ownerkey import fingerprint, verify
    current = appr.get("owner_key")
    if not appr.get("handovers") and not appr.get("owner_keys"):
        return ([(0, current)] if current else []), []
    try:
        listed, handovers = appr["owner_keys"], appr["handovers"]
        if len(listed) != len(handovers) + 1:
            return [], ["owner key history is incomplete"]
        keys = [(0, listed[0])]
        if fingerprint(listed[0]["public_key"]) != listed[0]["fingerprint"]:
            return [], ["owner key history: a fingerprint does not match its key"]
        project = None
        for new, h in zip(listed[1:], handovers):
            start, old = keys[-1]
            n, st, msg = _event_number(h["event"]), json.loads(h["statement"]), h["statement"].encode("utf-8")
            project = project or st.get("project")
            if not (n is not None and n > start and h["event"] == new["event"] and st.get("app") == "OntologyBuilder AI"
                    and st.get("action") == "owner.handover" and st.get("project") == project
                    and st.get("old_key") == old["fingerprint"] and st.get("public_key") == new["public_key"]
                    and fingerprint(new["public_key"]) == new["fingerprint"]
                    and new["public_key"] not in [k["public_key"] for _, k in keys]
                    and verify(old["public_key"], msg, h["signature"])
                    and verify(new["public_key"], msg, h["new_key_signature"])):
                return [], [f"owner key handover invalid: {h['event']}"]
            keys.append((n, new))
        for a in appr["signed_approvals"]:
            if json.loads(a["statement"]).get("project") != project:
                return [], ["owner key history belongs to another project"]
        if not current or current["public_key"] != keys[-1][1]["public_key"]:
            return [], ["owner key history does not end with this bundle's owner key"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return [], ["owner key history is damaged"]
    return keys, []


def _refuse_links(root: Path) -> None:
    """A folder from someone else: no link in it may lead to another file. Git's own folder is never read."""
    for at, dirs, names in os.walk(root):
        if Path(at) == root and ".git" in dirs:
            dirs.remove(".git")
        for name in sorted(dirs + names):
            inside(root, (Path(at) / name).relative_to(root).as_posix())


def verify_bundle(folder: str | Path) -> dict:
    """`folder` can come from someone else: a link in it, or a name in its records that leads outside it, stops the
    verification before that file is read. The report then has `refused`, and no scenario results."""
    root = Path(folder).resolve()  # the folder that the user names can itself be reached through a link
    try:
        _refuse_links(root)
        return _verify(root)
    except ObaiError as e:
        if e.code != "policy_denied":
            raise
        return {"ok": False, "refused": True, "problems": [e.message], "scenarios": []}


def _verify(root: Path) -> dict:
    problems: list[str] = []
    sums_path = root / "SHA256SUMS"
    if not sums_path.exists():
        return {"ok": False, "problems": ["SHA256SUMS missing"], "scenarios": []}
    listed = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        h, _, rel = line.partition("  ")
        listed[rel] = h
    paths = {rel: inside(root, rel) for rel in listed}  # every name is checked before the first file is read
    present = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()} - {"SHA256SUMS"}
    for rel in sorted(present - set(listed)):
        problems.append(f"unlisted file: {rel}")
    for rel, h in sorted(listed.items()):
        p = paths[rel]
        if not p.exists():
            problems.append(f"missing file: {rel}")
        elif sha256_file(p) != h:
            problems.append(f"checksum mismatch: {rel}")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for f in manifest["files"]:
        if listed.get(f["path"]) != f["sha256"]:
            problems.append(f"manifest and SHA256SUMS disagree: {f['path']}")
    ontology = (root / "ontology/core.ttl").read_text(encoding="utf-8")
    scenarios = []
    for exp_file in sorted((root / "expected").glob("*.json")):
        cid = exp_file.stem
        exp = json.loads(exp_file.read_text(encoding="utf-8"))
        query = (root / "queries" / f"{cid}.rq").read_text(encoding="utf-8")
        for sc in exp["scenarios"]:
            if sc["fixture"] is None:
                res = {"status": "blocked_missing_data", "rows": None, "detail": sc.get("note", "")}
            else:
                res = run_oracle(ontology, inside(root, sc["fixture"]).read_text(encoding="utf-8"), query,
                                 exp["oracle"], sc.get("expect", sc.get("expected_rows")))
            ok = res["status"] == sc["expect_status"] and not res.get("not_run")
            if res.get("not_run"):
                problems.append(f"{cid}/{sc['scenario']}: {res['detail']}")
            elif not ok:
                problems.append(f"{cid}/{sc['scenario']}: expected {sc['expect_status']}, got {res['status']}")
            scenarios.append({"cq": cid, "scenario": sc["scenario"], "status": res["status"],
                              "expected_status": sc["expect_status"], "rows": res["rows"], "ok": ok})
    approvals_file = root / "approvals" / "approvals.json"
    signatures = {"checked": 0, "valid": 0}
    if approvals_file.exists():
        from .ownerkey import verify
        appr = json.loads(approvals_file.read_text(encoding="utf-8"))
        keys, key_problems = _owner_keys(appr)
        problems += key_problems
        if appr.get("handovers"):
            signatures["handovers"] = len(appr["handovers"])
        for a in appr["signed_approvals"]:
            signatures["checked"] += 1
            n = _event_number(a["event"])
            key = next((k["public_key"] for start, k in reversed(keys) if n is not None and start < n), None)
            if key and verify(key, a["statement"].encode("utf-8"), a["signature"]):
                signatures["valid"] += 1
            else:
                problems.append(f"approval signature invalid: {a['event']}")
        signatures["owner_key_fingerprint"] = (appr["owner_key"] or {}).get("fingerprint")
    else:
        problems.append("approvals/approvals.json missing")
    return {"ok": not problems, "release": manifest["release"], "signatures": signatures, "graph_digest": manifest["graph_digest"],
            "approvals_notice": manifest["approvals"].get("notice"), "problems": problems, "scenarios": scenarios}
