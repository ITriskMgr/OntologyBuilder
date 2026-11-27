"""Increment D review workflow: notes, split/merge, rejection, deprecation, workbooks (GOV-01)."""
import json

import openpyxl
import pytest
import rdflib

from conftest import build_demo
from obai.testing import fixture_owner
from obai.util import ObaiError


@pytest.fixture
def pending(tmp_path):
    """Approved demo plus three fresh proposals awaiting review."""
    svc = build_demo(tmp_path / "p")
    for i, name in enumerate(["SkillBundle", "SkillChannel", "SkillOwner"]):
        svc.propose_term({"kind": "class", "name": name, "labels": {"en": name.lower(), "fr": f"fr {name.lower()}"},
                          "definitions": {"en": f"A {name}.", "fr": f"Un {name}."}}, request_id=f"np{i}")
    return svc


def st(svc, pid):
    return next(s for s in svc.proposal_states() if s["proposal"] == pid)


def pid_of(svc, name):
    return next(s["proposal"] for s in svc.proposal_states() if s["name"] == name)


def member(svc, pid):
    s = st(svc, pid)
    return {"proposal": pid, "revision": s["latest_revision"], "hash": s["latest_hash"]}


def test_reviewer_notes_are_named_unsigned_and_carry_no_authority(pending):
    p = pid_of(pending, "SkillBundle")
    pending.add_note(p, "comment", reviewer="Rev A", text="Too broad?", request_id="n1")
    pending.add_note(p, "grade", reviewer="Rev A", value="defensible", request_id="n2")
    pending.add_note(p, "request_changes", reviewer="Rev B", text="Split by channel", request_id="n3")
    s = st(pending, p)
    assert s["status"] == "proposed" and s["notes"] == 3 and s["changes_requested"]
    assert all(n["reviewer"]["verified"] is False for n in pending.notes(p))
    with pytest.raises(ObaiError):
        pending.add_note(p, "grade", reviewer="Rev A", value="great", request_id="n4")
    with pytest.raises(ObaiError):
        pending.add_note(p, "comment", reviewer="", text="x", request_id="n5")
    pending.revise_proposal(p, {"labels": {"en": "skill bundle"}}, request_id="rv")
    assert not st(pending, p)["changes_requested"]  # requests attach to the revision they were made on


def test_reject_needs_the_owner_and_an_unchanged_suggestion_stays_rejected(pending):
    from obai.providers import CANDIDATE_SCHEMA  # noqa: F401 - import check only
    p = pid_of(pending, "SkillChannel")
    with pytest.raises(ObaiError) as e:
        pending.reject_proposals([member(pending, p)], "out of scope", request_id="r0")
    assert e.value.code == "policy_denied"
    pending.reject_proposals([member(pending, p)], "out of scope", fixture_owner(pending), request_id="r1")
    assert st(pending, p)["status"] == "rejected"
    assert p not in [m["proposal"] for m in pending.group_view("terms/core")["members"]]
    # the same payload proposed again (e.g. a rerun re-adds the same evidence) stays rejected
    pending.revise_proposal(p, {"labels": {"en": "skillchannel"}}, request_id="same")
    assert st(pending, p)["status"] == "rejected"
    pending.revise_proposal(p, {"labels": {"en": "skill channel"}}, request_id="changed")
    assert st(pending, p)["status"] == "proposed"
    tsv = pending.store.read_bytes("src/approvals.tsv").decode()
    assert "\treject\t" in tsv and "proposal.reject" in tsv


def test_split_and_merge_record_identity_and_refuse_approved_terms(pending):
    a, b, c = (pid_of(pending, n) for n in ("SkillBundle", "SkillChannel", "SkillOwner"))
    r = pending.split_proposal(a, [
        {"name": "SkillPack", "labels": {"en": "skill pack", "fr": "paquet"}, "definitions": {"en": "A.", "fr": "A."}},
        {"name": "SkillSet", "labels": {"en": "skill set", "fr": "ensemble"}, "definitions": {"en": "B.", "fr": "B."}}],
        reviewer="Rev A", request_id="sp")
    assert st(pending, a)["status"] == "superseded" and len(r["into"]) == 2
    assert all(st(pending, x)["status"] == "proposed" for x in r["into"])
    m = pending.merge_proposals([b], c, reviewer="Rev B", rationale="same thing", request_id="mg")
    assert st(pending, b)["status"] == "superseded" and st(pending, b)["identity"]["into"] == c
    assert m["into"] == c
    approved = next(s["proposal"] for s in pending.proposal_states() if s["status"] == "approved")
    with pytest.raises(ObaiError) as e:
        pending.split_proposal(approved, [{"name": "X1", "labels": {"en": "x"}, "definitions": {"en": "x"}},
                                          {"name": "X2", "labels": {"en": "y"}, "definitions": {"en": "y"}}],
                               reviewer="Rev", request_id="sp2")
    assert e.value.code == "policy_denied"


def test_deprecation_flags_the_term_with_its_replacement_and_keeps_the_iri(pending, tmp_path):
    ids = [r["id"] for r in pending.ids()]
    old, new = ids[0], ids[1]
    with pytest.raises(ObaiError):
        pending.deprecate_term(old, "superseded", new, request_id="d0")
    pending.deprecate_term(old, "Use the newer term.", new, fixture_owner(pending), request_id="d1")
    assert any(s["status"] == "deprecated" and s["term_id"] == old for s in pending.proposal_states())
    pending.build()
    g = rdflib.Graph().parse(pending.store.path("ontology/core.ttl"), format="turtle")
    base = pending.config()["base_iri"]
    t = rdflib.URIRef(base + old)
    assert (t, rdflib.OWL.deprecated, rdflib.Literal(True)) in g
    assert (t, rdflib.URIRef("http://purl.org/dc/terms/isReplacedBy"), rdflib.URIRef(base + new)) in g
    with pytest.raises(ObaiError):
        pending.deprecate_term(old, "again", None, fixture_owner(pending), request_id="d2")


def _fill(path, rows):
    book = openpyxl.load_workbook(path)
    ws = book["Review"]
    header = [c.value for c in ws[1]]
    for r in range(2, ws.max_row + 1):
        name = ws.cell(r, header.index("name") + 1).value
        for k, v in rows.get(name, {}).items():
            ws.cell(r, header.index(k) + 1).value = v
    book.save(path)


def test_workbook_round_trip_with_stale_duplicate_and_invalid_rows(pending, tmp_path):
    out = tmp_path / "review.xlsx"
    ex = pending.export_workbook(str(out), audience="external", request_id="wb1")
    assert ex["rows"] == 3 and out.exists()
    book = openpyxl.load_workbook(out)
    assert book["Review"].column_dimensions["D"].hidden
    _fill(out, {
        "SkillBundle": {"action": "edit", "new_label_fr": "lot de compétences", "reviewer": "Rev A", "grade": "exact"},
        "SkillChannel": {"action": "reject", "comment": "not in scope", "reviewer": "Rev A"},
        "SkillOwner": {"action": "approve", "reviewer": ""},  # invalid: no reviewer
    })
    # SkillChannel changes after export: its row becomes stale
    pending.revise_proposal(pid_of(pending, "SkillChannel"), {"labels": {"en": "skill channel"}}, request_id="chg")
    imp = pending.import_workbook(str(out), request_id="im1")
    assert imp["summary"] == {"valid": 1, "stale": 1, "duplicate": 0, "invalid": 1, "no-action": 0}
    again = pending.import_workbook(str(out), request_id="im2")
    assert again["duplicate"] and again["import"] == imp["import"]  # same file: no-op
    rep = pending.import_report(imp["import"])
    assert {r["outcome"] for r in rep["rows"]} == {"valid", "stale", "invalid"}
    # nothing changed by importing
    assert st(pending, pid_of(pending, "SkillBundle"))["latest_revision"] == 1
    with pytest.raises(ObaiError) as e:
        pending.apply_import(imp["import"], request_id="ap0")
    assert e.value.code == "policy_denied"
    res = pending.apply_import(imp["import"], None, fixture_owner(pending), request_id="ap1")
    assert res["applied"] == 1 and res["revisions"] and res["notes"] == 1
    bundle = st(pending, pid_of(pending, "SkillBundle"))
    assert bundle["latest_revision"] == 2
    with pytest.raises(ObaiError) as e:
        pending.apply_import(imp["import"], None, fixture_owner(pending), request_id="ap2")
    assert e.value.code == "conflict"
    # audit history: import record, event, notes and the edit's origin all name the workbook row
    ev = next(e for e in pending.valid_events() if e["type"] == "workbook.apply")
    assert ev["import"]["id"] == imp["import"] and ev["rows"][0]["action"] == "edit"
    prop = pending.store.read_yaml(f"src/proposals/{bundle['proposal']}.yaml")
    assert prop["revisions"][-1]["origin"]["workbook"] == imp["import"]
    assert pending.event_problems() == []


def test_workbook_tampered_identity_and_foreign_project(pending, tmp_path):
    out = tmp_path / "r.xlsx"
    pending.export_workbook(str(out), request_id="wb")
    book = openpyxl.load_workbook(out)
    ws = book["Review"]
    header = [c.value for c in ws[1]]
    ws.cell(2, header.index("hash") + 1).value = "0" * 64
    ws.cell(2, header.index("action") + 1).value = "approve"
    ws.cell(2, header.index("reviewer") + 1).value = "Rev"
    book["About"]["B2"].value = "someone-else"
    book.save(out)
    with pytest.raises(ObaiError) as e:
        pending.import_workbook(str(out), request_id="i1")
    assert e.value.code == "conflict"
    book["About"]["B2"].value = pending.config()["project_id"]
    book.save(out)
    imp = pending.import_workbook(str(out), request_id="i2")
    assert imp["summary"]["invalid"] == 1


def test_external_pack_never_quotes_restricted_sources(pending, tmp_path):
    out = tmp_path / "ext.xlsx"
    pending.export_workbook(str(out), statuses=("approved",), audience="external", request_id="x")
    text = json.dumps([[c for c in r] for r in openpyxl.load_workbook(out)["Review"].iter_rows(values_only=True)])
    assert "CANARY" not in text and "for background only" not in text
    # locators of non-quotable sources keep numbers only (no heading or sheet text)
    from obai.workbooks import WorkbooksMixin  # noqa: F401
    rev = {"evidence": [{"relation": "context", "anchor": {"source": "SRC-002", "revision": 1, "text_sha256": "x",
                                                              "locator": {"block": 3, "heading": "Secret plans"}}}]}
    rows = {r["source_id"]: r for r in pending.sources()}
    assert "Secret" not in pending._evidence_text(rev, "external", rows)
    assert "SRC-002" in text or "SRC-001" in text


def test_an_import_record_edited_after_import_is_refused(pending, tmp_path):
    import yaml
    out = tmp_path / "w.xlsx"
    pending.export_workbook(str(out), request_id="w")
    _fill(out, {"SkillBundle": {"action": "comment", "comment": "fine", "reviewer": "Rev"}})
    imp = pending.import_workbook(str(out), request_id="i")
    rel = f"reviews/imports/{imp['import']}.yaml"
    rec = yaml.safe_load(pending.store.path(rel).read_text())
    rec["rows"][0]["action"] = "reject"  # tampered between import and the signed apply
    pending.store.path(rel).write_text(yaml.safe_dump(rec, allow_unicode=True))
    pending.store.baseline()  # even if the edit were accepted as a file change, the digest no longer matches
    with pytest.raises(ObaiError) as e:
        pending.apply_import(imp["import"], None, fixture_owner(pending), request_id="a")
    assert e.value.code == "conflict"


def test_an_applied_decision_resubmitted_in_a_new_file_is_a_duplicate(pending, tmp_path):
    out = tmp_path / "w.xlsx"
    pending.export_workbook(str(out), request_id="w")
    _fill(out, {"SkillBundle": {"action": "comment", "comment": "fine", "reviewer": "Rev"}})
    imp = pending.import_workbook(str(out), request_id="i1")
    pending.apply_import(imp["import"], None, fixture_owner(pending), request_id="a1")
    copy = tmp_path / "copy.xlsx"  # the same decision, re-saved: different bytes, same row
    book = openpyxl.load_workbook(out)
    book["About"].append(["resaved", "yes"])
    book.save(copy)
    imp2 = pending.import_workbook(str(copy), request_id="i2")
    assert imp2["duplicate"] is False and imp2["summary"]["duplicate"] == 1 and imp2["summary"]["valid"] == 0
