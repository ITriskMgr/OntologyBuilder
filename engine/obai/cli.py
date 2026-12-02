"""obai — command-line interface over the shared ApplicationService.

Owner actions (design approve, review approve, owner enroll) are signed by the owner's
Secure Enclave key, which asks for Touch ID or the login password. Before that prompt the
CLI asks for the first 8 characters of the digest on the controlling terminal, so
non-interactive callers are refused without raising a dialog.
"""
from __future__ import annotations

import argparse
import json
import os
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
    from .sessions import Session
    svc = ApplicationService(Path(args.project))
    if getattr(args, "_session", None) is None:  # once per command; main() closes it
        args._session = Session(svc.store, "terminal")
        warning = args._session.warning()
        if warning:
            print(warning, file=sys.stderr)  # never on stdout, which can be JSON
    return svc


def _w(args, svc) -> dict:
    return {"request_id": args.request_id or f"cli-{uuid.uuid4().hex[:12]}",
            "expected_revision": args.expected_revision if args.expected_revision is not None else svc.store.revision()}


def cmd_init(args):
    from .service import ApplicationService
    return ApplicationService.init_project(args.dir, args.name, args.base_iri, owner=args.owner, fixture=args.fixture,
                                           data_origin=args.data_origin)


def _decide(args, svc, kind: str, summary: str, confirm: str, reason: str, **params):
    """Every owner decision: terminal confirmation, statement with the chain head, Secure Enclave
    signature (Touch ID or password), then the service call that verifies it."""
    confirm_on_terminal(summary, confirm, svc.config()["owner"]["name"])
    st = svc.statement_for(kind, **params)
    sig = ownerkey.sign_with_local_key(st["statement"].encode("utf-8"), reason)
    why = getattr(args, "rationale", None) or "Decided in the terminal with the owner key."
    w = _w(args, svc)
    if kind == "enroll":
        return svc.enroll_owner_key(params["public_key"], sig, origin=params.get("origin", "undeclared"),
                                    prev=st["prev"], **w)
    if kind == "orsd":
        return svc.accept_orsd(params["revision"], params["digest"], signature=sig, prev=st["prev"], rationale=why, **w)
    if kind == "cq":
        return svc.accept_cq(params["cq"], params["revision"], params["digest"], signature=sig, prev=st["prev"],
                             rationale=why, **w)
    if kind == "design":
        return svc.approve_design(params["design"], params["revision"], params["digest"], signature=sig,
                                  prev=st["prev"], rationale=why, **w)
    if kind == "run":
        plan = {"plan_digest": params["plan_digest"], "budget_usd": params["budget_usd"],
                "provider": {"provider": params["provider"], "model": params["model"]}}
        return svc.authorize_run(plan, signature=sig, prev=st["prev"], **w)
    if kind == "reject":
        return svc.reject_proposals(params["members"], params["reason"], signature=sig, prev=st["prev"], **w)
    if kind == "deprecate":
        return svc.deprecate_term(params["term"], params["note"], params.get("replacement"), signature=sig,
                                  prev=st["prev"], **w)
    if kind == "apply":
        return svc.apply_import(params["import"], params.get("rows"), signature=sig, prev=st["prev"],
                                rationale=why, **w)
    if kind == "publish":
        return svc.authorize_publication(params["version"], params["destination"], params.get("tag", False),
                                         signature=sig, prev=st["prev"], **w)
    if kind == "safeguards":
        return svc.accept_safeguards(params["digest"], signature=sig, prev=st["prev"], rationale=why, **w)
    return svc.approve_group(params["group"], params["members"], params["design_digest"], signature=sig,
                             prev=st["prev"], rationale=why, **w)


# ---------------------------------------------------------------- increment D: review
def _members_of(svc, pids):
    states = {s["proposal"]: s for s in svc.proposal_states()}
    out = []
    for p in pids:
        if p not in states:
            raise ObaiError("not_found", f"no proposal {p}")
        out.append({"proposal": p, "revision": states[p]["latest_revision"], "hash": states[p]["latest_hash"]})
    return out


def cmd_curate(args):
    svc = _svc(args)
    a = args.action
    if a == "inbox":
        return svc.inbox(status=args.status, group=args.group, q=args.q, offset=args.offset, limit=args.limit)
    if a == "note":
        return svc.add_note(args.ids[0], args.type, reviewer=args.reviewer, text=args.text or "",
                            value=args.value or "", **_w(args, svc))
    if a == "notes":
        return {"notes": svc.notes(args.ids[0] if args.ids else None)}
    if a == "split":
        parts = json.loads(Path(args.parts).read_text(encoding="utf-8"))
        return svc.split_proposal(args.ids[0], parts, reviewer=args.reviewer, rationale=args.text or "",
                                  **_w(args, svc))
    if a == "merge":
        return svc.merge_proposals(args.ids[:-1], args.ids[-1], reviewer=args.reviewer, rationale=args.text or "",
                                   **_w(args, svc))
    if a == "diff":
        return svc.revision_diff(args.ids[0]) if args.ids else svc.pending_diff()
    if a == "reject":
        if not args.text:
            raise ObaiError("schema_validation", "give the reason with --text")
        members = _members_of(svc, args.ids)
        summary = "Reject:\n" + "\n".join(f"  {m['proposal']}@{m['revision']}" for m in members) + \
                  f"\n  reason: {args.text}"
        st = svc.statement_for("reject", members=members, reason=args.text)
        return _decide(args, svc, "reject", summary, st["sha256"], f"reject {len(members)} proposal(s)",
                       members=members, reason=args.text)
    if a == "deprecate":
        term = args.ids[0]
        replacement = args.ids[1] if len(args.ids) > 1 else None
        summary = f"Deprecate {term}" + (f", replaced by {replacement}" if replacement else "") + f"\n  note: {args.text}"
        st = svc.statement_for("deprecate", term=term, replacement=replacement, note=args.text or "")
        return _decide(args, svc, "deprecate", summary, st["sha256"], f"deprecate {term}", term=term,
                       replacement=replacement, note=args.text or "")
    raise ObaiError("invalid_request", f"unknown review action {a}")


def cmd_workbook(args):
    svc = _svc(args)
    if args.action == "export":
        return svc.export_workbook(args.file, group=args.group, audience=args.audience, **_w(args, svc))
    if args.action == "import":
        return svc.import_workbook(args.file, **_w(args, svc))
    if args.action == "report":
        return svc.import_report(args.file)
    if args.action == "apply":
        rows = [int(x) for x in args.rows.split(",")] if args.rows else None
        body = svc.apply_body(args.file, rows)
        summary = f"Apply {args.file}: {len(body['rows'])} row(s)\n" + "\n".join(
            f"  row {r['row']}: {r['action']} {r['proposal']}@{r['revision']}" for r in body["rows"])
        st = svc.statement_for("apply", **{"import": args.file, "rows": rows})
        return _decide(args, svc, "apply", summary, st["sha256"], f"apply workbook import {args.file}",
                       **{"import": args.file, "rows": rows})
    raise ObaiError("invalid_request", "export, import, report or apply")


def cmd_reconcile(args):
    svc = _svc(args)
    return svc.reconcile(**_w(args, svc)) if args.accept else svc.reconcile_preview()


def cmd_backup(args):
    from .service import ApplicationService
    from .sessions import BACKUP_WARNING, RESTORE_WARNING
    print(BACKUP_WARNING if args.action == "create" else RESTORE_WARNING, file=sys.stderr)
    if args.action == "create":
        return _svc(args).backup(args.file, include_private=args.include_private, anyway=args.anyway)
    return ApplicationService.restore(args.file, args.dest)


def _dest(spec: str) -> dict:
    kind, _, target = spec.partition(":")
    if not target:
        raise ObaiError("schema_validation", "destination is KIND:TARGET, e.g. folder:/path or git:/path/repo.git")
    return {"kind": kind, "target": target}


def cmd_publish(args):
    a = args.action
    if a == "verify":
        from .publish import PublishMixin
        rep = PublishMixin.verify_publication(args.arg)
        args._exit = 0 if rep["ok"] else 1
        return rep
    svc = _svc(args)
    if a == "metadata":
        import yaml
        return svc.set_publication_metadata(yaml.safe_load(Path(args.arg).read_text(encoding="utf-8")), **_w(args, svc))
    if a == "prepare":
        return svc.prepare_publication(args.arg, **_w(args, svc))
    if a == "show":
        return svc.publication(args.arg)
    if a == "authorize":
        dest = _dest(args.to or "")
        body = svc.publication_body(args.arg, dest, args.tag)
        rec = svc.publication(args.arg)
        man = json.loads(svc.store.read_bytes(f"releases/{args.arg}/manifest.json"))
        summary = (f"Authorize publication {args.arg}\n  destination: {body['destination']['kind']} "
                   f"{body['destination']['target']}\n  commit {body['publication']['commit']}"
                   f" (parent {(rec.get('parent_commit') or 'none')[:12]})\n"
                   f"  licence: {man['licence']['name']} <{man['licence']['iri']}>\n"
                   f"  approved terms: {man['approvals']['approved_terms']}; compatibility: "
                   f"{man['compatibility']['classification']} ({man['compatibility']['changes']} changes)\n"
                   f"  excluded: {len(man['excluded']['pending_proposals'])} pending proposal(s), "
                   f"{len(man['excluded']['restricted_sources'])} restricted source(s)\n"
                   f"  tag v{args.arg}: {'yes' if args.tag else 'no'}")
        st = svc.statement_for("publish", version=args.arg, destination=dest, tag=args.tag)
        return _decide(args, svc, "publish", summary, st["sha256"], f"publish {args.arg} to {body['destination']['kind']}",
                       version=args.arg, destination=dest, tag=args.tag)
    if a == "submit":
        if not args.authorization:
            raise ObaiError("schema_validation", "give the authorization event with --authorization EV-…")
        return svc.submit_publication(args.arg, args.authorization, **_w(args, svc))
    if a == "rules":
        return {"htaccess": svc.redirect_rules(args.arg, args.site_base or "")}
    raise ObaiError("invalid_request", "metadata, prepare, show, authorize, submit, verify or rules")


def cmd_benchmark(args):
    svc = _svc(args)
    a = args.action
    if a == "init":
        corpus = []
        for c in args.corpus or []:
            p = Path(c).expanduser()
            corpus += sorted(str(x) for x in p.rglob("*") if x.is_file() and x.suffix.lower() in (".md", ".txt", ".pdf",
                                                                                                   ".docx", ".html")) \
                if p.is_dir() else [str(p)]
        fams = {}
        for f in args.family or []:
            prefix, _, name = f.partition("=")
            fams[str(Path(prefix).expanduser().resolve())] = name
        return svc.benchmark_init(args.reference, [m.strip() for m in args.modules.split(",")], corpus,
                                  rights=args.rights, name=args.name, families=fams, calibration=args.calibration or "",
                                  disclosure=args.disclosure or "", refreeze=args.refreeze,
                                  request_id=args.request_id or "bench")
    if a == "estimate":
        return svc.benchmark_estimate(_provider(args), args.budget_usd)
    if a == "align":
        return svc.benchmark_align(args.run, request_id=args.request_id or f"align-{args.run}-{uuid.uuid4().hex[:8]}",
                                   semantic=not args.lexical_only)
    if a == "tune":
        return svc.benchmark_tuning(args.note or "", request_id=args.request_id or f"tune-{uuid.uuid4().hex[:8]}")
    if a == "report":
        return svc.benchmark_report(request_id=args.request_id or f"report-{uuid.uuid4().hex[:8]}")
    if a == "show":
        return {"manifest": svc.benchmark_manifest(), "frozen_problems": svc.benchmark_frozen_problems()}
    raise ObaiError("invalid_request", "init, estimate, align, tune, report or show")


def cmd_doctor(args):
    from .runtime import doctor
    rep = doctor()
    args._exit = 0 if rep["ok"] else 1
    return rep


def cmd_view(args):
    svc = _svc(args)
    if args.what == "graph":
        return svc.graph(scope=args.scope)
    if args.what == "tree":
        return svc.tree(scope=args.scope)
    return svc.release_diff(args.release)


def _pick(revs: list[dict], revision: int | None, what: str) -> dict:
    if not revs:
        raise ObaiError("not_found", f"no {what}")
    if revision is None:
        return revs[-1]
    for r in revs:
        if r["revision"] == revision:
            return r
    raise ObaiError("not_found", f"no {what} revision {revision}")


def cmd_orsd(args):
    svc = _svc(args)
    if args.action == "save":
        return svc.save_orsd(yaml.safe_load(Path(args.file).read_text(encoding="utf-8")), **_w(args, svc))
    if args.action == "accept":
        r = _pick(svc.orsd_revisions(), args.revision, "ORSD")
        o = svc.store.read_yaml(f"requirements/orsd/r{r['revision']}.yaml")
        findings = svc._orsd_findings(o)
        summary = (f"Accept ORSD revision {r['revision']} ({r['status']})\n  decision: {o['decision'].get('en', '')}\n"
                   f"  use cases: {', '.join(u['id'] for u in o['use_cases'])}\n  findings: {len(findings)}\n"
                   f"  digest {r['digest']}")
        return _decide(args, svc, "orsd", summary, r["digest"], f"accept ORSD revision {r['revision']} ({r['digest'][:8]})",
                       revision=r["revision"], digest=r["digest"])
    o = svc.orsd()
    return {"orsd": o, "revisions": svc.orsd_revisions(), "findings": svc._orsd_findings(o or {})}


def cmd_cq(args):
    svc = _svc(args)
    if args.action == "list":
        return svc.cq_status()
    if args.action == "accept":
        r = _pick(svc.cq_revisions(args.yaml), args.revision, args.yaml)
        c = svc._cq_content(args.yaml, r["revision"])
        sc = ", ".join(f"{x['id']}→{x.get('expect_status', 'passed')}" for x in c["cq"]["scenarios"])
        summary = (f"Accept {args.yaml} revision {r['revision']} ({r['status']})\n  question: {c['cq']['question'].get('en', '')}\n"
                   f"  scenarios: {sc}\n  fixtures: {', '.join(sorted(c['fixtures']))}\n  digest {r['digest']}")
        return _decide(args, svc, "cq", summary, r["digest"], f"accept {args.yaml} revision {r['revision']} ({r['digest'][:8]})",
                       cq=args.yaml, revision=r["revision"], digest=r["digest"])
    cq = yaml.safe_load(Path(args.yaml).read_text(encoding="utf-8"))
    fixtures = {p.name: p.read_text(encoding="utf-8") for p in sorted(Path(args.fixtures).glob("*.ttl"))}
    return svc.save_cq(cq, Path(args.query).read_text(encoding="utf-8"), fixtures, **_w(args, svc))


def cmd_source(args):
    svc = _svc(args)
    if args.action == "list":
        return [{k: r[k] for k in ("source_id", "revision", "title", "type", "format", "status", "rights",
                                   "authority", "confidential", "perm_transmit", "sha256")} for r in svc.sources()]
    if args.action == "report":
        return svc.source_report()
    if args.action == "authority":
        if not args.path or args.authority is None:  # never the default below: that could record a wrong value
            raise ObaiError("schema_validation", "give the source and its authority, for example: "
                                                 "obai source authority SRC-001 --authority primary")
        return svc.set_source_authority(args.path, args.authority, **_w(args, svc))
    authority = "primary" if args.authority is None else args.authority
    if args.action == "root":
        return svc.register_root(args.path, rights=args.rights, confidential=args.confidential,
                                 authority=authority, anyway=args.anyway, request_id=_w(args, svc)["request_id"])
    if args.action == "url":
        return svc.register_url(args.path, title=args.title or args.path, rights=args.rights,
                                confidential=args.confidential, authority=authority, acquire=not args.lead,
                                discovered_from=args.discovered_from or "", anyway=args.anyway, **_w(args, svc))
    return svc.register_source(args.path, title=args.title or Path(args.path).stem, rights=args.rights,
                               confidential=args.confidential, authority=authority,
                               confirm_move=args.confirm_move, anyway=args.anyway, **_w(args, svc))


def cmd_design(args):
    svc = _svc(args)
    if args.action == "submit":
        return svc.submit_design(yaml.safe_load(Path(args.file).read_text(encoding="utf-8")), **_w(args, svc))
    if args.action == "list":
        return svc.design_revisions()
    if args.action == "diff":
        return svc.design_diff(args.id, args.a, args.b)
    if args.action == "fork":
        patch = yaml.safe_load(Path(args.patch).read_text(encoding="utf-8")) if args.patch else {}
        return svc.fork_design(args.id, args.revision, patch, **_w(args, svc))
    if args.action == "export":
        revs = [d for d in svc.design_revisions() if d["design"] == args.id]
        d = revs[-1] if args.revision is None else next(x for x in revs if x["revision"] == args.revision)
        return {"markdown": svc.store.read_bytes(f"design/revisions/{d['design']}@{d['revision']}.md").decode("utf-8"),
                **d}
    # approve (owner, interactive)
    d = _pick([x for x in svc.design_revisions() if x["design"] == args.id], args.revision, f"design {args.id}")
    summary = f"Approve design {d['design']}@{d['revision']} (status {d['status']})\n  digest {d['digest']}"
    return _decide(args, svc, "design", summary, d["digest"],
                   f"approve design {d['design']}@{d['revision']} ({d['digest'][:8]})",
                   design=d["design"], revision=d["revision"], digest=d["digest"])


def cmd_import(args):
    svc = _svc(args)
    if args.action == "list":
        return {"lock": svc.lock(), "problems": svc.import_problems(), "warnings": svc.import_warnings()}
    return svc.add_import(args.file, import_id=args.id, version=args.version, license=args.license, role=args.role,
                          anyway=args.anyway, **_w(args, svc))


def cmd_version(args):
    svc = _svc(args)
    if args.action == "show":
        return {"version": svc.config()["version"], "releases": svc.releases()}
    return svc.set_version(args.value, **_w(args, svc))


def _print_safeguards(st: dict) -> str:
    """Everything the signature covers, with what changed marked; text from files is made printable."""
    def clean(v) -> str:
        return "".join(c if c.isprintable() else "?" for c in str(v))[:80]
    mark = {c["item"]: c for p in st["parts"].values() for c in p["changes"]}
    lines = [f"Since your signature in {st['event']}:" if st["event"] else "Never signed on this project."]
    lines.append(f"Source rights ({st['parts']['rights']['items']}):")
    for sid, r in st["state"]["rights"].items():
        m = mark.get(sid)
        flag = f"  <- {m['change']}" + (f" ({', '.join(m['fields'])})" if m["fields"] else "") if m and st["event"] else ""
        lines.append(f"  {clean(sid)}  {clean(r['title'])}  [{r['sha256'][:8]}]  rights={clean(r['rights'])} "
                     f"confidential={clean(r['confidential'])} keep={clean(r['perm_retain'])} "
                     f"quote={clean(r['perm_quote'])} send-to={clean(r['perm_transmit'])} "
                     f"publish={clean(r['perm_redistribute'])}{flag}")
    for part, title in (("shapes", "Quality rules"), ("notes", "Migration notes")):
        lines.append(f"{title} ({st['parts'][part]['items']}):")
        lines += [f"  {clean(p)}  [{h[:8]}]" + (f"  <- {mark[p]['change']}" if p in mark and st["event"] else "")
                  for p, h in st["state"][part].items()]
    lines += [f"  removed since the signature: {clean(c['item'])}" for c in mark.values() if c["change"] == "removed"]
    return "\n".join(lines)


def cmd_safeguards(args):
    svc = _svc(args)
    st = svc.safeguards_status()
    if args.action == "show":
        return st
    if st["ok"]:
        return {"safeguards": "nothing to sign: as signed, or empty", "event": st["event"]}
    if svc.store.external_changes():  # the signature would be refused: say so before asking for it
        raise ObaiError("conflict", "project files changed outside OntologyBuilder; review them first: obai reconcile, "
                                    "then obai reconcile --accept")
    return _decide(args, svc, "safeguards", "Sign the source rights, quality rules and migration notes as they are now\n"
                   + _print_safeguards(st), st["digest"],
                   f"sign the source rights, quality rules and migration notes of {svc.config()['name']}",
                   digest=st["digest"])


def cmd_reasoner_timeout(args):
    from .quality import reasoner_timeout
    svc = _svc(args)
    if args.action == "set":
        if args.seconds is None:
            raise ObaiError("invalid_request", "usage: obai reasoner-timeout set SECONDS")
        svc.set_reasoner_timeout(args.seconds, **_w(args, svc))
    cfg = svc.config()
    return {"reasoner_timeout_s": reasoner_timeout(cfg), "project_setting": cfg.get("reasoner_timeout_s"),
            "environment": os.environ.get("OBAI_REASONER_TIMEOUT")}


def cmd_baseline(args):
    svc = _svc(args)
    if args.action == "inspect":
        return svc.inspect_import(args.target)
    d = Path(args.target)
    onts = sorted(d.glob("*.ttl"))
    if len(onts) != 1:
        raise ObaiError("invalid_request", "the baseline folder must hold exactly one .ttl ontology at its top level")
    return svc.add_import(str(onts[0]), import_id=args.id, version=args.version, license=args.license, role="baseline",
                          companions_dir=str(d), **_w(args, svc))


def _provider(args):
    from .provider import RecordedProvider
    from .providers import Provider, default_provider
    pid = args.provider or default_provider()
    if not pid:
        raise ObaiError("invalid_request", "choose --provider (no default yet: the first run you make becomes the "
                                           "default, or pin one with `obai providers default pin ID`)")
    if pid == "recorded":
        if not args.recording:
            raise ObaiError("invalid_request", "--recording FILE is required for the recorded provider")
        return RecordedProvider(Path(args.recording))
    return Provider(pid, model=args.model)


def _print_plan(plan: dict) -> str:
    p = plan["provider"]
    lines = [f"Provider: {p.get('label')} · model {p.get('model', 'n/a')} · "
             f"{'LOCAL' if p.get('local') else 'CLOUD'} · endpoint {p.get('endpoint', 'n/a')}"
             + (" (non-official)" if p.get("custom_endpoint") else ""),
             f"Passages: {plan['passages']['planned']} to send, {plan['passages']['withheld']} withheld",
             f"Data classes sent: {', '.join(plan['data_classes_sent']) or 'none'}",
             f"Estimate: US${plan['estimate']['amount_usd']} ({plan['estimate']['basis']})",
             f"Budget cap: {'US$' + str(plan['budget_usd']) if plan['budget_usd'] is not None else 'n/a'}"]
    for w in plan["withheld"][:20]:
        lines.append(f"  withheld {w['source']}#{w['block']}: {w['reason']}")
    return "\n".join(lines)


def cmd_extract(args):
    svc = _svc(args)
    prov = _provider(args)
    price = {"input": args.price_in, "output": args.price_out} if args.price_in is not None else None
    if args.resume:
        svc.require_run(args.resume)  # before any prompt: a placeholder or a run of another project is refused
        if hasattr(prov, "check_key"):
            prov.check_key()
        auth = args.authorization
        if auth is None and args.budget_usd is not None:
            plan = svc.plan_run(prov, budget_usd=args.budget_usd, price_override=price)
            if plan["price"] is not None:  # resuming a paid run under a new cap: the owner signs it
                res = _decide(args, svc, "run", f"Authorize resuming {args.resume} (PAID cloud run)\n" + _print_plan(plan),
                              plan["plan_digest"], f"resume {args.resume} up to US${plan['budget_usd']} in total",
                              plan_digest=plan["plan_digest"], provider=plan["provider"]["provider"],
                              model=plan["provider"]["model"], budget_usd=plan["budget_usd"])
                auth = res["event"]
        return svc.start_run(prov, budget_usd=args.budget_usd, price_override=price, run_id=args.resume,
                             authorization=auth, merge=not args.no_merge, resume=True,
                             progress=_progress(args), **_w(args, svc))
    plan = svc.plan_run(prov, budget_usd=args.budget_usd, price_override=price)
    if args.plan_only:
        return {k: v for k, v in plan.items() if k not in ("planned",)}
    if hasattr(prov, "check_key"):  # before the owner is asked to sign: a missing or malformed key stops here
        prov.check_key()
    auth = None
    if plan["price"] is not None:  # paid cloud run: the owner signs this exact plan and cap
        res = _decide(args, svc, "run", "Authorize a PAID cloud run\n" + _print_plan(plan), plan["plan_digest"],
                      f"authorize {plan['provider']['model']} run up to US${plan['budget_usd']}",
                      plan_digest=plan["plan_digest"], provider=plan["provider"]["provider"],
                      model=plan["provider"]["model"], budget_usd=plan["budget_usd"])
        auth = res["event"]
    elif not plan["provider"].get("recorded") and not args.yes:
        import sys
        if not sys.stdin.isatty():
            raise ObaiError("policy_denied", "a live run asks for confirmation; run it in a terminal or pass --yes "
                                             "(local providers only)")
        print(_print_plan(plan))
        if input("Proceed? [y/N] ").strip().lower() != "y":
            raise ObaiError("policy_denied", "cancelled; nothing was sent")
    return svc.start_run(prov, budget_usd=args.budget_usd, price_override=price, authorization=auth,
                         merge=not args.no_merge, progress=_progress(args), **_w(args, svc))


def _progress(args):
    return (lambda d, n: print(f"  {d}/{n}", flush=True)) if not args.json else None


def cmd_providers(args):
    from . import providers as P
    if args.action == "list":
        return {"providers": P.provider_status(), "default": P.default_provider(),
                "default_mode": P.load_settings()["default_mode"], "settings_file": str(P.settings_path())}
    if args.action == "configure":
        return P.configure(args.id, model=args.model, base_url=args.base_url)
    if args.action == "probe":
        return P.Provider(args.id, model=args.model, require_model=False).probe()
    # default
    if args.id in (None, "show"):
        s = P.load_settings()
        return {"default_mode": s["default_mode"], "pinned": s["pinned"], "last_used": s["last_used"],
                "default": P.default_provider()}
    if args.id == "last-used":
        return P.set_default("last_used")
    if args.id == "pin":
        return P.set_default("pinned", args.model)
    raise ObaiError("invalid_request", "use: providers default show | last-used | pin ID")


def cmd_secrets(args):
    from .providers import Keychain, SPECS
    names = sorted({s["secret"] for s in SPECS.values() if s["secret"]})
    kc = Keychain()
    if args.action == "status":
        return {n: ("present" if kc.present(n) else "missing") for n in names}
    if args.name not in names:
        raise ObaiError("invalid_request", f"secret name must be one of {names}")
    if args.action == "set":
        import sys
        if not sys.stdin.isatty():
            raise ObaiError("policy_denied", "keys are typed by the owner in a terminal")
        print(f"The macOS Keychain will ask for the {args.name} key (typed twice, not echoed).", flush=True)
        return kc.set_interactive(args.name)
    return kc.delete(args.name)


def cmd_run(args):
    import yaml as _yaml
    svc = _svc(args)
    if args.action == "list":
        return sorted(p.stem for p in svc.store.path("runs").glob("RUN-*.yaml")) if svc.store.path("runs").is_dir() \
            else []
    if args.action == "cancel":
        return svc.cancel_run(args.id)
    p = svc.store.path(f"runs/{args.id}.yaml")
    if p.exists():
        return _yaml.safe_load(p.read_text(encoding="utf-8"))
    st = svc.store.path(f"private/run-cache/{args.id}/state.json")
    if st.exists():
        import json as _json
        return _json.loads(st.read_text())
    raise ObaiError("not_found", f"no run {args.id}")


def cmd_compare(args):
    from .providers import Provider
    svc = _svc(args)
    provs = [Provider(x) for x in args.providers.split(",")]
    for p in provs:
        if not p.local:
            raise ObaiError("policy_denied", "compare runs local providers only from the CLI; cloud comparisons "
                                             "need one signed authorization per provider (use obai extract)")
    return svc.compare_providers(provs, request_id=_w(args, svc)["request_id"])


def cmd_prompts(args):
    svc = _svc(args)
    if args.action == "list":
        return svc.prompts()
    if args.action == "show":
        text, sha = svc.prompt(args.version)
        return {"version": args.version, "sha256": sha, "text": text}
    return svc.add_prompt(args.version, Path(args.file).read_text(encoding="utf-8"), request_id=_w(args, svc)["request_id"])


def cmd_proposals(args):
    return _svc(args).proposal_states()


def cmd_proposal(args):
    svc = _svc(args)
    if args.action == "add":
        spec = yaml.safe_load(Path(args.id).read_text(encoding="utf-8"))
        return svc.propose_term(spec["payload"], evidence=spec.get("evidence"), group=spec.get("group", "terms/core"),
                                by="cli", **_w(args, svc))
    if args.action == "evidence":
        evidence = []
        for item in args.evidence or []:
            source, _, rest = item.partition(":")
            block, _, relation = rest.partition(":")
            if not block.isdigit():
                raise ObaiError("invalid_request", f"give each passage as SOURCE:BLOCK or SOURCE:BLOCK:RELATION, not {item!r}")
            evidence.append({"source": source, "block": int(block), "relation": relation or "supports"})
        return svc.add_evidence(args.id, evidence, by="cli", **_w(args, svc))
    changes: dict = {}
    for flag, key in ((args.label, "labels"), (args.definition, "definitions"), (args.translation, "translation")):
        for item in flag or []:
            lang, _, text = item.partition("=")
            changes.setdefault(key, {})[lang] = text
    for key in ("domain", "range", "parent"):
        if getattr(args, key):
            changes[key] = getattr(args, key)
    for key in args.clear or []:
        if key in changes:
            raise ObaiError("invalid_request", f"--{key} and --clear {key} cannot be used together")
        changes[key] = None
    return svc.revise_proposal(args.id, changes, by="cli", **_w(args, svc))


def cmd_review(args):
    svc = _svc(args)
    view = svc.group_view(args.group)
    if args.action == "show":
        return view
    if not view["members"]:
        raise ObaiError("invalid_request", f"nothing pending in {args.group}")
    svc.require_complete(view["members"])  # before the owner is asked to confirm
    states = {s["proposal"]: s for s in svc.proposal_states()}
    lines = [f"Approve group {args.group} against design "
             f"{view['design']['design']}@{view['design']['revision']}" if view["design"] else "no approved design"]
    for m in view["members"]:
        s = states[m["proposal"]]
        lines.append(f"  {m['proposal']}@{m['revision']}  {s['kind']:<16} {s['name']:<20} "
                     f"en={s['labels'].get('en', '')!r} fr={s['labels'].get('fr', '')!r}  {m['hash'][:12]}")
    for m in view["mint"]:
        lines.append(f"  mints {m['id']} for {m['proposal']}")
    lines.append(f"  approval digest {view['approval_digest']}")
    if view["design"] is None:
        raise ObaiError("missing_dependency", "approve a design revision first")
    return _decide(args, svc, "group", "\n".join(lines), view["approval_digest"],
                   f"approve {len(view['members'])} terms in {args.group} ({view['approval_digest'][:8]})",
                   group=args.group, members=view["members"], design_digest=view["design"]["digest"])


HANDOVER = "obai-owner-handover@1"


def _handover(args, local: dict):
    """A planned move of the owner key to a new Mac, in two steps. The project folder must be the same on both."""
    svc = _svc(args)
    current = svc.owner_key()
    if not args.file:
        raise ObaiError("invalid_request", f"usage: obai --project DIR owner {args.action} FILE")
    if current is None:
        raise ObaiError("missing_dependency", "no owner key is enrolled, so there is none to hand over")
    mine, path, name = ownerkey.fingerprint(local["public_key"]), Path(args.file), svc.config()["name"]
    if svc.store.external_changes():
        raise ObaiError("conflict", "project files changed outside OntologyBuilder; review them first (obai reconcile)")
    if args.action == "handover-request":  # on the new Mac, with a copy of the project
        if any(k["public_key"] == local["public_key"] for k in svc.owner_keys()):
            raise ObaiError("conflict", "this Mac's key is, or was, the project's owner key; run this on the new Mac")
        if path.exists():
            raise ObaiError("conflict", f"{path} already exists; choose a new file name")
        if svc.store.root in path.resolve().parents:
            raise ObaiError("policy_denied", "write the request outside the project folder")
        confirm_on_terminal(f"Ask to become the owner key of {name}\n  current key {current['fingerprint']}\n"
                            f"  this Mac's  {mine}", mine.replace(":", ""), svc.config()["owner"]["name"])
        st = svc.statement_for("handover", public_key=local["public_key"])
        sig = ownerkey.sign_with_local_key(st["statement"].encode("utf-8"), f"ask to become the owner key of {name}")
        with open(path, "x", encoding="utf-8") as fh:
            json.dump({"format": HANDOVER, "project": svc.project_id(), "old_key": current["fingerprint"],
                       "public_key": local["public_key"], "origin": local.get("origin", "undeclared"),
                       "prev": st["prev"], "new_key_signature": sig}, fh, indent=2)
        return {"request": str(path), "new_key": mine, "current_key": current["fingerprint"],
                "next": "nothing has changed yet: on the old Mac, run `obai --project DIR owner handover-approve FILE` "
                        "and check that it shows this new_key"}
    # handover-approve: on the old Mac
    if local["public_key"] != current["public_key"]:
        raise ObaiError("policy_denied", "this Mac does not hold the project's current owner key; only that key can "
                                         "hand over")
    try:
        if path.stat().st_size > 20_000:
            raise ValueError
        req = json.loads(path.read_text(encoding="utf-8"))
        new, prev, sig = str(req["public_key"]), str(req["prev"]), str(req["new_key_signature"])
        origin = "".join(c for c in str(req.get("origin", "undeclared")) if c.isprintable())[:40]
        if req["format"] != HANDOVER:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise ObaiError("schema_validation", f"{path} is not a handover request") from None
    head = svc.chain_head()["head"]
    if req.get("project") != svc.project_id() or req.get("old_key") != current["fingerprint"] or prev != head:
        raise ObaiError("conflict", "the request is for another project, owner key or history: copy this project to the "
                                    "new Mac again and make a new request there")
    ownerkey.load_public_key(new)
    st = svc.statement_for("handover", public_key=new)
    if not ownerkey.verify(new, st["statement"].encode("utf-8"), sig):  # before the owner is asked to sign
        raise ObaiError("policy_denied", "the request's signature is not valid")
    fp = ownerkey.fingerprint(new)
    confirm_on_terminal(f"Hand over the owner key of {name}\n  from {current['fingerprint']} (this Mac)\n  to   {fp}\n"
                        "Compare the second fingerprint with new_key on the new Mac. Afterwards this Mac's key can no "
                        "longer decide anything in this project, and there is no way back without the new key.",
                        fp.replace(":", ""), svc.config()["owner"]["name"])
    old_sig = ownerkey.sign_with_local_key(st["statement"].encode("utf-8"), f"hand over the owner key of {name} to {fp}")
    res = svc.hand_over_owner_key(new, sig, signature=old_sig, prev=prev, origin=f"{origin} (reported by the request)",
                                  **_w(args, svc))
    return {**res, "next": "copy this project to the new Mac now; keep working only there"}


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
    if local is None:
        raise ObaiError("not_found", "no owner key on this Mac; run `obai owner create-key` first")
    if args.action in ("handover-request", "handover-approve"):
        return _handover(args, local)
    # enroll
    svc = _svc(args)
    fp = ownerkey.fingerprint(local["public_key"])
    return _decide(args, svc, "enroll", f"Enroll this Mac's owner key for project {svc.config()['name']}\n  fingerprint {fp}",
                   fp.replace(":", ""), f"enroll your owner key for {svc.config()['name']}",
                   public_key=local["public_key"], origin=f"{local.get('origin', 'undeclared')} (reported by helper)")


def cmd_trace(args):
    return _svc(args).trace_matrix()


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

    p = sub.add_parser("curate", help="inbox, reviewer notes, split/merge, diffs; reject or deprecate (owner)")
    p.add_argument("action", choices=["inbox", "note", "notes", "split", "merge", "diff", "reject", "deprecate"])
    p.add_argument("ids", nargs="*", help="proposal IDs (merge: sources then target; deprecate: TERM [REPLACEMENT])")
    p.add_argument("--type", choices=["comment", "grade", "request_changes", "recommend"])
    p.add_argument("--value", help="grade or recommendation")
    p.add_argument("--text", help="comment, change request, rationale, rejection reason or deprecation note")
    p.add_argument("--reviewer", help="your name (reviewer actions are named, unsigned)")
    p.add_argument("--parts", help="JSON file with the split parts")
    p.add_argument("--status")
    p.add_argument("--group")
    p.add_argument("--q")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(fn=cmd_curate)

    p = sub.add_parser("workbook", help="export an XLSX review pack, import it (staged), report, apply (owner)")
    p.add_argument("action", choices=["export", "import", "report", "apply"])
    p.add_argument("file", help="xlsx path (export/import) or import ID (report/apply)")
    p.add_argument("--group")
    p.add_argument("--audience", choices=["internal", "external"], default="internal")
    p.add_argument("--rows", help="apply only these sheet rows, comma-separated")
    p.add_argument("--rationale")
    p.set_defaults(fn=cmd_workbook)

    p = sub.add_parser("reconcile", help="show files changed outside OntologyBuilder; --accept records them")
    p.add_argument("--accept", action="store_true")
    p.set_defaults(fn=cmd_reconcile)

    p = sub.add_parser("backup", help="create a backup zip, or restore one into an empty folder")
    p.add_argument("action", choices=["create", "restore"])
    p.add_argument("file")
    p.add_argument("dest", nargs="?")
    p.add_argument("--include-private", action="store_true", help="add retained private evidence")
    p.add_argument("--anyway", action="store_true", help="do it after a warning (read the warning first)")
    p.set_defaults(fn=cmd_backup)

    p = sub.add_parser("publish", help="publication metadata, prepare a clean publication, authorize (owner), "
                                       "submit to a local destination, verify as a consumer")
    p.add_argument("action", choices=["metadata", "prepare", "show", "authorize", "submit", "verify", "rules"])
    p.add_argument("arg", help="metadata YAML (metadata), version (prepare/show/authorize/submit/rules) or folder (verify)")
    p.add_argument("--to", help="destination KIND:TARGET (folder:PATH, git:PATH; github/zenodo/w3id are prepare-only)")
    p.add_argument("--tag", action="store_true", help="allow creating tag v<version> (git destinations)")
    p.add_argument("--authorization", help="the owner's publication.authorize event ID (submit)")
    p.add_argument("--site-base", help="rules: make targets absolute under this https URL (w3id)")
    p.set_defaults(fn=cmd_publish)

    p = sub.add_parser("benchmark", help="benchmark workspace: init (freeze reference + corpus), estimate, "
                                         "align RUN, tune (records a change after seeing results), report, show")
    p.add_argument("action", choices=["init", "estimate", "align", "tune", "report", "show"])
    p.add_argument("--reference", help="init: folder holding the reference ontology modules")
    p.add_argument("--modules", default="", help="init: module names, e.g. gov,core,measure,crg,iam")
    p.add_argument("--corpus", action="append", help="init: corpus file or folder (repeatable)")
    p.add_argument("--rights", default="quote-limited", help="init: rights preset for the corpus")
    p.add_argument("--name", default="benchmark", help="init: benchmark name")
    p.add_argument("--run", help="align: run ID")
    p.add_argument("--provider")
    p.add_argument("--model")
    p.add_argument("--budget-usd", type=float)
    p.add_argument("--note", help="tune: what was changed and why")
    p.add_argument("--lexical-only", action="store_true", help="align without the MiniLM model")
    p.add_argument("--family", action="append", help="init: PATH_PREFIX=NAME source family (repeatable)")
    p.add_argument("--calibration", help="init: the declared calibration / held-out split")
    p.add_argument("--disclosure", help="init: what the corpus says about the reference (independence)")
    p.add_argument("--refreeze", action="store_true", help="init: re-freeze a benchmark that has no runs yet")
    p.add_argument("--recording")
    p.set_defaults(fn=cmd_benchmark)

    sub.add_parser("doctor", help="runtime diagnostics: Java, ROBOT, MiniLM, OCR, versions, checksums").set_defaults(
        fn=cmd_doctor)

    p = sub.add_parser("view", help="graph, tree, or diff against a release")
    p.add_argument("what", choices=["graph", "tree", "release-diff"])
    p.add_argument("--scope", choices=["approved", "preview"], default="preview")
    p.add_argument("--release")
    p.set_defaults(fn=cmd_view)

    p = sub.add_parser("orsd", help="save a draft revision, show, or accept a revision (owner)")
    p.add_argument("action", choices=["save", "show", "accept"])
    p.add_argument("file", nargs="?")
    p.add_argument("--revision", type=int)
    p.add_argument("--rationale")
    p.set_defaults(fn=cmd_orsd)

    p = sub.add_parser("cq", help="add (draft revision), list, or accept CQ-ID (owner)")
    p.add_argument("action", choices=["add", "list", "accept"])
    p.add_argument("yaml", nargs="?", help="CQ YAML (add) or CQ ID (accept)")
    p.add_argument("query", nargs="?")
    p.add_argument("--fixtures")
    p.add_argument("--revision", type=int)
    p.add_argument("--rationale")
    p.set_defaults(fn=cmd_cq)

    p = sub.add_parser("source")
    p.add_argument("action", choices=["add", "root", "url", "list", "report", "authority"])
    p.add_argument("path", nargs="?", help="file (add), folder (root), URL (url) or source ID (authority)")
    p.add_argument("--title")
    p.add_argument("--rights", default="unknown", help="reusable | quote-limited | identifiers-only | private | unknown")
    p.add_argument("--lead", action="store_true", help="url: record as a lead without fetching")
    p.add_argument("--discovered-from")
    p.add_argument("--confirm-move", help="add: owner confirms the file moved; keep this source ID")
    p.add_argument("--confidential", action="store_true")
    p.add_argument("--authority", help="primary | secondary | tertiary | internal (add, root, url: primary if not "
                                       "given; authority: the corrected value)")
    p.add_argument("--anyway", action="store_true", help="do it after a warning (read the warning first)")
    p.set_defaults(fn=cmd_source)

    p = sub.add_parser("design")
    p.add_argument("action", choices=["submit", "list", "export", "approve", "diff", "fork"])
    p.add_argument("id", nargs="?", help="design ID (export/approve/diff/fork) or YAML file (submit)")
    p.add_argument("a", nargs="?", type=int, help="diff: from revision")
    p.add_argument("b", nargs="?", type=int, help="diff: to revision")
    p.add_argument("--patch", help="fork: YAML patch applied to --revision (null removes a key)")
    p.add_argument("--revision", type=int)
    p.add_argument("--rationale")
    p.set_defaults(fn=lambda a: cmd_design(_alias(a, "file", "id")))

    p = sub.add_parser("import", help="pin an external ontology in imports/lock.yaml (copy + checksum), or list")
    p.add_argument("action", choices=["add", "list"])
    p.add_argument("file", nargs="?")
    p.add_argument("--id")
    p.add_argument("--version")
    p.add_argument("--license", default="unknown")
    p.add_argument("--role", default="import", choices=["import", "baseline"])
    p.add_argument("--anyway", action="store_true", help="do it after a warning (read the warning first)")
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("version", help="show, or set the version of the next release")
    p.add_argument("action", choices=["show", "set"])
    p.add_argument("value", nargs="?")
    p.set_defaults(fn=cmd_version)

    p = sub.add_parser("safeguards", help="source rights, quality rules (shapes/) and migration notes: show what "
                                          "changed since your signature, or sign them as they are (one signature)")
    p.add_argument("action", choices=["show", "sign"])
    p.add_argument("--rationale")
    p.set_defaults(fn=cmd_safeguards)

    p = sub.add_parser("reasoner-timeout", help="show, or set, the seconds each reasoner check may take on this "
                                                "project (default 120; OBAI_REASONER_TIMEOUT wins over it)")
    p.add_argument("action", choices=["show", "set"])
    p.add_argument("seconds", nargs="?", type=int)
    p.set_defaults(fn=cmd_reasoner_timeout)

    p = sub.add_parser("baseline", help="extension mode: register a read-only baseline folder, or inspect it")
    p.add_argument("action", choices=["add", "inspect"])
    p.add_argument("target", help="baseline folder (add) or import ID (inspect)")
    p.add_argument("--id")
    p.add_argument("--version")
    p.add_argument("--license", default="unknown")
    p.set_defaults(fn=cmd_baseline)

    p = sub.add_parser("extract", help="run term extraction: plan, (authorize if paid), run, merge")
    p.add_argument("--provider", help="claude | openai | google | omlx | ollama | lmstudio | recorded (default: your default)")
    p.add_argument("--model")
    p.add_argument("--recording")
    p.add_argument("--budget-usd", type=float)
    p.add_argument("--price-in", type=float, help="US$ per million input tokens (owner-supplied assumption)")
    p.add_argument("--price-out", type=float)
    p.add_argument("--plan-only", action="store_true")
    p.add_argument("--no-merge", action="store_true", help="keep candidates in the run only (benchmarks, comparisons)")
    p.add_argument("--yes", action="store_true", help="skip the confirmation for LOCAL providers (never for paid runs)")
    p.add_argument("--resume", metavar="RUN-ID")
    p.add_argument("--authorization", metavar="EV-ID", help="resume: the run's authorization event")
    p.set_defaults(fn=cmd_extract)

    p = sub.add_parser("providers", help="list | configure ID --model M [--base-url U] | probe ID | default show|last-used|pin --model ID")
    p.add_argument("action", choices=["list", "configure", "probe", "default"])
    p.add_argument("id", nargs="?")
    p.add_argument("--model")
    p.add_argument("--base-url")
    p.set_defaults(fn=cmd_providers)

    p = sub.add_parser("secrets", help="API keys in the macOS Keychain: status | set NAME | delete NAME")
    p.add_argument("action", choices=["status", "set", "delete"])
    p.add_argument("name", nargs="?")
    p.set_defaults(fn=cmd_secrets)

    p = sub.add_parser("run", help="extraction runs: list | show RUN | cancel RUN")
    p.add_argument("action", choices=["list", "show", "cancel"])
    p.add_argument("id", nargs="?")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("compare", help="same stage and snapshot through two local providers (no merge)")
    p.add_argument("--providers", required=True, help="comma-separated, e.g. omlx,lmstudio")
    p.set_defaults(fn=cmd_compare)

    p = sub.add_parser("prompts", help="prompt registry: list | show VERSION | add FAMILY --file F")
    p.add_argument("action", choices=["list", "show", "add"])
    p.add_argument("version", nargs="?")
    p.add_argument("--file")
    p.set_defaults(fn=cmd_prompts)

    p = sub.add_parser("proposals")
    p.set_defaults(fn=cmd_proposals)

    p = sub.add_parser("proposal", help="propose a revision (any caller); approval stays with the owner")
    p.add_argument("action", choices=["revise", "add", "evidence"])
    p.add_argument("id", help="proposal ID (revise, evidence) or YAML file with payload and evidence (add)")
    p.add_argument("--evidence", action="append", metavar="SOURCE:BLOCK[:RELATION]",
                   help="evidence: a passage to add (relation: supports, contradicts or context)")
    p.add_argument("--clear", action="append", choices=["parent", "domain", "range"], help="revise: remove this link")
    p.add_argument("--label", action="append", metavar="LANG=TEXT")
    p.add_argument("--definition", action="append", metavar="LANG=TEXT")
    p.add_argument("--translation", action="append", metavar="LANG=STATUS")
    p.add_argument("--domain", help="proposal ID or locked external IRI")
    p.add_argument("--range", help="proposal ID or locked external IRI")
    p.add_argument("--parent", help="proposal ID or locked external IRI")
    p.set_defaults(fn=cmd_proposal)

    p = sub.add_parser("review")
    p.add_argument("action", choices=["show", "approve"])
    p.add_argument("group")
    p.add_argument("--rationale")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("owner", help="the owner's Secure Enclave key: create-key (no prompt), enroll, show, "
                                     "self-test (scratch key, one Touch ID/password prompt); moving to a new Mac: "
                                     "handover-request FILE there, then handover-approve FILE on the old one")
    p.add_argument("action", choices=["create-key", "enroll", "show", "self-test", "handover-request",
                                      "handover-approve"])
    p.add_argument("file", nargs="?", help="the handover request")
    p.set_defaults(fn=cmd_owner)

    sub.add_parser("trace", help="trace matrix: requirement → use case → decision → CQ/check → status").set_defaults(
        fn=cmd_trace)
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
    if (sys.argv[1:] if argv is None else argv)[:1] == ["offline-worker"]:  # the packaged engine starts itself (offline.py)
        from .offline import worker
        return worker()
    args = build_parser().parse_args(argv)
    args._exit = 0
    try:
        res = args.fn(args)
    except ObaiError as e:
        print(json.dumps(e.to_dict(), indent=2, ensure_ascii=False), file=sys.stderr)
        if isinstance(e.details, dict) and e.details.get("warning"):
            print("Nothing was done. Read the warning above; to do it anyway, run the same command with --anyway.",
                  file=sys.stderr)
        return 2
    finally:
        if getattr(args, "_session", None) is not None:
            args._session.close()
    if res is not None:
        _out(args, res)
    return args._exit


if __name__ == "__main__":
    raise SystemExit(main())
