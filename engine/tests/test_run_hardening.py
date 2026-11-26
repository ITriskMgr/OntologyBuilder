"""Increment C hardening (0.1.20): single-use authorizations, model free text kept out of tracked files,
reasoning-only answers, and aborting on configuration errors. Model calls are SIMULATED (stub server)."""
import json

import pytest

import test_providers as T
from obai import providers as P
from obai.util import ObaiError
from test_providers import CANARY, SECRETS, Stub, authorize, demo, stub  # noqa: F401


def test_an_authorization_covers_one_run_only(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    ev, _ = authorize(svc, prov, 1.0)
    first = svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="one")
    sent = len(Stub.bodies)
    with pytest.raises(ObaiError) as e:
        svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="two")
    assert e.value.code == "policy_denied" and first["run"] in e.value.message
    assert len(Stub.bodies) == sent  # nothing sent on the replay


def test_resume_keeps_its_own_authorization(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    ev, _ = authorize(svc, prov, 1.0)

    def stop_after_two(done, total):
        if done == 2:
            svc.cancel_run("RUN-0002")
    res = svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="c1", progress=stop_after_two)
    assert res["status"] == "cancelled"
    done = svc.start_run(prov, budget_usd=1.0, authorization=ev, run_id="RUN-0002", request_id="c2")
    assert done["status"] == "merged"


def _echo(monkeypatch):
    orig = T._candidates

    def echo(text):
        out = orig(text)
        out["unresolved"] = [{"text": text, "reason": "echo " + text}]
        for c in out["candidates"]:
            c["rationale"] = text
            c["definitions"] = {"en": text, "fr": "Une définition reformulée."}
        return out
    monkeypatch.setattr(T, "_candidates", echo)


def test_model_echo_of_restricted_text_stays_private(tmp_path, stub, monkeypatch):
    _echo(monkeypatch)
    svc = demo(tmp_path)
    res = svc.run_extraction(P.Provider("omlx", secrets=SECRETS), request_id="echo")
    root = svc.store.root
    hits = sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and CANARY in p.read_text(errors="ignore"))
    assert hits and all(h.startswith("private/") for h in hits), hits
    assert res
    assert "[withheld: from non-quotable" in "".join(p.read_text() for p in (root / "runs").glob("*.yaml"))


def test_reasoning_only_answer_gives_a_clear_failure(tmp_path, stub):
    Stub.mode = "reasoning_only"
    svc = demo(tmp_path)
    res = svc.start_run(P.Provider("omlx", secrets=SECRETS), request_id="think", merge=False)
    state = json.loads((svc.store.path(svc._run_dir(res["run"])) / "state.json").read_text())
    assert state["failures"] and "thinking off" in state["failures"][0]["message"]
    run_yaml = list((svc.store.root / "runs").glob("*.yaml"))
    assert all("thinking off" not in p.read_text() for p in run_yaml)


@pytest.mark.parametrize("pid", ["omlx", "claude", "google"])
def test_a_configuration_error_aborts_after_the_first_call(tmp_path, stub, pid):
    Stub.mode = "status:400"
    svc = demo(tmp_path)
    prov = P.Provider(pid, secrets=SECRETS)
    kw = {}
    if pid == "claude":
        ev, _ = authorize(svc, prov, 1.0)
        kw = {"budget_usd": 1.0, "authorization": ev}
    elif pid == "google":
        kw = {"budget_usd": 1.0, "price_override": {"input": 0.1, "output": 0.5}}
        try:
            plan = svc.plan_run(prov, **kw)
        except ObaiError:
            pytest.skip("no price route for google in this build")
        from obai.testing import fixture_owner
        kw["authorization"] = svc.authorize_run(plan, fixture_owner(svc), request_id="auth-g")["event"]
    try:
        res = svc.start_run(prov, request_id="cfg", merge=False, **kw)
    except ObaiError as e:
        assert e.code in ("unavailable_provider", "policy_denied")
        res = None
    assert len(Stub.bodies) == 1, f"{len(Stub.bodies)} requests sent"
    if res:
        assert res["status"] == "aborted"


def test_probe_works_without_a_model(tmp_path, stub, monkeypatch):
    s = json.loads(open(__import__("os").environ["OBAI_SETTINGS_FILE"]).read())
    s["providers"]["omlx"].pop("model")
    open(__import__("os").environ["OBAI_SETTINGS_FILE"], "w").write(json.dumps(s))
    out = P.Provider("omlx", secrets=SECRETS, require_model=False).probe()
    assert "stub-model" in json.dumps(out)
