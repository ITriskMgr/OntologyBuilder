"""obai-mcp: an agent can read, propose, validate and preview, and cannot approve (real tests)."""
import json
import subprocess
from pathlib import Path

from conftest import build_demo

from obai.mcp_server import McpServer

FORBIDDEN = ("approve", "accept", "enroll", "decide", "release_prepare", "prepare_release", "publish", "push", "tag", "owner_key_sign")


def rpc(srv, method, params=None, mid=1):
    return srv.handle({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def call(srv, name, args=None):
    r = rpc(srv, "tools/call", {"name": name, "arguments": args or {}})["result"]
    return r["isError"], json.loads(r["content"][0]["text"])


def test_tool_list_has_no_owner_decisions(tmp_path):
    srv = McpServer(str(build_demo(tmp_path / "p", approve=False, fixture=False).store.root))
    init = rpc(srv, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})["result"]
    assert init["serverInfo"]["name"] == "obai-mcp"
    names = [t["name"] for t in rpc(srv, "tools/list")["result"]["tools"]]
    assert "coverage_report" in names and "propose_revision" in names
    assert not [n for n in names if any(f in n for f in FORBIDDEN)]
    src = (Path(__file__).parents[1] / "obai" / "mcp_server.py").read_text()
    for call_name in ("approve_design(", "approve_group(", "enroll_owner_key(", "prepare_release(", "ownerkey",
                      "accept_orsd(", "accept_cq(", "_record(", "fixture_owner"):
        assert call_name not in src  # no code path from MCP to an owner decision


def test_agent_gets_coverage_and_submits_a_proposal_but_cannot_approve(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    srv = McpServer(str(svc.store.root))
    err, cov = call(srv, "coverage_report")
    assert not err and cov["cq_coverage"][0]["source_coverage"] == "complete"
    rev = svc.store.revision()
    err, res = call(srv, "propose_revision", {"proposal": "P-0003", "labels": {"fr": "déclare comme dépendance"},
                                              "expected_revision": rev})
    assert not err and res["status"] == "proposed"
    for name in ("approve_group", "approve_design", "enroll_owner_key", "prepare_release", "accept_orsd", "accept_cq"):
        err, out = call(srv, name, {"group": "terms/core"})
        assert err and out["error"] == "policy_denied"
    assert all(e["type"] != "proposal.approve" for e in svc.events())
    assert {s["status"] for s in svc.proposal_states()} == {"proposed"}


def test_validate_and_preview_write_no_release(tmp_path):
    svc = build_demo(tmp_path / "p")  # fixture-approved, so the build has content
    srv = McpServer(str(svc.store.root))
    err, chk = call(srv, "run_checks")
    assert not err and chk["ok"] is True
    err, pv = call(srv, "preview_release")
    assert not err and pv["approved_terms"] == 4 and pv["checks_ok"] is True
    assert not svc.store.path("releases").exists()


def test_stdio_round_trip(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    obai = Path(__file__).parents[2] / ".venv/bin/obai"
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_sources", "arguments": {}}}]
    r = subprocess.run([str(obai), "--project", str(svc.store.root), "mcp"], capture_output=True, text=True,
                       input="\n".join(json.dumps(m) for m in msgs) + "\n", timeout=60)
    replies = [json.loads(line) for line in r.stdout.splitlines()]
    assert [x["id"] for x in replies] == [1, 2]
    sources = json.loads(replies[1]["result"]["content"][0]["text"])
    assert [s["source_id"] for s in sources] == ["SRC-001", "SRC-002"]
    assert "origin" not in sources[0] and "CANARY" not in r.stdout


def test_agent_can_propose_a_term_but_it_stays_proposed(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    srv = McpServer(str(svc.store.root))
    payload = {"kind": "class", "name": "SkillCatalogue", "labels": {"en": "skill catalogue", "fr": "catalogue"},
               "definitions": {"en": "A collection of skills.", "fr": "Une collection de compétences."},
               "parent": "https://example.org/obuv/Artifact"}
    err, res = call(srv, "propose_term", {"payload": payload, "evidence": [{"source": "SRC-001", "block": 2}]})
    assert not err and res["status"] == "proposed"
    st = {s["name"]: s for s in svc.proposal_states()}
    assert st["SkillCatalogue"]["status"] == "proposed" and st["SkillCatalogue"]["term_id"] is None
    err, inv = call(srv, "inspect_import", {"import_id": "obuv"})
    assert not err and inv["counts"]["classes"] == 2
