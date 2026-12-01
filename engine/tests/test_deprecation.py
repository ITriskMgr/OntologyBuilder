"""BACKLOG 99: a deprecated term no longer blocks every later release (real gate, real releases and publications).
A deprecated term is accepted only with its own signed deprecation; everything else is still refused."""
import hashlib
import json
from pathlib import Path

import pytest
import rdflib
from conftest import build_demo
from softkey import SoftKey, sign_flow, sign_safeguards

from obai.quality import generated_shapes
from obai.release import verify_bundle
from obai.testing import fixture_owner
from obai.util import ObaiError

BASE = "https://example.org/ob/"
OLD, NEW = "OB_0000001", "OB_0000002"
NOTE = "Use the other term from now on."
PFX = ("@prefix ob: <https://example.org/ob/> . @prefix gov: <https://example.org/ob/gov/> . "
       "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n")


def _deprecate(svc, replacement=NEW, rid="dep"):
    return svc.deprecate_term(OLD, NOTE, replacement, fixture_owner(svc), request_id=rid)


def _shacl_01(report):
    return next(c for c in report["gate"]["checks"] if c["id"] == "QA-SHACL-01")


def _only_shacl_01(report):
    assert not report["ok"] and report["gate"]["blocking"] == ["QA-SHACL-01"], report["gate"]["blocking"]
    return _shacl_01(report)["items"]


@pytest.mark.parametrize("replacement", [NEW, None])
@pytest.mark.parametrize("released_before", [False, True])
def test_releases_and_a_publication_with_a_deprecated_term(tmp_path, replacement, released_before):
    svc = build_demo(tmp_path / "p")
    if released_before:
        svc.prepare_release()
        svc.set_version("0.2.0", request_id="v2")
    version = svc.config()["version"]
    event = _deprecate(svc, replacement)["event"]
    r = svc.prepare_release()
    assert r["release"] == version and r["status"] == "prepared"
    bundle = Path(r["path"])
    v = verify_bundle(bundle)
    assert v["ok"], v["problems"]
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert manifest["quality"]["checks"]["QA-SHACL-01"] == "pass" and event in manifest["approvals"]["events"]
    dropped = next(s["proposal"] for s in svc.proposal_states() if s["term_id"] == OLD)
    assert dropped not in manifest["excluded"]["pending_proposals"]  # it is in the release, only marked

    g = rdflib.Graph().parse(bundle / "ontology/core.ttl", format="turtle")
    gov, t = rdflib.Namespace(BASE + "gov/"), rdflib.URIRef(BASE + OLD)
    assert [str(o) for o in g.objects(t, gov.governanceStatus)] == ["deprecated"]
    assert [str(o) for o in g.objects(t, gov.deprecationNote)] == [NOTE]
    assert [str(o) for o in g.objects(t, gov.deprecationEvent)] == [event]
    assert (t, rdflib.OWL.deprecated, rdflib.Literal(True)) in g
    assert [str(o) for o in g.objects(t, rdflib.DCTERMS.isReplacedBy)] == ([BASE + NEW] if replacement else [])
    if released_before:
        c = json.loads((bundle / "compatibility.json").read_text())
        assert c["classification"] == "editorial" and any(x["term"] == BASE + OLD for x in c["changes"])

    # a later release of the same ontology, and a publication of it
    svc.set_version("0.3.0", request_id="v3")
    r3 = svc.prepare_release()
    assert verify_bundle(r3["path"])["ok"]
    c3 = json.loads((Path(r3["path"]) / "compatibility.json").read_text())
    assert c3["parent"] == version and not [x for x in c3["changes"] if x["term"] == BASE + OLD]
    p = svc.prepare_publication("0.3.0", request_id="pub")
    assert NOTE in (Path(p["tree"]) / "ontology/core.ttl").read_text()


def test_the_release_is_the_same_bytes_when_it_is_made_again(tmp_path):
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    svc.prepare_release()
    assert svc.prepare_release()["status"] == "unchanged"


# ---------------------------------------------------------------- everything else is still refused
@pytest.mark.parametrize("extra", [
    'ob:OB_0000002 gov:governanceStatus "deprecated" .',
    "ob:OB_0000002 owl:deprecated true .",
    'ob:OB_0000002 gov:deprecationEvent "EV-0001" .',
    'ob:OB_0000002 gov:deprecationNote "made up"@en .',
    'ob:OB_0000002 gov:governanceStatus "rejected" .',
])
def test_a_deprecation_that_was_not_signed_is_refused(tmp_path, extra):
    """Another term has a signed deprecation; it must not cover this one."""
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    svc.build()
    assert svc.check()["ok"]  # control
    items = _only_shacl_01(svc.check(inject=PFX + extra))
    assert items and all(BASE + NEW in i for i in items)


@pytest.mark.parametrize("extra", [
    'ob:OB_0000001 gov:governanceStatus "approved" .',
    "ob:OB_0000001 owl:deprecated false .",
    'ob:OB_0000001 gov:deprecationNote "another note"@en .',
    'ob:OB_0000001 gov:deprecationEvent "EV-0001" .',
])
def test_a_deprecated_term_says_only_what_was_signed(tmp_path, extra):
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    svc.build()
    items = _only_shacl_01(svc.check(inject=PFX + extra))
    assert items and all(BASE + OLD in i for i in items)


@pytest.mark.parametrize("prop", ["governanceStatus", "deprecationNote", "deprecationEvent", "approvedBy",
                                  "approvalDate", "approvalEvent", "evidenceSource"])
def test_a_deprecated_term_needs_everything_an_approved_one_needs(tmp_path, prop):
    """Without one of these, the same checks as before still stop the release."""
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    svc.build()
    out = svc.store.path("ontology/core.ttl")
    g = rdflib.Graph().parse(out, format="turtle")
    g.remove((rdflib.URIRef(BASE + OLD), rdflib.URIRef(BASE + "gov/" + prop), None))
    out.write_text(g.serialize(format="turtle"))
    items = _only_shacl_01(svc.check())
    assert items and all(BASE + OLD in i for i in items) and any(prop in i for i in items)


def test_a_deprecated_flag_or_replacement_that_is_missing_or_wrong_is_refused(tmp_path):
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    svc.build()
    out, t = svc.store.path("ontology/core.ttl"), rdflib.URIRef(BASE + OLD)
    built = out.read_text()
    for prop, value in ((rdflib.OWL.deprecated, None), (rdflib.DCTERMS.isReplacedBy, None),
                        (rdflib.DCTERMS.isReplacedBy, rdflib.URIRef(BASE + "OB_0000003"))):
        g = rdflib.Graph().parse(data=built, format="turtle")
        g.remove((t, prop, None))
        if value is not None:
            g.add((t, prop, value))
        out.write_text(g.serialize(format="turtle"))
        assert _only_shacl_01(svc.check()), (prop, value)


def test_a_build_made_before_the_deprecation_is_refused(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.build()
    _deprecate(svc)
    assert any(BASE + OLD in i for i in _only_shacl_01(svc.check()))
    svc.build()
    assert svc.check()["ok"]


def _signed_project(root):
    """Signed as on a real project (no fixture owner), with a software stand-in for the owner's key."""
    svc, key = build_demo(root, approve=False, fixture=False), SoftKey()
    sign_flow(svc, key)
    sign_safeguards(svc, key)
    st = svc.statement_for("deprecate", term=OLD, replacement=NEW, note=NOTE)
    event = svc.deprecate_term(OLD, NOTE, NEW, signature=key.sign(st["statement"].encode()), prev=st["prev"],
                               request_id="dep")["event"]
    return svc, event


def test_a_release_carries_the_signed_deprecation(tmp_path):
    svc, event = _signed_project(tmp_path / "p")
    bundle = Path(svc.prepare_release()["path"])
    v = verify_bundle(bundle)
    assert v["ok"] and v["signatures"]["checked"] == v["signatures"]["valid"] == 5
    signed = json.loads((bundle / "approvals/approvals.json").read_text())["signed_approvals"]
    statement = json.loads(next(a["statement"] for a in signed if a["event"] == event))
    assert statement["action"] == "term.deprecate" and statement["note"] == NOTE
    assert statement["term"]["id"] == OLD and statement["replacement"] == NEW


def test_an_edited_deprecation_does_not_count(tmp_path):
    """The signature is verified again: the build stops, and the earlier build no longer passes either."""
    svc, event = _signed_project(tmp_path / "p")
    svc.build()
    assert svc.check()["ok"]  # control
    path = svc.store.path(f"reviews/events/{event}.yaml")
    text = path.read_text()
    assert text.count("note: " + NOTE) == 1
    path.write_text(text.replace("note: " + NOTE, "note: Changed afterwards."))
    with pytest.raises(ObaiError) as e:
        svc.build()
    assert e.value.code == "policy_denied"
    assert any(BASE + OLD in i for i in _only_shacl_01(svc.check()))
    with pytest.raises(ObaiError):
        svc.prepare_release()
    assert not svc.store.path("releases/0.1.0").exists()


def test_a_newer_pending_revision_of_a_deprecated_term_is_still_listed_as_excluded(tmp_path):
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    pid = next(s["proposal"] for s in svc.proposal_states() if s["term_id"] == OLD)
    assert pid not in svc.build()["pending_excluded"]
    svc.revise_proposal(pid, {"labels": {"en": "not approved yet"}}, request_id="rev")
    assert pid in svc.build()["pending_excluded"] and "not approved yet" not in svc.release_graph()


def test_without_a_deprecation_the_shapes_are_unchanged():
    """The bytes of 0.1.85: projects without a deprecated term get the same shapes as before."""
    terms = [BASE + OLD, BASE + NEW]
    before = generated_shapes(terms, ["en", "fr"], BASE + "gov/")
    assert hashlib.sha256(before).hexdigest() == "ed233e5ea105d029219d842b3a09bf389ffbe94b7697751e3f2131c9ec7cdc59"
    assert generated_shapes(terms, ["en", "fr"], BASE + "gov/", deprecated=[]) == before
    assert b"Deprecated" not in before


def test_the_shapes_in_a_release_say_the_same(tmp_path):
    """A consumer who applies the shapes of the release gets no error for the deprecated term."""
    from obai import offline
    svc = build_demo(tmp_path / "p")
    _deprecate(svc)
    bundle = Path(svc.prepare_release()["path"])
    shapes = (bundle / "ontology/shapes.ttl").read_text()
    g = rdflib.Graph().parse(bundle / "ontology/core.ttl", format="turtle")
    assert offline.call("shacl", data=g.serialize(format="nt"), shapes=shapes) == []
    t, gov = rdflib.URIRef(BASE + OLD), rdflib.Namespace(BASE + "gov/")
    g.set((t, gov.governanceStatus, rdflib.Literal("approved")))
    found = offline.call("shacl", data=g.serialize(format="nt"), shapes=shapes)
    assert found and all(BASE + OLD in f and "Governance" in f for f in found)
