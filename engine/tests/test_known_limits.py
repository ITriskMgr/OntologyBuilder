"""Known limitations, asserted so they cannot be forgotten (each has a BACKLOG item).

These tests pass while the limitation EXISTS. When a fix lands, the test must be inverted.
"""
import yaml
from conftest import build_demo
from softkey import SoftKey, sign_flow, sign_safeguards

from obai.service import ApplicationService


def test_limit_11_agent_can_enrol_its_own_key_on_a_project_without_one(tmp_path):
    """BACKLOG 11: trust on first use. On a project with no enrolled key, any process can enrol a
    key it controls (no presence) and decide. The release then looks clean apart from the
    fingerprint and the declared key origin."""
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    agent_key = SoftKey()
    sign_flow(svc, agent_key)  # the 'agent' key, enrolled first
    sign_safeguards(svc, agent_key)
    rel = svc.prepare_release()
    from obai.release import verify_bundle
    rep = verify_bundle(rel["path"])
    assert rep["ok"] and rep["signatures"]["valid"] == 4
    appr = yaml.safe_load(open(f"{rel['path']}/approvals/approvals.json"))
    assert appr["owner_key"]["origin"] == "software test key"  # declared by the enroller, not proven


def test_limit_17_truncation_before_the_first_release_is_not_detected(tmp_path):
    """BACKLOG 17: deleting the newest events leaves a valid chain. After a release, the next
    release detects it (test_chain.py); before the first release nothing records the head."""
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    sign_flow(svc, SoftKey())
    last = sorted(svc.store.path("reviews/events").glob("*.yaml"))[-1]  # the group approval
    last.unlink()
    svc2 = ApplicationService(svc.store.root)
    assert svc2.event_problems() == []
    assert {s["status"] for s in svc2.proposal_states()} == {"proposed"}
    # since 0.1.44 the deletion shows as an outside edit, even without .obai/, and stops the next write until accepted
    import shutil
    gone = [{"file": f"reviews/events/{last.name}", "change": "removed"}]
    assert svc2.store.external_changes() == gone
    shutil.rmtree(svc.store.root / ".obai")
    assert ApplicationService(svc.store.root).store.external_changes() == gone
