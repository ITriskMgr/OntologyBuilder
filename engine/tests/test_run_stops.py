"""0.1.34: a run stops on the first configuration error and after a few unanswered calls in a row, the key is
checked before anything is signed or sent, and a resume names a real run and retries its failures cleanly.
Found on the owner's first CRGO benchmark run (a key stored with a trailing space looped through every passage)."""
import json

import httpx
import pytest

from obai import providers as P
from obai.runs import MAX_TRANSIENT_IN_A_ROW
from obai.util import ObaiError
from test_providers import SECRETS, Stub, authorize, demo, stub  # noqa: F401


def _state(svc, rid):
    return json.loads(svc.store.path(f"private/run-cache/{rid}/state.json").read_text())


def _runs(svc):
    d = svc.store.path("private/run-cache")
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def test_a_pasted_space_around_the_key_is_trimmed(tmp_path, stub, monkeypatch):
    class R:
        returncode, stdout = 0, "  sk-ant-test-key \n"
    monkeypatch.setattr(P.subprocess, "run", lambda *a, **k: R())
    assert P.Keychain().get("anthropic") == "sk-ant-test-key"
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=P.MemorySecrets({"anthropic": "sk-test \n"}))
    ev, _ = authorize(svc, prov, 1.0)
    res = svc.start_run(prov, budget_usd=1.0, authorization=ev, merge=False, request_id="r")
    assert res["status"] == "completed" and res["passages"]["failed"] == 0
    assert all("sk-test \n" not in b for b in Stub.bodies)


@pytest.mark.parametrize("value", [None, "", "sk-a b", "sk-\tab", "sk-abé"])
def test_a_missing_or_malformed_key_stops_before_a_run_exists(tmp_path, stub, value):
    svc = demo(tmp_path)
    before, sent = _runs(svc), len(Stub.bodies)
    prov = P.Provider("omlx", secrets=P.MemorySecrets({} if value is None else {"omlx": value}))
    with pytest.raises(ObaiError) as e:
        prov.check_key()
    assert e.value.details.get("fatal") is True and "obai secrets set omlx" in e.value.message
    with pytest.raises(ObaiError):
        svc.start_run(prov, merge=False, request_id="r")
    assert _runs(svc) == before and len(Stub.bodies) == sent  # no new run directory, nothing sent


def test_connection_errors_are_classified():
    bad = P._connection_error("the Anthropic API", httpx.LocalProtocolError("Illegal header value b'Bearer x '"))
    assert bad.details == {"fatal": True} and "could not be built" in bad.message
    off = P._connection_error("the Anthropic API", httpx.ConnectError("nodename nor servname"))
    assert off.details == {"transient": True} and "ConnectError" in off.message and "awake" in off.message


def test_a_header_error_aborts_on_the_first_passage(tmp_path, stub, monkeypatch):
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)

    def refuse(*a, **k):
        raise httpx.LocalProtocolError("Illegal header value")
    monkeypatch.setattr(httpx, "post", refuse)
    res = svc.start_run(prov, merge=False, request_id="r")
    assert res["status"] == "aborted" and res["passages"]["failed"] == 1
    assert "could not be built" in _state(svc, res["run"])["stop_detail"]


def test_unanswered_calls_in_a_row_interrupt_and_a_resume_retries_them(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)
    planned = svc.plan_run(prov)["passages"]["planned"]
    assert planned > MAX_TRANSIENT_IN_A_ROW
    Stub.mode = "status:503"
    first = svc.start_run(prov, merge=False, request_id="r1")
    assert first["status"] == "interrupted" and first["passages"]["failed"] == MAX_TRANSIENT_IN_A_ROW
    rid = first["run"]
    assert "resume " + rid in _state(svc, rid)["stop_detail"]
    Stub.mode = ""
    second = svc.start_run(prov, merge=False, run_id=rid, resume=True, request_id="r2")
    assert second["status"] == "completed" and second["passages"]["done"] == planned
    assert second["passages"]["failed"] == 0 and second["failures"] == []  # the old failure log does not carry over
    state = _state(svc, rid)
    assert state["failures_before_resume"] == MAX_TRANSIENT_IN_A_ROW and "stop_detail" not in state
    assert not list(svc.store.path(f"private/run-cache/{rid}").glob("*.failed"))


def test_a_model_refusal_is_not_counted_as_unanswered(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)
    Stub.mode = "status:429"  # rate limited: transient
    assert svc.start_run(prov, merge=False, request_id="r1")["status"] == "interrupted"
    Stub.mode = "status:422"  # a 4xx other than 429 is a configuration error: fatal, not transient
    assert svc.start_run(prov, merge=False, request_id="r2")["status"] == "aborted"


def test_resume_needs_a_run_of_this_project(tmp_path, stub, monkeypatch, capsys):
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)
    before = _runs(svc)
    for rid in ("RUN-ID", "RUN-0042", None):
        with pytest.raises(ObaiError) as e:
            svc.start_run(prov, merge=False, run_id=rid, resume=True, request_id="r")
        assert e.value.code == "not_found"
    assert _runs(svc) == before
    from obai import cli
    monkeypatch.setattr(P, "Keychain", lambda *a, **k: SECRETS)
    rc = cli.main(["--project", str(svc.store.root), "--json", "extract", "--provider", "omlx", "--resume", "RUN-ID",
                   "--budget-usd", "8", "--no-merge"])
    out = capsys.readouterr()
    assert rc != 0 and "no run RUN-ID" in out.out + out.err  # refused before any digest prompt
