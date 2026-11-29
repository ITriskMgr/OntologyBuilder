"""Event hash chain, signed IDs and accepted-content integrity (real tests)."""
import shutil

import pytest
import yaml
from conftest import build_demo
from softkey import SoftKey, approve_group, sign_flow, sign_safeguards

from obai.ownerkey import fingerprint
from obai.service import ApplicationService
from obai.util import ObaiError


def _signed(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    key = SoftKey()
    sign_flow(svc, key)
    return svc, key


def test_replayed_old_approval_is_detected(tmp_path):
    """Was BACKLOG 16: a copied, validly signed older approval placed later breaks the chain."""
    svc, key = _signed(tmp_path)
    svc.revise_proposal("P-0003", {"labels": {"fr": "déclare comme dépendance"}}, request_id="r")
    approve_group(svc, key, "g2")
    ev_dir = svc.store.path("reviews/events")
    events = sorted(ev_dir.glob("*.yaml"))
    old = yaml.safe_load(events[-2].read_text())  # the first group approval
    n = len(events) + 1
    old["id"] = f"EV-{n:04d}"
    (ev_dir / f"EV-{n:04d}.yaml").write_text(yaml.safe_dump(old))
    svc2 = ApplicationService(svc.store.root)
    assert any("does not follow" in p["problem"] for p in svc2.event_problems())
    assert {s["proposal"]: s["approved_revision"] for s in svc2.proposal_states()}["P-0003"] == 2
    with pytest.raises(ObaiError) as e:
        svc2.build()
    assert e.value.code == "policy_denied"


def test_inserted_earlier_enrolment_breaks_the_chain(tmp_path):
    """Was BACKLOG 16: an enrolment inserted before the owner's no longer takes over silently."""
    svc, _ = _signed(tmp_path)
    forger = SoftKey()
    ev_dir = svc.store.path("reviews/events")
    first = yaml.safe_load((ev_dir / "EV-0001.yaml").read_text())
    fake = {**first, "id": "EV-0000", "public_key": forger.public_key, "fingerprint": fingerprint(forger.public_key)}
    (ev_dir / "EV-0000.yaml").write_text(yaml.safe_dump(fake))
    svc2 = ApplicationService(svc.store.root)
    assert svc2.event_problems() and svc2.owner_key() is None
    assert {s["status"] for s in svc2.proposal_states()} == {"proposed"}


def test_truncation_after_a_release_blocks_the_next_release(tmp_path):
    svc, key = _signed(tmp_path)
    sign_safeguards(svc, key)
    svc.prepare_release()
    svc.revise_proposal("P-0003", {"labels": {"fr": "déclare comme dépendance"}}, request_id="r")
    approve_group(svc, key, "g2")
    cfg = yaml.safe_load(svc.store.path("project.yaml").read_text())
    cfg["version"] = "0.2.0"
    svc.store.path("project.yaml").write_text(yaml.safe_dump(cfg))
    events = sorted(svc.store.path("reviews/events").glob("*.yaml"))
    events[-1].unlink()          # drop the new approval: still a valid chain on its own
    events[-2].unlink()          # and the last released approval: now the released history is gone
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root).prepare_release()
    assert e.value.code == "conflict" and "released in 0.1.0" in e.value.message


def test_swapping_id_rows_does_not_change_iris(tmp_path):
    """Minted IDs come from the signed approval, src/ids.tsv is only a projection."""
    svc, _ = _signed(tmp_path)
    svc.build()
    before = svc.store.read_bytes("ontology/core.ttl")
    p = svc.store.path("src/ids.tsv")
    lines = p.read_text().split("\n")
    lines[1], lines[2] = lines[2], lines[1]
    p.write_text("\n".join(lines).replace("P-0001", "P-XXXX").replace("P-0002", "P-0001").replace("P-XXXX", "P-0002"))
    svc2 = ApplicationService(svc.store.root)
    svc2.build()
    assert svc2.store.read_bytes("ontology/core.ttl") == before
    assert svc2.term_iri("P-0001").endswith("OB_0000001")


def test_stale_prev_is_a_conflict_not_a_silent_success(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    key = SoftKey()
    sign_flow(svc, key, design=False, group=False)
    d = svc.design_revisions()[-1]
    st = svc.statement_for("design", design=d["design"], revision=d["revision"], digest=d["digest"])
    svc.revise_proposal("P-0001", {"labels": {"en": "x"}}, request_id="unrelated")  # not an event: head unchanged
    c = svc.accepted_cqs()[0]
    r = svc.save_cq({**c["cq"], "owner": "someone else"}, c["query"], c["fixtures"], request_id="cq2")
    svc.accept_cq("CQ-001", r["revision"], r["digest"], rationale="t", request_id="acq2",
                  signature=key.sign(svc.cq_statement("CQ-001", r["revision"], r["digest"])))  # a new event
    with pytest.raises(ObaiError) as e:
        svc.approve_design(d["design"], d["revision"], d["digest"], rationale="t", request_id="d",
                           signature=key.sign(st["statement"].encode()), prev=st["prev"])
    assert e.value.code == "conflict"


def test_draft_oracle_edit_does_not_change_checks_or_release(tmp_path):
    svc, key = _signed(tmp_path)
    sign_safeguards(svc, key)
    svc.build()
    before = svc.check()
    c = svc.accepted_cqs()[0]
    cq = yaml.safe_load(yaml.safe_dump(c["cq"]))
    cq["scenarios"][0]["expect"]["rows"] = [["https://example.org/fixture/skillS_release1"]]  # a wrong oracle
    r = svc.save_cq(cq, c["query"], c["fixtures"], request_id="agent-draft")
    assert r["status"] == "draft"
    after = svc.check()
    assert [s["status"] for s in after["cqs"][0]["scenarios"]] == [s["status"] for s in before["cqs"][0]["scenarios"]]
    assert after["cqs"][0]["revision"] == 1 and after["cq_status"][0]["pending_draft"] is True
    rel = svc.prepare_release()
    from pathlib import Path
    assert "skillS_release1\"]]" not in (Path(rel["path"]) / "expected/CQ-001.json").read_text()


def test_editing_an_accepted_cq_in_place_stops_the_build(tmp_path):
    svc, _ = _signed(tmp_path)
    p = svc.store.path("requirements/cq/CQ-001/r1/cq.yaml")
    d = yaml.safe_load(p.read_text())
    d["scenarios"][0]["expect"]["rows"] = [["https://example.org/fixture/skillS_release1"]]
    p.write_text(yaml.safe_dump(d))
    svc2 = ApplicationService(svc.store.root)
    assert any("accepted CQ revision changed" in x["problem"] for x in svc2.event_problems())
    with pytest.raises(ObaiError):
        svc2.build()


def test_old_schema_project_is_refused_clearly(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    cfg = yaml.safe_load(svc.store.path("project.yaml").read_text())
    cfg["schema_version"] = 2
    svc.store.path("project.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root)
    assert e.value.code == "unsupported_construct" and "Recreate" in e.value.message
    shutil.rmtree(svc.store.path(".obai"), ignore_errors=True)
