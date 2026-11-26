"""Known limitations, asserted so they cannot be forgotten (each has a BACKLOG item).

These tests pass while the limitation EXISTS. When a fix lands, the test must be inverted.
"""
import shutil

import yaml
from conftest import build_demo
from softkey import SoftKey, enroll

from obai.service import ApplicationService


def _signed_project(tmp_path, name="p"):
    svc = build_demo(tmp_path / name, approve=False, fixture=False)
    key = SoftKey()
    enroll(svc, key)
    d = svc.design_revisions()[-1]
    svc.approve_design(d["design"], d["revision"], d["digest"], rationale="t", request_id="d",
                       signature=key.sign(svc.design_statement(d["design"], d["revision"], d["digest"])))
    v = svc.group_view("terms/core")
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], rationale="t", request_id="g",
                      signature=key.sign(svc.group_statement("terms/core", v["members"], v["design"]["digest"])))
    return svc, key


def test_limit_11_agent_can_enrol_its_own_key_on_a_project_without_one(tmp_path):
    """BACKLOG 11: trust on first use. On a project with no enrolled key, any process can enrol a
    key it controls (no presence) and approve. The release then looks clean apart from the
    fingerprint and the declared key origin."""
    svc, _ = _signed_project(tmp_path)  # 'agent' key, enrolled first
    rel = svc.prepare_release()
    from obai.release import verify_bundle
    rep = verify_bundle(rel["path"])
    assert rep["ok"] and rep["signatures"]["valid"] == 2
    appr = yaml.safe_load(open(f"{rel['path']}/approvals/approvals.json"))
    assert appr["owner_key"]["origin"] == "software test key"  # declared by the enroller, not proven


def test_limit_16_replayed_old_approval_rolls_back_silently(tmp_path):
    """BACKLOG 16: a copied, validly signed older approval event placed after a newer one makes the
    older revision current again, and verification finds no problem (no event sequence binding)."""
    svc, key = _signed_project(tmp_path)
    svc.revise_proposal("P-0003", {"labels": {"fr": "déclare comme dépendance"}}, request_id="r")
    v = svc.group_view("terms/core")
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], rationale="t", request_id="g2",
                      signature=key.sign(svc.group_statement("terms/core", v["members"], v["design"]["digest"])))
    states = {s["proposal"]: s for s in svc.proposal_states()}
    assert states["P-0003"]["approved_revision"] == 2
    ev_dir = svc.store.path("reviews/events")
    old = yaml.safe_load((ev_dir / "EV-0003.yaml").read_text())  # first group approval (P-0003@1)
    old["id"] = "EV-0099"
    (ev_dir / "EV-0099.yaml").write_text(yaml.safe_dump(old))
    svc2 = ApplicationService(svc.store.root)
    assert svc2.event_problems() == []
    states = {s["proposal"]: s for s in svc2.proposal_states()}
    assert states["P-0003"]["approved_revision"] == 1  # silently rolled back


def test_limit_16_inserted_enrolment_takes_over_only_with_resigned_history(tmp_path):
    """BACKLOG 16: an enrolment event inserted before the owner's switches the project key. Existing
    owner signatures then fail (build stops), unless the forger re-signs the whole history with
    its own key, which changes the fingerprint shown everywhere."""
    svc, _ = _signed_project(tmp_path)
    forger = SoftKey()
    ev_dir = svc.store.path("reviews/events")
    first = yaml.safe_load((ev_dir / "EV-0001.yaml").read_text())
    fake = {**first, "id": "EV-0000", "public_key": forger.public_key,
            "signature": forger.sign(svc.enroll_statement(forger.public_key))}
    from obai.ownerkey import fingerprint
    fake["fingerprint"] = fingerprint(forger.public_key)
    (ev_dir / "EV-0000.yaml").write_text(yaml.safe_dump(fake))
    svc2 = ApplicationService(svc.store.root)
    assert svc2.owner_key()["fingerprint"] == fingerprint(forger.public_key)
    assert len(svc2.event_problems()) == 2  # the owner's two signed approvals no longer verify
    shutil.rmtree(svc.store.path(".obai"), ignore_errors=True)
