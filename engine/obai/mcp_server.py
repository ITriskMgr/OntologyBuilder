"""obai-mcp: Model Context Protocol server (stdio, JSON-RPC 2.0) over the ApplicationService.

Scope (spec §8, §12): read, propose, validate and preview only. There is deliberately
no tool for approving a design or terms, enrolling an owner key, preparing or publishing
a release, or any Git operation; those are owner decisions made with the owner's key.
Agents can read status and coverage, inspect proposals and terms, propose label or
definition revisions, run the checks, and preview what a release would contain.

    obai --project DIR mcp
"""
from __future__ import annotations

import json
import sys
import uuid
from typing import Any, Callable

from . import __version__
from .util import ObaiError

PROTOCOL_VERSION = "2025-06-18"
LANG = {"type": "object", "additionalProperties": {"type": "string"},
        "description": "language tag → text, e.g. {\"fr\": \"...\"}"}


def _tools(svc) -> dict[str, tuple[str, dict, Callable[[dict], Any], str]]:
    """name → (description, input schema, handler, capability class)."""
    def status(_a):
        return svc.status()

    def coverage(_a):
        st = svc.status()
        return {"cq_coverage": st["cq_coverage"], "orsd_findings": st["orsd_findings"], "steps": st["steps"]}

    def sources(_a):
        return [{k: r[k] for k in ("source_id", "revision", "title", "rights", "confidential", "authority", "status")}
                for r in svc.sources()]

    def proposals(a):
        rows = svc.proposal_states()
        return [r for r in rows if not a.get("status") or r["status"] == a["status"]]

    def proposal(a):
        p = svc.store.read_yaml(f"src/proposals/{a['proposal']}.yaml")
        if p is None:
            raise ObaiError("not_found", f"no proposal {a['proposal']}")
        return p  # anchors and hashes only: passage text lives in private storage

    def search_terms(a):
        q = a["query"].lower()
        return [r for r in svc.proposal_states()
                if r["status"] == "approved" and (q in r["name"].lower() or
                                                  any(q in t.lower() for t in r["labels"].values()))]

    def propose_revision(a):
        changes = {k: a[k] for k in ("labels", "definitions") if a.get(k)}
        return svc.revise_proposal(a["proposal"], changes, by="mcp-agent",
                                   request_id=a.get("request_id") or f"mcp-{uuid.uuid4().hex[:12]}",
                                   expected_revision=a.get("expected_revision"))

    def propose_term(a):
        return svc.propose_term(a["payload"], evidence=a.get("evidence"), group=a.get("group", "terms/core"),
                                by="mcp-agent", request_id=a.get("request_id") or f"mcp-{uuid.uuid4().hex[:12]}",
                                expected_revision=a.get("expected_revision"))

    def inspect_import(a):
        return svc.inspect_import(a["import_id"])

    def run_checks(_a):
        build = svc.build()
        rep = svc.check()
        return {"build": build, "ok": rep["ok"],
                "scenarios": {c["cq"]: [{k: s[k] for k in ("scenario", "status", "expected_status", "rows")}
                                        for s in c["scenarios"]] for c in rep["cqs"]}}

    def preview_release(_a):
        build = svc.build()
        rep = svc.check()
        key = svc.owner_key()
        return {"would_release": svc.config()["version"], "graph_digest": build["graph_digest"],
                "approved_terms": build["approved_terms"], "pending_excluded": build["pending_excluded"],
                "checks_ok": rep["ok"], "owner_key_fingerprint": key["fingerprint"] if key else None,
                "event_problems": svc.event_problems(),
                "note": "Preview only. Preparing a release and every approval stay with the owner."}

    def inbox(a):
        return svc.inbox(status=a.get("status"), group=a.get("group"), q=a.get("query"),
                         offset=a.get("offset", 0), limit=a.get("limit", 50))

    def graph(a):
        return svc.graph(scope=a.get("scope", "approved"))

    def pending_changes(_a):
        return svc.pending_diff()

    def review_notes(a):
        return {"notes": svc.notes(a["proposal"])}

    obj = lambda props, req=(): {"type": "object", "properties": props, "required": list(req),  # noqa: E731
                                 "additionalProperties": False}
    return {
        "project_status": ("Project status: steps, counts, owner-key fingerprint, event problems.", obj({}), status, "read"),
        "coverage_report": ("Competency-question source coverage and ORSD completeness findings.", obj({}), coverage, "read"),
        "list_sources": ("Registered sources (IDs, rights, confidentiality; no passage text).", obj({}), sources, "read"),
        "list_proposals": ("Proposals with status (proposed, approved, changed-after-approval).",
                           obj({"status": {"type": "string"}}), proposals, "read"),
        "get_proposal": ("One proposal with its revisions, hashes and evidence anchors.",
                         obj({"proposal": {"type": "string"}}, ["proposal"]), proposal, "read"),
        "search_terms": ("Approved terms whose name or label contains the query.",
                         obj({"query": {"type": "string"}}, ["query"]), search_terms, "read"),
        "propose_revision": ("Propose a new revision of a proposal's labels or definitions. It stays proposed "
                             "until the owner approves it with their key.",
                             obj({"proposal": {"type": "string"}, "labels": LANG, "definitions": LANG,
                                  "request_id": {"type": "string"}, "expected_revision": {"type": "integer"}},
                                 ["proposal"]), propose_revision, "propose"),
        "propose_term": ("Propose a new class or object property (payload: kind, name, labels, definitions, optional "
                         "parent/domain/range; evidence: source + block). It stays proposed until the owner approves.",
                         obj({"payload": {"type": "object"}, "evidence": {"type": "array"}, "group": {"type": "string"},
                              "request_id": {"type": "string"}, "expected_revision": {"type": "integer"}}, ["payload"]),
                         propose_term, "propose"),
        "inspect_import": ("Read-only inventory of a locked import or baseline (IRIs, counts, unsupported constructs, "
                           "downstream queries).", obj({"import_id": {"type": "string"}}, ["import_id"]), inspect_import,
                           "read"),
        "inbox": ("Paged proposal inbox with filters (status, group, text).",
                  obj({"status": {"type": "string"}, "group": {"type": "string"}, "query": {"type": "string"},
                       "offset": {"type": "integer"}, "limit": {"type": "integer"}}), inbox, "read"),
        "graph": ("Nodes and edges of the approved ontology (scope approved) or with pending proposals (preview).",
                  obj({"scope": {"type": "string", "enum": ["approved", "preview"]}}), graph, "read"),
        "pending_changes": ("Every pending change against what is approved, field by field.", obj({}),
                            pending_changes, "read"),
        "review_notes": ("Named reviewer notes on a proposal (comments, grades, change requests). Agents can read "
                         "them; adding notes, rejecting, deprecating and applying workbooks are not agent tools.",
                         obj({"proposal": {"type": "string"}}, ["proposal"]), review_notes, "read"),
        "run_checks": ("Rebuild the approved ontology and run every competency-question scenario.",
                       obj({}), run_checks, "validate"),
        "preview_release": ("What a release would contain now (no files are written to releases/).",
                            obj({}), preview_release, "preview"),
    }


class McpServer:
    def __init__(self, project: str):
        from .service import ApplicationService
        from .sessions import Session
        self.svc = ApplicationService(project)
        self.session = Session(self.svc.store, "agent")
        self.tools = _tools(self.svc)

    def handle(self, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:  # notification
            return None
        try:
            if method == "initialize":
                result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "obai-mcp", "version": __version__},
                          "instructions": "Read, propose, validate and preview only. Approvals, owner-key enrollment, "
                                          "releases and publication are owner decisions and are not available here. "
                                          "A result can end with a WARNING: the project is also in use elsewhere. Tell "
                                          "the user, and propose nothing until that use has finished."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [{"name": n, "description": f"[{cap}] {d}", "inputSchema": s}
                                    for n, (d, s, _h, cap) in self.tools.items()]}
            elif method == "tools/call":
                name = params.get("name")
                if name not in self.tools:
                    return {"jsonrpc": "2.0", "id": mid, "result": {
                        "isError": True, "content": [{"type": "text", "text": json.dumps(
                            {"error": "policy_denied" if any(w in str(name) for w in ("approve", "accept", "enroll",
                                                                                       "release", "publish", "push",
                                                                                       "decide"))
                             else "not_found", "message": f"no tool {name}; owner decisions are not exposed"})}]}}
                try:
                    out = self.tools[name][2](params.get("arguments") or {})
                    result = {"isError": False, "content": [{"type": "text", "text": json.dumps(
                        out, ensure_ascii=False, sort_keys=True, default=str)}]}
                except ObaiError as e:
                    result = {"isError": True, "content": [{"type": "text", "text": json.dumps(e.to_dict())}]}
                warning = self.session.warning()
                if warning:  # a second item: the first one stays the JSON result alone
                    result["content"].append({"type": "text", "text": warning})
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
        except Exception as e:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def serve(self, stdin=sys.stdin, stdout=sys.stdout) -> None:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                         "error": {"code": -32700, "message": "parse error"}}) + "\n")
                stdout.flush()
                continue
            reply = self.handle(msg)
            if reply is not None:
                stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                stdout.flush()
