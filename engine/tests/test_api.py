"""HTTP API: session token, signature-only owner routes, and the agent route (real tests, in-process)."""
import time
from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from softkey import SoftKey

from obai.api import EngineState, create_app

TOKEN = "t" * 48


def client(tmp_path):
    """Any engine, however it was started: there is no owner secret any more."""
    c = TestClient(create_app(EngineState(tmp_path, None, TOKEN)))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c


def enroll(c, key: SoftKey, rid="enroll"):
    st = c.post("/api/owner/statement", json={"kind": "enroll", "public_key": key.public_key}).json()
    return c.post("/api/owner/enroll", json={"public_key": key.public_key, "request_id": rid,
                                             "signature": key.sign(st["statement"].encode())})


def design_body(c, key: SoftKey | None, rid):
    d = c.get("/api/design").json()[-1]
    body = {"design": d["design"], "revision": d["revision"], "digest": d["digest"], "request_id": rid}
    if key:
        st = c.post("/api/owner/statement", json={"kind": "design", **body}).json()["statement"]
        body["signature"] = key.sign(st.encode())
    return body


def group_body(c, key: SoftKey, rid, members=None):
    v = c.get("/api/review/terms/core").json()
    body = {"group": "terms/core", "members": members or v["members"], "design_digest": v["design"]["digest"],
            "request_id": rid}
    st = c.post("/api/owner/statement", json={"kind": "group", **body}).json()["statement"]
    body["signature"] = key.sign(st.encode())
    return body


def test_session_token_required(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/health", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_agent_with_its_own_engine_cannot_approve(tmp_path):
    """Closes the 0.1.2 loophole: starting an engine gives no owner authority."""
    c = client(tmp_path)
    rev = c.post("/api/example/open").json()["revision"]
    owner, agent = SoftKey(), SoftKey()
    assert enroll(c, owner).status_code == 200
    rev += 1
    attempts = [design_body(c, None, "a1"),                                   # no signature
                {**design_body(c, None, "a2"), "signature": "AAAA"},          # garbage
                design_body(c, agent, "a3")]                                  # a key that is not enrolled
    for body in attempts:
        for headers in ({}, {"X-Obai-Owner-Proof": "x"}, {"X-Obai-Reviewer": "owner"}):
            r = c.post("/api/owner/design/approve", json=body, headers=headers)
            assert r.status_code == 403 and r.json()["error"] == "policy_denied", r.text
    after = c.get("/api/status").json()
    assert after["revision"] == rev and after["design"] is None
    # the agent cannot replace the enrolled key either
    r = enroll(c, agent, "agent-enroll")
    assert r.status_code == 409


def test_signature_is_bound_to_exact_content(tmp_path):
    c = client(tmp_path)
    c.post("/api/example/open")
    key = SoftKey()
    enroll(c, key)
    good = design_body(c, key, "d1")
    tampered = {**good, "digest": "0" * 64}
    assert c.post("/api/owner/design/approve", json=tampered).status_code in (403, 409)
    assert c.post("/api/owner/design/approve", json=good).status_code == 200
    # a signature over a different member set does not approve the shown set
    v = c.get("/api/review/terms/core").json()
    body = group_body(c, key, "g1", members=v["members"][:2])
    body["members"] = v["members"]
    r = c.post("/api/owner/review/approve", json=body)
    assert r.status_code == 403
    # a correctly signed but stale view is rejected as a conflict
    stale = [dict(m) for m in v["members"]]
    stale[0]["hash"] = "0" * 64
    r = c.post("/api/owner/review/approve", json=group_body(c, key, "g2", members=stale))
    assert r.status_code == 409 and r.json()["error"] == "conflict"
    r = c.post("/api/owner/review/approve", json=group_body(c, key, "g3"))
    assert r.status_code == 200, r.text
    assert [m["id"] for m in r.json()["minted"]] == ["OB_0000001", "OB_0000002", "OB_0000003", "OB_0000004"]
    proj = Path(c.get("/api/health").json()["project"])
    rec = yaml.safe_load((proj / "reviews/events" / f"{r.json()['event']}.yaml").read_text())
    assert rec["reviewer"]["authority"] == "owner-key-signed" and rec["signature"]


def test_pipeline_job_builds_checks_releases_and_verifies_signatures(tmp_path):
    c = client(tmp_path)
    c.post("/api/example/open")
    key = SoftKey()
    enroll(c, key)
    assert c.post("/api/owner/design/approve", json=design_body(c, key, "d")).status_code == 200
    assert c.post("/api/owner/review/approve", json=group_body(c, key, "g")).status_code == 200
    jid = c.post("/api/jobs/pipeline").json()["job"]
    for _ in range(100):
        job = c.get(f"/api/jobs/{jid}").json()
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job["state"] == "done", job
    verify = job["steps"][-1]["result"]
    assert verify["ok"] is True and verify["approvals_notice"] is None
    assert verify["signatures"]["checked"] == 2 and verify["signatures"]["valid"] == 2


def test_engine_exits_when_its_parent_pipe_closes(tmp_path):
    """An engine started by the shell must not outlive it (orphans were seen after a shell crash)."""
    import json
    import subprocess
    obai = Path(__file__).parents[2] / ".venv/bin/obai"
    p = subprocess.Popen([str(obai), "serve", "--workspace", str(tmp_path), "--session-from-stdin"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps({"session_token": "x"}) + "\n")
    p.stdin.flush()
    assert p.stdout.readline().startswith("OBAI_READY ")
    p.stdin.close()  # what the OS does when the parent dies
    assert p.wait(timeout=15) is not None
