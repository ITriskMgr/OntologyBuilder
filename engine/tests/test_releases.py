"""Part 7 second and third releases, compatibility classes, and CQ oracle kinds (real tests)."""
import json
from pathlib import Path

import pytest
from conftest import build_demo

from obai.release import verify_bundle
from obai.service import run_oracle
from obai.testing import accept_safeguards, fixture_owner
from obai.util import ObaiError

P3 = "https://example.org/ob/OB_0000003"


def _approve(svc, rid):
    v = svc.group_view("terms/core")
    return svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale=rid,
                             request_id=rid)


def test_part7_second_and_third_release(tmp_path):
    svc = build_demo(tmp_path / "p")
    r1 = svc.prepare_release()
    # release 2: French label changes, the property IRI stays, the translation decision is recorded
    svc.revise_proposal("P-0003", {"labels": {"fr": "déclare comme dépendance"},
                                   "translation": {"fr": "revised-by-owner"}}, request_id="fr")
    _approve(svc, "approve-fr")
    svc.set_version("0.2.0", request_id="v2")
    r2 = svc.prepare_release()
    c2 = json.loads((Path(r2["path"]) / "compatibility.json").read_text())
    assert c2["parent"] == "0.1.0" and c2["classification"] == "editorial"
    assert all(q["unchanged"] for q in c2["consumer_queries"])
    ttl2 = (Path(r2["path"]) / "ontology/core.ttl").read_text()
    assert "déclare comme dépendance" in ttl2 and "fr:revised-by-owner" in ttl2 and "ob:OB_0000003" in ttl2
    assert svc.term_iri("P-0003") == P3
    m2 = json.loads((Path(r2["path"]) / "manifest.json").read_text())
    assert m2["parent_release"] == "0.1.0" and m2["compatibility"]["classification"] == "editorial"
    # release 3: the predicate's meaning changes (range broadened): breaking, needs a migration note
    svc.revise_proposal("P-0003", {"range": "https://example.org/obuv/ArtifactRevision",
                                   "definitions": {"en": "Relates an agent revision to any artifact revision it "
                                                         "declares it requires."}}, request_id="broaden")
    _approve(svc, "approve-broaden")
    svc.set_version("0.3.0", request_id="v3")
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "conflict" and "docs/migrations/0.3.0.md" in e.value.message
    assert not svc.store.path("releases/0.3.0").exists()
    note = svc.store.path("docs/migrations/0.3.0.md")
    note.parent.mkdir(parents=True)
    note.write_text("# Migration to 0.3.0\n\n`declaresDependency` now accepts any artifact revision as its object.\n")
    with pytest.raises(ObaiError) as e:  # BACKLOG 18: an agent could have written the note
        svc.prepare_release()
    assert e.value.code == "policy_denied" and "migration notes" in e.value.message
    svc.reconcile(request_id="note")  # written outside OntologyBuilder
    accept_safeguards(svc, fixture_owner(svc))
    r3 = svc.prepare_release()
    c3 = json.loads((Path(r3["path"]) / "compatibility.json").read_text())
    assert c3["classification"] == "breaking"
    assert any(c["term"] == P3 and c["property"].endswith("#range") for c in c3["changes"] if "property" in c)
    assert (Path(r3["path"]) / "MIGRATION.md").exists()
    for r in (r1, r2, r3):
        assert verify_bundle(r["path"])["ok"]
    # immutable older bundles, and versions only move forward
    assert (Path(r1["path"]) / "ontology/core.ttl").read_text().count("déclare une dépendance") == 1
    with pytest.raises(ObaiError):
        svc.set_version("0.2.5", request_id="back")


def test_removed_term_is_breaking_and_new_term_is_additive(tmp_path):
    from obai.compat import compare
    svc = build_demo(tmp_path / "p")
    r1 = svc.prepare_release()
    ttl = (Path(r1["path"]) / "ontology/core.ttl").read_text()
    removed = "\n\n".join(b for b in ttl.split("\n\n") if not b.startswith("ob:OB_0000004"))
    assert compare(Path(r1["path"]), removed, "https://example.org/ob/")["classification"] == "breaking"
    added = ttl + '\nob:OB_0000009 a <http://www.w3.org/2002/07/owl#Class> .\n'
    assert compare(Path(r1["path"]), added, "https://example.org/ob/")["classification"] == "additive"
    assert compare(Path(r1["path"]), ttl, "https://example.org/ob/")["classification"] == "none"


ONTO = "@prefix x: <https://example.org/x/> .\n"
FX = "@prefix f: <https://example.org/f/> .\nf:a f:p f:b , f:c .\n"


def test_ask_count_and_ordered_oracles():
    ask = "ASK { <https://example.org/f/a> <https://example.org/f/p> <https://example.org/f/b> }"
    assert run_oracle(ONTO, FX, ask, {"kind": "ask"}, {"boolean": True})["status"] == "passed"
    assert run_oracle(ONTO, FX, ask, {"kind": "ask"}, {"boolean": False})["status"] == "failed"
    assert run_oracle(ONTO, FX, "SELECT ?o WHERE { ?s ?p ?o }", {"kind": "ask"}, {"boolean": True})["status"] == "error"
    cnt = "SELECT (COUNT(?o) AS ?n) WHERE { <https://example.org/f/a> <https://example.org/f/p> ?o }"
    o = {"kind": "count", "columns": ["n"]}
    assert run_oracle(ONTO, FX, cnt, o, {"count": 2})["status"] == "passed"
    assert run_oracle(ONTO, FX, cnt, o, {"count": 3})["status"] == "failed"
    assert run_oracle(ONTO, FX, cnt, o, {"count": 3, "tolerance": 1})["status"] == "passed"
    sel = "SELECT ?o WHERE { <https://example.org/f/a> <https://example.org/f/p> ?o } ORDER BY DESC(?o)"
    rows = {"kind": "rows", "columns": ["o"], "ordered": True}
    assert run_oracle(ONTO, FX, sel, rows, {"rows": [["https://example.org/f/c"], ["https://example.org/f/b"]]})[
        "status"] == "passed"
    assert run_oracle(ONTO, FX, sel, rows, {"rows": [["https://example.org/f/b"], ["https://example.org/f/c"]]})[
        "status"] == "failed"


# 0.1.47 (BACKLOG 21): inferred changes and generated shapes
BASE = "https://example.org/ob/"
SUB = "http://www.w3.org/2000/01/rdf-schema#subClassOf"


@pytest.fixture(scope="module")
def released(tmp_path_factory):
    svc = build_demo(tmp_path_factory.mktemp("compat") / "p")
    bundle = Path(svc.prepare_release()["path"])
    return bundle, (bundle / "ontology/core.ttl").read_text(), svc.locked_import_texts(), \
        (bundle / "ontology/shapes.ttl").read_text()


OBUV = "https://example.org/obuv/"
CLASSES = {BASE + "OB_0000001", BASE + "OB_0000002"}  # both are subclasses of obuv:ArtifactRevision


def test_nothing_changed_infers_nothing(released):
    from obai.compat import compare
    bundle, ttl, imports, shapes = released
    rep = compare(bundle, ttl, BASE, imports=imports, shapes=shapes)
    assert rep["classification"] == "none" and rep["inferred"] == "ok" and rep["shapes"] == "ok"
    assert "HermiT" in rep["scope"] and "generated shapes" in rep["scope"]


def test_an_import_that_changes_a_terms_superclasses_is_breaking(released):
    from obai.compat import compare
    bundle, ttl, imports, _ = released
    changed = [t.replace("rdfs:subClassOf obuv:Artifact ;", "rdfs:subClassOf obuv:Record ;")
               + "\nobuv:Record a owl:Class .\n" for t in imports]
    assert changed != imports
    assert compare(bundle, ttl, BASE)["classification"] == "none"  # asserted changes alone see nothing
    rep = compare(bundle, ttl, BASE, imports=changed)
    assert {(c["term"], c["change"], c["value"], c["class"]) for c in rep["changes"]} == {
        (t, change, f"<{OBUV}{name}>", "breaking") for t in CLASSES
        for change, name in (("inferred lost", "Artifact"), ("inferred gained", "Record"))}
    assert rep["classification"] == "breaking"


def test_a_consequence_only_the_reasoner_finds_is_reported(released):
    """The import gains an axiom on an anonymous class: no plain subclass link to the new superclass is written."""
    from obai.compat import compare
    bundle, ttl, imports, _ = released
    axiom = ("\nobuv:ArtifactRevision rdfs:subClassOf [ a owl:Class ; owl:intersectionOf ( obuv:Artifact obuv:Dated ) ] ."
             "\nobuv:Dated a owl:Class .\n")
    rep = compare(bundle, ttl, BASE, imports=[imports[0] + axiom, *imports[1:]])
    assert {(c["term"], c["change"], c["value"]) for c in rep["changes"]} == {
        (t, "inferred gained", f"<{OBUV}Dated>") for t in CLASSES}


def test_an_asserted_change_is_reported_once_with_its_consequences(released):
    from obai.compat import compare
    bundle, ttl, imports, _ = released
    extra = "\nobuv:Base a owl:Class .\nobuv:Extra a owl:Class ; rdfs:subClassOf obuv:Base .\n"
    first = BASE + "OB_0000001"
    rep = compare(bundle, ttl + f"\n<{first}> <{SUB}> <{OBUV}Extra> .\n", BASE, imports=[imports[0] + extra])
    assert [(c["term"], c["change"], c.get("value")) for c in rep["changes"]] == [
        (first, "modified", None), (first, "inferred gained", f"<{OBUV}Base>")]


def test_a_new_term_that_becomes_a_superterm_is_not_breaking_by_inference(released):
    """Only its inferred place is additive: an asserted superclass added to a released term stays breaking."""
    from obai.compat import compare
    bundle, ttl, imports, _ = released
    new = BASE + "OB_0000009"
    ttl2 = ttl + (f"\n<{new}> a <http://www.w3.org/2002/07/owl#Class> .\n<{OBUV}ArtifactRevision> <{SUB}> <{new}> .\n")
    rep = compare(bundle, ttl2, BASE, imports=imports)
    assert {c["class"] for c in rep["changes"]} == {"additive"} and rep["classification"] == "additive"
    assert {c["term"] for c in rep["changes"] if c["change"] == "inferred gained"} == CLASSES


def test_without_a_usable_reasoner_the_report_says_so(released, monkeypatch):
    from obai import quality
    from obai.compat import compare
    bundle, ttl, imports, _ = released
    late = compare(bundle, ttl, BASE, imports=imports, timeout=0.01)
    assert late["inferred"] == "inconclusive" and "inferred changes: inconclusive" in late["scope"]
    monkeypatch.setattr(quality, "toolchain", lambda: {"ok": False, "problems": ["none"]})
    assert compare(bundle, ttl, BASE, imports=imports)["inferred"] == "not_run"


def test_generated_shape_constraints_are_compared(released):
    from obai.compat import compare
    from obai.quality import generated_shapes
    bundle, ttl, _, shapes = released
    more = generated_shapes([P3], ["en", "fr", "es"], BASE + "gov/").decode()
    rep = compare(bundle, ttl, BASE, shapes=more)
    assert rep["classification"] == "editorial" and rep["inferred"] == "not_analysed"
    assert all(c["change"] == "shape constraint added" for c in rep["changes"])
    assert any("Language-label-es" in c["term"] for c in rep["changes"])


def test_a_release_is_blocked_when_the_inferred_comparison_does_not_finish(tmp_path, monkeypatch):
    """0.1.54: a comparison that did not finish could hide a breaking change."""
    from obai import compat
    svc = build_demo(tmp_path / "p")
    svc.prepare_release()
    svc.set_version("0.2.0", request_id="v2")
    for status in ("inconclusive", "not_run"):
        with monkeypatch.context() as m:
            m.setattr(compat, "inferred_supers", lambda *a, status=status: (status, set()))
            with pytest.raises(ObaiError) as e:
                svc.prepare_release()
        assert e.value.code == "conflict" and status.replace("_", " ") in e.value.message
        assert not svc.store.path("releases/0.2.0").exists()
    assert svc.prepare_release()["release"] == "0.2.0"
