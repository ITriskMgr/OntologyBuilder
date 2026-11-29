"""Extension mode (increment B exit): an approved additive module loads beside an unchanged baseline,
reuses an existing baseline IRI and keeps the baseline's own query answer (real tests)."""
import hashlib
import json
from pathlib import Path

import pytest
import rdflib
import yaml
from conftest import REPO

from obai.release import verify_bundle
from obai.service import ApplicationService
from obai.testing import accept_requirements, fixture_owner
from obai.util import ObaiError

EXT = REPO / "examples" / "extension-demo"
SC = "https://example.org/skillcat/"
AGENT = {"kind": "class", "name": "AgentRevision", "labels": {"en": "agent revision", "fr": "révision d'agent"},
         "definitions": {"en": "A specific revision of an agent definition.",
                         "fr": "Une révision précise d'une définition d'agent."}}
DEP = {"kind": "object_property", "name": "declaresDependency",
       "labels": {"en": "declares dependency", "fr": "déclare une dépendance"},
       "definitions": {"en": "Relates an agent revision to a skill release it declares it requires.",
                       "fr": "Relie une révision d'agent à une version de compétence qu'elle déclare requérir."},
       "domain": "P-0001", "range": SC + "SC_0000002"}


def snap():
    return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted((EXT / "baseline").rglob("*")) if p.is_file()}


def build_extension(root: Path, approve=True):
    ApplicationService.init_project(root, "Agent dependency extension", "https://example.org/agentdep/",
                                    owner="Demo owner", fixture=True, data_origin="synthetic test fixture")
    svc = ApplicationService(root)
    svc.save_orsd(yaml.safe_load((EXT / "inputs/orsd.yaml").read_text()), request_id="orsd")
    svc.save_cq(yaml.safe_load((EXT / "inputs/CQ-001.yaml").read_text()), (EXT / "inputs/CQ-001.rq").read_text(),
                {"positive.ttl": (EXT / "fixtures/positive.ttl").read_text()}, request_id="cq")
    svc.register_source(str(EXT / "sources/integration-note.md"), title="Integration note", rights="reusable",
                        confidential=False, authority="primary", request_id="src")
    svc.add_import(str(EXT / "baseline/skill-catalogue-1.0.0.ttl"), import_id="skillcat", version="1.0.0",
                   license="CC0-1.0", role="baseline", companions_dir=str(EXT / "baseline"), request_id="baseline")
    svc.submit_design(yaml.safe_load((EXT / "inputs/design.yaml").read_text()), request_id="design")
    svc.set_publication_metadata(yaml.safe_load((EXT / "inputs/publication.yaml").read_text()), request_id="pub-meta")
    owner = fixture_owner(svc)
    accept_requirements(svc, owner)
    d = svc.design_revisions()[-1]
    svc.approve_design(d["design"], d["revision"], d["digest"], owner, rationale="t", request_id="ad")
    svc.propose_term(AGENT, evidence=[{"source": "SRC-001", "block": 4}], request_id="p1")
    svc.propose_term(DEP, evidence=[{"source": "SRC-001", "block": 4}], request_id="p2")
    if approve:
        v = svc.group_view("terms/core")
        svc.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="ag")
    return svc


def test_additive_module_beside_unchanged_baseline(tmp_path):
    before = snap()
    svc = build_extension(tmp_path / "ext")
    svc.build()
    rep = svc.check()
    gate = {c["id"]: c["status"] for c in rep["gate"]["checks"]}
    assert rep["ok"], rep["gate"]["blocking"]
    assert gate["QA-BASELINE-01"] == "pass" and gate["QA-REASON-01"] == "pass" and gate["QA-PROFILE-01"] == "pass"
    core = rdflib.Graph().parse(svc.store.path("ontology/core.ttl"), format="turtle")
    # nothing in the baseline namespace is (re)generated; the baseline IRI is reused, not minted
    assert not [s for s in core.subjects() if str(s).startswith(SC)]
    assert (rdflib.URIRef("https://example.org/agentdep/OB_0000002"), rdflib.RDFS.range,
            rdflib.URIRef(SC + "SC_0000002")) in core
    assert [r["id"] for r in svc.ids()] == ["OB_0000001", "OB_0000002"]
    from obai.testing import accept_safeguards, fixture_owner
    accept_safeguards(svc, fixture_owner(svc))
    rel = svc.prepare_release()
    root = Path(rel["path"])
    assert (root / "imports/skillcat-1.0.0.ttl").read_bytes() == (EXT / "baseline/skill-catalogue-1.0.0.ttl").read_bytes()
    assert (root / "imports/skillcat-1.0.0/queries/BQ-001.rq").exists()
    assert verify_bundle(rel["path"])["ok"]
    m = json.loads((root / "manifest.json").read_text())
    assert m["dependency_lock"]["imports"][0]["role"] == "baseline"
    assert snap() == before  # the baseline folder is untouched (bytes and mtimes)


def test_baseline_inventory_flags_unsupported_constructs(tmp_path):
    svc = build_extension(tmp_path / "ext", approve=False)
    inv = svc.inspect_import("skillcat")
    assert inv["counts"]["classes"] == 2 and inv["counts"]["object_properties"] == 1
    assert SC + "SC_0000002" in inv["iris"]["classes"]
    assert any("Restriction" in u for u in inv["unsupported_constructs"])
    assert inv["ownership"].startswith("unowned") and inv["downstream_queries"] == [
        "imports/skillcat-1.0.0/queries/BQ-001.rq"]


def test_extension_that_changes_a_baseline_answer_fails_only_the_baseline_check(tmp_path):
    svc = build_extension(tmp_path / "ext")
    svc.build()
    rep = svc.check(inject="<https://example.org/fixture/skillS_release2> <https://example.org/skillcat/SC_0000003> "
                           "<https://example.org/fixture/otherSkill> .")
    failed = {c["id"]: c["status"] for c in rep["gate"]["checks"] if c["status"] not in ("pass", "not_applicable")}
    assert failed == {"QA-BASELINE-01": "fail"}


def test_reusing_an_undeclared_baseline_iri_is_refused(tmp_path):
    svc = build_extension(tmp_path / "ext", approve=False)
    svc.revise_proposal("P-0002", {"range": SC + "SC_0000099"}, request_id="bad")
    v = svc.group_view("terms/core")
    with pytest.raises(ObaiError) as e:
        svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t",
                          request_id="g")
    assert e.value.code == "missing_dependency"


def test_project_may_not_mint_in_the_baseline_namespace(tmp_path):
    ApplicationService.init_project(tmp_path / "bad", "x", SC, fixture=True)
    svc = ApplicationService(tmp_path / "bad")
    with pytest.raises(ObaiError) as e:
        svc.add_import(str(EXT / "baseline/skill-catalogue-1.0.0.ttl"), import_id="skillcat", version="1.0.0",
                       license="CC0-1.0", role="baseline", request_id="b")
    assert e.value.code == "conflict"


def test_changed_baseline_companion_stops_the_build(tmp_path):
    svc = build_extension(tmp_path / "ext")
    p = svc.store.path("imports/skillcat-1.0.0/expected/BQ-001.json")
    p.write_text(p.read_text().replace("skillS", "skillT"))
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root).build()
    assert "companion" in json.dumps(e.value.details)


def test_duplicate_proposal_name_is_refused(tmp_path):
    svc = build_extension(tmp_path / "ext", approve=False)
    with pytest.raises(ObaiError) as e:
        svc.propose_term(AGENT, request_id="dup")
    assert e.value.code == "conflict"
