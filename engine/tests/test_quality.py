"""Quality gate: one injected defect per check; exactly that check fires (real ROBOT, real pyshacl).

Requires Java 17 and the pinned robot.jar (scripts/setup.sh). check.sh treats a missing jar as a
failure (these tests then fail on QA-REASON-* being not_run), never as a silent skip.
"""
import pytest
import yaml
from conftest import build_demo

from obai import quality
from obai.testing import fixture_owner
from obai.util import ObaiError

OB = "https://example.org/ob/"
PFX = "@prefix ob: <https://example.org/ob/> . @prefix owl: <http://www.w3.org/2002/07/owl#> . " \
      "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"


@pytest.fixture
def built(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.build()
    return svc


def fired(rep):
    """Every check that is not a pass (not_applicable included, so nothing hides)."""
    return {c["id"]: c["status"] for c in rep["gate"]["checks"] if c["status"] != "pass"}


OPEN_PROPERTY = f"{OB}OB_0000004: no domain or range"  # "mentions resource" is open on purpose
BASE = {"QA-PITFALL-01": "fail",  # advice only: OPEN_PROPERTY
        "QA-SHACL-03": "not_applicable",  # the demo has no hand-written shapes
        "QA-BASELINE-01": "not_applicable"}  # and no baseline (extension mode is tested in test_extension.py)


def test_clean_demo_passes_every_check(built):
    rep = built.check()
    assert rep["ok"] and fired(rep) == BASE and _pitfalls(rep) == [OPEN_PROPERTY]


def test_unsatisfiable_class(built):
    rep = built.check(inject=PFX + "ob:OB_0000001 owl:disjointWith ob:OB_0000002 . "
                                   "ob:X a owl:Class ; rdfs:subClassOf ob:OB_0000001 , ob:OB_0000002 .")
    assert fired(rep) == {**BASE, "QA-REASON-02": "fail"}
    assert next(c for c in rep["gate"]["checks"] if c["id"] == "QA-REASON-02")["items"] == [OB + "X"]
    assert rep["gate"]["blocking"] == ["QA-REASON-02"]


def test_inconsistent_graph(built):
    rep = built.check(inject=PFX + "ob:OB_0000001 owl:disjointWith ob:OB_0000002 . "
                                   "ob:i a owl:NamedIndividual , ob:OB_0000001 , ob:OB_0000002 .")
    assert fired(rep) == {**BASE, "QA-REASON-01": "fail", "QA-REASON-02": "not_applicable"}
    assert rep["gate"]["blocking"] == ["QA-REASON-01"]


def test_owl2_dl_profile_violation(built):
    rep = built.check(inject=PFX + 'ob:OB_0000001 <https://example.org/undeclared#note> "x" .')
    assert fired(rep) == {**BASE, "QA-PROFILE-01": "fail"}


def _drop_line(svc, term: str, needle: str):
    p = svc.store.path("ontology/core.ttl")
    out, inside = [], False
    for line in p.read_text().split("\n"):
        if line.startswith("ob:"):
            inside = line.strip() == f"ob:{term}"
        if inside and needle in line:
            continue
        out.append(line)
    p.write_text("\n".join(out).replace(";\n\n", ".\n\n"))


def test_missing_governance_annotation(built):
    _drop_line(built, "OB_0000002", "gov:approvedBy")
    assert fired(built.check()) == {**BASE, "QA-SHACL-01": "fail"}


def test_missing_french_label(built):
    p = built.store.path("ontology/core.ttl")
    p.write_text(p.read_text().replace('"version de compétence"@fr', '"version de compétence"@en'))
    rep = built.check()
    assert fired(rep) == {**BASE, "QA-SHACL-02": "fail"}
    assert any("label" in i and "fr" in i for i in next(c for c in rep["gate"]["checks"]
                                                       if c["id"] == "QA-SHACL-02")["items"])


def test_hand_written_shape_on_fixtures(built):
    built.store.path("shapes").mkdir()
    built.store.path("shapes/needs-label.ttl").write_text(
        "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
        "<https://example.org/shape/AgentNeedsLabel> a sh:NodeShape ; sh:targetClass <https://example.org/ob/OB_0000001> ;"
        " sh:property <https://example.org/shape/AgentNeedsLabel-p> .\n"
        "<https://example.org/shape/AgentNeedsLabel-p> sh:path <http://www.w3.org/2000/01/rdf-schema#label> ;"
        " sh:minCount 1 .\n")
    rep = built.check()
    assert fired(rep) == {**BASE, "QA-SHACL-03": "fail"}


def test_wrong_accepted_oracle_fails_cq_check(built):
    c = built.accepted_cqs()[0]
    cq = yaml.safe_load(yaml.safe_dump(c["cq"]))
    cq["scenarios"][0]["expect"]["rows"] = [["https://example.org/fixture/skillS_release1"]]
    r = built.save_cq(cq, c["query"], c["fixtures"], request_id="bad-oracle")
    built.accept_cq("CQ-001", r["revision"], r["digest"], fixture_owner(built), rationale="t", request_id="acc-bad")
    assert fired(built.check()) == {**BASE, "QA-CQ-01": "fail"}


def test_unaccepted_cq_blocks(built):
    c = built.accepted_cqs()[0]
    built.save_cq({**c["cq"], "id": "CQ-002"}, c["query"], c["fixtures"], request_id="cq2")
    rep = built.check()
    assert fired(rep) == {**BASE, "QA-REQ-01": "fail"} and rep["ok"] is False


def test_missing_robot_is_not_run_and_blocks(built, monkeypatch, tmp_path):
    monkeypatch.setenv("OBAI_ROBOT_JAR", str(tmp_path / "nope.jar"))
    quality.toolchain.cache_clear()
    try:
        rep = built.check()
    finally:
        quality.toolchain.cache_clear()
    assert fired(rep) == {**BASE, "QA-REASON-01": "not_run", "QA-REASON-02": "not_run", "QA-ELK-01": "not_run",
                          "QA-PROFILE-01": "not_run"}
    assert rep["ok"] is False and "QA-REASON-01" in rep["gate"]["blocking"]


def test_tampered_robot_jar_is_not_run(built, monkeypatch, tmp_path):
    fake = tmp_path / "robot.jar"
    fake.write_bytes(b"not robot")
    monkeypatch.setenv("OBAI_ROBOT_JAR", str(fake))
    quality.toolchain.cache_clear()
    try:
        rep = built.check()
    finally:
        quality.toolchain.cache_clear()
    assert fired(rep)["QA-REASON-01"] == "not_run" and "checksum" in next(
        c for c in rep["gate"]["checks"] if c["id"] == "QA-REASON-01")["detail"]


def test_reasoner_timeout_is_inconclusive_not_pass(built, monkeypatch):
    monkeypatch.setenv("OBAI_REASONER_TIMEOUT", "0.01")
    rep = built.check()
    assert fired(rep)["QA-REASON-01"] == "inconclusive" and rep["ok"] is False
    late = next(c for c in rep["gate"]["checks"] if c["id"] == "QA-REASON-01")["detail"]
    assert "0.01 s" in late and "obai reasoner-timeout set" in late


def test_the_reasoner_time_limit_is_a_project_setting(built, monkeypatch, capsys):
    """BACKLOG 49: the environment wins over the project's setting, which wins over the default."""
    from obai import cli
    monkeypatch.delenv("OBAI_REASONER_TIMEOUT", raising=False)
    assert quality.reasoner_timeout(built.config()) == 120
    for bad in (9, 7201):
        with pytest.raises(ObaiError):
            built.set_reasoner_timeout(bad, request_id=f"bad-{bad}")
    assert cli.main(["--project", str(built.store.root), "--json", "reasoner-timeout", "set", "240"]) == 0
    assert '"project_setting": 240' in capsys.readouterr().out
    assert quality.reasoner_timeout(built.config()) == 240
    seen = []
    real = quality._robot
    monkeypatch.setattr(quality, "_robot", lambda args, cwd, limit: (seen.append(limit), real(args, cwd, limit))[1])
    rep = built.check()
    assert seen == [240, 240, 240] and rep["ok"] is True
    monkeypatch.setenv("OBAI_REASONER_TIMEOUT", "300")
    assert quality.reasoner_timeout(built.config()) == 300


# 0.1.50 (BACKLOG 6): the pitfall scan
def _pitfalls(rep):
    c = next(c for c in rep["gate"]["checks"] if c["id"] == "QA-PITFALL-01")
    assert c["severity"] == "warning"
    return c["items"]


@pytest.mark.parametrize("ttl,expected", [
    ("ob:P a owl:ObjectProperty ; rdfs:domain ob:A . ob:A a owl:Class .", [f"{OB}P: no range"]),
    ("ob:P a owl:ObjectProperty .", [f"{OB}P: no domain or range"]),
    ("ob:P a owl:ObjectProperty ; rdfs:subPropertyOf <https://example.org/imported> . "
     "<https://example.org/imported> rdfs:domain owl:Thing ; rdfs:range owl:Thing .", []),
    ("ob:A a owl:Class .", [f"{OB}A: not connected to any other term"]),
    ("ob:A a owl:Class ; rdfs:subClassOf owl:Thing .", [f"{OB}A: not connected to any other term"]),
    ("ob:A a owl:Class ; rdfs:subClassOf <https://example.org/imported> .", []),
    ("ob:B a owl:Class . <https://example.org/x> rdfs:subClassOf [ a owl:Restriction ; owl:someValuesFrom ob:B ] .", []),
    ("ob:A a owl:Class ; rdfs:subClassOf ob:B . ob:B a owl:Class ; rdfs:subClassOf ob:A .",
     [f"{OB}A: its hierarchy loops back to itself", f"{OB}B: its hierarchy loops back to itself"]),
    ('ob:A a owl:Class ; rdfs:subClassOf ob:B ; rdfs:label "Risk"@en , "Risque"@fr . '
     'ob:B a owl:Class ; rdfs:label "risk "@en , "Danger"@fr .', [f'{OB}A, {OB}B: same label (en) "risk"']),
    ("ob:A a owl:Class ; owl:deprecated true . ob:P a owl:ObjectProperty ; owl:deprecated true .", []),
])
def test_each_pitfall(ttl, expected):
    import rdflib
    g = rdflib.Graph().parse(data=PFX + ttl, format="turtle")
    assert quality.pitfalls(g, [OB + n for n in ("A", "B", "P")]) == expected


def test_pitfalls_are_advice_and_never_block(built):
    p = built.store.path("ontology/core.ttl")
    p.write_text(p.read_text().replace('"agent revision"@en', '"skill release"@en'))  # the second class's label
    rep = built.check()
    assert rep["ok"] is True and rep["gate"]["blocking"] == []
    assert fired(rep) == BASE
    assert _pitfalls(rep) == [f'{OB}OB_0000001, {OB}OB_0000002: same label (en) "skill release"', OPEN_PROPERTY]
