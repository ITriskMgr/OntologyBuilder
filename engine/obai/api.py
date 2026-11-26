"""Local HTTP API on 127.0.0.1 over the shared ApplicationService.

Every request needs `Authorization: Bearer <session token>`.
Owner endpoints (/api/owner/...) additionally need `X-Obai-Owner-Proof: <owner secret>`.
The owner secret exists only when the Electron shell started the engine and wrote
{"session_token": ..., "owner_secret": ...} as one JSON line on the engine's stdin.
Started any other way (`obai serve` by an agent), the engine has no owner capability:
owner endpoints always answer 403 policy_denied.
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
from .authority import shell_owner
from .util import ObaiError

STATUS = {"policy_denied": 403, "stale_revision": 409, "conflict": 409, "not_found": 404, "schema_validation": 422,
          "invalid_request": 422, "leak_detected": 409, "missing_dependency": 409, "unavailable_provider": 503,
          "unsupported_construct": 422}


class EngineState:
    def __init__(self, workspace: Path, project: Path | None, session_token: str, owner_secret: str | None):
        self.workspace = Path(workspace).resolve()
        self.project = Path(project).resolve() if project else None
        self.session_token = session_token
        self.owner_secret = owner_secret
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

    def owner(request: Request):
        proof = request.headers.get("x-obai-owner-proof", "")
        if state.owner_secret is None or not hmac.compare_digest(proof.encode(), state.owner_secret.encode()):
            raise ObaiError("policy_denied", "owner approval is available only through the interactive desktop shell")
        return shell_owner(state.svc().config()["owner"]["name"])

    @app.get("/api/health")
    def health():
        return {"version": __version__, "project": str(state.project) if state.project else None,
                "owner_capability": state.owner_secret is not None}

    @app.post("/api/example/open")
    def example_open():
        from .example import open_example
        state.project = open_example(state.workspace)
        return state.svc().status()

    @app.get("/api/status")
    def status():
        return state.svc().status()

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

    @app.post("/api/owner/design/approve")
    async def approve_design(request: Request):
        auth_ = owner(request)
        b = await request.json()
        return state.svc().approve_design(b["design"], int(b["revision"]), b["digest"], auth_,
                                          rationale=b.get("rationale", "Approved in the desktop app after Touch ID."),
                                          request_id=b["request_id"], expected_revision=b.get("expected_revision"))

    @app.post("/api/owner/review/approve")
    async def approve_group(request: Request):
        auth_ = owner(request)
        b = await request.json()
        return state.svc().approve_group(b["group"], b["members"], b["design_digest"], auth_,
                                         rationale=b.get("rationale", "Approved in the desktop app after Touch ID."),
                                         request_id=b["request_id"], expected_revision=b.get("expected_revision"))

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
    owner_secret = None
    if session_from_stdin:
        cfg = json.loads(sys.stdin.readline())
        token, owner_secret = cfg["session_token"], cfg.get("owner_secret")
    else:
        token = secrets.token_hex(24)
    Path(workspace).mkdir(parents=True, exist_ok=True)
    state = EngineState(Path(workspace), Path(project) if project else None, token, owner_secret)
    port = port or _free_port()
    ready = {"port": port, "owner_capability": owner_secret is not None}
    if not session_from_stdin:
        ready["token"] = token  # caller-chosen engine: read/propose token only
    server = uvicorn.Server(uvicorn.Config(create_app(state), host="127.0.0.1", port=port, log_level="warning"))

    def announce():  # print READY only once the socket is accepting connections
        import time
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.02)
        print("OBAI_READY " + json.dumps(ready), flush=True)
    threading.Thread(target=announce, daemon=True).start()
    server.run()
