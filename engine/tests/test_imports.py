"""Import lock: copy + checksum, design binding, build stop, bundle contents (real tests)."""
import json
from pathlib import Path

import pytest
import rdflib
from conftest import DEMO, build_demo

from obai.service import ApplicationService
from obai.util import ObaiError

UV = "https://example.org/obuv/"


def test_terms_sit_under_imported_classes_and_bundle_ships_the_lock(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.build()
    g = rdflib.Graph().parse(svc.store.path("ontology/core.ttl"), format="turtle")
    assert (rdflib.URIRef("https://example.org/ob/OB_0000001"), rdflib.RDFS.subClassOf,
            rdflib.URIRef(UV + "ArtifactRevision")) in g
    assert (None, rdflib.OWL.imports, rdflib.URIRef(UV + "0.1.0/ontology")) in g
    rel = svc.prepare_release()
    root = Path(rel["path"])
    assert (root / "imports/obuv-0.1.0.ttl").read_bytes() == (DEMO / "imports/obuv-0.1.0.ttl").read_bytes()
    assert "obuv-0.1.0.ttl" in (root / "catalog-v001.xml").read_text()
    lock = json.loads((root / "manifest.json").read_text())["dependency_lock"]["imports"]
    assert lock[0]["id"] == "obuv" and lock[0]["sha256"] and "source_name" not in lock[0]


def test_checksum_mismatch_names_the_dependency_and_stops_the_build(tmp_path):
    svc = build_demo(tmp_path / "p")
    p = svc.store.path("imports/obuv-0.1.0.ttl")
    p.write_text(p.read_text() + "\n# edited\n")
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root).build()
    assert e.value.code == "missing_dependency" and "obuv 0.1.0" in json.dumps(e.value.details)


def test_lock_change_needs_a_newly_approved_design(tmp_path):
    svc = build_demo(tmp_path / "p")
    v2 = tmp_path / "obuv-0.2.0.ttl"
    v2.write_text((DEMO / "imports/obuv-0.1.0.ttl").read_text().replace("0.1.0", "0.2.0"))
    svc.add_import(str(v2), import_id="obuv", version="0.2.0", license="CC0-1.0", request_id="upgrade")
    probs = svc.import_problems()
    assert any("not in the approved design" in p for p in probs) and any("not in the lock" in p for p in probs)
    with pytest.raises(ObaiError):
        svc.build()


def test_external_parent_must_be_declared_in_a_locked_import(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    svc.store.path("imports/lock.yaml").unlink()  # no lock at all: the parent IRI is unknown
    (svc.store.path("imports/obuv-0.1.0.ttl")).unlink()
    svc.reconcile(request_id="accept-removal")  # files removed by hand: accepted as a new revision
    from obai.testing import accept_requirements, fixture_owner
    owner = fixture_owner(svc)
    accept_requirements(svc, owner)
    svc2 = ApplicationService(svc.store.root)
    d = svc2.design_revisions()[-1]
    svc2.approve_design(d["design"], d["revision"], d["digest"], owner, rationale="t", request_id="d")
    v = svc2.group_view("terms/core")
    with pytest.raises(ObaiError) as e:
        svc2.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="g")
    assert e.value.code == "missing_dependency" and "locked import" in e.value.message


def test_import_cannot_overlap_the_project_namespace(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    bad = tmp_path / "bad.ttl"
    bad.write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> .\n<https://example.org/ob/thing> a owl:Ontology .\n")
    with pytest.raises(ObaiError) as e:
        svc.add_import(str(bad), import_id="bad", version="1", license="x", request_id="b")
    assert e.value.code == "conflict"


def test_source_file_is_read_once_and_untouched(tmp_path):
    before = (DEMO / "imports/obuv-0.1.0.ttl").stat().st_mtime_ns
    build_demo(tmp_path / "p")
    assert (DEMO / "imports/obuv-0.1.0.ttl").stat().st_mtime_ns == before
