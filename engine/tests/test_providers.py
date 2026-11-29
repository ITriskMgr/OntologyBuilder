"""Provider layer against local stub servers (labelled SIMULATED in each test name's docstring):
rights at dispatch, canary, paid-run authorization, budget, cancel/resume, retries, endpoint
policy, default provider, and local-only isolation with the network stubbed."""
import http.server
import json
import re
import socket
import threading
import time

import pytest
import yaml
from conftest import build_demo

from obai import providers as P
from obai.service import ApplicationService
from obai.testing import accept_safeguards, fixture_owner
from obai.util import ObaiError

CANARY = "CANARY-OBAI-7F3Q-RESTRICTED"


def _candidates(text: str) -> dict:
    t = text.lower()
    out = {"candidates": [], "unresolved": []}
    if "declares" in t or "déclare" in t:
        out["candidates"] += [
            {"name": "AgentRevision", "kind": "class", "labels": {"en": "agent revision", "fr": "révision d'agent"},
             "definitions": {"en": "A revision of an agent.", "fr": "Une révision d'agent."}, "relation": "supports",
             "confidence": "high", "rationale": "named in the passage"},
            {"name": "declaresDependency", "kind": "object_property", "labels": {"en": "declares dependency",
                                                                                 "fr": "déclare une dépendance"},
             "definitions": {"en": "Declared requirement.", "fr": "Exigence déclarée."}, "relation": "supports",
             "confidence": "high", "rationale": "explicit", "domain": "AgentRevision", "range": "NotAReturnedName"}]
    return out


class Stub(http.server.BaseHTTPRequestHandler):
    bodies: list = []
    bad_json_first: set = set()
    mode: str = ""  # "" | "reasoning_only" | "status:NNN" | "trickle" | "trickle_once" | "slow" | "error_body" | "error_body_once"
    cut: list = []  # per POST, oldest first: True = half an answer with the provider's output-limit reason

    def _send(self, obj, status=200):
        b = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.endswith("/models"):
            self._send({"data": [{"id": "stub-model"}], "models": [{"name": "models/stub-model"}]})
        else:
            self._send({}, 404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        Stub.bodies.append(raw)
        body = json.loads(raw)
        text = raw
        m = re.search(r"<<<\\n(.*?)\\n>>>", raw, re.S)
        passage = m.group(1) if m else text
        key = re.sub(r"\W", "", passage)[:40]
        if key in Stub.bad_json_first:
            Stub.bad_json_first.discard(key)
            reply = "not json at all"
        else:
            reply = json.dumps(_candidates(passage))
        cut = Stub.cut.pop(0) if Stub.cut else False
        if cut:
            reply = '{"candidates": [{"name": "Half"}'
        if Stub.mode.startswith("status:"):
            return self._send({"error": {"type": "invalid_request_error", "message": "stub refusal"}},
                              int(Stub.mode.split(":")[1]))
        if self.path.endswith("/chat/completions") and Stub.mode in ("trickle", "trickle_once", "slow"):
            # oMLX on a non-streaming call: status 200 at once, then spaces until the answer is ready. "trickle"
            # never answers (its model was unloaded); bounded here so that a missing limit fails instead of hanging.
            spaces = 3 if Stub.mode == "slow" else 40
            if Stub.mode == "trickle_once":
                Stub.mode = ""
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                for _ in range(spaces):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.1)
                self.wfile.write(json.dumps({"model": body["model"], "choices": [{"message": {"content": reply}}],
                                             "usage": {"prompt_tokens": 500, "completion_tokens": 200}}).encode())
            except OSError:  # the client gave up and closed the connection
                pass
            return
        if self.path.endswith("/chat/completions") and Stub.mode in ("error_body", "error_body_once"):
            if Stub.mode == "error_body_once":
                Stub.mode = ""
            return self._send({"error": {"type": "aborted", "message": "Request was aborted"}})  # HTTP 200
        if self.path.endswith("/chat/completions") and Stub.mode == "reasoning_only":
            return self._send({"model": body["model"], "choices": [{"message": {
                "content": "", "reasoning_content": "Let me think about this passage at length..."}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 2000}})
        if self.path.endswith("/chat/completions"):
            self._send({"model": body["model"], "choices": [{"message": {"content": reply},
                                                             "finish_reason": "length" if cut else "stop"}],
                        "usage": {"prompt_tokens": 500, "completion_tokens": 200}})
        elif self.path.endswith("/messages"):
            self._send({"id": "msg_stub", "type": "message", "role": "assistant", "model": body["model"],
                        "content": [{"type": "text", "text": reply}], "stop_reason": "end_turn",
                        "stop_sequence": None, "usage": {"input_tokens": 500, "output_tokens": 200}})
        elif ":generateContent" in self.path:
            self._send({"candidates": [{"content": {"parts": [{"text": reply}]},
                                        "finishReason": "MAX_TOKENS" if cut else "STOP"}],
                        "modelVersion": "stub-model",
                        "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 200}})
        else:
            self._send({}, 404)

    def log_message(self, *a):
        pass


@pytest.fixture
def stub(tmp_path, monkeypatch):
    Stub.bodies = []
    Stub.bad_json_first = set()
    Stub.mode = ""
    Stub.cut = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "allow_custom_endpoints": True,
        "providers": {"claude": {"base_url": base, "model": "claude-haiku-5-5"},
                      "openai": {"base_url": base + "/v1", "model": "stub-model"},
                      "google": {"base_url": base + "/v1beta", "model": "stub-model"},
                      "omlx": {"base_url": base + "/v1", "model": "stub-model"}}}))
    monkeypatch.setenv("OBAI_SETTINGS_FILE", str(settings))
    yield base
    srv.shutdown()


SECRETS = P.MemorySecrets({"anthropic": "sk-test", "openai": "sk-test", "google": "g-test", "omlx": "o-test"})


def demo(tmp_path, approve=False):
    return build_demo(tmp_path / "p", approve=approve)


def authorize(svc, prov, budget):
    accept_safeguards(svc, fixture_owner(svc))  # source rights, needed before a cloud run
    plan = svc.plan_run(prov, budget_usd=budget)
    return svc.authorize_run(plan, fixture_owner(svc), request_id=f"auth-{prov.id}")["event"], plan


def test_local_run_reads_restricted_sources_and_merges(tmp_path, stub):
    """SIMULATED local model (stub on loopback)."""
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)
    plan = svc.plan_run(prov)
    assert plan["passages"]["withheld"] == 0 and plan["estimate"]["amount_usd"] == 0.0
    res = svc.run_extraction(prov, request_id="local")
    assert res["status"] == "merged" and res["cost"]["actual_usd"] == 0.0
    assert any(f["unknown"] == "NotAReturnedName" for f in res["findings"])  # dropped, reported, not fatal
    rec = yaml.safe_load(svc.store.path(f"runs/{res['run']}.yaml").read_text())
    assert rec["origin"] == "live local model" and rec["provider"]["local"] is True
    assert P.load_settings()["last_used"] == "omlx" and P.default_provider() == "omlx"


def test_cloud_run_withholds_restricted_text_and_needs_authorization(tmp_path, stub):
    """SIMULATED cloud model (Anthropic Messages protocol on a stub, via the official SDK)."""
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    with pytest.raises(ObaiError) as e:  # first, the source rights need the owner's signature
        svc.run_extraction(prov, budget_usd=1.0, request_id="norights")
    assert e.value.code == "policy_denied" and "source rights have never been signed" in e.value.message
    accept_safeguards(svc, fixture_owner(svc))
    with pytest.raises(ObaiError) as e:
        svc.plan_run(prov)
    assert "budget" in e.value.message
    with pytest.raises(ObaiError) as e:
        svc.run_extraction(prov, budget_usd=1.0, request_id="noauth")
    assert e.value.code == "policy_denied" and "authorization" in e.value.message
    assert Stub.bodies == []  # nothing was sent
    ev, plan = authorize(svc, prov, 1.0)
    assert {w["source"] for w in plan["withheld"]} == {"SRC-002"}
    res = svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="cloud")
    assert res["status"] == "merged" and res["passages"]["withheld"] == 2
    assert 0 < res["cost"]["actual_usd"] < 0.01 and "Anthropic API pricing" in res["cost"]["price"]["source"]
    sent = "\n".join(Stub.bodies)
    assert CANARY not in sent and "for background only" not in sent
    cache = svc.store.path(f"private/run-cache/{res['run']}")
    assert CANARY not in (cache / "outbound.jsonl").read_text()
    assert CANARY not in svc.store.path(f"runs/{res['run']}.yaml").read_text()
    # an authorization is bound to the exact plan and cap
    with pytest.raises(ObaiError):
        svc.start_run(prov, budget_usd=2.0, authorization=ev, request_id="other-cap")


def test_confidential_never_goes_to_cloud_even_if_rights_say_any(tmp_path, stub):
    svc = demo(tmp_path)
    reg = svc.store.path("sources/registry.tsv")
    reg.write_text(reg.read_text().replace("\tlocal\t", "\tany\t"))  # widen transmit; stays confidential
    plan = svc.plan_run(P.Provider("claude", secrets=SECRETS), budget_usd=1.0)
    assert all("confidential" in w["reason"] for w in plan["withheld"]) and plan["passages"]["withheld"] == 2


def test_local_only_project_refuses_cloud(tmp_path, stub):
    svc = demo(tmp_path)
    cfg = yaml.safe_load(svc.store.path("project.yaml").read_text())
    cfg["local_only"] = True
    svc.store.path("project.yaml").write_text(yaml.safe_dump(cfg))
    svc = ApplicationService(svc.store.root)
    with pytest.raises(ObaiError) as e:
        svc.plan_run(P.Provider("google", secrets=SECRETS), budget_usd=1.0)
    assert e.value.code == "policy_denied"


def test_budget_is_reserved_before_dispatch(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    ev, _ = authorize(svc, prov, 0.001)  # below one call's reservation (input estimate + 4096 output tokens)
    res = svc.start_run(prov, budget_usd=0.001, authorization=ev, request_id="tiny")
    assert res["status"] == "budget_stopped" and "budget" in res["stop_detail"]
    assert res["cost"]["actual_usd"] <= 0.001
    assert len(Stub.bodies) == res["passages"]["done"] < res["passages"]["planned"]


def test_cancel_and_resume_without_duplicate_calls(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)
    calls = []

    def stop_after_two(done, total):
        calls.append(done)
        if done == 2:
            svc.cancel_run("RUN-0002")
    res = svc.start_run(prov, request_id="r1", progress=stop_after_two)
    assert res["run"] == "RUN-0002" and res["status"] == "cancelled" and res["passages"]["done"] == 2
    before = len(Stub.bodies)
    res2 = svc.start_run(prov, run_id="RUN-0002", request_id="r2")
    assert res2["status"] == "merged"
    assert len(Stub.bodies) - before == res["passages"]["planned"] - 2  # only the missing passages


def test_schema_retry_then_failure_is_recorded(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("omlx", secrets=SECRETS)
    for p in svc._passages():
        if "declares skill S release 2" in p["block"]["text"]:
            Stub.bad_json_first.add(re.sub(r"\W", "", p["block"]["text"])[:40])
    res = svc.start_run(prov, request_id="retry")
    assert res["status"] == "merged" and res["failures"] == [] and res["usage"]["calls"] == res["passages"]["planned"] + 1


PASSAGE = {"text": "The manifest declares skill S.", "language": "en", "anchor": {"source": "SRC-001", "locator": {}}}


@pytest.mark.parametrize("pid", ["omlx", "openai", "google"])
def test_a_cut_off_answer_is_named_and_the_retry_text_is_unchanged(tmp_path, stub, pid):
    """BACKLOG 56 (SIMULATED servers): the recorded reason is the output limit. What the model is sent on the retry
    must stay as it was, or later benchmark runs would differ from earlier ones."""
    prov = P.Provider(pid, secrets=SECRETS)
    Stub.cut = [True, True]
    with pytest.raises(ObaiError) as e:
        prov.complete_with_usage("v", "prompt", PASSAGE)
    assert e.value.code == "schema_validation" and "cut off at the output token limit" in e.value.message
    assert "invalid JSON" not in e.value.message
    assert e.value.details["calls"] == 2 and e.value.details["output_tokens"] == 400 and "cut_off" not in e.value.details
    assert len(Stub.bodies) == 2
    assert "Your previous answer was rejected: the model returned invalid JSON: Expecting ',' delimiter" in Stub.bodies[1]


def test_only_a_cut_off_last_answer_is_reported_as_cut_off(tmp_path, stub):
    prov = P.Provider("omlx", secrets=SECRETS)
    Stub.cut = [True]  # cut off, then a good answer: no failure
    resp, usage = prov.complete_with_usage("v", "prompt", PASSAGE)
    assert resp["candidates"] and usage["calls"] == 2
    Stub.cut = [True, False]  # cut off, then a complete answer that is not JSON: that is the reason
    bad = prov._call_openai
    prov._call_openai = lambda s, u: bad(s, u) if Stub.cut[0] else ("not json", {"cut_off": False}, "stub-model")
    with pytest.raises(ObaiError) as e:
        prov.complete_with_usage("v", "prompt", PASSAGE)
    assert "failed the schema twice: the model returned no JSON object" in e.value.message


def test_a_run_records_the_output_limit_as_the_reason(tmp_path, stub):
    svc = demo(tmp_path)
    Stub.cut = [True, True]  # both attempts on the first passage
    res = svc.start_run(P.Provider("omlx", secrets=SECRETS), merge=False, request_id="cut")
    assert res["status"] == "completed" and res["passages"]["failed"] == 1
    assert "cut off at the output token limit" in res["failures"][0]["message"]


@pytest.mark.parametrize("pid", ["openai", "google"])
def test_openai_and_gemini_adapters(tmp_path, stub, pid):
    """SIMULATED OpenAI and Gemini (stub servers). Live runs need a separate owner decision."""
    svc = demo(tmp_path)
    prov = P.Provider(pid, secrets=SECRETS)
    accept_safeguards(svc, fixture_owner(svc))
    plan_price = {"input": 1.0, "output": 2.0}
    plan = svc.plan_run(prov, budget_usd=0.5, price_override=plan_price)
    ev = svc.authorize_run(plan, fixture_owner(svc), request_id="a")["event"]
    res = svc.start_run(prov, budget_usd=0.5, price_override=plan_price, authorization=ev, request_id="run")
    assert res["status"] == "merged" and res["cost"]["price"]["source"] == "owner-supplied for this run"


def test_unknown_cloud_price_refuses(tmp_path, stub):
    svc = demo(tmp_path)
    with pytest.raises(ObaiError) as e:
        svc.plan_run(P.Provider("openai", secrets=SECRETS), budget_usd=1.0)
    assert e.value.code == "missing_dependency" and "price" in e.value.message


def test_endpoint_policy(tmp_path, stub, monkeypatch):
    s = json.loads(open(P.settings_path()).read())
    s["providers"]["ollama"] = {"base_url": "http://example.org:11434/v1", "model": "m"}
    s["allow_custom_endpoints"] = False
    open(P.settings_path(), "w").write(json.dumps(s))
    with pytest.raises(ObaiError) as e:
        P.Provider("ollama")
    assert "loopback" in e.value.message
    with pytest.raises(ObaiError) as e:
        P.Provider("claude", secrets=SECRETS)  # stub endpoint, custom endpoints not allowed
    assert "non-official" in e.value.message


def test_default_provider_last_used_or_pinned(tmp_path, stub):
    assert P.default_provider() is None
    P.record_used("ollama")
    assert P.default_provider() == "ollama"
    P.set_default("pinned", "claude")
    P.record_used("omlx")
    assert P.default_provider() == "claude"
    P.set_default("last_used")
    assert P.default_provider() == "omlx"


def test_local_only_isolation_with_the_network_stubbed(tmp_path, stub, monkeypatch):
    """Any connection to a non-loopback address raises; a local run still completes."""
    real = socket.socket.connect

    def guard(self, addr):
        host = addr[0] if isinstance(addr, tuple) else addr
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"non-local connection attempted: {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)
    svc = demo(tmp_path)
    cfg = yaml.safe_load(svc.store.path("project.yaml").read_text())
    cfg["local_only"] = True
    svc.store.path("project.yaml").write_text(yaml.safe_dump(cfg))
    svc = ApplicationService(svc.store.root)
    svc.reconcile(request_id="local-only")  # the owner edited project.yaml by hand
    res = svc.run_extraction(P.Provider("omlx", secrets=SECRETS), request_id="iso")
    assert res["status"] == "merged"
    with pytest.raises(ObaiError):
        svc.plan_run(P.Provider("claude", secrets=SECRETS), budget_usd=1.0)
