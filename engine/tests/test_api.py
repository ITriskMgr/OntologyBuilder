"""HTTP API: session token, owner proof and the agent route (real tests, in-process client)."""
from fastapi.testclient import TestClient

from obai.api import EngineState, create_app

TOKEN = "t" * 48
SECRET = "s" * 48


def client(tmp_path, owner_secret=None):
    app = create_app(EngineState(tmp_path, None, TOKEN, owner_secret))
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c


def test_session_token_required(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/health", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_agent_engine_cannot_approve_and_state_is_unchanged(tmp_path):
    """An engine started without the shell pipe has no owner capability at all."""
    c = client(tmp_path)  # no owner secret: how `obai serve` looks when an agent starts it
    st = c.post("/api/example/open").json()
    rev = st["revision"]
    design = c.get("/api/design").json()[-1]
    body = {"design": design["design"], "revision": design["revision"], "digest": design["digest"],
            "request_id": "agent-try", "expected_revision": rev}
    for headers in ({}, {"X-Obai-Owner-Proof": "anything"}, {"X-Obai-Reviewer": "owner"}):
        r = c.post("/api/owner/design/approve", json=body, headers=headers)
        assert r.status_code == 403 and r.json()["error"] == "policy_denied"
    after = c.get("/api/status").json()
    assert after["revision"] == rev and after["events"] == 0


def test_wrong_owner_proof_denied_right_proof_approves(tmp_path):
    c = client(tmp_path, owner_secret=SECRET)
    st = c.post("/api/example/open").json()
    design = c.get("/api/design").json()[-1]
    body = {"design": design["design"], "revision": design["revision"], "digest": design["digest"],
            "request_id": "ui-design-1", "expected_revision": st["revision"]}
    assert c.post("/api/owner/design/approve", json=body, headers={"X-Obai-Owner-Proof": "nope"}).status_code == 403
    r = c.post("/api/owner/design/approve", json=body, headers={"X-Obai-Owner-Proof": SECRET})
    assert r.status_code == 200, r.text
    view = c.get("/api/review/terms/core").json()
    assert [i["name"] for i in view["items"]] == ["AgentRevision", "SkillRelease", "declaresDependency",
                                                  "mentionsResource"]
    rev = c.get("/api/status").json()["revision"]
    # a stale view (one member hash altered) is rejected
    stale = [dict(m) for m in view["members"]]
    stale[0]["hash"] = "0" * 64
    gbody = {"group": "terms/core", "members": stale, "design_digest": view["design"]["digest"],
             "request_id": "ui-group-stale", "expected_revision": rev}
    r = c.post("/api/owner/review/approve", json=gbody, headers={"X-Obai-Owner-Proof": SECRET})
    assert r.status_code == 409 and r.json()["error"] == "conflict"
    gbody.update(members=view["members"], request_id="ui-group-1")
    r = c.post("/api/owner/review/approve", json=gbody, headers={"X-Obai-Owner-Proof": SECRET})
    assert r.status_code == 200, r.text
    ev = r.json()
    assert [m["id"] for m in ev["minted"]] == ["OB_0000001", "OB_0000002", "OB_0000003", "OB_0000004"]
    # the event records a shell session whose Touch ID the engine could not verify
    import yaml
    from pathlib import Path
    proj = Path(c.get("/api/health").json()["project"])
    rec = yaml.safe_load((proj / "reviews/events" / f"{ev['event']}.yaml").read_text())
    assert rec["reviewer"]["authority"] == "desktop-shell-session-touchid-unverified"


def test_pipeline_job_builds_checks_and_releases(tmp_path):
    import time
    c = client(tmp_path, owner_secret=SECRET)
    c.post("/api/example/open")
    d = c.get("/api/design").json()[-1]
    h = {"X-Obai-Owner-Proof": SECRET}
    c.post("/api/owner/design/approve", headers=h, json={"design": d["design"], "revision": d["revision"],
                                                        "digest": d["digest"], "request_id": "a1"})
    v = c.get("/api/review/terms/core").json()
    c.post("/api/owner/review/approve", headers=h, json={"group": "terms/core", "members": v["members"],
                                                        "design_digest": v["design"]["digest"], "request_id": "a2"})
    jid = c.post("/api/jobs/pipeline").json()["job"]
    for _ in range(100):
        job = c.get(f"/api/jobs/{jid}").json()
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job["state"] == "done", job
    assert job["steps"][-1]["result"]["ok"] is True
    assert job["steps"][-1]["result"]["approvals_notice"] is None  # a shell approval is not a fixture approval


def test_known_limitation_self_started_engine_can_approve(tmp_path):
    """KNOWN LIMITATION (BACKLOG 9), asserted so it cannot be forgotten: whoever starts
    the engine with --session-from-stdin chooses the owner secret, so a same-user agent can
    approve through it. The record must then say Touch ID was not verified."""
    c = client(tmp_path, owner_secret="chosen-by-whoever-started-the-engine")
    c.post("/api/example/open")
    d = c.get("/api/design").json()[-1]
    r = c.post("/api/owner/design/approve", headers={"X-Obai-Owner-Proof": "chosen-by-whoever-started-the-engine"},
               json={"design": d["design"], "revision": d["revision"], "digest": d["digest"], "request_id": "k"})
    assert r.status_code == 200
    import yaml
    from pathlib import Path
    proj = Path(c.get("/api/health").json()["project"])
    rec = yaml.safe_load((proj / "reviews/events/EV-0001.yaml").read_text())
    assert rec["reviewer"]["authority"].endswith("touchid-unverified")
