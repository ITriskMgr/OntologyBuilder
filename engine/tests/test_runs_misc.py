"""Matching hints, prompt registry, comparison, and the paid-run guard over HTTP (real; stubbed models)."""
import json

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient
from test_providers import SECRETS, Stub, stub  # noqa: F401  (fixture reuse)

from obai import matching
from obai import providers as P
from obai.api import EngineState, create_app


def test_lexical_and_semantic_matching():
    assert matching.lexical("declaresDependency", "declares dependency") > 0.8
    assert matching.lexical("SkillRelease", "AgentRevision") < 0.2
    assert matching.semantic_available(), "run scripts/setup.sh: the pinned MiniLM model is missing"


def test_new_proposal_gets_similarity_hints_not_a_merge(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    r = svc.propose_term({"kind": "class", "name": "AgentRevisionRecord", "labels": {"en": "agent revision record"},
                          "definitions": {"en": "x"}}, request_id="p")
    assert r["proposal"] == "P-0005"  # a separate proposal: homonyms are never merged silently
    from obai.runs_merge import merge_candidates  # noqa: F401
    props = {p["id"]: p for p in svc._load_proposals()}
    hints = matching.similar_terms(svc, props["P-0005"], props)
    assert hints and hints[0]["ref"] == "P-0001" and hints[0]["semantic"] is not None


def test_prompt_registry_project_override(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    assert any(p["version"] == "term-extraction@1" and p["origin"] == "built-in" for p in svc.prompts())
    r = svc.add_prompt("term-extraction", "Adapted prompt text.", request_id="pr")
    assert r["version"] == "term-extraction@2"
    text, sha = svc.prompt("term-extraction@2")
    assert text == "Adapted prompt text." and sha == r["sha256"]


def test_compare_two_local_providers(tmp_path, stub):  # noqa: F811
    s = json.loads(open(P.settings_path()).read())
    s["providers"]["lmstudio"] = {"base_url": stub + "/v1", "model": "stub-model"}
    open(P.settings_path(), "w").write(json.dumps(s))
    svc = build_demo(tmp_path / "p", approve=False)
    rep = svc.compare_providers([P.Provider("omlx", secrets=SECRETS), P.Provider("lmstudio", secrets=SECRETS)],
                                request_id="cmp")
    assert rep["agreement_jaccard"] == 1.0 and rep["reviewer_precision"].startswith("pending")
    assert all(r["failure_rate"] == 0 and r["grounded_candidates"] >= 1 for r in rep["results"])
    assert svc.proposal_states()[0]["latest_revision"] == 1  # nothing merged


def test_paid_run_over_http_without_authorization_fails_and_sends_nothing(tmp_path, stub, monkeypatch):  # noqa: F811
    monkeypatch.setattr(P, "Keychain", lambda: SECRETS)
    c = TestClient(create_app(EngineState(tmp_path, None, "t" * 48)))
    c.headers["Authorization"] = "Bearer " + "t" * 48
    c.post("/api/example/open")
    plan = c.post("/api/runs/plan", json={"provider": "claude", "budget_usd": 1.0}).json()
    assert plan["passages"]["withheld"] == 2
    jid = c.post("/api/runs", json={"provider": "claude", "budget_usd": 1.0, "request_id": "x"}).json()["job"]
    import time
    for _ in range(100):
        job = c.get(f"/api/jobs/{jid}").json()
        if job["state"] != "running":
            break
        time.sleep(0.05)
    assert job["state"] == "failed" and job["error"]["error"] == "policy_denied"
    assert Stub.bodies == []
