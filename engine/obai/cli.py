"""obai — command-line interface over the shared ApplicationService.

Owner actions (design approve, review approve, owner enroll) are signed by the owner's
Secure Enclave key, which asks for Touch ID or the login password. Before that prompt the
CLI asks for the first 8 characters of the digest on the controlling terminal, so
non-interactive callers are refused without raising a dialog.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

import yaml

from . import __version__
from . import ownerkey
from .authority import confirm_on_terminal
from .util import ObaiError


def _out(args, obj, text: str | None = None) -> None:
    if args.json or text is None:
        print(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True))
    else:
        print(text)


def _svc(args):
    from .service import ApplicationService
    return ApplicationService(Path(args.project))


def _w(args, svc) -> dict:
    return {"request_id": args.request_id or f"cli-{uuid.uuid4().hex[:12]}",
            "expected_revision": args.expected_revision if args.expected_revision is not None else svc.store.revision()}


def cmd_init(args):
    from .service import ApplicationService
    return ApplicationService.init_project(args.dir, args.name, args.base_iri, owner=args.owner, fixture=args.fixture,
                                           data_origin=args.data_origin)


def cmd_orsd(args):
    svc = _svc(args)
    if args.action == "save":
        return svc.save_orsd(yaml.safe_load(Path(args.file).read_text(encoding="utf-8")), **_w(args, svc))
    o = svc.orsd()
    return {"orsd": o, "findings": svc._orsd_findings(o or {})}


def cmd_cq(args):
    svc = _svc(args)
    cq = yaml.safe_load(Path(args.yaml).read_text(encoding="utf-8"))
    fixtures = {p.name: p.read_text(encoding="utf-8") for p in sorted(Path(args.fixtures).glob("*.ttl"))}
    return svc.add_cq(cq, Path(args.query).read_text(encoding="utf-8"), fixtures, **_w(args, svc))


def cmd_source(args):
    svc = _svc(args)
    if args.action == "list":
        return [{k: r[k] for k in ("source_id", "revision", "title", "rights", "confidential", "sha256")}
                for r in svc.sources()]
    return svc.register_source(args.path, title=args.title or Path(args.path).stem, rights=args.rights,
                               confidential=args.confidential, authority=args.authority, **_w(args, svc))


def cmd_design(args):
    svc = _svc(args)
    if args.action == "submit":
        return svc.submit_design(yaml.safe_load(Path(args.file).read_text(encoding="utf-8")), **_w(args, svc))
    if args.action == "list":
        return svc.design_revisions()
    if args.action == "export":
        revs = [d for d in svc.design_revisions() if d["design"] == args.id]
        d = revs[-1] if args.revision is None else next(x for x in revs if x["revision"] == args.revision)
        return {"markdown": svc.store.read_bytes(f"design/revisions/{d['design']}@{d['revision']}.md").decode("utf-8"),
                **d}
    # approve (owner, interactive)
    revs = [d for d in svc.design_revisions() if d["design"] == args.id]
    if not revs:
        raise ObaiError("not_found", f"no design {args.id}")
    d = revs[-1] if args.revision is None else next(x for x in revs if x["revision"] == args.revision)
    owner_name = svc.config()["owner"]["name"]
    summary = f"Approve design {d['design']}@{d['revision']} (status {d['status']})\n  digest {d['digest']}"
    confirm_on_terminal(summary, d["digest"], owner_name)
    sig = ownerkey.sign_with_local_key(svc.design_statement(d["design"], d["revision"], d["digest"]),
                                       f"approve design {d['design']}@{d['revision']} ({d['digest'][:8]})")
    return svc.approve_design(d["design"], d["revision"], d["digest"], signature=sig,
                              rationale=args.rationale or "Approved in the terminal with the owner key.", **_w(args, svc))


def cmd_extract(args):
    from .provider import RecordedProvider
    svc = _svc(args)
    if args.provider != "recorded":
        raise ObaiError("unavailable_provider", "increment A ships only the recorded provider")
    return svc.run_extraction(RecordedProvider(Path(args.recording)), **_w(args, svc))


def cmd_proposals(args):
    return _svc(args).proposal_states()


def cmd_proposal(args):
    svc = _svc(args)
    changes: dict = {}
    for flag, key in ((args.label, "labels"), (args.definition, "definitions")):
        for item in flag or []:
            lang, _, text = item.partition("=")
            changes.setdefault(key, {})[lang] = text
    return svc.revise_proposal(args.id, changes, by="cli", **_w(args, svc))


def cmd_review(args):
    svc = _svc(args)
    view = svc.group_view(args.group)
    if args.action == "show":
        return view
    if not view["members"]:
        raise ObaiError("invalid_request", f"nothing pending in {args.group}")
    states = {s["proposal"]: s for s in svc.proposal_states()}
    lines = [f"Approve group {args.group} against design "
             f"{view['design']['design']}@{view['design']['revision']}" if view["design"] else "no approved design"]
    for m in view["members"]:
        s = states[m["proposal"]]
        lines.append(f"  {m['proposal']}@{m['revision']}  {s['kind']:<16} {s['name']:<20} "
                     f"en={s['labels'].get('en', '')!r} fr={s['labels'].get('fr', '')!r}  {m['hash'][:12]}")
    lines.append(f"  approval digest {view['approval_digest']}")
    confirm_on_terminal("\n".join(lines), view["approval_digest"], svc.config()["owner"]["name"])
    if view["design"] is None:
        raise ObaiError("missing_dependency", "approve a design revision first")
    sig = ownerkey.sign_with_local_key(
        svc.group_statement(args.group, view["members"], view["design"]["digest"]),
        f"approve {len(view['members'])} terms in {args.group} ({view['approval_digest'][:8]})")
    return svc.approve_group(args.group, view["members"], view["design"]["digest"], signature=sig,
                             rationale=args.rationale or "Approved in the terminal with the owner key.", **_w(args, svc))


def cmd_owner(args):
    if args.action == "create-key":
        return ownerkey.create_local_key()
    if args.action == "self-test":
        return ownerkey.self_test()
    local = ownerkey.local_public_key()
    if args.action == "show":
        out = {"local_key_file": str(ownerkey.local_key_path()),
               "local_fingerprint": ownerkey.fingerprint(local["public_key"]) if local else None}
        if Path(args.project, "project.yaml").exists():
            svc = _svc(args)
            enrolled = svc.owner_key()
            out["enrolled_fingerprint"] = enrolled["fingerprint"] if enrolled else None
            out["matches_this_mac"] = bool(enrolled and local and enrolled["public_key"] == local["public_key"])
            out["event_problems"] = svc.event_problems()
        return out
    # enroll
    if local is None:
        raise ObaiError("not_found", "no owner key on this Mac; run `obai owner create-key` first")
    svc = _svc(args)
    fp = ownerkey.fingerprint(local["public_key"])
    confirm_on_terminal(f"Enroll this Mac's owner key for project {svc.config()['name']}\n  fingerprint {fp}",
                        fp.replace(":", ""), svc.config()["owner"]["name"])
    sig = ownerkey.sign_with_local_key(svc.enroll_statement(local["public_key"]),
                                       f"enroll your owner key for {svc.config()['name']}")
    return svc.enroll_owner_key(local["public_key"], sig, origin=f"{local.get('origin', 'undeclared')} (reported by helper)",
                                **_w(args, svc))


def cmd_build(args):
    return _svc(args).build()


def cmd_check(args):
    rep = _svc(args).check()
    args._exit = 0 if rep["ok"] else 1
    return rep


def cmd_release(args):
    if args.action == "verify":
        from .release import verify_bundle
        rep = verify_bundle(args.dir)
        args._exit = 0 if rep["ok"] else 1
        return rep
    return _svc(args).prepare_release()


def cmd_status(args):
    return _svc(args).status()


def cmd_index(args):
    from .index import rebuild
    return rebuild(_svc(args))


def cmd_mcp(args):
    from .mcp_server import McpServer
    McpServer(args.project).serve()
    return None


def cmd_serve(args):
    from .api import serve
    serve(workspace=args.workspace, project=args.project_dir, port=args.port, session_from_stdin=args.session_from_stdin)
    return None


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="obai", description=f"OntologyBuilder AI engine {__version__}")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--project", default=".", help="project folder (default: current directory)")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--request-id", help="idempotency key for writes")
    ap.add_argument("--expected-revision", type=int, help="fail if the project revision differs")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create a project folder")
    p.add_argument("dir")
    p.add_argument("--name", required=True)
    p.add_argument("--base-iri", required=True)
    p.add_argument("--owner", default="Project owner")
    p.add_argument("--fixture", action="store_true", help="mark as a test fixture project (visible in releases)")
    p.add_argument("--data-origin")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("orsd")
    p.add_argument("action", choices=["save", "show"])
    p.add_argument("file", nargs="?")
    p.set_defaults(fn=cmd_orsd)

    p = sub.add_parser("cq", help="add a competency question with its query template and fixtures")
    p.add_argument("action", choices=["add"])
    p.add_argument("yaml")
    p.add_argument("query")
    p.add_argument("--fixtures", required=True)
    p.set_defaults(fn=cmd_cq)

    p = sub.add_parser("source")
    p.add_argument("action", choices=["add", "list"])
    p.add_argument("path", nargs="?")
    p.add_argument("--title")
    p.add_argument("--rights", default="identifiers-only")
    p.add_argument("--confidential", action="store_true")
    p.add_argument("--authority", default="primary")
    p.set_defaults(fn=cmd_source)

    p = sub.add_parser("design")
    p.add_argument("action", choices=["submit", "list", "export", "approve"])
    p.add_argument("id", nargs="?", help="design ID (export/approve) or YAML file (submit)")
    p.add_argument("--revision", type=int)
    p.add_argument("--rationale")
    p.set_defaults(fn=lambda a: cmd_design(_alias(a, "file", "id")))

    p = sub.add_parser("extract", help="run term extraction with a provider")
    p.add_argument("--provider", default="recorded")
    p.add_argument("--recording", required=True)
    p.set_defaults(fn=cmd_extract)

    p = sub.add_parser("proposals")
    p.set_defaults(fn=cmd_proposals)

    p = sub.add_parser("proposal", help="propose a revision (any caller); approval stays with the owner")
    p.add_argument("action", choices=["revise"])
    p.add_argument("id")
    p.add_argument("--label", action="append", metavar="LANG=TEXT")
    p.add_argument("--definition", action="append", metavar="LANG=TEXT")
    p.set_defaults(fn=cmd_proposal)

    p = sub.add_parser("review")
    p.add_argument("action", choices=["show", "approve"])
    p.add_argument("group")
    p.add_argument("--rationale")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("owner", help="the owner's Secure Enclave key: create-key (no prompt), enroll, show, "
                                     "self-test (scratch key, one Touch ID/password prompt)")
    p.add_argument("action", choices=["create-key", "enroll", "show", "self-test"])
    p.set_defaults(fn=cmd_owner)

    sub.add_parser("build").set_defaults(fn=cmd_build)
    sub.add_parser("check").set_defaults(fn=cmd_check)

    p = sub.add_parser("release")
    p.add_argument("action", choices=["prepare", "verify"])
    p.add_argument("dir", nargs="?")
    p.set_defaults(fn=cmd_release)

    sub.add_parser("status").set_defaults(fn=cmd_status)
    p = sub.add_parser("index")
    p.add_argument("action", choices=["rebuild"])
    p.set_defaults(fn=cmd_index)

    sub.add_parser("mcp", help="MCP server on stdio for agents: read, propose, validate, preview only").set_defaults(
        fn=cmd_mcp)

    p = sub.add_parser("serve", help="local HTTP API on 127.0.0.1 (used by the Electron shell)")
    p.add_argument("--workspace", required=True)
    p.add_argument("--project-dir")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--session-from-stdin", action="store_true",
                   help="read the session token as one JSON line from stdin (used by the desktop shell)")
    p.set_defaults(fn=cmd_serve)
    return ap


def _alias(args, new: str, old: str):
    setattr(args, new, getattr(args, old))
    return args


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    args._exit = 0
    try:
        res = args.fn(args)
    except ObaiError as e:
        print(json.dumps(e.to_dict(), indent=2, ensure_ascii=False), file=sys.stderr)
        return 2
    if res is not None:
        _out(args, res)
    return args._exit


if __name__ == "__main__":
    raise SystemExit(main())
