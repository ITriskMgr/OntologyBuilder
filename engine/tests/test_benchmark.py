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
         "family": "book"},
        {"name": "declaresDependency", "kind": "object_property", "labels": {"en": "declares dependency"},
         "domain": "AgentRevision", "range": "SkillReleases", "family": "guide"},
        {"name": "Banana", "kind": "class", "labels": {"en": "banana"}, "confidence": "low"},
        {"name": "TheThreatActor", "kind": "class", "labels": {"en": "the threat actor"}, "confidence": "medium"},
        {"name": "agentRevision", "kind": "object_property", "labels": {"en": "agent revision"}},  # wrong family
    ]
    res = align(ref, cands, semantic=False)
    assert res["reference"]["eligible"] == 4 and res["reference"]["not_eligible"]["datatype_property"] == 1
    assert res["candidates"]["distinct"] == 7  # the duplicate counts once; the same name as a property does not
    how = {m["candidate"]: m["how"] for m in res["matches"]}
    assert how["AgentRevision"] == "exact" and how["dependsOn"] == "exact"  # via alternative label
    assert how["SkillReleases"] == "exact"  # plural folded
    assert how["TheThreatActor"] == "close-lexical"
    assert res["recall_strict"] == {"n": 3, "of": 4, "rate": 0.75}
    assert res["recall_lenient"]["n"] == 4
    assert {u["candidate"] for u in res["unmatched_candidates"]} == {"Banana", "agentRevision"}
    assert res["domain_range_agreement"] == {"n": 2, "of": 2, "rate": 1.0}  # declares dependency: domain and range
    assert "not compared" in res["class_hierarchy"]
    assert res["recall_by_source_family"]["book"]["n"] == 1 and res["recall_by_source_family"]["guide"]["n"] == 1
    assert res["rules"]["version"] == "align@2"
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


def test_cli_path_the_owner_runs_with_realign_after_resume(tmp_path, refdir, stub, monkeypatch, capsys):
    """init → extract --no-merge (cancelled) → align → resume → align again → report, all through the CLI."""
    import os
    from obai import cli
    s = json.loads(open(os.environ["OBAI_SETTINGS_FILE"]).read())
    s["providers"]["ollama"] = {"base_url": stub + "/v1", "model": "stub-model"}
    open(os.environ["OBAI_SETTINGS_FILE"], "w").write(json.dumps(s))
    monkeypatch.setattr(P, "Keychain", lambda *a, **k: SECRETS)
    corpus = tmp_path / "corpus"
    (corpus / "book").mkdir(parents=True)
    (corpus / "guides").mkdir()
    (corpus / "book/a.md").write_text("# A\n\nAgent A revision 1 declares skill S release 2 as a dependency.\n\n"
                                      "Agent B revision 3 declares skill T release 1.\n")
    (corpus / "guides/g.md").write_text("# Guide\n\nThreat actors are described elsewhere.\n")
    ws = tmp_path / "ws"
    assert cli.main(["init", str(ws), "--name", "b", "--base-iri", "https://example.org/b/"]) == 0
    capsys.readouterr()
    run = lambda *a: (cli.main(["--project", str(ws), "--json", *a]), capsys.readouterr())  # noqa: E731
    rc, out = run("benchmark", "init", "--reference", str(refdir), "--modules", "core", "--corpus", str(corpus),
                  "--rights", "reusable", "--name", "synthetic-cli", "--family", f"{corpus / 'book'}=book",
                  "--family", f"{corpus / 'guides'}=guides", "--calibration", "guides calibrate, book held out")
    assert rc == 0, out.err
    man = ApplicationService(ws).benchmark_manifest()
    assert sorted(set(man["source_families"].values())) == ["book", "guides"]
    svc = ApplicationService(ws)
    calls = {"n": 0}
    real = svc.start_run

    def cancel_after_one(*a, **k):  # cancel the first run after its first passage
        k["progress"] = lambda d, n: d == 1 and svc.cancel_run("RUN-0001")
        return real(*a, **k)
    monkeypatch.setattr(ApplicationService, "start_run", lambda self, *a, **k: cancel_after_one(*a, **k)
                        if calls.__setitem__("n", calls["n"] + 1) or calls["n"] == 1 else real(*a, **k))
    rc, out = run("--request-id", "x1", "extract", "--provider", "ollama", "--yes", "--no-merge")
    first = json.loads(out.out)
    assert rc == 0 and first["status"] == "cancelled"
    rc, out = run("benchmark", "align", "--run", first["run"], "--lexical-only")
    partial = json.loads(out.out)["candidates"]["distinct"]
    rc, out = run("--request-id", "x2", "extract", "--provider", "ollama", "--resume", first["run"], "--no-merge")
    assert json.loads(out.out)["status"] == "completed"
    rc, out = run("benchmark", "align", "--run", first["run"], "--lexical-only")
    assert json.loads(out.out)["candidates"]["distinct"] >= partial  # re-aligned, not replayed
    rc, out = run("benchmark", "report")
    row = json.loads(out.out)["runs"][0]
    assert row["provider"] == "ollama" and row["model"] == "stub-model" and row["status"] == "completed"
    assert row["passages_done"] == row["passages_planned"] and row["rules"] == "align@2"
    assert not ApplicationService(ws).store.list("src/proposals", ".yaml")


def test_a_budget_stop_resumes_under_a_new_signed_total_cap(tmp_path, stub):
    from obai.testing import accept_safeguards, fixture_owner
    from test_providers import demo
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    accept_safeguards(svc, fixture_owner(svc))
    plan = svc.plan_run(prov, budget_usd=0.0022)
    ev = svc.authorize_run(plan, fixture_owner(svc), request_id="a1")["event"]
    first = svc.start_run(prov, budget_usd=0.0022, authorization=ev, merge=False, request_id="r1")
    assert first["status"] == "budget_stopped"
    spent = first["cost"]["actual_usd"]
    plan2 = svc.plan_run(prov, budget_usd=1.0)
    assert plan2["plan_digest"] == plan["plan_digest"]  # the cap is not part of the plan digest
    ev2 = svc.authorize_run(plan2, fixture_owner(svc), request_id="a2")["event"]
    second = svc.start_run(prov, budget_usd=1.0, authorization=ev2, run_id=first["run"], merge=False, request_id="r2")
    assert second["status"] == "completed" and second["cost"]["actual_usd"] > spent


def test_a_run_that_did_no_work_is_left_out_of_the_report(tmp_path, refdir, stub):
    """0.1.36: the owner's first CRGO run failed every call (0 passages done); the report listed it as a run and
    compared the real run against it (jaccard 0.0)."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "a.md").write_text("# Agents\n\nAgent A revision 1 declares skill S release 2 as a dependency.\n")
    ws = tmp_path / "ws"
    ApplicationService.init_project(ws, "bench", "https://example.org/b/", data_origin="synthetic benchmark test")
    svc = ApplicationService(ws)
    svc.benchmark_init(str(refdir), ["core"], [str(corpus / "a.md")], rights="reusable", name="b", request_id="b")
    prov = P.Provider("omlx", secrets=SECRETS)
    Stub.mode = "status:422"  # a configuration error: aborted on the first passage, nothing done
    dead = svc.start_run(prov, merge=False, request_id="r1")
    assert dead["status"] == "aborted" and dead["passages"]["done"] == 0
    Stub.mode = ""
    good = svc.start_run(prov, merge=False, request_id="r2")
    for i, rid in enumerate((dead["run"], good["run"])):
        svc.benchmark_align(rid, request_id=f"al{i}", semantic=False)
    rep = svc.benchmark_report(request_id="rep")
    assert [r["run"] for r in rep["runs"]] == [good["run"]]
    assert rep["skipped_runs"] == [{"run": dead["run"], "status": "aborted", "failures": 1}]
    assert rep["provider_agreement"] is None  # one real run: nothing to compare
    md = svc.store.read_bytes("benchmark/report.md").decode()
    assert f"Left out, no passage done: {dead['run']} (aborted" in md and "Provider agreement" not in md
    assert f"| {dead['run']} |" not in md
