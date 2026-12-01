"""BACKLOG 77: import a vocabulary through the app's route, and change the links of a proposal."""
import json
import threading

import pytest
import rdflib
from conftest import build_demo
from fastapi.testclient import TestClient

from obai.api import EngineState, create_app
from obai.testing import accept_safeguards, fixture_owner
from obai.util import ObaiError

TOKEN = "t" * 48
UV = "https://example.org/obuv/"
VOC = ("@prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
       "<https://example.org/voc/ontology> a owl:Ontology .\n"
       '<https://example.org/voc/Tool> a owl:Class ; rdfs:label "tool"@en , "outil"@fr .\n'
       "<https://example.org/voc/uses> a owl:ObjectProperty .\n"
       "<https://example.org/voc/size> a owl:DatatypeProperty .\n[] a owl:Class .\n")


@pytest.fixture
def svc(tmp_path):
    return build_demo(tmp_path / "p")


@pytest.fixture
def api(svc, tmp_path):
    c = TestClient(create_app(EngineState(tmp_path, svc.store.root, TOKEN)))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c


def _file(tmp_path, text=VOC, name="voc.ttl"):
    p = tmp_path / name
    p.write_bytes(text if isinstance(text, bytes) else text.encode())
    return str(p)


def _body(path, **more):
    return {"path": path, "id": "voc", "version": "1.0", "license": "CC0-1.0", "request_id": "i", **more}


def _classes(svc):
    return [s["proposal"] for s in svc.proposal_states() if s["kind"] == "class"]


def _property(svc):
    return next(s["proposal"] for s in svc.proposal_states() if s["kind"] == "object_property")


def _payload(svc, pid):
    return next(p for p in svc._load_proposals() if p["id"] == pid)["revisions"][-1]["payload"]


# ---------------------------------------------------------------- import
def test_an_imported_term_can_be_used_up_to_a_release(svc, api, tmp_path):
    path = _file(tmp_path)
    r = api.post("/api/imports", json=_body(path))
    assert r.status_code == 200 and r.json()["status"] == "added", r.text
    terms = [x for x in api.get("/api/imports/terms").json()["terms"] if x["import"] == "voc"]
    assert [(x["iri"], x["kind"]) for x in terms] == [("https://example.org/voc/Tool", "class"),
                                                      ("https://example.org/voc/uses", "object_property")]
    assert terms[0]["labels"] == {"en": "tool", "fr": "outil"}
    with pytest.raises(ObaiError) as e:  # the import is not in the approved design yet
        svc.build()
    assert e.value.code == "missing_dependency" and any("not in the approved design" in x for x in e.value.details)
    owner, d = fixture_owner(svc), svc.design_revisions()[-1]
    # the app sends the design again, unchanged: the new lock alone makes a new revision
    forked = api.post("/api/design/fork", json={"design": d["design"], "from_revision": d["revision"], "patch": {},
                                                "request_id": "fork"})
    assert forked.status_code == 200 and forked.json()["revision"] == d["revision"] + 1
    d = svc.design_revisions()[-1]
    svc.approve_design(d["design"], d["revision"], d["digest"], owner, rationale="t", request_id="design")
    pid = _classes(svc)[0]
    r = api.post(f"/api/proposals/{pid}/links", json={"links": {"parent": "https://example.org/voc/Tool"}, "request_id": "l"})
    assert r.status_code == 200 and r.json()["status"] == "proposed"
    v = svc.group_view("terms/core")
    assert v["problems"] == [] and [m["proposal"] for m in v["members"]] == [pid]
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="g")
    accept_safeguards(svc, owner)
    rel = svc.prepare_release()
    g = rdflib.Graph().parse(f"{rel['path']}/ontology/core.ttl", format="turtle")
    assert (rdflib.URIRef(svc.term_iri(pid)), rdflib.RDFS.subClassOf, rdflib.URIRef("https://example.org/voc/Tool")) in g
    lock = json.loads(open(f"{rel['path']}/manifest.json").read())["dependency_lock"]["imports"]
    assert [x["id"] for x in lock] == ["obuv", "voc"]


@pytest.mark.parametrize("text", [b"not turtle at all {", b"\xff\xfe\x00", b"", "<x> <y> .",
                                  "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n<https://a.example/x> a owl:Class ."])
def test_a_file_that_is_not_one_turtle_ontology_is_refused(svc, api, tmp_path, text):
    before = (svc.store.revision(), svc.lock())
    r = api.post("/api/imports", json=_body(_file(tmp_path, text)))
    assert r.status_code == 422 and r.json()["error"] in ("schema_validation", "unsupported_construct"), r.text
    assert (svc.store.revision(), svc.lock()) == before


@pytest.mark.parametrize("change", [{"id": ""}, {"id": "Up"}, {"id": "../x"}, {"id": None}, {"version": " "},
                                    {"version": "../1"}, {"version": 1}, {"license": ""}, {"license": "  "}, {"license": None}])
def test_the_id_version_and_licence_are_checked(svc, api, tmp_path, change):
    r = api.post("/api/imports", json=_body(_file(tmp_path), **change))
    assert r.status_code == 422 and r.json()["error"] == "schema_validation"
    assert [e["id"] for e in svc.lock()] == ["obuv"]


def test_an_existing_import_is_replaced_only_when_asked(svc, api, tmp_path):
    path = _file(tmp_path)
    assert api.post("/api/imports", json=_body(path)).json()["status"] == "added"
    assert api.post("/api/imports", json=_body(path, request_id="i2")).json()["status"] == "unchanged"
    for n, replace in enumerate((False, None, "true", 1)):
        r = api.post("/api/imports", json=_body(path, version="2.0", replace=replace, request_id=f"no{n}"))
        assert r.status_code == 409 and "choose another ID, or replace it" in r.json()["message"]
    r = api.post("/api/imports", json=_body(path, version="2.0", replace=True, request_id="yes"))
    assert r.json()["status"] == "updated" and [e["version"] for e in svc.lock() if e["id"] == "voc"] == ["2.0"]


def test_the_route_cannot_add_a_baseline_or_its_queries(svc, api, tmp_path):
    api.post("/api/imports", json=_body(_file(tmp_path), role="baseline", companions_dir=str(tmp_path)))
    entry = next(e for e in svc.lock() if e["id"] == "voc")
    assert entry["role"] == "import" and entry["companions"] == []


# ---------------------------------------------------------------- links
def test_links_are_replaced_and_a_missing_one_is_removed(svc):
    pid, (a, b) = _property(svc), _classes(svc)[:2]
    before = _payload(svc, pid)
    r = svc.change_links(pid, {"domain": b, "range": UV + "ArtifactRevision"}, request_id="l")
    assert r["status"] == "proposed"
    after = _payload(svc, pid)
    assert after["domain"] == b and after["range"] == UV + "ArtifactRevision" and "parent" not in after
    assert {k: v for k, v in after.items() if k not in ("domain", "range", "parent")} == \
           {k: v for k, v in before.items() if k not in ("domain", "range", "parent")}
    assert svc._state_of(pid)["status"] == "changed-after-approval"  # the owner must approve it again
    assert svc.change_links(pid, {"domain": b, "range": UV + "ArtifactRevision"}, request_id="l2")["status"] == "unchanged"
    assert svc.change_links(pid, {"domain": a}, request_id="l") == r  # the same request is not run twice
    assert _payload(svc, pid)["domain"] == b


@pytest.mark.parametrize("links,code", [
    ({"domain": "P-9999"}, "not_found"), ({"domain": "https://example.org/nowhere/X"}, "not_found"),
    ({"domain": UV + "relatesTo"}, "schema_validation"), ({"parent": UV + "Artifact"}, "schema_validation"),
    ({"name": "Other"}, "schema_validation"), ({"labels": {"en": "x"}}, "schema_validation"),
    ([], "schema_validation"), (None, "schema_validation"), ({"domain": ["P-0001"]}, "not_found"), ({"domain": 5}, "not_found")])
def test_a_bad_link_is_refused_and_nothing_is_written(svc, links, code):
    pid, before = _property(svc), svc.store.revision()
    with pytest.raises(ObaiError) as e:
        svc.change_links(pid, links, request_id="x")
    assert e.value.code == code and svc.store.revision() == before


def test_a_class_has_no_domain_or_range(svc):
    a, b = _classes(svc)[:2]
    for ref in ("domain", "range"):
        with pytest.raises(ObaiError) as e:
            svc.change_links(a, {ref: b}, request_id="x" + ref)
        assert e.value.code == "schema_validation"


def test_a_hierarchy_cannot_loop(svc):
    made = [svc.propose_term({"kind": "class", "name": f"Level{i}", "labels": {"en": "x", "fr": "x"},
                              "definitions": {"en": "x", "fr": "x"}}, request_id=f"p{i}")["proposal"] for i in range(3)]
    a, b, c = made
    svc.change_links(b, {"parent": a}, request_id="b")
    svc.change_links(c, {"parent": b}, request_id="c")
    for parent in (a, b, c):
        with pytest.raises(ObaiError) as e:
            svc.change_links(a, {"parent": parent}, request_id="loop" + parent)
        assert e.value.code == "schema_validation" and "loop" in e.value.message
    assert svc.change_links(c, {"parent": a}, request_id="ok")["status"] == "proposed"  # control


def test_an_older_loop_elsewhere_does_not_hang_and_can_be_undone(svc):
    """`revise_proposal` (the terminal, agents) does not look for loops."""
    a, b, c = [svc.propose_term({"kind": "class", "name": f"Old{i}", "labels": {"en": "x", "fr": "x"},
                                 "definitions": {"en": "x", "fr": "x"}}, request_id=f"p{i}")["proposal"] for i in range(3)]
    svc.revise_proposal(a, {"parent": b}, request_id="r1")
    svc.revise_proposal(b, {"parent": a}, request_id="r2")
    assert svc.change_links(c, {"parent": a}, request_id="c")["status"] == "proposed"
    assert svc.change_links(a, {}, request_id="undo")["status"] == "proposed" and "parent" not in _payload(svc, a)


def test_links_of_a_term_that_is_no_longer_live_are_refused(svc):
    a, b = [r["id"] for r in svc.ids()][:2]
    pid = next(r["proposal"] for r in svc.ids() if r["id"] == a)
    svc.deprecate_term(a, "Replaced.", b, fixture_owner(svc), request_id="d")
    with pytest.raises(ObaiError) as e:
        svc.change_links(pid, {}, request_id="x")
    assert e.value.code == "conflict" and "deprecated" in e.value.message
    with pytest.raises(ObaiError) as e:
        svc.change_links("../x", {}, request_id="y")
    assert e.value.code == "schema_validation"


def test_a_saved_link_to_a_deprecated_term_can_be_kept_but_not_chosen(svc):
    """A deprecated term stays in the ontology, so a link to it is still right. Changing another link must keep it:
    its removal would be a breaking change."""
    pid, (target, other) = _property(svc), _classes(svc)[:2]
    saved = {k: v for k, v in _payload(svc, pid).items() if k in ("parent", "domain", "range")}
    assert saved == {"domain": target, "range": other}
    ids = {r["proposal"]: r["id"] for r in svc.ids()}
    svc.deprecate_term(ids[target], "Old.", ids[other], fixture_owner(svc), request_id="d")
    r = svc.change_links(pid, {"domain": target, "range": UV + "ArtifactRevision"}, request_id="keep")
    assert r["status"] == "proposed" and _payload(svc, pid)["domain"] == target
    v = svc.group_view("terms/core")
    assert v["problems"] == []
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t", request_id="g")
    assert svc.prepare_release()["status"] == "prepared"
    for n, links in enumerate(({"domain": other, "range": target}, {"domain": target, "range": target})):
        with pytest.raises(ObaiError) as e:  # a new link to it
            svc.change_links(pid, links, request_id=f"new{n}")
        assert e.value.code == "conflict" and "range" in e.value.message and "deprecated" in e.value.message
    svc.change_links(pid, {"domain": other}, request_id="away")
    with pytest.raises(ObaiError) as e:  # and once removed, it cannot be chosen again
        svc.change_links(pid, {"domain": target}, request_id="back")
    assert e.value.code == "conflict" and "deprecated" in e.value.message


def test_a_change_made_meanwhile_is_refused(svc, api):
    pid, rev = _property(svc), svc.store.revision()
    svc.revise_proposal(pid, {"labels": {"en": "changed meanwhile"}}, request_id="other")
    r = api.post(f"/api/proposals/{pid}/links", json={"links": {}, "request_id": "l", "expected_revision": rev})
    assert r.status_code == 409 and r.json()["error"] == "stale_revision"


# ---------------------------------------------------------------- found by a review of 0.1.90, before its commit
O = "@prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
VO = O + "<https://v.example/voc/ontology> a owl:Ontology .\n"


@pytest.mark.parametrize("text", [
    VO + "<https://v.example/voc/My Tool> a owl:Class .",  # rdflib only warns: the build then stopped without an answer
    VO + "<https://v.example/voc/A\\u003EB> a owl:Class .",
    VO + "<https://v.example/voc/A\\u0022B> a owl:Class .",
    VO + "<https://v.example/voc/A\\uD800B> a owl:Class .",
    VO + '<https://v.example/voc/A> a owl:Class ; rdfs:label "a\\uD800b"@en .',
    VO + "<https://v.example/voc/A> a owl:Class ; rdfs:seeAlso <relative> .",
    VO + "<https://v.example/voc/A> rdfs:seeAlso <https://v.example/a b> .",
    O + "<> a owl:Ontology .",  # the address was the engine's own folder
    O + "<voc> a owl:Ontology .",
    O + "@prefix : <#> . :onto a owl:Ontology .",
    O + "[] a owl:Ontology .",  # a new address at each import: no build could pass
    O + "<file:///Users/someone/voc.ttl> a owl:Ontology .",
    O + "<voc:1> a owl:Ontology .",
    VO + "<https://v.example/voc/ontology> owl:versionIRI <> .",
    VO + '<https://v.example/voc/ontology> owl:versionIRI "1.0" .',
    VO + "<https://v.example/voc/ontology> owl:versionIRI [] .",
    VO + "<https://v.example/voc/ontology> owl:versionIRI <file:///x> .",
])
def test_a_file_whose_addresses_cannot_be_used_is_refused(svc, api, tmp_path, text):
    before = (svc.store.revision(), svc.lock())
    r = api.post("/api/imports", json=_body(_file(tmp_path, text)))
    assert r.status_code == 422 and r.json()["error"] in ("schema_validation", "unsupported_construct"), r.text
    assert (svc.store.revision(), svc.lock()) == before
    assert api.get("/api/imports/terms").status_code == 200


@pytest.mark.parametrize("head", ["@base <https://v.example/voc/> .\n" + O + "<ontology> a owl:Ontology ; owl:versionIRI <1.0/ontology> .\n<Tool> a owl:Class .",
                                  O + "<urn:example:voc> a owl:Ontology .\n<https://v.example/voc/Outil/é%20x?a=1&b=2#f> a owl:Class ."])
def test_usable_addresses_are_accepted(svc, api, tmp_path, head):
    """Controls: a file with its own base, a URN, and unusual but valid addresses."""
    r = api.post("/api/imports", json=_body(_file(tmp_path, head)))
    assert r.status_code == 200, r.text
    assert len([x for x in api.get("/api/imports/terms").json()["terms"] if x["import"] == "voc"]) == 1
    import xml.etree.ElementTree as ET
    ET.fromstring(svc.catalog_xml())


def test_the_projects_own_terms_are_never_imported_terms(svc, api, tmp_path):
    """A vocabulary can mention them. The checks of links (also for loops) would then not be made."""
    own = svc.term_iri("P-0001")
    r = api.post("/api/imports", json=_body(_file(tmp_path, VO + f"<{own}> a owl:Class .")))
    assert r.status_code == 200
    assert own not in {x["iri"] for x in api.get("/api/imports/terms").json()["terms"]}
    assert own not in svc.declared_external_iris()
    with pytest.raises(ObaiError) as e:
        svc.change_links("P-0001", {"parent": own}, request_id="x")
    assert e.value.code == "not_found"
    svc.revise_proposal("P-0001", {"parent": own}, request_id="loose")  # the terminal and agents
    assert [(x["code"], x["field"]) for x in svc.group_view("terms/core")["problems"]] == [("undeclared", "parent")]


def test_a_damaged_import_is_named_and_can_be_put_back(svc, api, tmp_path):
    from conftest import DEMO
    path = svc.store.path("imports/obuv-0.1.0.ttl")
    path.write_bytes(path.read_bytes() + b"\nthis is not turtle {{{")
    svc.reconcile(request_id="accepted-by-mistake")
    r = api.get("/api/imports/terms")  # "Add a term" and "Change links" need this answer
    assert r.status_code == 200 and r.json() == {"terms": [], "unreadable": ["obuv 0.1.0"]}
    with pytest.raises(ObaiError) as e:  # a link to it can be neither checked nor saved
        svc.change_links("P-0001", {"parent": UV + "ArtifactRevision"}, request_id="x")
    assert e.value.code == "missing_dependency" and "obuv 0.1.0" in e.value.message
    svc.revise_proposal("P-0001", {"labels": {"en": "changed"}}, request_id="r")
    v = svc.group_view("terms/core")
    assert [(x["code"], x["field"]) for x in v["problems"]] == [("unreadable", "parent")]
    with pytest.raises(ObaiError) as e:
        svc.require_complete(v["members"])
    assert e.value.code == "missing_dependency"
    # the way out: import the same file again
    good = {"path": str(DEMO / "imports/obuv-0.1.0.ttl"), "id": "obuv", "version": "0.1.0", "license": "CC0-1.0"}
    assert api.post("/api/imports", json={**good, "request_id": "again"}).json()["status"] == "repaired"
    assert api.post("/api/imports", json={**good, "request_id": "again2"}).json()["status"] == "unchanged"
    v = svc.group_view("terms/core")
    assert v["problems"] == [] and svc.import_problems() == []
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t", request_id="g")
    accept_safeguards(svc, fixture_owner(svc))
    assert svc.prepare_release()["status"] == "prepared"


def test_an_altered_import_that_is_still_turtle_offers_no_term(svc, api):
    path = svc.store.path("imports/obuv-0.1.0.ttl")
    path.write_bytes(path.read_bytes() + b"\n<https://example.org/obuv/Added> a <http://www.w3.org/2002/07/owl#Class> .\n")
    assert api.get("/api/imports/terms").json() == {"terms": [], "unreadable": ["obuv 0.1.0"]}
    assert UV + "Added" not in svc.declared_external_iris()


def test_the_app_never_replaces_a_baseline(svc, api, tmp_path):
    path = _file(tmp_path)
    svc.add_import(path, import_id="voc", version="1.0", license="CC0-1.0", role="baseline", request_id="b")
    before = (svc.store.revision(), svc.lock())
    for n, version in enumerate(("1.0", "2.0")):
        r = api.post("/api/imports", json=_body(path, version=version, replace=True, request_id=f"r{n}"))
        assert r.status_code == 409 and "baseline" in r.json()["message"]
    assert (svc.store.revision(), svc.lock()) == before


def test_nothing_is_imported_while_a_build_works(svc, tmp_path):
    state = EngineState(tmp_path, svc.store.root, TOKEN)
    c = TestClient(create_app(state))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    go, path = threading.Event(), _file(tmp_path)
    state.start(lambda: go.wait(30))
    try:
        r = c.post("/api/imports", json=_body(path))
        assert r.status_code == 409 and "still running" in r.json()["message"]
        assert [e["id"] for e in svc.lock()] == ["obuv"]
    finally:
        go.set()
    state.threads[0].join(10)
    assert c.post("/api/imports", json=_body(path)).status_code == 200


@pytest.mark.parametrize("change", ["import", "import and back", "label"])
def test_a_project_that_changes_during_the_release_makes_none(svc, tmp_path, monkeypatch, change):
    """Also from the terminal. The release reads the project more than once, so it could mix a checked import with
    another one, with QA-IMPORT-01 "pass" in its manifest."""
    from obai.service import ApplicationService
    from conftest import DEMO
    good = DEMO / "imports/obuv-0.1.0.ttl"
    other = _file(tmp_path, good.read_text() + f"\n<{UV}Unchecked> a <http://www.w3.org/2002/07/owl#Class> .\n", "other.ttl")
    real, calls = ApplicationService.widoco_docs, []
    second = ApplicationService(svc.store.root)  # another program

    def meanwhile(self, *a):
        out = real(self, *a)
        if not calls:
            calls.append(1)
            if change == "label":
                second.revise_proposal("P-0001", {"labels": {"en": "changed"}}, request_id="m")
            else:
                second.add_import(other, import_id="obuv", version="0.1.0", license="CC0-1.0", request_id="m")
                if change == "import and back":
                    second.add_import(str(good), import_id="obuv", version="0.1.0", license="CC0-1.0", request_id="back")
        return out
    monkeypatch.setattr(ApplicationService, "widoco_docs", meanwhile)
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert calls and e.value.code == "conflict" and "changed during the release" in e.value.message
    assert not svc.store.path("releases/0.1.0").exists()
    if change != "import":
        assert svc.prepare_release()["status"] == "prepared"  # control: the next one, with no change


def test_a_release_holds_only_files_with_their_locked_checksum(svc, monkeypatch):
    """A file changed outside OntologyBuilder after the check: no revision changes."""
    from obai.service import ApplicationService
    real = ApplicationService.widoco_docs
    path = svc.store.path("imports/obuv-0.1.0.ttl")

    def meanwhile(self, *a):
        out = real(self, *a)
        path.write_bytes(path.read_bytes() + b"\n# changed\n")
        return out
    monkeypatch.setattr(ApplicationService, "widoco_docs", meanwhile)
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "conflict" and "changed during the release" in e.value.message
    assert not svc.store.path("releases/0.1.0").exists()
