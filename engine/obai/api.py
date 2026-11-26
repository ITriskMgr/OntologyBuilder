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
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import __version__
from .util import ObaiError

STATUS = {"policy_denied": 403, "stale_revision": 409, "conflict": 409, "not_found": 404, "schema_validation": 422,
          "invalid_request": 422, "leak_detected": 409, "missing_dependency": 409, "unavailable_provider": 503,
          "unsupported_construct": 422}


class EngineState:
    def __init__(self, workspace: Path, project: Path | None, session_token: str):
        self.workspace = Path(workspace).resolve()
        self.project = Path(project).resolve() if project else None
        self.session_token = session_token
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def svc(self):
        from .service import ApplicationService
        if self.project is None:
            raise ObaiError("not_found", "no project is open; open the example first")
        return ApplicationService(self.project)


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

    @app.get("/api/health")
    def health():
        return {"version": __version__, "project": str(state.project) if state.project else None}

    @app.post("/api/example/open")
    def example_open():
        from .example import open_example
        state.project = open_example(state.workspace)
        return state.svc().status()

    @app.get("/api/status")
    def status():
        return state.svc().status()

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
                                          "confidential", "perm_retain", "perm_quote", "perm_transmit",
                                          "perm_redistribute", "duplicate_of", "note", "language")}
                for r in svc.sources()]
        return {"sources": rows, "report": svc.source_report()}

    @app.get("/api/imports")
    def imports():
        svc = state.svc()
        return {"lock": svc.lock(), "problems": svc.import_problems()}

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

    @app.get("/api/owner/key")
    def owner_key():
        svc = state.svc()
        return {"enrolled": svc.owner_key(), "event_problems": svc.event_problems()}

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
        raise ObaiError("invalid_request", "kind must be enroll, orsd, cq, design or group")

    @app.post("/api/jobs/pipeline")
    def pipeline():
        svc = state.svc()
        jid = f"JOB-{uuid.uuid4().hex[:8]}"
        job = {"id": jid, "state": "running", "steps": [{"name": n, "status": "pending"} for n in
                                                        ("build", "check", "release", "verify")], "error": None}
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
            except ObaiError as e:
                job["state"], job["error"] = "failed", e.to_dict()
                for step in job["steps"]:
                    if step["status"] == "running":
                        step["status"] = "failed"
        threading.Thread(target=run, daemon=True).start()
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
