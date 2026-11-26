"""Consumer-side verification of a release bundle (needs only the bundle folder)."""
from __future__ import annotations

import json
from pathlib import Path

from .service import run_oracle
from .util import sha256_file


def verify_bundle(folder: str | Path) -> dict:
    root = Path(folder).resolve()
    problems: list[str] = []
    sums_path = root / "SHA256SUMS"
    if not sums_path.exists():
        return {"ok": False, "problems": ["SHA256SUMS missing"], "scenarios": []}
    listed = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        h, _, rel = line.partition("  ")
        listed[rel] = h
    present = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()} - {"SHA256SUMS"}
    for rel in sorted(present - set(listed)):
        problems.append(f"unlisted file: {rel}")
    for rel, h in sorted(listed.items()):
        p = root / rel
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
                res = run_oracle(ontology, (root / sc["fixture"]).read_text(encoding="utf-8"), query,
                                 exp["oracle"], sc.get("expect", sc.get("expected_rows")))
            ok = res["status"] == sc["expect_status"]
            if not ok:
                problems.append(f"{cid}/{sc['scenario']}: expected {sc['expect_status']}, got {res['status']}")
            scenarios.append({"cq": cid, "scenario": sc["scenario"], "status": res["status"],
                              "expected_status": sc["expect_status"], "rows": res["rows"], "ok": ok})
    approvals_file = root / "approvals" / "approvals.json"
    signatures = {"checked": 0, "valid": 0}
    if approvals_file.exists():
        from .ownerkey import verify
        appr = json.loads(approvals_file.read_text(encoding="utf-8"))
        for a in appr["signed_approvals"]:
            signatures["checked"] += 1
            if appr["owner_key"] and verify(appr["owner_key"]["public_key"], a["statement"].encode("utf-8"),
                                             a["signature"]):
                signatures["valid"] += 1
            else:
                problems.append(f"approval signature invalid: {a['event']}")
        signatures["owner_key_fingerprint"] = (appr["owner_key"] or {}).get("fingerprint")
    else:
        problems.append("approvals/approvals.json missing")
    return {"ok": not problems, "release": manifest["release"], "signatures": signatures, "graph_digest": manifest["graph_digest"],
            "approvals_notice": manifest["approvals"].get("notice"), "problems": problems, "scenarios": scenarios}
