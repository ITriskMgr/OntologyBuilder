"""Checkpoint 2 review findings, fixed and tested (real tests)."""
import json

import pytest
import yaml
from conftest import build_demo

from obai.service import ApplicationService
from obai.testing import accept_requirements, fixture_owner
from obai.util import ObaiError


def test_ids_cannot_escape_the_project(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    c = svc._cq_content("CQ-001", 1)
    for bad in ("../../../escaped", "CQ-001/../../x", "/abs", "a" * 41, ""):
        with pytest.raises(ObaiError) as e:
            svc.save_cq({**c["cq"], "id": bad}, c["query"], c["fixtures"], request_id="x")
        assert e.value.code == "schema_validation"
    with pytest.raises(ObaiError):
        svc.save_cq(c["cq"], c["query"], {"../evil.ttl": "x"}, request_id="y")
    d = svc.store.read_yaml("design/revisions/ODS-001@1.yaml")
    with pytest.raises(ObaiError):
        svc.submit_design({**d, "id": "../../evil"}, request_id="z")
    with pytest.raises(ObaiError):
        svc.revise_proposal("../P-0001", {"labels": {"en": "x"}}, request_id="w")
    with pytest.raises(ObaiError) as e:
        svc.store.path("../outside")
    assert e.value.code == "policy_denied"
    assert not list(tmp_path.rglob("*escaped*")) and not list(tmp_path.rglob("*evil*"))


def test_api_refuses_traversal_in_bodies(tmp_path):
    from fastapi.testclient import TestClient

    from obai.api import EngineState, create_app
    c = TestClient(create_app(EngineState(tmp_path, None, "t" * 48)))
    c.headers["Authorization"] = "Bearer " + "t" * 48
    c.post("/api/example/open")
    cq = c.get("/api/cqs/CQ-001/1").json()
    r = c.post("/api/cqs", json={"cq": {**cq["cq"], "id": "../../x"}, "query": cq["query"], "fixtures": cq["fixtures"],
                                 "request_id": "t"})
    assert r.status_code == 422
    assert c.get("/api/design/..%2F..%2Fx/1").status_code in (404, 422)


def test_editing_a_baseline_answer_and_its_lock_together_is_caught(tmp_path):
    import sys
    sys.path.insert(0, str(tmp_path))
    from test_extension import build_extension
    svc = build_extension(tmp_path / "ext")
    svc.build()
    exp = svc.store.path("imports/skillcat-1.0.0/expected/BQ-001.json")
    exp.write_text(exp.read_text().replace("skillS\"", "skillT\""))
    lock = yaml.safe_load(svc.store.path("imports/lock.yaml").read_text())
    import hashlib
    for c in lock["imports"][0]["companions"]:
        if c["file"].endswith("BQ-001.json"):
            c["sha256"] = hashlib.sha256(exp.read_bytes()).hexdigest()   # forge the lock too
    svc.store.path("imports/lock.yaml").write_text(yaml.safe_dump(lock))
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root).build()
    assert "not in the approved design" in json.dumps(e.value.details)


def test_accepting_a_new_orsd_after_design_approval_blocks_until_a_new_design(tmp_path):
    svc = build_demo(tmp_path / "p")
    o = svc.save_orsd({**svc.orsd(), "excluded_questions": []}, request_id="o2")
    svc.accept_orsd(o["orsd_revision"], o["digest"], fixture_owner(svc), rationale="t", request_id="ao2")
    svc.build()
    rep = svc.check()
    req = next(c for c in rep["gate"]["checks"] if c["id"] == "QA-REQ-01")
    assert req["status"] == "fail" and "builds on ORSD r1" in req["items"][0]
    with pytest.raises(ObaiError):
        svc.prepare_release()


def test_design_revisions_sort_numerically(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    for n in range(2, 12):
        svc.fork_design("ODS-001", 1, {"title": {"en": f"t{n}", "fr": f"t{n}"}}, request_id=f"f{n}")
    assert [d["revision"] for d in svc.design_revisions()] == list(range(1, 12))
