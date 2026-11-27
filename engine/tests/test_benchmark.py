"""Increment F benchmark harness on a synthetic reference and corpus (the stub model server stands in for a
provider; the real CRGO benchmark runs are the owner's)."""
import json

import pytest

from obai import providers as P
from obai.benchmark import align, extract_reference
from obai.service import ApplicationService
from obai.util import ObaiError
from test_providers import SECRETS, Stub, stub  # noqa: F401

REF = """@prefix ex: <https://example.org/ref/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
ex:R1 a owl:Class ; rdfs:label "agent revision"@en, "révision d'agent"@fr ; skos:definition "A revision."@en .
ex:R2 a owl:Class ; rdfs:label "skill release"@en, "version de compétence"@fr ; rdfs:subClassOf ex:R1 .
ex:R3 a owl:ObjectProperty ; rdfs:label "declares dependency"@en, "déclare une dépendance"@fr ;
    skos:altLabel "depends on"@en ; rdfs:domain ex:R1 ; rdfs:range ex:R2 .
ex:R4 a owl:DatatypeProperty ; rdfs:label "release number"@en .
ex:R5 a owl:Class ; rdfs:label "retired thing"@en ; owl:deprecated true .
ex:R6 a owl:Class ; rdfs:label "threat actor"@en, "acteur de menace"@fr .
"""


@pytest.fixture
def refdir(tmp_path):
    d = tmp_path / "ref"
    d.mkdir()
    (d / "ex-core.ttl").write_text(REF, encoding="utf-8")
    return d


def test_reference_extraction_is_read_only_and_skips_deprecated(refdir):
    before = (refdir / "ex-core.ttl").read_bytes()
    r = extract_reference(refdir, ["core"])
    assert r["counts"] == {"class": 3, "object_property": 1, "datatype_property": 1}
    assert {t["labels"]["en"] for t in r["terms"]} >= {"agent revision", "declares dependency"}
    assert "retired thing" not in {t["labels"]["en"] for t in r["terms"]}
    assert (refdir / "ex-core.ttl").read_bytes() == before
    with pytest.raises(ObaiError):
        extract_reference(refdir, ["nosuchmodule"])


def test_alignment_metrics(refdir):
    ref = extract_reference(refdir, ["core"])
    cands = [
        {"name": "AgentRevision", "kind": "class", "labels": {"en": "agent revision", "fr": "révision d'agent"},
         "confidence": "high"},
        {"name": "AgentRevision", "kind": "class", "labels": {"en": "agent revision"}, "confidence": "high"},  # dup
        {"name": "dependsOn", "kind": "object_property", "labels": {"en": "depends on"}, "confidence": "medium"},
        {"name": "SkillReleases", "kind": "class", "labels": {"en": "skill releases"}, "confidence": "low",
         "parent": "AgentRevision"},
        {"name": "Banana", "kind": "class", "labels": {"en": "banana"}, "confidence": "low"},
        {"name": "TheThreatActor", "kind": "class", "labels": {"en": "the threat actor"}, "confidence": "medium"},
        {"name": "agentRevision", "kind": "object_property", "labels": {"en": "agent revision"}},  # wrong family
    ]
    res = align(ref, cands, semantic=False)
    assert res["reference"]["eligible"] == 4 and res["reference"]["not_eligible"]["datatype_property"] == 1
    assert res["candidates"]["distinct"] == 6  # the duplicate counts once; the same name as a property does not
    how = {m["candidate"]: m["how"] for m in res["matches"]}
    assert how["AgentRevision"] == "exact" and how["dependsOn"] == "exact"  # via alternative label
    assert how["SkillReleases"] == "exact"  # plural folded
    assert how["TheThreatActor"] == "close-lexical"
    assert res["recall_strict"] == {"n": 3, "of": 4, "rate": 0.75}
    assert res["recall_lenient"]["n"] == 4
    assert {u["candidate"] for u in res["unmatched_candidates"]} == {"Banana", "agentRevision"}
    assert res["hierarchy_agreement"] == {"n": 1, "of": 1, "rate": 1.0}
    assert res["per_kind"]["object_property"]["recall_strict"]["rate"] == 1.0
    assert res["missed_reference"] == []


def test_workspace_run_align_report_and_tuning(tmp_path, refdir, stub):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "a.md").write_text("# Agents\n\nAgent A revision 1 declares skill S release 2 as a dependency.\n")
    (corpus / "b.md").write_text("# Notes\n\nThreat actors are outside this note.\n")
    ws = tmp_path / "ws"
    ApplicationService.init_project(ws, "bench", "https://example.org/b/", data_origin="synthetic benchmark test")
    svc = ApplicationService(ws)
    with pytest.raises(ObaiError):
        ApplicationService.init_project(tmp_path / "fx", "fx", "https://example.org/f/", fixture=True)
        ApplicationService(tmp_path / "fx").benchmark_init(str(refdir), ["core"], [], rights="reusable",
                                                           name="real", request_id="x")
    out = svc.benchmark_init(str(refdir), ["core"], [str(corpus / "a.md"), str(corpus / "b.md")], rights="reusable",
                             name="synthetic-bench", request_id="b")
    assert out["sources"] == 2 and out["passages"] >= 2
    run = svc.start_run(P.Provider("omlx", secrets=SECRETS), merge=False, request_id="r1")
    assert not svc.store.list("src/proposals", ".yaml")  # benchmark runs never merge
    a = svc.benchmark_align(run["run"], request_id="al", semantic=False)
    assert a["recall_strict"]["n"] == 2 and a["independent"] is True  # agent revision + declares dependency
    rep = svc.benchmark_report(request_id="rep")
    assert rep["runs"][0]["recall_strict"] == 0.5 and rep["independent"] is True
    pub = json.loads(svc.store.read_bytes("benchmark/public-metrics.json"))
    assert "agent revision" not in json.dumps(pub).lower()  # counts only, no term text
    svc.benchmark_tuning("changed the prompt after reading the misses", request_id="t")
    assert svc.benchmark_report(request_id="rep2")["independent"] is False
    (corpus / "a.md").write_text("changed\n")
    svc.register_source(str(corpus / "a.md"), title="a", rights="reusable", confidential=False, authority="primary",
                        request_id="re")
    assert "corpus changed" in " ".join(svc.benchmark_frozen_problems())
