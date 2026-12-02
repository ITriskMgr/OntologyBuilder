"""Local HTTP API on 127.0.0.1 over the shared ApplicationService.

Every request needs `Authorization: Bearer <session token>`. The desktop shell starts the
engine with --session-from-stdin and writes {"session_token": ...} on its stdin; started any
other way the engine prints a token for its caller.

Owner routes (/api/owner/...approve, /api/owner/enroll) carry the owner's signature over the
statement returned by POST /api/owner/statement. The engine verifies it against the project's
enrolled owner key, so possessing a session token, starting an engine, or any header or flag
gives no owner authority.
"""
from __future__ import annotations

import hmac
import json
import secrets
import socket
import sys
import threading
import traceback
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import __version__
from .util import ObaiError, file_error, obai_command

STATUS = {"policy_denied": 403, "stale_revision": 409, "conflict": 409, "not_found": 404, "schema_validation": 422,
          "invalid_request": 422, "leak_detected": 409, "missing_dependency": 409, "unavailable_provider": 503,
          "unsupported_construct": 422, "file_error": 500}


def job_error(e: Exception) -> ObaiError:
    """Why a job failed. An unexpected error is written in the engine's log; its text is not shown, because it could
    contain part of a source."""
    if isinstance(e, ObaiError):
        return e
    if isinstance(e, OSError):
        return file_error(e)
    traceback.print_exception(e)
    return ObaiError("internal_error", f"unexpected error in the engine ({type(e).__name__}). Check the project "
                                       "before you try again")


class EngineState:
    def __init__(self, workspace: Path, project: Path | None, session_token: str):
        self.workspace = Path(workspace).resolve()
        self.project = Path(project).resolve() if project else None
        self.opened: tuple[str, str] | None = None  # folder and project_id of the last switch
        self.session_token = session_token
        self.jobs: dict[str, dict] = {}
        self.threads: list[threading.Thread] = []  # jobs still at work (a crashed job's own state can stay "running")
        self.lock = threading.Lock()
        self.session = None  # tells the terminal and agents that the app uses this project
        if self.project:
            try:
                self._announce(self.project)
            except ObaiError:
                pass  # not a usable project: the first request says why

    def _announce(self, root: Path) -> None:
        from .sessions import Session
        from .store import ProjectStore
        session, old = Session(ProjectStore(root), "app"), self.session
        self.session = session
        if old is not None:
            old.close()

    def working(self) -> bool:
        return any(th.is_alive() for th in list(self.threads))

    def also_used_by(self) -> list[str]:
        session = self.session
        return session.others() if session is not None else []

    def svc(self):
        from .service import ApplicationService
        if self.project is None:
            raise ObaiError("not_found", "no project is open; create or open one first")
        return ApplicationService(self.project)

    def refuse_while_working(self, what: str) -> None:
        """For a change to what a build reads more than once. The caller holds `lock`."""
        if self.working():
            raise ObaiError("conflict", "a run or a build is still running; wait for it to finish, or cancel the run, "
                                        f"then {what}")

    def start(self, run) -> None:
        with self.lock:
            self.threads = [th for th in self.threads if th.is_alive()]
            self.threads.append(threading.Thread(target=run, daemon=True))
            self.threads[-1].start()

    def switch(self, find) -> dict:
        """Open another project. `find` returns its folder once it opened correctly; until then nothing changes.
        `same` is true when this very project was already open: the page can then keep its unsaved work."""
        from .service import ApplicationService
        with self.lock:
            if self.working():
                raise ObaiError("conflict", "a run or a build is still running in the open project; wait for it to "
                                            "finish, or cancel the run, then try again")
            root = find()
            cfg = ApplicationService(root).config()
            now = (str(root), cfg["project_id"])
            same = self.opened == now and self.project == root
            if not same or self.session is None:
                self._announce(root)
            self.project, self.opened = root, now
        return {"path": str(root), "name": str(cfg["name"]), "same": same}


def create_app(state: EngineState) -> FastAPI:
    app = FastAPI(title="OntologyBuilder AI engine", version=__version__, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def auth(request: Request, call_next):
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(token.encode(), state.session_token.encode()):
            return JSONResponse({"error": "policy_denied", "message": "missing or wrong session token"}, 401)
        return await call_next(request)

    @app.exception_handler(ObaiError)
    async def obai_error(_request, exc: ObaiError):
        return JSONResponse(exc.to_dict(), STATUS.get(exc.code, 400))

    @app.exception_handler(UnicodeEncodeError)
    async def text_error(_request, _exc: UnicodeEncodeError):  # `utf8` refuses most of these before
        return JSONResponse({"error": "schema_validation",
                             "message": "a text contains half of a character, often because it was cut; type it again"}, 422)

    @app.exception_handler(OSError)
    async def os_error(_request, exc: OSError):
        return JSONResponse(file_error(exc).to_dict(), STATUS["file_error"])

    @app.get("/api/health")
    def health():
        """Also what the app warns about: a run or a build at work, and who else uses the project. This never opens
        the project, so the app can ask often."""
        return {"version": __version__, "project": str(state.project) if state.project else None,
                "working": state.working(), "also_used_by": state.also_used_by()}

    @app.post("/api/example/open")
    def example_open():
        from .example import open_example
        from .projects import open_project
        return state.switch(lambda: open_project(str(open_example(state.workspace))))

    @app.post("/api/project/create")
    async def project_create(request: Request):
        """Folder chosen by the owner in the main process's save dialog (not forwarded from the renderer)."""
        from .projects import create_project
        b = await request.json()
        return state.switch(lambda: create_project(b.get("path"), name=b.get("name"), base_iri=b.get("base_iri"),
                                                   owner=b.get("owner"), data_origin=b.get("data_origin")))

    @app.post("/api/project/open")
    async def project_open(request: Request):
        """Folder chosen by the owner in the main process's open dialog, or opened before."""
        from .projects import open_project
        b = await request.json()
        return state.switch(lambda: open_project(b.get("path")))

    @app.get("/api/status")
    def status():
        return state.svc().status()

    @app.post("/api/version")
    async def version_set(request: Request):
        """The next release's version. A build reads it more than once, so never change it while one is at work."""
        b = await request.json()
        with state.lock:  # no job can start, and no other project can be opened, in between
            state.refuse_while_working("set the version")
            return state.svc().set_version(b.get("version"), request_id=b["request_id"],
                                   expected_revision=b.get("expected_revision"))

    @app.get("/api/orsd")
    def orsd():
        svc = state.svc()
        latest = svc.orsd()
        return {"latest": latest, "accepted": svc.accepted_orsd(), "revisions": svc.orsd_revisions(),
                "findings": svc._orsd_findings(latest or {})}

    @app.post("/api/orsd")
    async def save_orsd(request: Request):
        b = await request.json()
        return state.svc().save_orsd(b["orsd"], request_id=b["request_id"], expected_revision=b.get("expected_revision"))

    @app.get("/api/orsd/{revision}")
    def orsd_revision(revision: int):
        svc = state.svc()
        d = svc.store.read_yaml(f"requirements/orsd/r{revision}.yaml")
        if d is None:
            raise ObaiError("not_found", f"no ORSD revision {revision}")
        st = next(r for r in svc.orsd_revisions() if r["revision"] == revision)
        return {"orsd": d, **st, "findings": svc._orsd_findings(d)}

    @app.post("/api/cqs")
    async def save_cq(request: Request):
        b = await request.json()
        return state.svc().save_cq(b["cq"], b["query"], b.get("fixtures", {}), request_id=b["request_id"],
                                   expected_revision=b.get("expected_revision"))

    @app.get("/api/cqs/{cq_id}/{revision}")
    def cq_revision(cq_id: str, revision: int):
        svc = state.svc()
        c = svc._cq_content(cq_id, revision)
        if c is None:
            raise ObaiError("not_found", f"no {cq_id} revision {revision}")
        st = next(r for r in svc.cq_revisions(cq_id) if r["revision"] == revision)
        return {**c, "status": st["status"]}

    @app.get("/api/design/{design_id}/diff")
    def design_diff(design_id: str, a: int, b: int):
        return state.svc().design_diff(design_id, a, b)

    @app.get("/api/design/{design_id}/{revision}")
    def design_revision(design_id: str, revision: int):
        return state.svc().design_content(design_id, revision)

    @app.post("/api/design")
    async def submit_design(request: Request):
        b = await request.json()
        return state.svc().submit_design(b["design"], request_id=b["request_id"],
                                         expected_revision=b.get("expected_revision"))

    @app.post("/api/design/fork")
    async def fork_design(request: Request):
        b = await request.json()
        return state.svc().fork_design(b["design"], int(b["from_revision"]), b.get("patch", {}),
                                       request_id=b["request_id"], expected_revision=b.get("expected_revision"))

    @app.get("/api/trace")
    def trace():
        return state.svc().trace_matrix()

    @app.get("/api/quality")
    def quality_report():
        return state.svc().store.read_yaml("reports/quality.json") or {"checks": None, "note": "run the pipeline first"}

    @app.get("/api/releases")
    def releases():
        import json as _json
        svc = state.svc()
        out = []
        for v in svc.releases():
            m = _json.loads(svc.store.read_bytes(f"releases/{v}/manifest.json"))
            comp = svc.store.read_yaml(f"releases/{v}/compatibility.json")
            out.append({"version": v, "parent": m.get("parent_release"), "graph_digest": m["graph_digest"],
                        "compatibility": m.get("compatibility"), "changes": (comp or {}).get("changes", []),
                        "quality": m["quality"].get("checks"), "approvals": m["approvals"]})
        return out

    @app.get("/api/cqs")
    def cqs():
        svc = state.svc()
        status = {s["cq"]: s for s in svc.cq_status()}
        return [{"cq": cid, **status[cid], "revisions": svc.cq_revisions(cid)} for cid in svc.cq_ids()]

    @app.get("/api/sources")
    def sources_list():
        svc = state.svc()
        rows = [{k: r.get(k, "") for k in ("source_id", "revision", "title", "type", "format", "status", "rights",
                                          "authority", "confidential", "perm_retain", "perm_quote", "perm_transmit",
                                          "perm_redistribute", "duplicate_of", "note", "language")}
                for r in svc.sources()]
        return {"sources": rows, "report": svc.source_report()}

    @app.get("/api/sources/{sid}/passages")
    def source_passages(sid: str, offset: int = 0, limit: int = 20, q: str = ""):
        """Passages that can support a term added by hand; no text when the source may not be quoted."""
        return state.svc().source_passages(sid, offset=offset, limit=limit, q=q)

    @app.post("/api/terms")
    async def term_add(request: Request):
        """Add a term by hand (the app's form). Stricter than POST /api/proposals: see terms.py."""
        b = await request.json()
        return state.svc().add_term(b.get("payload"), evidence=b.get("evidence"), request_id=b["request_id"],
                                    expected_revision=b.get("expected_revision"))

    @app.post("/api/sources/file")
    async def sources_file(request: Request):
        b = await request.json()
        return state.svc().register_source(b["path"], title=b.get("title") or Path(b["path"]).stem,
                                           rights=b.get("rights", "unknown"), confidential=bool(b.get("confidential")),
                                           authority=b.get("authority", "primary"),
                                           confirm_move=b.get("confirm_move"), anyway=b.get("anyway") is True,
                                           request_id=b["request_id"],
                                           expected_revision=b.get("expected_revision"))

    @app.post("/api/sources/root")
    async def sources_root(request: Request):
        b = await request.json()
        return state.svc().register_root(b["path"], rights=b.get("rights", "unknown"),
                                         confidential=bool(b.get("confidential")),
                                         authority=b.get("authority", "primary"), anyway=b.get("anyway") is True,
                                         request_id=b["request_id"])

    @app.post("/api/sources/url")
    async def sources_url(request: Request):
        b = await request.json()
        return state.svc().register_url(b["url"], title=b.get("title") or b["url"], rights=b.get("rights", "unknown"),
                                        confidential=bool(b.get("confidential")),
                                        authority=b.get("authority", "secondary"), acquire=not b.get("lead", False),
                                        discovered_from=b.get("discovered_from", ""), anyway=b.get("anyway") is True,
                                        request_id=b["request_id"],
                                        expected_revision=b.get("expected_revision"))

    @app.post("/api/sources/{sid}/authority")
    async def source_authority(sid: str, request: Request):
        b = await request.json()
        return state.svc().set_source_authority(sid, b.get("authority"), request_id=b["request_id"],
                                                expected_revision=b.get("expected_revision"))

    @app.get("/api/imports")
    def imports():
        svc = state.svc()
        return {"lock": svc.lock(), "problems": svc.import_problems(), "warnings": svc.import_warnings()}

    @app.post("/api/imports")
    async def imports_add(request: Request):
        """File chosen by the owner in the main process's open dialog (not forwarded from the renderer). Baselines,
        which can bring their own queries, stay in the terminal."""
        b = await request.json()
        given = {k: b.get(k).strip() if isinstance(b.get(k), str) else "" for k in ("id", "version", "license")}
        if not all(given.values()):
            raise ObaiError("schema_validation", "an import needs an ID, a version and a licence")
        with state.lock:
            state.refuse_while_working("import the vocabulary")
            return state.svc().add_import(b["path"], import_id=given["id"], version=given["version"],
                                          license=given["license"], replace=b.get("replace") is True, keep_role=True,
                                          anyway=b.get("anyway") is True,
                                          request_id=b["request_id"], expected_revision=b.get("expected_revision"))

    @app.get("/api/imports/terms")
    def imports_terms():
        return state.svc().external_terms()

    @app.get("/api/imports/{import_id}/inventory")
    def inventory(import_id: str):
        return state.svc().inspect_import(import_id)

    @app.post("/api/proposals")
    async def propose(request: Request):
        b = await request.json()
        return state.svc().propose_term(b["payload"], evidence=b.get("evidence"), group=b.get("group", "terms/core"),
                                        by="api", request_id=b["request_id"], expected_revision=b.get("expected_revision"))

    @app.get("/api/proposals")
    def proposals():
        return state.svc().proposal_states()

    @app.get("/api/design")
    def design():
        return state.svc().design_revisions()

    @app.get("/api/review/{group:path}")
    def review(group: str):
        svc = state.svc()
        view = svc.group_view(group)
        states = {s["proposal"]: s for s in svc.proposal_states()}
        view["items"] = [{**m, **{k: states[m["proposal"]][k] for k in ("name", "kind", "labels")}}
                         for m in view["members"]]
        return view

    @app.post("/api/proposals/{pid}/revise")
    async def revise(pid: str, request: Request):
        b = await request.json()
        return state.svc().revise_proposal(pid, b["changes"], by="api", request_id=b["request_id"],
                                           expected_revision=b.get("expected_revision"))

    @app.post("/api/proposals/{pid}/links")
    async def links_change(pid: str, request: Request):
        b = await request.json()
        return state.svc().change_links(pid, b.get("links"), by="app", request_id=b["request_id"],
                                        expected_revision=b.get("expected_revision"))

    @app.post("/api/proposals/{pid}/evidence")
    async def evidence_add(pid: str, request: Request):
        b = await request.json()
        return state.svc().add_evidence(pid, b.get("evidence"), by="app", request_id=b["request_id"],
                                        expected_revision=b.get("expected_revision"))

    @app.get("/api/owner/key")
    def owner_key():
        svc = state.svc()
        return {"enrolled": svc.owner_key(), "event_problems": svc.event_problems()}

    @app.get("/api/safeguards")
    def safeguards():
        """Source rights, quality rules and migration notes: current state, and what changed since the signature."""
        return state.svc().safeguards_status()

    @app.post("/api/owner/statement")
    async def owner_statement(request: Request):
        """The exact bytes to sign (UTF-8 JSON text) plus the chain head (`prev`) and, for groups,
        the IDs that would be minted. The decision must repeat `prev`."""
        b = await request.json()
        kind = b.pop("kind", None)
        return state.svc().statement_for(kind, **b)

    @app.post("/api/owner/decide")
    async def owner_decide(request: Request):
        """One route for every owner decision; each needs the owner's signature over its statement."""
        b = await request.json()
        svc = state.svc()
        kind, sig, prev = b.get("kind"), b.get("signature"), b.get("prev")
        common = {"request_id": b["request_id"], "expected_revision": b.get("expected_revision")}
        why = b.get("rationale", "Decided in the desktop app with the owner key.")
        if kind == "enroll":
            return svc.enroll_owner_key(b["public_key"], sig, origin=b.get("origin", "undeclared"), prev=prev, **common)
        if kind == "orsd":
            return svc.accept_orsd(int(b["revision"]), b["digest"], signature=sig, prev=prev, rationale=why, **common)
        if kind == "cq":
            return svc.accept_cq(b["cq"], int(b["revision"]), b["digest"], signature=sig, prev=prev, rationale=why,
                                 **common)
        if kind == "design":
            return svc.approve_design(b["design"], int(b["revision"]), b["digest"], signature=sig, prev=prev,
                                      rationale=why, **common)
        if kind == "group":
            return svc.approve_group(b["group"], b["members"], b["design_digest"], signature=sig, prev=prev,
                                     rationale=why, **common)
        if kind == "run":
            plan = {"plan_digest": b["plan_digest"], "budget_usd": b["budget_usd"],
                    "provider": {"provider": b["provider"], "model": b["model"]}}
            return svc.authorize_run(plan, signature=sig, prev=prev, **common)
        if kind == "reject":
            return svc.reject_proposals(b["members"], b["reason"], signature=sig, prev=prev, **common)
        if kind == "deprecate":
            return svc.deprecate_term(b["term"], b["note"], b.get("replacement"), signature=sig, prev=prev, **common)
        if kind == "apply":
            return svc.apply_import(b["import"], b.get("rows"), signature=sig, prev=prev, rationale=why, **common)
        if kind == "publish":
            return svc.authorize_publication(b["version"], b["destination"], bool(b.get("tag")), signature=sig,
                                             prev=prev, **common)
        if kind == "safeguards":
            return svc.accept_safeguards(b["digest"], signature=sig, prev=prev, rationale=why, **common)
        raise ObaiError("invalid_request", "kind must be enroll, orsd, cq, design, group, run, reject, deprecate, "
                                           "apply, publish or safeguards")

    # ---------------------------------------------------------------- review (increment D)
    def _common(b):
        return {"request_id": b["request_id"], "expected_revision": b.get("expected_revision")}

    @app.get("/api/inbox")
    def inbox(status: str | None = None, group: str | None = None, kind: str | None = None, q: str | None = None,
              changes_requested: bool | None = None, sort: str = "id", offset: int = 0, limit: int = 50):
        return state.svc().inbox(status=status, group=group, kind=kind, q=q, changes_requested=changes_requested,
                                 sort=sort, offset=offset, limit=limit)

    @app.get("/api/proposals/{pid}")
    def proposal_detail(pid: str):
        """One proposal with every revision, its evidence anchors (no passage text) and current state."""
        from .util import check_id
        svc = state.svc()
        check_id(pid, "proposal id")
        p = svc.store.read_yaml(f"src/proposals/{pid}.yaml")
        if p is None:
            raise ObaiError("not_found", f"no proposal {pid}")
        return {**p, "state": svc._state_of(pid), "revision_of_project": svc.store.revision()}

    @app.get("/api/proposals/{pid}/notes")
    def notes_list(pid: str):
        return {"notes": state.svc().notes(pid)}

    @app.post("/api/proposals/{pid}/notes")
    async def notes_add(pid: str, request: Request):
        b = await request.json()
        return state.svc().add_note(pid, b["type"], reviewer=b.get("reviewer", ""), text=b.get("text", ""),
                                    value=b.get("value", ""), **_common(b))

    @app.post("/api/proposals/{pid}/split")
    async def split(pid: str, request: Request):
        b = await request.json()
        return state.svc().split_proposal(pid, b["parts"], reviewer=b.get("reviewer", ""),
                                          rationale=b.get("rationale", ""), **_common(b))

    @app.post("/api/proposals/merge")
    async def merge(request: Request):
        b = await request.json()
        return state.svc().merge_proposals(b["pids"], b["into"], reviewer=b.get("reviewer", ""),
                                           rationale=b.get("rationale", ""), **_common(b))

    @app.get("/api/proposals/{pid}/diff")
    def revision_diff(pid: str, a: int | None = None, b: int | None = None):
        return state.svc().revision_diff(pid, a, b)

    @app.get("/api/diff/pending")
    def pending_diff():
        return state.svc().pending_diff()

    @app.get("/api/diff/release")
    def release_diff(release: str | None = None):
        return state.svc().release_diff(release)

    @app.get("/api/graph")
    def graph(scope: str = "preview", group: str | None = None):
        return state.svc().graph(scope=scope, group=group)

    @app.get("/api/tree")
    def tree(scope: str = "preview"):
        return state.svc().tree(scope=scope)

    @app.post("/api/workbooks/export")
    async def workbook_export(request: Request):
        """Path chosen by the owner in the main process's save dialog (not forwarded from the renderer)."""
        b = await request.json()
        return state.svc().export_workbook(b["path"], group=b.get("group"), audience=b.get("audience", "internal"),
                                           **_common(b))

    @app.post("/api/workbooks/import")
    async def workbook_import(request: Request):
        b = await request.json()
        return state.svc().import_workbook(b["path"], **_common(b))

    @app.get("/api/workbooks/imports")
    def workbook_imports():
        svc = state.svc()
        return {"imports": [{k: v for k, v in svc.import_report(i["id"]).items() if k != "rows"}
                            for i in svc.imports()]}

    @app.get("/api/workbooks/imports/{imp}")
    def workbook_import_report(imp: str):
        return state.svc().import_report(imp)

    @app.get("/api/reconcile")
    def reconcile_preview():
        return state.svc().reconcile_preview()

    @app.post("/api/reconcile")
    async def reconcile(request: Request):
        b = await request.json()
        return state.svc().reconcile(**_common(b))

    @app.post("/api/backup")
    async def backup(request: Request):
        b = await request.json()
        return state.svc().backup(b["path"], include_private=bool(b.get("include_private")), anyway=b.get("anyway") is True)

    # ---------------------------------------------------------------- publication (increment E)
    @app.get("/api/publication/metadata")
    def publication_metadata():
        from .docs import LICENCES
        return {"metadata": state.svc().publication_metadata(),
                "licences": {k: {"iri": v[0], "name": v[1]} for k, v in LICENCES.items()}}

    @app.post("/api/publication/metadata")
    async def publication_metadata_set(request: Request):
        b = await request.json()
        return state.svc().set_publication_metadata(b["metadata"], **_common(b))

    @app.post("/api/publications/{version}/prepare")
    async def publication_prepare(version: str, request: Request):
        b = await request.json()
        return state.svc().prepare_publication(version, **_common(b))

    @app.get("/api/publications/{version}")
    def publication_show(version: str):
        return state.svc().publication(version)

    @app.post("/api/publications/{version}/submit")
    async def publication_submit(version: str, request: Request):
        b = await request.json()
        return state.svc().submit_publication(version, b["authorization"], **_common(b))

    @app.get("/api/publications/{version}/rules")
    def publication_rules(version: str):
        return {"htaccess": state.svc().redirect_rules(version)}

    @app.post("/api/restore")
    async def restore(request: Request):
        """Zip and empty target folder chosen by the owner in the main process's dialogs."""
        from .service import ApplicationService
        b = await request.json()
        return ApplicationService.restore(b["zip"], b["dest"])

    # ---------------------------------------------------------------- providers and runs
    def _prov(b):
        from .provider import RecordedProvider
        from .providers import Provider, default_provider
        pid = b.get("provider") or default_provider()
        if not pid:
            raise ObaiError("invalid_request", "choose a provider (no default yet)")
        if pid == "recorded":
            from .example import DEMO
            return RecordedProvider(DEMO / "recordings/term-extraction@1.json")
        return Provider(pid, model=b.get("model"))

    @app.get("/api/providers")
    def providers_list():
        from . import providers as P
        s = P.load_settings()
        return {"providers": P.provider_status(), "default": P.default_provider(), "default_mode": s["default_mode"],
                "pinned": s["pinned"], "last_used": s["last_used"],
                "command": obai_command(),
                "key_hint": f"keys are entered in a terminal: {obai_command()} secrets set <name>"}

    @app.post("/api/providers/default")
    async def providers_default(request: Request):
        from . import providers as P
        b = await request.json()
        return P.set_default(b["mode"], b.get("pinned"))

    @app.post("/api/providers/{pid}/configure")
    async def providers_configure(pid: str, request: Request):
        from . import providers as P
        b = await request.json()
        return P.configure(pid, model=b.get("model"), base_url=b.get("base_url"))

    @app.get("/api/providers/{pid}/probe")
    def providers_probe(pid: str):
        from .providers import Provider
        return Provider(pid, require_model=False).probe()

    @app.post("/api/runs/plan")
    async def runs_plan(request: Request):
        b = await request.json()
        plan = state.svc().plan_run(_prov(b), budget_usd=b.get("budget_usd"), price_override=b.get("price"))
        return {k: v for k, v in plan.items() if k != "planned"}

    @app.post("/api/runs")
    async def runs_start(request: Request):
        """Start a run as a job. A paid cloud run needs `authorization`: the event of the owner's
        signed run decision (kind "run" via /api/owner/statement + /api/owner/decide)."""
        b = await request.json()
        svc = state.svc()
        prov = _prov(b)
        jid = f"JOB-{uuid.uuid4().hex[:8]}"
        if b.get("resume"):
            svc.require_run(b["resume"])
        if hasattr(prov, "check_key"):
            prov.check_key()
        rid = b.get("resume") or svc._new_run_id()
        svc.store.path(f"private/run-cache/{rid}").mkdir(parents=True, exist_ok=True)  # reserve the run ID
        job = {"id": jid, "state": "running", "kind": "run", "run": rid, "progress": {"done": 0, "total": None},
               "error": None}
        state.jobs[jid] = job

        def run():
            try:
                job["result"] = svc.start_run(prov, budget_usd=b.get("budget_usd"), price_override=b.get("price"),
                                              authorization=b.get("authorization"), run_id=rid,
                                              resume=bool(b.get("resume")),
                                              request_id=b["request_id"],
                                              progress=lambda d, n: job["progress"].update(done=d, total=n))
                job["state"] = "done"
            except Exception as e:  # noqa: BLE001 - the app waits until the job ends
                job["error"], job["state"] = job_error(e).to_dict(), "failed"
        state.start(run)
        return {"job": jid}

    @app.get("/api/runs")
    def runs_list():
        import yaml as _yaml
        svc = state.svc()
        d = svc.store.folder("runs")
        out = []
        for p in sorted(d.glob("RUN-*.yaml")) if d.is_dir() else []:
            r = _yaml.safe_load(p.read_text(encoding="utf-8"))
            out.append({k: r.get(k) for k in ("id", "origin", "provider", "passages", "cost", "usage", "failures")})
        cache = svc.store.path("private/run-cache")
        for p in sorted(cache.iterdir()) if cache.is_dir() else []:
            st = svc.store.path(f"private/run-cache/{p.name}/state.json")
            if st.exists() and not (d / f"{p.name}.yaml").exists():
                s = json.loads(st.read_text())
                out.append({"id": p.name, "status": s["status"], "failures": s["failures"],
                            "spent_usd": s["spent_usd"]})
        return out

    @app.post("/api/runs/{rid}/cancel")
    def runs_cancel(rid: str):
        return state.svc().cancel_run(rid)

    @app.get("/api/prompts")
    def prompts_list():
        return state.svc().prompts()

    @app.get("/api/reports/compare")
    def compare_reports():
        svc = state.svc()
        d = svc.store.folder("reports")
        return [json.loads(p.read_text()) for p in sorted(d.glob("compare-*.json"))] if d.is_dir() else []

    @app.post("/api/jobs/pipeline")
    def pipeline():
        svc = state.svc()
        jid = f"JOB-{uuid.uuid4().hex[:8]}"
        job = {"id": jid, "state": "running", "steps": [{"name": n, "status": "pending"} for n in
                                                        ("build", "check", "release", "verify")], "error": None}
        with state.lock:
            if any(j["state"] == "running" and "steps" in j for j in state.jobs.values()):
                raise ObaiError("conflict", "a build is already running; wait for it to end")
            state.jobs[jid] = job

        def run():
            from .release import verify_bundle
            try:
                results: dict[str, Any] = {}
                for step in job["steps"]:
                    step["status"] = "running"
                    if step["name"] == "build":
                        results["build"] = svc.build()
                    elif step["name"] == "check":
                        results["check"] = svc.check()
                        if not results["check"]["ok"]:
                            raise ObaiError("conflict", "quality checks failed", results["check"])
                    elif step["name"] == "release":
                        results["release"] = svc.prepare_release()
                    else:
                        results["verify"] = verify_bundle(results["release"]["path"])
                    step["status"], step["result"] = "done", results[step["name"]]
                job["state"] = "done"
            except Exception as e:  # noqa: BLE001 - the app waits until the job ends
                job["error"], job["state"] = job_error(e).to_dict(), "failed"
                for step in job["steps"]:
                    if step["status"] == "running":
                        step["status"] = "failed"
        try:
            state.start(run)
        except BaseException:  # nothing would end this job, so every later build would be refused
            del state.jobs[jid]
            raise
        return {"job": jid}

    @app.get("/api/jobs/{jid}")
    def job(jid: str):
        if jid not in state.jobs:
            raise ObaiError("not_found", f"no job {jid}")
        return state.jobs[jid]

    return app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(workspace: str, project: str | None = None, port: int = 0, session_from_stdin: bool = False) -> None:
    import uvicorn
    if session_from_stdin:
        token = json.loads(sys.stdin.readline())["session_token"]
    else:
        token = secrets.token_hex(24)
    Path(workspace).mkdir(parents=True, exist_ok=True)
    state = EngineState(Path(workspace), Path(project) if project else None, token)
    port = port or _free_port()
    ready = {"port": port}
    if not session_from_stdin:
        ready["token"] = token  # the session token gives read/propose access, never owner authority
    server = uvicorn.Server(uvicorn.Config(create_app(state), host="127.0.0.1", port=port, log_level="warning"))

    def announce():  # print READY only once the socket is accepting connections
        import time
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.02)
        print("OBAI_READY " + json.dumps(ready), flush=True)
    threading.Thread(target=announce, daemon=True).start()
    if session_from_stdin:
        def parent_watch():  # the shell keeps stdin open; EOF means it quit or crashed
            for _ in sys.stdin:
                pass
            server.should_exit = True
        threading.Thread(target=parent_watch, daemon=True).start()
    server.run()
