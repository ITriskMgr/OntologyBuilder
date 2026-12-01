"""0.1.73 (BACKLOG 78): add a term by hand in the app. The engine checks what a release needs before anything is
written. Where `propose_term` (the terminal, agents) accepts the same input, the test shows it, as a control."""
import copy
import json

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient

from obai import sources as S
from obai.api import EngineState, create_app
from obai.service import ApplicationService
from obai.testing import accept_safeguards, fixture_owner
from obai.util import ObaiError

TERM = {"kind": "class", "name": "SkillBundle", "labels": {"en": "skill bundle", "fr": "lot de compétences"},
        "definitions": {"en": "A set of skill releases.", "fr": "Un ensemble de versions de compétences."}}
LINK = {**TERM, "kind": "object_property", "name": "bundlesRelease", "domain": "P-0001", "range": "P-0002"}
EV = [{"source": "SRC-001", "block": 4, "relation": "supports"}]


@pytest.fixture
def svc(tmp_path):
    return build_demo(tmp_path / "p")


def _without(d, *keys):
    return {k: v for k, v in d.items() if k not in keys}


def _refused(svc, payload, evidence=EV, code="schema_validation", text=""):
    before = (svc.store.revision(), len(svc.proposal_states()))
    with pytest.raises(ObaiError) as e:
        svc.add_term(copy.deepcopy(payload), evidence=copy.deepcopy(evidence), request_id="x")
    assert e.value.code == code and text in e.value.message, e.value
    assert (svc.store.revision(), len(svc.proposal_states())) == before  # nothing was written


def test_kinds_of_the_demo_terms(svc):
    """What the tests below rely on."""
    kinds = {s["proposal"]: (s["kind"], s["status"]) for s in svc.proposal_states()}
    assert kinds["P-0001"] == kinds["P-0002"] == ("class", "approved") and kinds["P-0003"] == ("object_property", "approved")


@pytest.mark.parametrize("payload", [TERM, {**TERM, "parent": "P-0001"}, LINK, _without(LINK, "domain", "range"),
                                     {**LINK, "parent": "P-0003"}])
def test_a_term_is_only_proposed_and_can_be_released_once_approved(svc, payload):
    events = len(svc.events())
    r = svc.add_term(payload, evidence=EV, request_id="one")
    st = svc._state_of(r["proposal"])
    assert r["status"] == st["status"] == "proposed" and st["term_id"] is None and st["group"] == "terms/core"
    assert len(svc.events()) == events  # nothing is signed
    prop = svc.store.read_yaml(f"src/proposals/{r['proposal']}.yaml")["revisions"][0]
    assert prop["payload"] == {**payload, "translation": {}} and prop["evidence"][0]["anchor"]["source"] == "SRC-001"
    owner = fixture_owner(svc)
    v = svc.group_view("terms/core")
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="approve")
    svc.build()
    rep = svc.check()
    assert rep["ok"] is True, rep["gate"]["blocking"]
    accept_safeguards(svc, owner)
    svc.set_version("0.2.0", request_id="v")
    assert svc.prepare_release()["status"] == "prepared"


def test_the_same_request_gives_the_same_answer_and_adds_nothing(svc):
    first = svc.add_term(TERM, evidence=EV, request_id="same")
    n = len(svc.proposal_states())
    assert svc.add_term(TERM, evidence=EV, request_id="same") == first and len(svc.proposal_states()) == n
    with pytest.raises(ObaiError) as e:  # a request ID of another command is never reused
        svc.add_term({**TERM, "name": "Other"}, evidence=EV, request_id="t-design")
    assert e.value.code == "conflict"


def test_an_old_revision_is_refused(svc):
    with pytest.raises(ObaiError) as e:
        svc.add_term(TERM, evidence=EV, request_id="r", expected_revision=svc.store.revision() - 1)
    assert e.value.code == "stale_revision"


def test_a_change_between_the_checks_and_the_write_is_refused(svc, monkeypatch):
    real = svc._checked_evidence

    def slow(evidence):
        out = real(evidence)
        ApplicationService(svc.store.root).propose_term(TERM, evidence=EV, request_id="meanwhile")
        return out
    monkeypatch.setattr(svc, "_checked_evidence", slow)
    with pytest.raises(ObaiError) as e:
        svc.add_term({**TERM, "name": "skillbundle"}, evidence=EV, request_id="mine")
    assert e.value.code == "stale_revision"


# (payload, evidence) refused here. propose_term also refuses MALFORMED ones since 0.1.74 (BACKLOG 87), and accepts
# the others, which can be completed later, or are only stricter here
MALFORMED = ("empty name", "class with a domain", "class with a range", "property as the parent of a class",
             "class as the parent of a property", "property as a domain", "unknown relation")
LOOSE = {
    "no evidence": (TERM, []),
    "no French label": ({**TERM, "labels": {"en": "x"}}, EV),
    "no French definition": ({**TERM, "definitions": {"en": "x"}}, EV),
    "empty French": ({**TERM, "labels": {"en": "x", "fr": "  "}}, EV),
    "empty name": ({**TERM, "name": ""}, EV),
    "name with a space": ({**TERM, "name": "Skill bundle"}, EV),
    "another language": ({**TERM, "labels": {**TERM["labels"], "de": "x"}}, EV),
    "class with a domain": ({**TERM, "domain": "P-0001"}, EV),
    "class with a range": ({**TERM, "range": "P-0001"}, EV),
    "property as the parent of a class": ({**TERM, "parent": "P-0003"}, EV),
    "class as the parent of a property": ({**LINK, "parent": "P-0001"}, EV),
    "property as a domain": ({**LINK, "domain": "P-0003"}, EV),
    "unknown relation": (TERM, [{**EV[0], "relation": "nonsense"}]),
    "evidence against it only": (TERM, [{**EV[0], "relation": "contradicts"}]),
    "the same passage twice": (TERM, EV + EV),
    "withheld text": ({**TERM, "definitions": {"en": "[withheld: x]", "fr": "x"}}, EV)}


@pytest.mark.parametrize("case", LOOSE)
def test_what_is_refused_here_and_what_the_other_way_accepts(svc, case):
    payload, evidence = LOOSE[case]
    _refused(svc, payload, evidence)
    if case in MALFORMED:
        with pytest.raises(ObaiError) as e:
            svc.propose_term(copy.deepcopy(payload), evidence=copy.deepcopy(evidence), request_id="loose")
        assert e.value.code == "schema_validation"
        return
    assert svc.propose_term(copy.deepcopy(payload), evidence=copy.deepcopy(evidence), request_id="loose")["status"] == "proposed"


@pytest.mark.parametrize("parent,code", [("P-9999", "not_found"), ("https://example.org/nowhere/X", "not_found"),
                                         (["P-0001"], "not_found"), (5, "not_found"),
                                         ("https://example.org/obuv/relatesTo", "schema_validation")])
def test_a_link_must_be_to_a_proposal_or_to_an_imported_term_of_the_right_kind(svc, parent, code):
    _refused(svc, {**TERM, "parent": parent}, code=code)


def test_a_link_can_be_to_an_imported_term(svc):
    """BACKLOG 77: the terminal could already do this."""
    pid = svc.add_term({**TERM, "parent": "https://example.org/obuv/ArtifactRevision"}, evidence=EV, request_id="a")["proposal"]
    assert svc.member_problems(svc.group_view("terms/core")["members"]) == []
    assert svc._load_proposals()[-1]["id"] == pid


def test_a_link_to_a_term_that_is_no_longer_live_is_refused(svc):
    a = svc.add_term({**TERM, "name": "ToSplit"}, evidence=EV, request_id="a")["proposal"]
    parts = [{"name": n, "labels": TERM["labels"], "definitions": TERM["definitions"]} for n in ("PartOne", "PartTwo")]
    made = svc.split_proposal(a, parts, reviewer="R", request_id="split")["into"]
    _refused(svc, {**TERM, "parent": a}, code="conflict", text="superseded")
    assert svc.add_term({**TERM, "parent": made[0]}, evidence=EV, request_id="b")["status"] == "proposed"  # control: proposed


@pytest.mark.parametrize("name", ["SKILLBUNDLE", "skillbundle", "ＳkillBundle"])
def test_a_name_that_differs_only_in_case_or_width_is_taken(svc, name):
    svc.add_term(TERM, evidence=EV, request_id="a")
    _refused(svc, {**TERM, "name": name}, code="conflict")


@pytest.mark.parametrize("name", ["Évaluation", "a", "has_part-2", "x" * 80])
def test_names_that_are_accepted(svc, name):
    r = svc.add_term({**TERM, "name": f" {name} "}, evidence=EV, request_id="n")
    assert svc._state_of(r["proposal"])["name"] == name


@pytest.mark.parametrize("name", ["1st", "-x", "_x", "x" * 81, "a/b", "a.b", "a\nb", "a\tb", "<b>", None, 5, ["x"]])
def test_names_that_are_refused(svc, name):
    _refused(svc, {**TERM, "name": name})


@pytest.mark.parametrize("payload", [
    None, [], "text", {}, {**TERM, "kind": "individual"}, {**TERM, "group": "terms/other"}, {**TERM, "translation": {}},
    {**TERM, "labels": "text"}, {**TERM, "labels": {"en": 5, "fr": "x"}}, {**TERM, "labels": {"en": "two\nlines", "fr": "x"}},
    {**TERM, "labels": {"en": "x" * 201, "fr": "x"}}, {**TERM, "definitions": {"en": "x" * 4001, "fr": "x"}}])
def test_other_badly_formed_terms_are_refused(svc, payload):
    _refused(svc, payload)


@pytest.mark.parametrize("evidence,code", [
    (None, "schema_validation"), ("SRC-001", "schema_validation"), ([5], "schema_validation"), ([{}], "schema_validation"),
    ([{**EV[0], "block": "4"}], "schema_validation"), ([{**EV[0], "block": True}], "schema_validation"),
    ([{**EV[0], "extra": 1}], "schema_validation"), ([_without(EV[0], "relation")], "schema_validation"),
    ([{**EV[0], "block": 999}], "not_found"), ([{**EV[0], "source": "SRC-999"}], "not_found"),
    ([{**EV[0], "source": ["SRC-001"]}], "schema_validation")])
def test_badly_formed_evidence_is_refused(svc, evidence, code):
    _refused(svc, TERM, evidence, code)


def test_a_heading_is_not_evidence(svc):
    heading = next(b["block"] for b in svc._blocks("SRC-001", 1) if b["kind"] == "heading")
    _refused(svc, TERM, [{**EV[0], "block": heading}], "not_found")


def test_a_definition_can_have_several_lines(svc):
    r = svc.add_term({**TERM, "definitions": {"en": "One.\nTwo.", "fr": "Un.\nDeux."}}, evidence=EV, request_id="d")
    assert svc.store.read_yaml(f"src/proposals/{r['proposal']}.yaml")["revisions"][0]["payload"]["definitions"]["en"] == "One.\nTwo."


# ---- passages

def test_passages_of_a_quotable_source_have_their_text_and_no_headings(svc):
    p = svc.source_passages("SRC-001")
    usable = [b for b in svc._blocks("SRC-001", 1) if b["kind"] != "heading" and b["text"].strip()]
    assert p["quotable"] is True and p["total"] == len(usable) == len(p["items"]) and "fictional" in json.dumps(p)
    assert [i["block"] for i in p["items"]] == [b["block"] for b in usable]
    assert all(i["text"] and i["locator"]["block"] == i["block"] for i in p["items"])


def test_pages_and_search(svc):
    every = [i["block"] for i in svc.source_passages("SRC-001")["items"]]
    pages = [svc.source_passages("SRC-001", offset=o, limit=2) for o in range(0, len(every), 2)]
    assert [i["block"] for pg in pages for i in pg["items"]] == every and all(len(pg["items"]) <= 2 for pg in pages)
    hit = svc.source_passages("SRC-001", q="FICTIONAL")
    assert 1 <= hit["total"] < len(every) and all("fictional" in i["text"].lower() for i in hit["items"])
    assert svc.source_passages("SRC-001", q="nowhere-in-it")["total"] == 0
    assert svc.source_passages("SRC-001", offset=-5, limit=9999)["limit"] == 50
    assert svc.source_passages("SRC-001", offset=9999)["items"] == []


def test_a_long_passage_is_cut(svc, monkeypatch):
    real = svc._blocks("SRC-001", 1)
    monkeypatch.setattr(svc, "_blocks", lambda sid, rev: [{**b, "text": b["text"] + "x" * 5000} for b in real])
    items = svc.source_passages("SRC-001")["items"]
    assert items and all(len(i["text"]) == 600 and i["cut"] for i in items)


def _words(svc, sid):
    """Every word of the source's text, and of its headings."""
    out = set()
    for b in svc._blocks(sid, 1):
        for text in [b["text"], *(b.get("heading_path") or [])]:
            out |= {w.strip(".,;:/()'\"").lower() for w in text.split() if len(w.strip(".,;:/()'\"")) > 5}
    return out


def test_a_source_that_may_not_be_quoted_shows_only_where_its_passages_are(svc):
    row = next(r for r in svc.sources() if r["source_id"] == "SRC-002")
    assert not S.is_quotable(row)
    words = _words(svc, "SRC-002")
    p = svc.source_passages("SRC-002")
    assert p["quotable"] is False and p["total"] == len(p["items"]) > 0 and len(words) > 5
    assert all(set(i) == {"block", "language", "locator"} and all(type(v) is int for v in i["locator"].values()) for i in p["items"])
    assert not [w for w in words if w in json.dumps(p, ensure_ascii=False).lower()]
    assert [w for w in _words(svc, "SRC-001") if w in json.dumps(svc.source_passages("SRC-001"), ensure_ascii=False).lower()]  # control
    # a search must not tell whether a word is in it
    assert svc.source_passages("SRC-002", q=sorted(words)[0]) == svc.source_passages("SRC-002", q="nowhere-in-it") == p


@pytest.mark.parametrize("rights,confidential,quotable", [
    ("reusable", False, True), ("quote-limited", False, True), ("identifiers-only", False, False), ("private", False, False),
    ("unknown", False, False), ("reusable", True, False), ("quote-limited", True, False)])
def test_text_is_shown_only_with_the_right_to_quote_and_never_when_confidential(svc, tmp_path, rights, confidential, quotable):
    f = tmp_path / "mine.md"
    f.write_text("# Title\n\nMADE-UP-PASSAGE here.\n")
    sid = svc.register_source(str(f), title="Mine", rights=rights, confidential=confidential, authority="primary",
                              request_id="mine")["source"]
    p = svc.source_passages(sid)
    assert p["quotable"] is quotable and p["total"] == 1 and ("MADE-UP-PASSAGE" in json.dumps(p)) is quotable
    r = svc.add_term(TERM, evidence=[{"source": sid, "block": p["items"][0]["block"], "relation": "supports"}], request_id="t")
    assert "MADE-UP-PASSAGE" not in (svc.store.root / f"src/proposals/{r['proposal']}.yaml").read_text()  # a pointer only


@pytest.mark.parametrize("change", ["changed", "deleted"])
def test_a_source_that_changed_or_disappeared_cannot_be_used(svc, tmp_path, change):
    f = tmp_path / "mine.md"
    f.write_text("First text.\n")
    sid = svc.register_source(str(f), title="Mine", rights="reusable", confidential=False, authority="primary",
                              request_id="mine")["source"]
    block = svc.source_passages(sid)["items"][0]["block"]  # control
    f.write_text("Another text.\n") if change == "changed" else f.unlink()
    with pytest.raises(ObaiError) as e:
        svc.source_passages(sid)
    assert e.value.code == "missing_dependency" and sid in e.value.message
    _refused(svc, TERM, [{"source": sid, "block": block, "relation": "supports"}], "missing_dependency")


def test_the_apps_routes(svc, tmp_path):
    token = "t" * 48
    c = TestClient(create_app(EngineState(tmp_path / "ws", svc.store.root, token)))
    assert c.get("/api/sources/SRC-001/passages").status_code == 401
    assert c.post("/api/terms", json={}).status_code == 401
    c.headers["authorization"] = f"Bearer {token}"
    p = c.get("/api/sources/SRC-001/passages?offset=1&limit=2&q=a").json()
    assert p["offset"] == 1 and len(p["items"]) <= 2
    assert c.get("/api/sources/SRC-999/passages").status_code == 404
    body = {"payload": TERM, "evidence": EV, "request_id": "api", "expected_revision": svc.store.revision()}
    r = c.post("/api/terms", json=body)
    assert r.status_code == 200 and r.json()["status"] == "proposed", r.text
    assert c.post("/api/terms", json=body).json() == r.json()
    prop = ApplicationService(svc.store.root).store.read_yaml(f"src/proposals/{r.json()['proposal']}.yaml")
    assert "app" in json.dumps({k: v for k, v in prop["revisions"][0].items() if k not in ("payload", "evidence")})
    bad = c.post("/api/terms", json={"payload": {**TERM, "name": "Other"}, "evidence": [], "request_id": "api2"})
    assert bad.status_code == 422 and bad.json()["error"] == "schema_validation"
