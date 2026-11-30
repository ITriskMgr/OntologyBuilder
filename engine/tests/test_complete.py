"""0.1.74 (BACKLOG 87): nothing incomplete is signed or approved, because an approval creates a permanent address.
Each refusal has a way out, and each way out is tried here up to a passing quality check. `_store` writes a proposal
as a model run or an earlier version could have left it."""
import copy
import json
import subprocess
import sys

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient
from softkey import SoftKey
from test_api import accept_requirements, decide, design_params, enroll, group_params

from obai import cli
from obai.api import EngineState, create_app
from obai.mcp_server import McpServer
from obai.service import ApplicationService
from obai.terms import release_problems
from obai.testing import fixture_owner
from obai.util import ObaiError

TERM = {"kind": "class", "name": "SkillBundle", "labels": {"en": "skill bundle", "fr": "lot de compétences"},
        "definitions": {"en": "A set of skill releases.", "fr": "Un ensemble de versions de compétences."}}
LINK = {**TERM, "kind": "object_property", "name": "bundlesRelease"}
EV = [{"source": "SRC-001", "block": 4, "relation": "supports"}]


@pytest.fixture
def svc(tmp_path):
    return build_demo(tmp_path / "p")


def _store(svc, payload, evidence=EV, rid="stored"):
    def fn(tx):
        pid = f"P-{len(svc._load_proposals()) + 1:04d}"
        prop = {"id": pid, "group": "terms/core", "revisions": []}
        svc._add_revision(prop, {"translation": {}, **copy.deepcopy(payload)}, svc._anchored(evidence), {"run": "RUN-0001"})
        tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
        return pid
    return svc.mutate("test.store", rid, None, fn)


def _approve(svc, rid="approve"):
    v = svc.group_view("terms/core")
    return svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t", request_id=rid)


def _state(svc):
    return len(svc.events()), [r["id"] for r in svc.ids()], svc.store.revision()


def _refused(svc, *texts):
    before = _state(svc)
    with pytest.raises(ObaiError) as e:
        _approve(svc, "refused")
    assert e.value.code == "schema_validation" and all(t in e.value.message for t in texts), e.value.message
    assert _state(svc) == before  # no event, no new address
    return e.value.details["problems"]


def _check_ok(svc):
    svc.build()
    rep = svc.check()
    assert rep["ok"] is True, rep["gate"]["blocking"]


# case: (payload, evidence, expected problem, the way out)
CASES = {
    "no evidence": (TERM, [], ("missing", "evidence"), "evidence"),
    "no French label": ({**TERM, "labels": {"en": "x"}}, EV, ("missing", "labels.fr"), {"labels": {"fr": "x"}}),
    "blank French definition": ({**TERM, "definitions": {"en": "x", "fr": "  "}}, EV, ("missing", "definitions.fr"),
                                {"definitions": {"fr": "x"}}),
    "no English label": ({**TERM, "labels": {"fr": "x"}}, EV, ("missing", "labels.en"), {"labels": {"en": "x"}}),
    "class with a domain": ({**TERM, "domain": "P-0001"}, EV, ("not_for_class", "domain"), {"domain": None}),
    "class with a range": ({**TERM, "range": "P-0001"}, EV, ("not_for_class", "range"), {"range": ""}),
    "property as a class's parent": ({**TERM, "parent": "P-0003"}, EV, ("wrong_kind", "parent"), {"parent": "P-0001"}),
    "class as a property's parent": ({**LINK, "parent": "P-0001"}, EV, ("wrong_kind", "parent"), {"parent": None}),
    "property as a domain": ({**LINK, "domain": "P-0003"}, EV, ("wrong_kind", "domain"), {"domain": "P-0001"}),
    "unknown parent": ({**TERM, "parent": "P-9999"}, EV, ("unknown", "parent"), {"parent": None}),
    "a link that is not text": ({**TERM, "parent": ["P-0001"]}, EV, ("unknown", "parent"), {"parent": None}),
    "empty name": ({**TERM, "name": " "}, EV, ("missing", "name"), "reject")}


@pytest.mark.parametrize("case", CASES)
def test_an_incomplete_term_is_refused_before_it_gets_an_address_and_can_be_put_right(svc, case):
    payload, evidence, (code, field), way_out = CASES[case]
    pid = _store(svc, payload, evidence)
    problems = _refused(svc, "nothing was approved", pid)
    assert [(p["proposal"], p["code"], p["field"]) for p in problems] == [(pid, code, field)]
    assert svc.group_view("terms/core")["problems"] == problems
    if way_out == "evidence":
        assert svc.add_evidence(pid, EV, request_id="fix")["status"] == "proposed"
    elif way_out == "reject":
        st = svc._state_of(pid)
        svc.reject_proposals([{"proposal": pid, "revision": st["latest_revision"], "hash": st["latest_hash"]}], "no name",
                             fixture_owner(svc), request_id="fix")
        assert svc.group_view("terms/core")["members"] == [] and svc._state_of(pid)["status"] == "rejected"
        _check_ok(svc)
        return
    else:
        svc.revise_proposal(pid, way_out, request_id="fix")
    assert svc.group_view("terms/core")["problems"] == []
    assert _approve(svc)["approved"] == [pid]
    _check_ok(svc)


def test_every_problem_of_every_member_is_listed(svc):
    a = _store(svc, {**TERM, "labels": {}, "domain": "P-0001"}, [], "a")
    b = _store(svc, {**LINK, "parent": "P-9999"}, EV, "b")
    found = {(p["proposal"], p["code"], p["field"]) for p in _refused(svc, a, b)}
    assert found == {(a, "missing", "labels.en"), (a, "missing", "labels.fr"), (a, "missing", "evidence"),
                     (a, "not_for_class", "domain"), (b, "unknown", "parent")}


def test_after_the_bad_member_is_rejected_the_others_can_be_approved(svc):
    good = svc.add_term(TERM, evidence=EV, request_id="good")["proposal"]
    bad = _store(svc, {**LINK, "domain": "P-0003"})
    _refused(svc, bad)
    st = svc._state_of(bad)
    svc.reject_proposals([{"proposal": bad, "revision": st["latest_revision"], "hash": st["latest_hash"]}], "wrong",
                         fixture_owner(svc), request_id="reject")
    assert _approve(svc)["approved"] == [good]
    _check_ok(svc)


def test_complete_terms_that_the_form_would_refuse_can_still_be_approved(svc):
    """As from a model run: a context passage only, a name with a space, and a parent that a locked import declares."""
    _store(svc, {**TERM, "name": "Skill bundle", "parent": "https://example.org/obuv/ArtifactRevision"},
           [{**EV[0], "relation": "context"}])
    assert svc.group_view("terms/core")["problems"] == []
    _approve(svc)
    _check_ok(svc)


def _fix(svc, pid, change, code):
    """Listed and refused with its earlier error code; nothing is recorded; the way out works up to a passing check."""
    (problem,) = svc.group_view("terms/core")["problems"]
    before = _state(svc)
    with pytest.raises(ObaiError) as e:
        _approve(svc, "refused")
    assert e.value.code == code and e.value.details == {"problems": [problem]} and _state(svc) == before
    svc.revise_proposal(pid, change, request_id="fix")
    assert svc.group_view("terms/core")["problems"] == []
    _approve(svc)
    _check_ok(svc)
    return problem, e.value.message


def test_an_external_link_that_no_import_declares_is_listed_and_can_be_removed(svc):
    pid = _store(svc, {**TERM, "parent": "https://example.org/nowhere/X"})
    problem, text = _fix(svc, pid, {"parent": None}, "missing_dependency")
    assert (problem["code"], problem["field"], problem["target"]) == ("undeclared", "parent", "https://example.org/nowhere/X")
    assert "not declared in any locked import" in text


def test_a_link_to_a_rejected_term_is_listed_and_can_be_removed(svc):
    """Rejecting a term is a way out, but another term of the group may point to it."""
    parent = svc.add_term(TERM, evidence=EV, request_id="parent")["proposal"]
    child = svc.add_term({**TERM, "name": "SmallBundle", "parent": parent}, evidence=EV, request_id="child")["proposal"]
    assert svc.group_view("terms/core")["problems"] == []  # control: both can be approved together
    st = svc._state_of(parent)
    svc.reject_proposals([{"proposal": parent, "revision": st["latest_revision"], "hash": st["latest_hash"]}], "no",
                         fixture_owner(svc), request_id="reject")
    problem, _ = _fix(svc, child, {"parent": None}, "missing_dependency")
    assert (problem["proposal"], problem["code"], problem["field"], problem["target"]) == (child, "not_approved", "parent", parent)


def test_a_link_to_a_term_of_another_group_waits_for_its_approval(svc):
    other = svc.propose_term({**TERM, "name": "Other"}, evidence=EV, group="terms/other", request_id="other")["proposal"]
    _store(svc, {**TERM, "parent": other})
    assert [p["code"] for p in svc.group_view("terms/core")["problems"]] == ["not_approved"]
    v = svc.group_view("terms/other")
    svc.approve_group("terms/other", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t", request_id="o")
    assert svc.group_view("terms/core")["problems"] == []
    _approve(svc)
    _check_ok(svc)


def test_withheld_text_is_listed_and_can_be_replaced(svc):
    pid = _store(svc, {**TERM, "definitions": {"en": "[withheld: from a source]", "fr": "Un lot."}})
    problem, text = _fix(svc, pid, {"definitions": {"en": "A bundle."}}, "conflict")
    assert (problem["code"], problem["field"]) == ("withheld", "definitions.en") and "withheld text" in text


def test_an_incomplete_term_gives_the_error_code_when_there_are_other_problems_too(svc):
    _store(svc, {**TERM, "parent": "https://example.org/nowhere/X"}, EV, "a")
    _store(svc, {**TERM, "name": "Second"}, [], "b")
    assert [p["code"] for p in _refused(svc, "locked import", "no evidence")] == ["undeclared", "missing"]


def test_imports_are_read_only_when_a_link_needs_them(svc, monkeypatch):
    def read(self):
        raise AssertionError("read")
    monkeypatch.setattr(ApplicationService, "declared_external_iris", read)
    svc.add_term(TERM, evidence=EV, request_id="t")
    assert svc.group_view("terms/core")["problems"] == []
    _store(svc, {**TERM, "name": "Second", "parent": "https://example.org/nowhere/X"})
    with pytest.raises(AssertionError):  # control
        svc.group_view("terms/core")


def test_a_change_to_an_approved_term_is_checked_too(svc):
    svc.revise_proposal("P-0001", {"definitions": {"fr": " "}}, request_id="blank")
    assert svc._state_of("P-0001")["status"] == "changed-after-approval"
    _refused(svc, "P-0001")
    svc.revise_proposal("P-0001", {"definitions": {"fr": "Une révision."}}, request_id="text")
    _approve(svc)
    _check_ok(svc)


def test_a_term_approved_without_evidence_by_an_earlier_version_can_be_repaired(svc, monkeypatch):
    """Before this, nothing could unblock the project; deprecation did not help either (control)."""
    pid = _store(svc, TERM, [])
    with monkeypatch.context() as m:
        m.setattr(ApplicationService, "require_complete", lambda self, members: None)  # as before 0.1.74
        _approve(svc, "old")
    svc.build()
    assert svc.check()["gate"]["blocking"] == ["QA-SHACL-01"]  # control
    address = svc._state_of(pid)["term_id"]
    assert svc.add_evidence(pid, EV, request_id="add")["revision"] == 2
    assert svc._state_of(pid)["status"] == "changed-after-approval"
    _approve(svc, "again")
    assert svc._state_of(pid)["term_id"] == address  # the same address
    _check_ok(svc)


# ---- nothing is signed for a group that would be refused

def test_the_app_never_asks_for_a_signature_for_an_incomplete_group(tmp_path):
    """Through the app's routes, with a software test key: refused at the statement, before the key is used."""
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    token = "t" * 48
    c = TestClient(create_app(EngineState(tmp_path / "ws", svc.store.root, token)))
    c.headers["authorization"] = f"Bearer {token}"
    key = SoftKey()
    assert enroll(c, key).status_code == 200
    pid = _store(svc, {**TERM, "labels": {"en": "x"}}, [])
    asked = []
    real = key.sign
    key.sign = lambda *a, **k: asked.append(1) or real(*a, **k)
    accept_requirements(c, key)
    assert decide(c, key, "design", "ad", **design_params(c)).status_code == 200
    assert asked  # control: a signature that is asked for is seen
    asked.clear()
    before = _state(svc)
    shown = c.get("/api/review/terms/core").json()
    assert {(p["proposal"], p["field"]) for p in shown["problems"]} == {(pid, "labels.fr"), (pid, "evidence")}
    r = c.post("/api/owner/statement", json={"kind": "group", **group_params(c)})
    assert r.status_code == 422 and {p["code"] for p in r.json()["details"]["problems"]} == {"missing"}, r.text
    assert asked == [] and _state(svc) == before
    # once it is complete, the same steps ask for the signature and approve all five terms
    svc.revise_proposal(pid, {"labels": {"fr": "x"}}, request_id="fr")
    svc.add_evidence(pid, EV, request_id="ev")
    r = decide(c, key, "group", "ag", **group_params(c))
    assert r.status_code == 200 and asked and len(r.json()["approved"]) == 5, r.text


def test_the_terminal_refuses_before_it_asks_for_a_confirmation(svc, monkeypatch, capsys):
    pid = _store(svc, TERM, [])
    monkeypatch.setattr(cli, "confirm_on_terminal", lambda *a: pytest.fail("the owner was asked to confirm"))
    assert cli.main(["--project", str(svc.store.root), "review", "approve", "terms/core"]) == 2
    assert pid in capsys.readouterr().err


def test_the_problems_are_not_part_of_what_is_signed(svc, monkeypatch):
    svc.add_term(TERM, evidence=EV, request_id="t")
    digest = svc.group_view("terms/core")["approval_digest"]
    monkeypatch.setattr(ApplicationService, "member_problems", lambda self, members: [{"proposal": "P-0005"}])
    v = svc.group_view("terms/core")
    assert v["problems"] and v["approval_digest"] == digest


def test_members_that_do_not_match_what_is_stored_are_left_to_the_approval(svc):
    for members in ([{"proposal": "P-9999", "revision": 1}], [{"proposal": "P-0001", "revision": 99}],
                    [{"proposal": "P-0001", "revision": "1"}], [{}]):
        assert svc.member_problems(members) == []


# ---- proposals

@pytest.mark.parametrize("change", [
    {"name": ""}, {"name": "  "}, {"name": None}, {"name": 5}, {"name": "x" * 201}, {"name": "two\nlines"},
    {"labels": "text"}, {"labels": None}, {"labels": {"en": 5}}, {"definitions": ["x"]}, {"definitions": {"en": None}},
    {"domain": "P-0001"}, {"range": "P-0001"}, {"parent": "P-0003"}, {"parent": "P-9999"}, {"parent": ["P-0001"]}])
def test_malformed_terms_cannot_be_proposed(svc, change):
    before = _state(svc)
    with pytest.raises(ObaiError) as e:
        svc.propose_term({**TERM, **change}, evidence=EV, request_id="x")
    assert e.value.code == "schema_validation" and _state(svc) == before


@pytest.mark.parametrize("evidence", [["SRC-001"], [{}], [{"source": "SRC-001"}], [{**EV[0], "block": "4"}],
                                      [{**EV[0], "block": True}], [{**EV[0], "relation": "nonsense"}]])
def test_malformed_evidence_cannot_be_proposed(svc, evidence):
    with pytest.raises(ObaiError) as e:
        svc.propose_term(TERM, evidence=evidence, request_id="x")
    assert e.value.code == "schema_validation"


def test_an_incomplete_term_can_still_be_proposed_and_completed_later(svc):
    r = svc.propose_term({**TERM, "labels": {"en": "x"}, "definitions": {"en": "x"}}, request_id="x")
    assert {p["field"] for p in svc.group_view("terms/core")["problems"]} == {"labels.fr", "definitions.fr", "evidence"}
    svc.revise_proposal(r["proposal"], {"labels": {"fr": "x"}, "definitions": {"fr": "x"}}, request_id="fr")
    svc.add_evidence(r["proposal"], EV, request_id="ev")
    _approve(svc)
    _check_ok(svc)


@pytest.mark.parametrize("change", [{"domain": "P-0001"}, {"parent": "P-0003"}, {"parent": "P-9999"}, {"parent": 5},
                                    {"labels": "text"}, {"labels": {"fr": 5}}, {"definitions": None}])
def test_a_revision_cannot_make_a_term_malformed(svc, change):
    before = _state(svc)
    with pytest.raises(ObaiError) as e:
        svc.revise_proposal("P-0001", change, request_id="x")
    assert e.value.code == "schema_validation" and _state(svc) == before


def test_older_content_does_not_stop_the_repair_of_another_field(svc):
    pid = _store(svc, {**TERM, "domain": "P-0001", "parent": "P-9999", "labels": {"en": "x"}})
    svc.revise_proposal(pid, {"labels": {"fr": "x"}}, request_id="1")
    svc.revise_proposal(pid, {"domain": None}, request_id="2")
    assert svc.revise_proposal(pid, {"parent": ""}, request_id="3")["revision"] == 4
    payload = svc.store.read_yaml(f"src/proposals/{pid}.yaml")["revisions"][-1]["payload"]
    assert "domain" not in payload and "parent" not in payload and svc.group_view("terms/core")["problems"] == []


def test_agents_get_the_same_refusal(svc):
    srv = McpServer(str(svc.store.root))

    def call(payload):
        r = srv.handle({"id": 1, "method": "tools/call",
                        "params": {"name": "propose_term", "arguments": {"payload": payload, "evidence": EV}}})["result"]
        return r["isError"], json.loads(r["content"][0]["text"])
    failed, out = call({**TERM, "domain": "P-0001"})
    assert failed and out["error"] == "schema_validation" and "cannot have a domain" in out["message"]
    assert call(TERM)[0] is False  # control


# ---- evidence for an existing proposal

def test_added_evidence_is_a_new_revision_and_signs_nothing(svc):
    events = len(svc.events())
    before = svc.store.read_yaml("src/proposals/P-0001.yaml")["revisions"]
    block = next(i["block"] for i in svc.source_passages("SRC-001")["items"]
                 if i["block"] not in {e["anchor"]["locator"]["block"] for e in before[-1]["evidence"]})
    new = [{"source": "SRC-001", "block": block, "relation": "contradicts"}]
    r = svc.add_evidence("P-0001", new, by="me", request_id="one")
    after = svc.store.read_yaml("src/proposals/P-0001.yaml")["revisions"]
    assert after[:-1] == before and r == {"proposal": "P-0001", "revision": len(after), "status": "proposed"}
    assert after[-1]["payload"] == before[-1]["payload"] and after[-1]["evidence"][:-1] == before[-1]["evidence"]
    assert after[-1]["evidence"][-1]["relation"] == "contradicts" and after[-1]["origin"] == {"evidence": "me"}
    assert svc._state_of("P-0001")["status"] == "changed-after-approval" and len(svc.events()) == events
    assert svc.add_evidence("P-0001", new, by="me", request_id="one") == r  # repeated
    assert svc.add_evidence("P-0001", new, request_id="two")["status"] == "unchanged"


@pytest.mark.parametrize("pid,evidence,code", [
    ("P-9999", EV, "not_found"), ("../x", EV, "schema_validation"), ("P-0001", [], "schema_validation"),
    ("P-0001", None, "schema_validation"), ("P-0001", EV + EV, "schema_validation"),
    ("P-0001", [{**EV[0], "block": 999}], "not_found"), ("P-0001", [{**EV[0], "source": "SRC-999"}], "not_found"),
    ("P-0001", [{**EV[0], "relation": "nonsense"}], "schema_validation")])
def test_evidence_that_cannot_be_added(svc, pid, evidence, code):
    before = _state(svc)
    with pytest.raises(ObaiError) as e:
        svc.add_evidence(pid, evidence, request_id="x")
    assert e.value.code == code and _state(svc) == before


def test_evidence_cannot_be_added_to_a_proposal_that_is_no_longer_live(svc):
    pid = svc.add_term(TERM, evidence=EV, request_id="t")["proposal"]
    st = svc._state_of(pid)
    svc.reject_proposals([{"proposal": pid, "revision": st["latest_revision"], "hash": st["latest_hash"]}], "no",
                         fixture_owner(svc), request_id="r")
    with pytest.raises(ObaiError) as e:
        svc.add_evidence(pid, [{**EV[0], "block": 5}], request_id="x")
    assert e.value.code == "conflict" and "rejected" in e.value.message


def test_a_change_between_the_checks_and_the_write_is_refused(svc, monkeypatch):
    real = svc._anchored

    def slow(evidence):
        out = real(evidence)
        ApplicationService(svc.store.root).revise_proposal("P-0001", {"labels": {"en": "meanwhile"}}, request_id="meanwhile")
        return out
    monkeypatch.setattr(svc, "_anchored", slow)
    with pytest.raises(ObaiError) as e:
        svc.add_evidence("P-0001", [{**EV[0], "relation": "context"}], request_id="x")
    assert e.value.code == "stale_revision"


def test_the_apps_route_for_evidence(svc, tmp_path):
    token = "t" * 48
    pid = _store(svc, TERM, [])
    c = TestClient(create_app(EngineState(tmp_path / "ws", svc.store.root, token)))
    assert c.post(f"/api/proposals/{pid}/evidence", json={}).status_code == 401
    c.headers["authorization"] = f"Bearer {token}"
    r = c.post(f"/api/proposals/{pid}/evidence", json={"evidence": EV, "request_id": "e"})
    assert r.status_code == 200 and r.json()["revision"] == 2 and c.get("/api/review/terms/core").json()["problems"] == []
    assert c.post(f"/api/proposals/{pid}/evidence", json={"evidence": [], "request_id": "e2"}).status_code == 422


def test_the_terminal_can_add_evidence_and_remove_a_link(svc):
    def run(*args):
        r = subprocess.run([sys.executable, "-m", "obai.cli", "--project", str(svc.store.root), "--json", *args],
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr
    pid = _store(svc, {**TERM, "domain": "P-0001", "parent": "P-9999"}, [])
    assert run("proposal", "evidence", pid, "--evidence", "SRC-001")[0] == 2
    assert run("proposal", "revise", pid, "--clear", "domain", "--domain", "P-0001")[0] == 2
    assert run("proposal", "evidence", pid, "--evidence", "SRC-001:4", "--evidence", "SRC-001:5:context")[0] == 0
    code, out, err = run("proposal", "revise", pid, "--clear", "domain", "--clear", "parent")
    assert code == 0 and json.loads(out)["status"] == "proposed", err
    fresh = ApplicationService(svc.store.root)
    evidence = fresh.store.read_yaml(f"src/proposals/{pid}.yaml")["revisions"][-1]["evidence"]
    assert [e["relation"] for e in evidence] == ["supports", "context"] and fresh.group_view("terms/core")["problems"] == []
    _approve(fresh)
    _check_ok(fresh)


# ---- the rule itself

def test_the_rule_on_each_problem_and_on_complete_terms():
    kinds = {"P-1": "class", "P-2": "object_property"}

    def codes(payload, evidence=(1,), langs=("en", "fr")):
        return [(p["code"], p["field"]) for p in release_problems(payload, list(evidence), list(langs), kinds)]
    link = {**TERM, "kind": "object_property"}
    assert codes(TERM) == codes({**TERM, "parent": "P-1"}) == codes({**TERM, "parent": ""}) == codes(link) == []
    assert codes({**link, "parent": "P-2", "domain": "P-1", "range": "P-1"}) == []
    assert codes({**link, "domain": "https://example.org/x", "range": "http://example.org/y"}) == []
    assert codes({**TERM, "domain": "https://example.org/x"}) == [("not_for_class", "domain")]
    assert codes({**TERM, "parent": "P-1"}, ()) == [("missing", "evidence")]
    assert codes(TERM, langs=("en", "fr", "de")) == [("missing", "labels.de"), ("missing", "definitions.de")]
    assert codes({**TERM, "labels": "x"}) == [("missing", "labels.en"), ("missing", "labels.fr")]
    assert codes({**TERM, "kind": "individual"}) == [("kind", "kind")]
    assert codes({}) == [("kind", "kind"), ("missing", "name"), ("missing", "labels.en"), ("missing", "labels.fr"),
                         ("missing", "definitions.en"), ("missing", "definitions.fr")]


def test_the_demo_project_has_no_problem(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    view = svc.group_view("terms/core")
    assert len(view["members"]) == 4 and view["problems"] == []
