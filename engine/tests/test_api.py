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


def decide(c, key: SoftKey | None, kind: str, rid: str, **params):
    """statement -> sign -> decide, like the desktop shell does."""
    body = {"kind": kind, **params, "request_id": rid}
    if key:
        st = c.post("/api/owner/statement", json={"kind": kind, **params}).json()
        body.update(signature=key.sign(st["statement"].encode()), prev=st["prev"])
    return c.post("/api/owner/decide", json=body)


def enroll(c, key: SoftKey, rid="enroll"):
    return decide(c, key, "enroll", rid, public_key=key.public_key)


def accept_requirements(c, key: SoftKey):
    o = c.get("/api/orsd").json()["revisions"][-1]
    assert decide(c, key, "orsd", "ao", revision=o["revision"], digest=o["digest"]).status_code == 200
    for cq in c.get("/api/cqs").json():
        r = cq["revisions"][-1]
        assert decide(c, key, "cq", "ac-" + cq["cq"], cq=cq["cq"], revision=r["revision"],
                      digest=r["digest"]).status_code == 200


def design_params(c):
    d = c.get("/api/design").json()[-1]
    return {"design": d["design"], "revision": d["revision"], "digest": d["digest"]}


def group_params(c, members=None):
    v = c.get("/api/review/terms/core").json()
    return {"group": "terms/core", "members": members or v["members"], "design_digest": v["design"]["digest"]}


def test_session_token_required(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/health", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_agent_with_its_own_engine_cannot_approve(tmp_path):
    """Starting an engine gives no owner authority: no signature, garbage, or an unenrolled key."""
    c = client(tmp_path)
    c.post("/api/example/open")
    owner, agent = SoftKey(), SoftKey()
    assert enroll(c, owner).status_code == 200
    accept_requirements(c, owner)
    rev = c.get("/api/status").json()["revision"]
    p = design_params(c)
    attempts = [{"kind": "design", **p, "request_id": "a1"},
                {"kind": "design", **p, "request_id": "a2", "signature": "AAAA"}]
    st = c.post("/api/owner/statement", json={"kind": "design", **p}).json()
    attempts.append({"kind": "design", **p, "request_id": "a3", "prev": st["prev"],
                     "signature": agent.sign(st["statement"].encode())})
    for body in attempts:
        for headers in ({}, {"X-Obai-Owner-Proof": "x"}, {"X-Obai-Reviewer": "owner"}):
            r = c.post("/api/owner/decide", json=body, headers=headers)
            assert r.status_code == 403 and r.json()["error"] == "policy_denied", r.text
    after = c.get("/api/status").json()
    assert after["revision"] == rev and after["design"] is None
    assert enroll(c, agent, "agent-enroll").status_code == 409  # cannot replace the enrolled key


def test_signature_is_bound_to_exact_content(tmp_path):
    c = client(tmp_path)
    c.post("/api/example/open")
    key = SoftKey()
    enroll(c, key)
    accept_requirements(c, key)
    p = design_params(c)
    st = c.post("/api/owner/statement", json={"kind": "design", **p}).json()
    sig = key.sign(st["statement"].encode())
    r = c.post("/api/owner/decide", json={"kind": "design", **{**p, "digest": "0" * 64}, "signature": sig,
                                          "prev": st["prev"], "request_id": "t"})
    assert r.status_code in (403, 409)
    assert c.post("/api/owner/decide", json={"kind": "design", **p, "signature": sig, "prev": st["prev"],
                                             "request_id": "d1"}).status_code == 200
    v = c.get("/api/review/terms/core").json()
    assert [m["id"] for m in v["mint"]] == ["OB_0000001", "OB_0000002", "OB_0000003", "OB_0000004"]
    # a signature over 2 members does not approve 4
    st = c.post("/api/owner/statement", json={"kind": "group", **group_params(c, v["members"][:2])}).json()
    r = c.post("/api/owner/decide", json={"kind": "group", **group_params(c), "request_id": "g1",
                                          "signature": key.sign(st["statement"].encode()), "prev": st["prev"]})
    assert r.status_code == 403
    # a correctly signed but stale view is a conflict
    stale = [dict(m) for m in v["members"]]
    stale[0]["hash"] = "0" * 64
    r = c.post("/api/owner/statement", json={"kind": "group", **group_params(c, stale)})  # refused before a signature
    assert r.status_code == 409 and r.json()["error"] == "conflict" and "P-0001 changed since" in r.json()["message"]
    r = c.post("/api/owner/decide", json={"kind": "group", **group_params(c, stale), "request_id": "g2",
                                          "signature": key.sign(st["statement"].encode()), "prev": st["prev"]})
    assert r.status_code == 409 and r.json()["error"] == "conflict"  # and by itself, whatever is signed
    r = decide(c, key, "group", "g3", **group_params(c))
    assert r.status_code == 200, r.text
    assert [m["id"] for m in r.json()["minted"]] == ["OB_0000001", "OB_0000002", "OB_0000003", "OB_0000004"]
    proj = Path(c.get("/api/health").json()["project"])
    rec = yaml.safe_load((proj / "reviews/events" / f"{r.json()['event']}.yaml").read_text())
    assert rec["reviewer"]["authority"] == "owner-key-signed" and rec["signature"] and rec["prev"]


def test_pipeline_job_builds_checks_releases_and_verifies_signatures(tmp_path):
    c = client(tmp_path)
    c.post("/api/example/open")
    key = SoftKey()
    enroll(c, key)
    accept_requirements(c, key)
    assert decide(c, key, "design", "d", **design_params(c)).status_code == 200
    assert decide(c, key, "group", "g", **group_params(c)).status_code == 200
    sg = c.get("/api/safeguards").json()
    assert sg["ok"] is False and sg["parts"]["rights"]["items"] == 2
    assert decide(c, key, "safeguards", "s", digest=sg["digest"]).status_code == 200
    assert c.get("/api/safeguards").json()["ok"] is True
    jid = c.post("/api/jobs/pipeline").json()["job"]
    for _ in range(600):  # up to 60 s: the pipeline runs the full gate twice
        job = c.get(f"/api/jobs/{jid}").json()
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job["state"] == "done", job
    verify = job["steps"][-1]["result"]
    assert verify["ok"] is True and verify["approvals_notice"] is None
    assert verify["signatures"]["checked"] == 4 and verify["signatures"]["valid"] == 4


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
