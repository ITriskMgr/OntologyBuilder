"""Scripted fixture owner: TEST-FIXTURE BEHAVIOR, NOT A HUMAN DECISION.

Used by tests and by scripts/demo.sh to play the owner on fixture projects only
(project.yaml fixture: true). It is not reachable from the obai CLI, from any
flag or from any environment variable. Every event it writes is recorded with
authority "fixture-scripted", the build refuses such events on non-fixture
projects, and release manifests carry a visible notice.

    python -m obai.testing --project DIR accept-requirements      (latest ORSD and every CQ)
    python -m obai.testing --project DIR approve-design ODS-001
    python -m obai.testing --project DIR approve-group terms/core
    python -m obai.testing --project DIR accept-safeguards        (source rights, shapes/, migration notes)
"""
from __future__ import annotations

import argparse
import json
import sys

from .authority import OwnerAuthority, _fixture
from .service import ApplicationService
from .util import ObaiError

BANNER = "[scripted fixture owner — test-fixture behavior, not a human decision]"


def fixture_owner(svc: ApplicationService) -> OwnerAuthority:
    cfg = svc.config()
    if not cfg.get("fixture"):
        raise ObaiError("policy_denied", "the scripted fixture owner works only on projects created as fixtures")
    return _fixture(f"{cfg['owner']['name']} (scripted fixture)")


def accept_requirements(svc: ApplicationService, owner: OwnerAuthority) -> list[dict]:
    """Accept the latest ORSD revision and the latest revision of every CQ (fixture projects only)."""
    out = []
    o = svc.orsd_revisions()[-1]
    if o["status"] != "accepted":
        out.append(svc.accept_orsd(o["revision"], o["digest"], owner, rationale="Scripted fixture acceptance.",
                                   request_id=f"fixture-accept-orsd-r{o['revision']}"))
    for cid in svc.cq_ids():
        r = svc.cq_revisions(cid)[-1]
        if r["status"] != "accepted":
            out.append(svc.accept_cq(cid, r["revision"], r["digest"], owner, rationale="Scripted fixture acceptance.",
                                     request_id=f"fixture-accept-{cid}-r{r['revision']}"))
    return out


def accept_safeguards(svc: ApplicationService, owner: OwnerAuthority) -> dict:
    """Accept the current source rights, quality rules and migration notes (fixture projects only)."""
    st = svc.safeguards_status()
    if st["ok"]:
        return {"safeguards": "already accepted", "event": st["event"]}
    return svc.accept_safeguards(st["digest"], owner, rationale="Scripted fixture acceptance.",
                                 request_id=f"fixture-safeguards-{svc.chain_head()['length']}-{st['digest'][:12]}")


def fill_workbook(src: str, dst: str) -> None:
    """Test helper: a reviewer's filled-in review workbook (one comment row)."""
    import openpyxl
    wb = openpyxl.load_workbook(src)
    ws = wb["Review"]
    h = [c.value for c in ws[1]]
    ws.cell(row=2, column=h.index("action") + 1, value="comment")
    ws.cell(row=2, column=h.index("comment") + 1, value="smoke review comment")
    ws.cell(row=2, column=h.index("reviewer") + 1, value="Smoke Reviewer")
    wb.save(dst)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["fill-workbook"] and len(argv) == 3:
        fill_workbook(argv[1], argv[2])
        return 0
    ap = argparse.ArgumentParser(prog="python -m obai.testing", description=BANNER)
    ap.add_argument("--project", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("accept-requirements")
    sub.add_parser("accept-safeguards")
    d = sub.add_parser("approve-design")
    d.add_argument("design")
    g = sub.add_parser("approve-group")
    g.add_argument("group")
    pa = sub.add_parser("authorize-publication")
    pa.add_argument("version")
    pa.add_argument("destination", help="KIND:TARGET, e.g. folder:/path")
    pa.add_argument("--tag", action="store_true")
    args = ap.parse_args(argv)
    svc = ApplicationService(args.project)
    try:
        owner = fixture_owner(svc)
        if args.cmd == "accept-requirements":
            res = accept_requirements(svc, owner)
        elif args.cmd == "accept-safeguards":
            res = accept_safeguards(svc, owner)
        elif args.cmd == "approve-design":
            cur = [x for x in svc.design_revisions() if x["design"] == args.design][-1]
            res = svc.approve_design(cur["design"], cur["revision"], cur["digest"], owner,
                                     rationale="Scripted fixture approval for the offline demo.",
                                     request_id=f"fixture-approve-{cur['design']}@{cur['revision']}",
                                     expected_revision=svc.store.revision())
        elif args.cmd == "authorize-publication":
            kind, _, target = args.destination.partition(":")
            res = svc.authorize_publication(args.version, {"kind": kind, "target": target}, args.tag, owner,
                                            request_id=f"fixture-publish-{args.version}-{kind}-{abs(hash(target)) % 10**8}",
                                            expected_revision=svc.store.revision())
        else:
            view = svc.group_view(args.group)
            res = svc.approve_group(args.group, view["members"], view["design"]["digest"], owner,
                                    rationale="Scripted fixture approval for the offline demo.",
                                    request_id=f"fixture-approve-{args.group.replace('/', '.')}-{view['approval_digest'][:12]}",
                                    expected_revision=svc.store.revision())
    except ObaiError as e:
        print(json.dumps(e.to_dict(), ensure_ascii=False), file=sys.stderr)
        return 2
    print(BANNER)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
