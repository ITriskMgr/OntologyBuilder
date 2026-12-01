"""BACKLOG 100 and 101: the app can set the next release's version, and errors say what can be put right."""
import threading

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient

from obai.api import EngineState, create_app
from obai.util import ObaiError

TOKEN = "t" * 48


def _client(tmp_path):
    svc = build_demo(tmp_path / "p")
    state = EngineState(tmp_path, svc.store.root, TOKEN)
    c = TestClient(create_app(state))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return svc, state, c


def test_the_version_is_set_through_the_api(tmp_path):
    svc, _, c = _client(tmp_path)
    rev = c.get("/api/status").json()["revision"]
    r = c.post("/api/version", json={"version": "0.2.0", "request_id": "v", "expected_revision": rev})
    assert r.status_code == 200 and r.json() == {"version": "0.2.0", "previous": "0.1.0"}
    assert c.get("/api/status").json()["version"] == svc.config()["version"] == "0.2.0"
    late = c.post("/api/version", json={"version": "0.3.0", "request_id": "v2", "expected_revision": rev})
    assert late.status_code == 409 and late.json()["error"] == "stale_revision"


@pytest.mark.parametrize("bad", ["1.2", "", "v0.2.0", "0.2.0-beta", "0.2.0\n", "10000.0.0", "\u0661.2.3", "../x", None, 2, ["0.2.0"],
                                 {"version": "0.2.0"}])
def test_a_bad_version_is_refused(tmp_path, bad):
    svc, _, c = _client(tmp_path)
    r = c.post("/api/version", json={"version": bad, "request_id": "v"})
    assert r.status_code == 422 and r.json()["error"] == "schema_validation"
    assert svc.config()["version"] == "0.1.0"


def test_a_released_version_is_refused_and_the_error_says_so(tmp_path):
    svc, _, c = _client(tmp_path)
    svc.prepare_release()
    for v in ("0.1.0", "0.0.9"):
        r = c.post("/api/version", json={"version": v, "request_id": "v" + v})
        assert r.status_code == 409 and "newer than every existing release" in r.json()["message"]
    svc.propose_term({"kind": "class", "name": "Later", "labels": {"en": "later", "fr": "plus tard"},
                      "definitions": {"en": "x", "fr": "x"}}, request_id="p")
    with pytest.raises(ObaiError) as e:  # even a pending proposal changes a release
        svc.prepare_release()
    assert e.value.code == "conflict" and e.value.details == {"version": "released"}
    assert "Set the next version first" in e.value.message
    assert c.post("/api/version", json={"version": "0.1.1", "request_id": "ok"}).status_code == 200
    assert svc.prepare_release()["release"] == "0.1.1"


def test_the_version_is_not_changed_while_a_build_works(tmp_path):
    svc, state, c = _client(tmp_path)
    go = threading.Event()
    state.start(lambda: go.wait(30))
    try:
        r = c.post("/api/version", json={"version": "0.2.0", "request_id": "v"})
        assert r.status_code == 409 and "still running" in r.json()["message"]
        assert svc.config()["version"] == "0.1.0"
    finally:
        go.set()
    state.threads[0].join(10)
    assert c.post("/api/version", json={"version": "0.2.0", "request_id": "v"}).status_code == 200


def test_each_refused_release_gives_its_cause(tmp_path):
    """The app chooses its button from these details: both refusals have the code policy_denied."""
    svc = build_demo(tmp_path / "p")
    (tmp_path / "new.md").write_text("# New\n\nA new passage.\n")
    svc.register_source(str(tmp_path / "new.md"), title="New", rights="reusable", confidential=False, authority="primary",
                        request_id="new-source")
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "policy_denied" and set(e.value.details) == {"safeguards"}
    svc.store.path("publication/metadata.yaml").unlink()
    svc.reconcile(request_id="rm")
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "policy_denied" and e.value.details == {"metadata": "missing"}
