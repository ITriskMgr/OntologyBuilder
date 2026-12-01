"""BACKLOG 102: what is saved reads back exactly as it was signed. U+0085 (an old line break, which pasted text can
contain) became a newline, so a valid decision no longer matched its signature, and every later build was refused."""
import random

import pytest
import yaml
from conftest import build_demo
from softkey import SoftKey, approve_group, sign_flow, sign_safeguards

from obai import governance, util
from obai.util import ObaiError, dump_yaml, load_yaml

NEL = "Use the other\x85term."


@pytest.fixture
def signed(tmp_path):
    """No fixture owner: every decision has a real signature, by a software stand-in for the owner's key."""
    svc, key = build_demo(tmp_path / "p", approve=False, fixture=False), SoftKey()
    sign_flow(svc, key)
    sign_safeguards(svc, key)
    return svc, key


def _deprecate(svc, key, note, rid="d"):
    st = svc.statement_for("deprecate", term="OB_0000001", replacement="OB_0000002", note=note)
    return svc.deprecate_term("OB_0000001", note, "OB_0000002", signature=key.sign(st["statement"].encode()),
                              prev=st["prev"], request_id=rid)


def test_a_signed_note_with_this_character_stays_valid(signed):
    svc, key = signed
    event = _deprecate(svc, key, NEL)["event"]
    assert svc.event_problems() == []
    assert load_yaml(svc.store.path(f"reviews/events/{event}.yaml"))["note"] == NEL
    assert svc.prepare_release()["status"] == "prepared"


def test_a_signed_rejection_with_this_character_stays_valid(signed):
    svc, key = signed
    pid = svc.propose_term({"kind": "class", "name": "Unwanted", "labels": {"en": "x", "fr": "x"},
                            "definitions": {"en": "x", "fr": "x"}}, request_id="p")["proposal"]
    s = svc._state_of(pid)
    members = [{"proposal": pid, "revision": s["latest_revision"], "hash": s["latest_hash"]}]
    st = svc.statement_for("reject", members=members, reason=NEL)
    svc.reject_proposals(members, NEL, signature=key.sign(st["statement"].encode()), prev=st["prev"], request_id="r")
    assert svc.event_problems() == [] and svc._state_of(pid)["status"] == "rejected"
    assert svc.build()


def test_an_approved_term_with_this_character_stays_valid(signed):
    """Its hash was made before it was saved, so it no longer matched after the approval."""
    svc, key = signed
    svc.revise_proposal("P-0001", {"labels": {"en": "agent\x85revision"}, "definitions": {"fr": "Une\x85révision."}},
                        request_id="r")
    approve_group(svc, key, "g")
    assert svc.event_problems() == []
    assert svc.build()["approved_terms"] >= 3


def test_texts_read_back_exactly_and_the_others_keep_their_bytes():
    chars = list("ab :#-?!&*|>%@`'\"{}[],\\\t\n\r~=.0\x00\x07\x1b\x7f\x80\x85\x9f\xa0\xad\u2028\u2029\ufeff\ufffd") \
        + ["é", "e\u0301", "\U0001f642", "null", "true", "1e3", "---", "\n\n", "  "]
    rng, special = random.Random(7), 0
    for i in range(4000):
        s = "".join(rng.choice(chars) for _ in range(rng.randint(1, 12) if i % 10 else 100))
        obj = {"note": s, "list": [s, {"en": s}]}
        data = dump_yaml(obj)
        assert yaml.load(data.decode("utf-8"), Loader=util._YAML_LOADER) == obj, ascii(s)
        assert yaml.safe_load(data.decode("utf-8")) == obj, ascii(s)
        if "\x85" in s:
            special += 1
        else:
            assert data == yaml.safe_dump(obj, sort_keys=True, allow_unicode=True, default_flow_style=False).encode("utf-8")
    assert special > 100


def test_a_decision_that_would_not_be_saved_exactly_is_refused_before_it_is_signed(signed, monkeypatch):
    """A second guard, for any other text that the file format would change (none is known)."""
    svc, key = signed

    def old(obj):
        return yaml.safe_dump(obj, sort_keys=True, allow_unicode=True, default_flow_style=False).encode("utf-8")
    good = svc.statement_for("deprecate", term="OB_0000001", replacement=None, note=NEL)
    before = (svc.store.revision(), svc.chain_head())
    monkeypatch.setattr(governance, "dump_yaml", old)
    with pytest.raises(ObaiError) as e:
        svc.statement_for("deprecate", term="OB_0000001", replacement=None, note=NEL)
    assert e.value.code == "schema_validation" and "cannot be saved exactly" in e.value.message
    with pytest.raises(ObaiError) as e:  # and again before it is recorded
        svc.deprecate_term("OB_0000001", NEL, None, signature=key.sign(good["statement"].encode()), prev=good["prev"],
                           request_id="x")
    assert e.value.code == "schema_validation" and (svc.store.revision(), svc.chain_head()) == before
    assert svc.statement_for("deprecate", term="OB_0000001", replacement=None, note="Fine.")  # control


# ---------------------------------------------------------------- content that does not match its recorded hash
def _saved_by_an_older_version(svc, pid):
    """Its hash was made for a text with U+0085, and the file has a newline there. (An outside edit does not lead to
    this: `reconcile` already refuses a hash that does not match, as checked below.)"""
    path = svc.store.path(f"src/proposals/{pid}.yaml")
    prop = load_yaml(path)
    last = prop["revisions"][-1]
    last["payload"]["labels"]["en"] = "agent\x85revision"
    last["hash"] = svc._rev_hash(last["payload"], last["evidence"])
    path.write_bytes(yaml.safe_dump(prop, sort_keys=True, allow_unicode=True, default_flow_style=False).encode("utf-8"))
    assert load_yaml(path)["revisions"][-1]["payload"]["labels"]["en"] != "agent\x85revision"
    with pytest.raises(ObaiError, match="broken revision hashes"):
        svc.reconcile(request_id=f"reconcile-{pid}")
    svc.store.baseline()  # as if OntologyBuilder had written it


def test_content_that_does_not_match_its_hash_is_listed_before_a_signature_and_can_be_saved_again(tmp_path):
    svc, key = build_demo(tmp_path / "p", approve=False, fixture=False), SoftKey()
    sign_flow(svc, key, group=False)
    sign_safeguards(svc, key)
    _saved_by_an_older_version(svc, "P-0001")
    v = svc.group_view("terms/core")
    assert [(x["proposal"], x["code"], x["field"]) for x in v["problems"]] == [("P-0001", "mismatch", "content")]
    before = (svc.store.revision(), svc.chain_head())
    with pytest.raises(ObaiError) as e:  # no statement, so nothing to sign
        svc.statement_for("group", group="terms/core", members=v["members"], design_digest=v["design"]["digest"])
    assert e.value.code == "conflict" and "save it again as a new revision" in e.value.message
    assert (svc.store.revision(), svc.chain_head()) == before
    r = svc.revise_proposal("P-0001", {"labels": {}}, request_id="again")  # what "Save it again" sends
    assert r["status"] == "proposed" and r["revision"] == 2
    assert svc._load_proposals()[0]["revisions"][-1]["payload"]["labels"]["en"] == "agent revision"
    v = svc.group_view("terms/core")
    assert v["problems"] == []
    approve_group(svc, key, "g")
    assert svc.event_problems() == [] and svc.prepare_release()["status"] == "prepared"


def test_such_a_proposal_cannot_be_rejected_or_recorded_either(tmp_path):
    """Any decision about it would stop every later build."""
    svc, key = build_demo(tmp_path / "p", approve=False, fixture=False), SoftKey()
    sign_flow(svc, key, group=False)
    s = svc._state_of("P-0001")
    members = [{"proposal": "P-0001", "revision": s["latest_revision"], "hash": s["latest_hash"]}]
    good = svc.statement_for("reject", members=members, reason="No.")  # control: before the change
    _saved_by_an_older_version(svc, "P-0001")
    before = (svc.store.revision(), svc.chain_head())
    with pytest.raises(ObaiError) as e:
        svc.statement_for("reject", members=members, reason="No.")
    assert e.value.code == "conflict" and "P-0001" in e.value.message
    with pytest.raises(ObaiError) as e:
        svc.reject_proposals(members, "No.", signature=key.sign(good["statement"].encode()), prev=good["prev"],
                             request_id="r")
    assert e.value.code == "conflict" and (svc.store.revision(), svc.chain_head()) == before
    assert svc.event_problems() == []


# ---------------------------------------------------------------- characters and releases
ODD = "\x85\u2028\u2029\r\n\t \"quoted\" \\ <&> ]]> \x7f\x9f\xa0\u200b\ufeff\ufffd e\u0301 \U0001f642 end"
NEVER = ["\x00", "\x01", "\x08", "\x0b", "\x0c", "\x0e", "\x1b", "\x1f", "\ufffe", "\uffff"]


def test_unusual_characters_reach_a_verified_release_unchanged(signed):
    """Before, U+0085, U+2028, U+2029 and a carriage return stopped every release, also in a note that was signed."""
    import rdflib

    from obai.release import verify_bundle
    svc, key = signed
    svc.revise_proposal("P-0002", {"definitions": {"en": "Before " + ODD}}, request_id="r")
    approve_group(svc, key, "g")
    _deprecate(svc, key, "Note " + ODD)
    assert svc.event_problems() == []
    bundle = svc.prepare_release()["path"]
    assert verify_bundle(bundle)["ok"]
    gov = rdflib.Namespace("https://example.org/ob/gov/")
    for name, fmt in (("core.ttl", "turtle"), ("core.nt", "nt"), ("core.owl", "xml"), ("core.jsonld", "json-ld")):
        g = rdflib.Graph().parse(f"{bundle}/ontology/{name}", format=fmt)
        base = "https://example.org/ob/"
        assert str(g.value(rdflib.URIRef(base + "OB_0000001"), gov.deprecationNote)) == "Note " + ODD, name
        texts = [str(o) for o in g.objects(rdflib.URIRef(base + "OB_0000002"), rdflib.SKOS.definition)]
        assert "Before " + ODD in texts, name


@pytest.mark.parametrize("char", NEVER)
def test_a_character_that_no_release_can_contain_is_refused_before_a_signature(signed, char):
    svc, key = signed
    code = f"U+{ord(char):04X}"
    assert util.unpublishable(f"a{char}b") == code
    before = (svc.store.revision(), svc.chain_head())
    note = f"Use the other{char}term."
    for act in (lambda: svc.statement_for("deprecate", term="OB_0000001", replacement=None, note=note),
                lambda: svc.deprecate_term("OB_0000001", note, None, signature="x", request_id="d")):
        with pytest.raises(ObaiError) as e:
            act()
        assert e.value.code == "schema_validation" and code in e.value.message
    assert (svc.store.revision(), svc.chain_head()) == before
    # a term: it can still be proposed and corrected, but not approved
    svc.revise_proposal("P-0001", {"labels": {"fr": f"a{char}b"}}, request_id="r")
    v = svc.group_view("terms/core")
    assert [(x["code"], x["field"], x["target"]) for x in v["problems"]] == [("character", "labels.fr", code)]
    with pytest.raises(ObaiError) as e:
        svc.statement_for("group", group="terms/core", members=v["members"], design_digest=v["design"]["digest"])
    assert e.value.code == "schema_validation" and code in e.value.message
    svc.revise_proposal("P-0001", {"labels": {"fr": "a b"}}, request_id="fix")
    assert svc.group_view("terms/core")["problems"] == []
    approve_group(svc, key, "g")
    assert svc.event_problems() == []


def test_the_forms_refuse_such_a_character_too(signed):
    svc, _ = signed
    from test_terms import EV, TERM
    with pytest.raises(ObaiError) as e:
        svc.add_term({**TERM, "definitions": {**TERM["definitions"], "fr": "Un\x0blot."}}, evidence=EV, request_id="t")
    assert "U+000B" in e.value.message
    meta = svc.publication_metadata()
    for change in ({"title": {"en": "a\x0bb", "fr": "x"}}, {"description": {"en": "a\x0cb"}}, {"keywords": ["a\x01"]},
                   {"creators": [{"name": "A\x0bB"}]}, {"creators": [{"name": "A", "affiliation": "B\uffff"}]}):
        with pytest.raises(ObaiError) as e:
            svc.set_publication_metadata({**meta, "licence": "CC0-1.0", **change}, request_id="m")
        assert e.value.code == "schema_validation" and "cannot be published (U+" in e.value.message
    svc.set_publication_metadata({**meta, "licence": "CC0-1.0"}, request_id="ok")  # control


def test_a_release_names_the_term_with_such_a_character(signed, monkeypatch):
    """One approved with an older version: before, the release only said that core.owl "does not parse"."""
    from obai import terms
    svc, key = signed
    svc.revise_proposal("P-0001", {"labels": {"fr": "a\x0bb"}}, request_id="r")
    with monkeypatch.context() as m:
        m.setattr(terms, "unpublishable", lambda text: None)
        approve_group(svc, key, "g")
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "conflict" and "OB_0000001" in e.value.message and "U+000B" in e.value.message
    svc.revise_proposal("P-0001", {"labels": {"fr": "a b"}}, request_id="fix")  # the way out
    approve_group(svc, key, "g2")
    assert svc.prepare_release()["status"] == "prepared"


def test_ordinary_formats_keep_their_bytes(tmp_path):
    """core.nt and core.owl as they were made before 0.1.91, for an ontology without unusual characters."""
    import rdflib

    from obai import docs
    svc = build_demo(tmp_path / "p")
    svc.build()
    ttl = svc.store.read_bytes("ontology/core.ttl")
    g = rdflib.Graph().parse(data=ttl.decode("utf-8"), format="turtle")
    out = svc.serializations(ttl)
    assert out["core.nt"] == "".join(sorted(g.serialize(format="nt").splitlines(keepends=True))).encode("utf-8")
    assert b"&#13;" not in out["core.owl"] and out["core.owl"] == docs._rdfxml(g)


# ---------------------------------------------------------------- half of an emoji (a lone surrogate)
HALF = "cut \ud83d"


def _readable(svc):
    from obai.service import ApplicationService
    again = ApplicationService(svc.store.root)
    return again.event_problems() == [] and bool(again.status()) and bool(again.build())


def test_half_a_character_never_makes_the_project_unreadable(signed):
    """It was written as an escape that the reader refuses: the whole project could not be opened any more. A signed
    event could hold it in its rationale, which is not part of what is signed."""
    from fastapi.testclient import TestClient

    from obai.api import EngineState, create_app
    svc, key = signed
    for obj in ({"a": HALF}, {HALF: 1}, [[HALF]]):
        with pytest.raises(ObaiError) as e:
            dump_yaml(obj)
        assert e.value.code == "schema_validation" and "U+D83D" in e.value.message
    c = TestClient(create_app(EngineState(svc.store.root.parent, svc.store.root, "t" * 48)))
    c.headers["Authorization"] = "Bearer " + "t" * 48
    before = (svc.store.revision(), svc.chain_head())
    svc.revise_proposal("P-0001", {"labels": {"en": "changed"}}, request_id="r")
    v = svc.group_view("terms/core")
    st = svc.statement_for("group", group="terms/core", members=v["members"], design_digest=v["design"]["digest"])
    head = (svc.store.revision(), svc.chain_head())
    r = c.post("/api/owner/decide", content=__import__("json").dumps({
        "kind": "group", "group": "terms/core", "members": v["members"], "design_digest": v["design"]["digest"],
        "signature": key.sign(st["statement"].encode()), "prev": st["prev"], "rationale": HALF, "request_id": "g"}))
    assert r.status_code == 422 and (svc.store.revision(), svc.chain_head()) == head != before
    for path, body in (("/api/proposals/P-0001/notes", {"type": "comment", "reviewer": "R", "text": HALF}),
                       ("/api/proposals/P-0001/notes", {"type": "comment", "reviewer": HALF, "text": "x"}),
                       ("/api/proposals/P-0001/revise", {"changes": {"labels": {"en": HALF}}}),
                       ("/api/proposals", {"payload": {"kind": "class", "name": "N", "labels": {"en": "x", "fr": "x"},
                                                       "definitions": {"en": "x", "fr": "x"}}, "group": "terms/" + HALF}),
                       ("/api/orsd", {"orsd": {"decision": {"en": HALF}}})):
        r = c.post(path, content=__import__("json").dumps({**body, "request_id": "x" + str(len(path) + len(str(body)))}))
        assert r.status_code == 422, (path, r.status_code, r.text[:200])
        assert (svc.store.revision(), svc.chain_head()) == head
    assert _readable(svc)
    approve_group(svc, key, "g2")  # control
    assert _readable(svc)


# ---------------------------------------------------------------- languages and translation
PROPOSAL = {"kind": "class", "name": "Agency", "labels": {"en": "agency", "fr": "agence"},
            "definitions": {"en": "An agency.", "fr": "Une agence."}}


def _older(svc, key=None, **change):
    """A proposal as an older version, or a model run, could store it (no check of the languages)."""
    payload = {**PROPOSAL, "translation": {}}
    for k, v in change.items():
        payload[k] = {**payload[k], **v} if isinstance(v, dict) and isinstance(payload.get(k), dict) else v
    evidence = svc._load_proposals()[0]["revisions"][-1]["evidence"]

    def fn(tx):
        prop = {"id": "P-0005", "group": "terms/core", "revisions": []}
        svc._add_revision(prop, payload, evidence, {"run": "RUN-0001"})
        tx.write_yaml("src/proposals/P-0005.yaml", prop)
        return {}
    svc.mutate("test.older", "older", None, fn)
    return "P-0005"


@pytest.mark.parametrize("tag", ["pt_BR", "de_CH", "i-", "x y", "", "en-canadian1", "fr-x-montrealais", "fr-", "-fr", "1fr"])
def test_a_language_that_a_release_cannot_use_is_listed_and_can_be_removed(signed, tag):
    """Once approved, it stopped every build, and no revision could remove it."""
    svc, key = signed
    with pytest.raises(ObaiError) as e:
        svc.propose_term({**PROPOSAL, "labels": {**PROPOSAL["labels"], tag: "x"}}, request_id="p")
    assert e.value.code == "schema_validation"
    with pytest.raises(ObaiError):
        svc.revise_proposal("P-0001", {"labels": {tag: "x"}}, request_id="r")
    pid = _older(svc, labels={tag: "x"}, definitions={tag: "y"})
    v = svc.group_view("terms/core")
    assert sorted((x["code"], x["field"]) for x in v["problems"]) == [("language", f"definitions.{tag}"), ("language", f"labels.{tag}")]
    with pytest.raises(ObaiError):
        svc.statement_for("group", group="terms/core", members=v["members"], design_digest=v["design"]["digest"])
    svc.revise_proposal(pid, {"definitions": {"en": "Repaired."}}, request_id="other")  # another field can be repaired
    svc.revise_proposal(pid, {"labels": {tag: None}}, request_id="a")  # what the app sends
    svc.revise_proposal(pid, {"definitions": {tag: None}}, request_id="b")
    assert svc.group_view("terms/core")["problems"] == []
    approve_group(svc, key, "g")
    assert svc.prepare_release()["status"] == "prepared"


def test_usual_languages_reach_a_release(signed):
    svc, key = signed
    more = {"fr-CA": "agence", "zh-Hant-TW": "x", "es-419": "agencia", "de-1996": "Agentur", "sr-Latn": "agencija"}
    svc.propose_term({**PROPOSAL, "labels": {**PROPOSAL["labels"], **more}}, request_id="p",
                     evidence=[{"source": "SRC-001", "block": 4, "relation": "supports"}])
    assert svc.group_view("terms/core")["problems"] == []
    approve_group(svc, key, "g")
    assert svc.prepare_release()["status"] == "prepared"


@pytest.mark.parametrize("bad", ["done", 5, ["fr"], {"fr": 1}, {"x y": "done"}, {"fr": "a\x0bb"}, {1: "x"}])
def test_a_translation_that_a_release_cannot_use_is_listed_and_can_be_removed(signed, bad):
    svc, key = signed
    for act in (lambda: svc.propose_term({**PROPOSAL, "translation": bad}, request_id="p"),
                lambda: svc.revise_proposal("P-0001", {"translation": bad}, request_id="r")):
        with pytest.raises(ObaiError) as e:
            act()
        assert e.value.code == "schema_validation"
    pid = _older(svc, translation=bad)
    assert [(x["code"], x["field"]) for x in svc.group_view("terms/core")["problems"]] == [("translation", "translation")]
    svc.revise_proposal(pid, {"translation": None}, request_id="fix")
    assert svc.group_view("terms/core")["problems"] == []
    approve_group(svc, key, "g")
    assert svc.prepare_release()["status"] == "prepared"


def test_no_translation_at_all_is_usable(signed):
    svc, key = signed
    _older(svc, translation=None)
    assert svc.group_view("terms/core")["problems"] == []
    approve_group(svc, key, "g")
    assert svc.prepare_release()["status"] == "prepared"


def test_a_term_approved_with_a_bad_language_by_an_older_version_can_be_repaired(signed, monkeypatch):
    from obai import terms
    svc, key = signed
    pid = _older(svc, labels={"pt_BR": "agência"})
    with monkeypatch.context() as m:
        m.setattr(terms, "bad_language", lambda tag: False)
        approve_group(svc, key, "g")
    with pytest.raises(ObaiError) as e:
        svc.build()
    assert e.value.code == "conflict" and "OB_0000005" in e.value.message and "pt_BR" in e.value.message
    svc.revise_proposal(pid, {"labels": {"pt_BR": None}}, request_id="fix")
    approve_group(svc, key, "g2")
    assert svc.prepare_release()["status"] == "prepared"


# ---------------------------------------------------------------- a deprecation is for good: nothing in it, or in its term, may block releases
def _not_recorded(svc, note, words, term="OB_0000001"):
    before = (svc.store.revision(), svc.chain_head())
    for act in (lambda: svc.statement_for("deprecate", term=term, replacement=None, note=note),
                lambda: svc.deprecate_term(term, note, None, signature="x", request_id="d")):
        with pytest.raises(ObaiError) as e:
            act()
        assert e.value.code in ("conflict", "leak_detected"), e.value
        for w in words:
            assert w in e.value.message, e.value.message
    assert (svc.store.revision(), svc.chain_head()) == before


def test_a_note_that_every_release_would_refuse_is_refused_before_a_signature(signed):
    """Local paths, the address of a registered source and restricted text stop every release (the leak scan)."""
    svc, key = signed
    svc.register_url("https://example.com/glossary", title="Glossary", rights="reusable", confidential=False,
                     authority="secondary", acquire=False, request_id="lead")
    sign_safeguards(svc, key, "ss2")
    _not_recorded(svc, "Replaced: see /Users/me/notes/decision.md", ["/Users/", "Nothing was signed"])
    _not_recorded(svc, "See https://example.com/glossary instead.", ["https://example.com/glossary"])
    _not_recorded(svc, "See &#47;Users&#47;me/x", ["/Users/"])  # escaped text is read too, as in a release
    _deprecate(svc, key, "See https://other.example/glossary instead.")  # control
    assert svc.prepare_release()["status"] == "prepared"


def test_a_term_that_already_blocks_releases_cannot_be_deprecated(signed, monkeypatch):
    """Its correction could no longer be approved: the last way out would be gone."""
    from obai import terms
    svc, key = signed
    svc.revise_proposal("P-0001", {"labels": {"fr": "a\x0bb"}}, request_id="r")
    with monkeypatch.context() as m:
        m.setattr(terms, "unpublishable", lambda text: None)
        approve_group(svc, key, "g")
    _not_recorded(svc, "Old.", ["U+000B", "approve it again first"])
    svc.revise_proposal("P-0001", {"labels": {"fr": "a b"}}, request_id="fix")
    _not_recorded(svc, "Old.", ["U+000B"])  # a correction that is not approved yet is not enough
    approve_group(svc, key, "g2")
    _deprecate(svc, key, "Old.")
    assert svc.prepare_release()["status"] == "prepared"


def test_a_term_whose_text_holds_a_local_path_cannot_be_deprecated(signed):
    svc, key = signed
    svc.revise_proposal("P-0001", {"definitions": {"en": "See /Users/me/notes."}}, request_id="r")
    approve_group(svc, key, "g")
    _not_recorded(svc, "Old.", ["OB_0000001", "/Users/"])
    svc.revise_proposal("P-0001", {"definitions": {"en": "See the notes."}}, request_id="fix")
    approve_group(svc, key, "g2")
    _deprecate(svc, key, "Old.")
    assert svc.prepare_release()["status"] == "prepared"


def test_the_origin_of_the_data_cannot_be_a_local_path(tmp_path):
    from obai.projects import create_project
    for i, change in enumerate(({"data_origin": "Files in /Users/me/Documents"}, {"name": "/Users/me"}, {"owner": "x /Users/me"})):
        given = {"name": "N", "base_iri": "https://example.org/n/", "owner": "O", "data_origin": "Public files", **change}
        with pytest.raises(ObaiError) as e:
            create_project(str(tmp_path / f"p{i}"), **given)
        assert e.value.code == "schema_validation" and not (tmp_path / f"p{i}").exists()

