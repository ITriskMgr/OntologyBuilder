"""Part 7 second and third releases, compatibility classes, and CQ oracle kinds (real tests)."""
import json
from pathlib import Path

import pytest
from conftest import build_demo

from obai.release import verify_bundle
from obai.service import run_oracle
from obai.testing import fixture_owner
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
