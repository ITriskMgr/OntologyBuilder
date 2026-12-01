"""Quality gate: independent checks with stable IDs, run over the release graph.

    QA-REQ-01     requirements accepted (ORSD and every CQ)                     error
    QA-CQ-01      competency-question scenarios (exact oracle)                  error
    QA-REASON-01  consistency, HermiT via ROBOT                                 error
    QA-REASON-02  no unsatisfiable named classes, HermiT via ROBOT              error
    QA-ELK-01     ELK classification of the EL-supported portion, via ROBOT     warning
    QA-PROFILE-01 OWL 2 DL profile over the imports closure, via ROBOT          error
    QA-SHACL-01   generated governance shapes (status, approver, date, event, evidence), and a status and
                  deprecation that say exactly what the owner signed (status_problems)   error
    QA-SHACL-02   generated language shapes (label and definition in every project language)   error
    QA-SHACL-03   hand-written shapes (shapes/*.ttl) on every positive CQ fixture          error
    QA-IMPORT-01  import lock: each locked file matches its checksum and the design      error
    QA-BASELINE-01 a baseline's own queries keep their answers beside the extension     error
    QA-PITFALL-01 modelling pitfalls in this project's terms (offline; see pitfalls())   warning

Status: pass | fail | not_run | inconclusive | not_applicable. A required (error) check that
is not_run or inconclusive blocks a release just like a failure. A reasoner timeout is
inconclusive, never a pass. Results carry no timings or temporary paths (bundles stay
byte-identical across machines).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import rdflib

from .turtle import RDF_TYPE, Writer, iri, lit
from .util import ObaiError, sha256_file

REPO = Path(__file__).resolve().parents[2]
BASE = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else REPO  # frozen engine: bundle root
SH = "http://www.w3.org/ns/shacl#"
OWL = "http://www.w3.org/2002/07/owl#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
XSD = "http://www.w3.org/2001/XMLSchema#"
DCTERMS = "http://purl.org/dc/terms/"


DEFAULT_TIMEOUT = 120


def reasoner_timeout(cfg: dict) -> float:
    """Seconds allowed per reasoner or profile check: OBAI_REASONER_TIMEOUT, else the project's setting, else 120."""
    return float(os.environ.get("OBAI_REASONER_TIMEOUT") or cfg.get("reasoner_timeout_s") or DEFAULT_TIMEOUT)

CHECKS = {
    "QA-REQ-01": ("Requirements accepted by the owner", "error"),
    "QA-CQ-01": ("Competency-question scenarios", "error"),
    "QA-REASON-01": ("Consistency (HermiT)", "error"),
    "QA-REASON-02": ("No unsatisfiable classes (HermiT)", "error"),
    "QA-ELK-01": ("EL classification (ELK)", "warning"),
    "QA-PROFILE-01": ("OWL 2 DL profile", "error"),
    "QA-SHACL-01": ("Governance shapes", "error"),
    "QA-SHACL-02": ("Language shapes", "error"),
    "QA-SHACL-03": ("Hand-written shapes on CQ fixtures", "error"),
    "QA-IMPORT-01": ("Import lock checksums", "error"),
    "QA-BASELINE-01": ("Baseline queries unchanged beside the extension", "error"),
    "QA-PITFALL-01": ("Modelling pitfalls", "warning"),
}


def result(cid: str, status: str, detail: str = "", items: list | None = None) -> dict:
    title, severity = CHECKS[cid]
    return {"id": cid, "title": title, "severity": severity, "status": status, "detail": detail,
            "items": sorted(items or [])}


# ----------------------------------------------------------------------------- toolchain
def _robot_lock() -> dict:
    lock = {"version": "?", "sha256": ""}
    path = BASE / "tools" / "robot.lock"
    if not path.exists():
        return lock
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            lock[k.strip()] = v.strip()
    return lock


@lru_cache(maxsize=1)
def toolchain() -> dict:
    """Locate Java 17 and the pinned, checksum-verified robot.jar. Never downloads anything."""
    lock = _robot_lock()
    from .runtime import bundled_java, runtime_dir
    jar = Path(os.environ.get("OBAI_ROBOT_JAR") or runtime_dir() / "robot" / lock["version"] / "robot.jar")
    java = os.environ.get("OBAI_JAVA") or (str(bundled_java()) if bundled_java() else "")
    if not java:
        try:
            home = subprocess.run(["/usr/libexec/java_home", "-v", "17"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
            java = str(Path(home) / "bin" / "java") if home else ""
        except (OSError, subprocess.TimeoutExpired):
            java = ""
    problems = []
    if not java or not Path(java).exists():
        problems.append("Java 17 not found")
    if not jar.exists():
        problems.append(f"robot.jar {lock['version']} not found (run scripts/setup.sh)")
    elif not lock["sha256"] or sha256_file(jar) != lock["sha256"]:
        problems.append(f"robot.jar checksum does not match tools/robot.lock ({lock['version']})")
    return {"java": java, "jar": str(jar), "version": lock["version"], "ok": not problems, "problems": problems}


def _robot(args: list[str], cwd: Path, timeout: float) -> tuple[str, str]:
    """Run ROBOT with the network denied; returns (outcome, combined output). outcome: ok | failed | timeout."""
    from .javarun import run_java
    tc = toolchain()
    try:
        r, _how = run_java(tc["java"], ["-Xmx2g", "-jar", tc["jar"], *args], cwd, timeout)
    except subprocess.TimeoutExpired:
        return "timeout", ""
    return ("ok" if r.returncode == 0 else "failed"), (r.stdout + r.stderr)


# ----------------------------------------------------------------------------- shapes
def generated_shapes(terms: list[str], languages: list[str], gov: str, deprecated=()) -> bytes:
    """SHACL shapes for governance and language coverage, as named nodes (canonical Turtle). `deprecated`: the terms
    with a valid signed deprecation, never read from the graph. They need what the others need, but marked
    deprecated, with the note and the event. Without any, the shapes are those of the versions before 0.1.86."""
    S = gov + "shape/"
    T: set[tuple] = set()
    add = lambda s, p, o: T.add((s, p, o))  # noqa: E731
    gshape, lshape = S + "Governance", S + "Language"
    dshape, retired = S + "GovernanceDeprecated", set(deprecated) & set(terms)
    for shape, targets in ((gshape, set(terms) - retired), (lshape, terms), (dshape, retired)):
        if shape != dshape or retired:
            add(shape, RDF_TYPE, iri(SH + "NodeShape"))
        for t in targets:
            add(shape, SH + "targetNode", iri(t))
    for prop, extra in (("governanceStatus", {"hasValue": lit("approved")}), ("approvedBy", {}),
                        ("approvalDate", {"datatype": iri(XSD + "date")}), ("approvalEvent", {}),
                        ("evidenceSource", {})):
        ps = S + "Governance-" + prop
        add(gshape, SH + "property", iri(ps))
        if retired and prop != "governanceStatus":
            add(dshape, SH + "property", iri(ps))  # the same approval and evidence
        add(ps, SH + "path", iri(gov + prop))
        add(ps, SH + "minCount", lit("1", datatype=XSD + "integer"))
        add(ps, SH + "name", lit(prop))
        for k, v in extra.items():
            add(ps, SH + k, v)
    one = lit("1", datatype=XSD + "integer")
    for prop, path, extra in (("governanceStatus", gov + "governanceStatus", {"hasValue": lit("deprecated")}),
                              ("deprecated", OWL + "deprecated",
                               {"hasValue": lit("true", datatype=XSD + "boolean")}),
                              ("deprecationNote", gov + "deprecationNote", {"pattern": lit("\\S")}),
                              ("deprecationEvent", gov + "deprecationEvent", {}),
                              ("deprecatedIn", gov + "deprecatedIn", {})) if retired else ():
        ps = S + "GovernanceDeprecated-" + prop
        add(dshape, SH + "property", iri(ps))
        for k, v in {"path": iri(path), "minCount": one, "maxCount": one, "name": lit(prop), **extra}.items():
            add(ps, SH + k, v)
    for lang in languages:
        for what, path in (("label", RDFS + "label"), ("definition", SKOS + "definition")):
            c = S + f"Language-{what}-{lang}"
            add(lshape, SH + "sparql", iri(c))
            add(c, SH + "message", lit(f"missing {what} in '{lang}'"))
            add(c, SH + "select", lit(
                f"SELECT $this WHERE {{ FILTER NOT EXISTS {{ $this <{path}> ?v . FILTER(lang(?v) = \"{lang}\") }} }}"))
    return Writer({"sh": SH, "xsd": XSD, "gov": gov}).serialize(T)


def _shacl(data: rdflib.Graph, shapes_ttl: str) -> list[str]:
    """Violations, one per line. The shapes are applied in the helper that cannot use the network (offline.py).
    Raises TaskFailed when they could not be applied, and ObaiError when the helper cannot run. These are never an
    empty or ordinary list: the checks below look for words in it, so a message there could be missed (a pass)."""
    from . import offline
    try:
        shapes = rdflib.Graph().parse(data=shapes_ttl, format="turtle")
    except Exception as e:  # noqa: BLE001
        raise offline.TaskFailed(f"the shapes cannot be read ({type(e).__name__})") from None
    if any(isinstance(o, rdflib.Literal) and offline.uses_service(str(o))
           for p in ("select", "ask", "construct", "update")
           for o in shapes.objects(None, rdflib.URIRef(SH + p))):
        raise offline.TaskFailed(f"the shapes were {offline.SERVICE_REFUSED}".replace("not run", "not applied"))
    return offline.call("shacl", data=data.serialize(format="nt"), shapes=shapes_ttl)


def status_problems(g: rdflib.Graph, terms: list[str], deprecated: dict[str, dict], base: str) -> list[str]:
    """Where the status of a term, or what is said of its deprecation, is not exactly what the owner signed. The
    shapes cannot see this: `sh:hasValue` accepts an "approved" beside a "deprecated", and they do not know the
    signed note. `deprecated`: the signed event of each deprecated term, by term ID (never read from the graph)."""
    gov, L, U = base + "gov/", rdflib.Literal, rdflib.URIRef
    out = []
    for t in terms:
        e = deprecated.get(t.removeprefix(base))
        want = {gov + "governanceStatus": {L("deprecated" if e else "approved")},
                OWL + "deprecated": {L(True)} if e else set(),
                gov + "deprecationNote": {L(e["note"], lang="en")} if e else set(),
                gov + "deprecatedIn": {L(e["version"])} if e else set(),
                gov + "deprecationEvent": {L(e["id"])} if e else set(),
                DCTERMS + "isReplacedBy": {U(base + e["replacement"])} if e and e["replacement"] else set()}
        for prop, values in want.items():
            if set(g.objects(U(t), U(prop))) != values:
                name = re.split("[/#]", prop)[-1]
                out.append(f"{t} Governance-{name}: not what the owner signed "
                           + ("(this term has a signed deprecation)" if e else "(this term has no signed deprecation)"))
    return out


def _not_applied(e: Exception) -> tuple[str, str]:
    """(status, detail) of a SHACL check whose shapes were not applied; both statuses block a release."""
    if isinstance(e, ObaiError):
        return "not_run", e.message
    return "fail", f"the shapes could not be applied: {e}"


# ----------------------------------------------------------------------------- pitfalls
def pitfalls(g: rdflib.Graph, terms: list[str]) -> list[str]:
    """The OOPS!-style pitfalls that can be checked mechanically, on this project's own terms that are not deprecated
    (imported terms count as connections only). The OOPS! web service is never called. Missing labels and
    definitions are errors already (QA-SHACL-02). Missing disjointness is not checked: terms cannot declare it yet."""
    R, RS, O = rdflib.RDF, rdflib.RDFS, rdflib.OWL
    own = {rdflib.URIRef(t) for t in terms}
    own = {t for t in own if (t, O.deprecated, rdflib.Literal(True)) not in g}
    classes = {t for t in own if (t, R.type, O.Class) in g}
    props = {t for t in own if (t, R.type, O.ObjectProperty) in g}
    out = []

    def above(t, pred) -> set:
        seen, todo = set(), list(g.objects(t, pred))
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo += g.objects(node, pred)
        return seen
    for p in props:
        family = {p} | above(p, RS.subPropertyOf)  # a domain or range can be inherited
        missing = [n for n, pred in (("domain", RS.domain), ("range", RS.range))
                   if not any((q, pred, None) in g for q in family)]
        if missing:
            out.append(f"{p}: no {' or '.join(missing)}")
    links = (RS.subClassOf, O.equivalentClass, O.disjointWith, RS.domain, RS.range, O.someValuesFrom,
             O.allValuesFrom, R.first)
    for c in classes:
        near = [o for pred in links for o in g.objects(c, pred) if o not in (c, O.Thing)]
        near += [s for pred in links for s in g.subjects(pred, c) if s != c]
        if not near:
            out.append(f"{c}: not connected to any other term")
    for pred, kind in ((RS.subClassOf, classes), (RS.subPropertyOf, props)):
        out += [f"{t}: its hierarchy loops back to itself" for t in kind if t in above(t, pred)]
    for kind in (classes, props):
        by_label: dict[tuple, set] = {}
        for t in kind:
            for lb in g.objects(t, RS.label):
                by_label.setdefault((lb.language or "", " ".join(str(lb).split()).casefold()), set()).add(str(t))
        out += [f"{', '.join(sorted(ts))}: same label ({lang}) \"{text}\""
                for (lang, text), ts in by_label.items() if len(ts) > 1]
    return sorted(out)


# ----------------------------------------------------------------------------- the gate
def run_gate(svc, release_graph_ttl: str, terms: list[str], cq_report: dict, inject: str = "",
             fixtures: list[str] | None = None, import_problems: list[str] | None = None,
             baseline_results: list[dict] | None = None) -> dict:
    """Run every check. `inject` (tests only) is extra Turtle merged into the release graph."""
    cfg = svc.config()
    gov = cfg["base_iri"] + "gov/"
    limit = reasoner_timeout(cfg)
    late = f"timed out after {limit:g} s; to allow more time: obai reasoner-timeout set SECONDS"
    checks = []

    # requirements and CQs (from the CQ report)
    req_items = []
    if cq_report.get("orsd_accepted") is None:
        req_items.append("ORSD has no accepted revision")
    req_items += [f"{s['cq']} has no accepted revision" for s in cq_report.get("cq_status", [])
                  if s["accepted_revision"] is None]
    if cq_report.get("design_orsd_mismatch"):
        req_items.append(cq_report["design_orsd_mismatch"])
    checks.append(result("QA-REQ-01", "fail" if req_items else "pass", "", req_items))
    cq_items = [f"{c['cq']}/{s['scenario']}: expected {s['expected_status']}, got {s['status']}"
                for c in cq_report.get("cqs", []) for s in c["scenarios"] if not s["check_ok"]]
    checks.append(result("QA-CQ-01", "fail" if cq_items else "pass", "", cq_items))

    graph = rdflib.Graph().parse(data=release_graph_ttl, format="turtle")
    if inject:
        graph.parse(data=inject, format="turtle")
    graph.remove((None, rdflib.URIRef(OWL + "imports"), None))  # imports are merged already; ROBOT never fetches

    # reasoner and profile (ROBOT)
    from .javarun import offline_problem
    tc = toolchain()
    why = "; ".join(tc["problems"]) if not tc["ok"] else offline_problem()
    if why:
        for cid in ("QA-REASON-01", "QA-REASON-02", "QA-ELK-01", "QA-PROFILE-01"):
            checks.append(result(cid, "not_run", why))
    else:
        work = Path(tempfile.mkdtemp(prefix="obai-gate-", dir=svc.store.path(".obai") if svc.store.path(".obai").exists()
                                     else None))
        try:
            (work / "graph.ttl").write_text(graph.serialize(format="turtle"), encoding="utf-8")
            outcome, out = _robot(["reason", "--reasoner", "hermit", "--input", "graph.ttl", "--output", "r.ttl"], work,
                                  limit)
            if outcome == "timeout":
                checks += [result("QA-REASON-01", "inconclusive", f"HermiT {late}"),
                           result("QA-REASON-02", "inconclusive", f"HermiT {late}")]
            elif "ontology is inconsistent" in out:
                checks += [result("QA-REASON-01", "fail", "the release graph is inconsistent"),
                           result("QA-REASON-02", "not_applicable", "not computed: the graph is inconsistent")]
            else:
                unsat = re.findall(r"unsatisfiable: (\S+)", out)
                checks.append(result("QA-REASON-01", "pass" if outcome == "ok" or unsat else "fail",
                                     "" if outcome == "ok" or unsat else "HermiT failed"))
                checks.append(result("QA-REASON-02", "fail" if unsat else "pass", "", unsat))
            outcome, out = _robot(["reason", "--reasoner", "ELK", "--input", "graph.ttl", "--output", "e.ttl"], work,
                                  limit)
            logical = "unsatisfiable" in out or "inconsistent" in out  # reported by QA-REASON-01/02
            elk = "pass" if outcome == "ok" or logical else ("inconclusive" if outcome == "timeout" else "fail")
            checks.append(result("QA-ELK-01", elk,
                                 "ELK covers the EL-supported portion only; HermiT results decide DL claims"))
            outcome, out = _robot(["validate-profile", "--profile", "DL", "--input", "graph.ttl", "--output",
                                   "profile.txt"], work, limit)
            report = (work / "profile.txt").read_text(encoding="utf-8") if (work / "profile.txt").exists() else ""
            if outcome == "timeout":
                checks.append(result("QA-PROFILE-01", "inconclusive", late))
            elif "NOT in profile" in report:
                items = sorted({re.sub(r" in (annotation|axiom) \[.*$", "", ln).strip()
                                for ln in report.splitlines()[1:] if ln.strip()})
                checks.append(result("QA-PROFILE-01", "fail", "not in OWL 2 DL", items[:50]))
            elif "in profile" in report:
                checks.append(result("QA-PROFILE-01", "pass"))
            else:
                checks.append(result("QA-PROFILE-01", "fail", "profile report missing"))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    # SHACL
    shapes = shapes_bytes(svc, terms).decode("utf-8")
    from .offline import TaskFailed
    try:
        viol = _shacl(graph, shapes)
    except (TaskFailed, ObaiError) as e:
        for cid in ("QA-SHACL-01", "QA-SHACL-02"):
            checks.append(result(cid, *_not_applied(e)))
    else:
        gov_v = sorted({v for v in viol if "Governance" in v}
                       | set(status_problems(graph, terms, svc._deprecations(), cfg["base_iri"])))
        lang_v = [v for v in viol if "Language" in v]
        checks.append(result("QA-SHACL-01", "fail" if gov_v else "pass", "", gov_v))
        checks.append(result("QA-SHACL-02", "fail" if lang_v else "pass", "", lang_v))
    hand = [svc.store.path(rel) for rel in svc.store.list("shapes", ".ttl")]
    if not hand:
        checks.append(result("QA-SHACL-03", "not_applicable", "no hand-written shapes in shapes/"))
    else:
        hv = []
        try:
            for fx in fixtures or []:
                g = rdflib.Graph().parse(data=release_graph_ttl, format="turtle")
                g.parse(data=fx, format="turtle")
                for h in hand:
                    hv += _shacl(g, h.read_text(encoding="utf-8"))
        except (TaskFailed, ObaiError) as e:
            checks.append(result("QA-SHACL-03", *_not_applied(e)))
        else:
            checks.append(result("QA-SHACL-03", "fail" if hv else "pass", "", sorted(set(hv))))

    imp = import_problems or []
    checks.append(result("QA-IMPORT-01", "fail" if imp else "pass", "", imp))
    if not baseline_results:
        checks.append(result("QA-BASELINE-01", "not_applicable", "no baseline in the import lock"))
    else:
        bad = [f"{b['query']}: {b['status']} ({b['detail']})" for b in baseline_results if b["status"] != "passed"]
        checks.append(result("QA-BASELINE-01", "fail" if bad else "pass", "", bad))

    found = pitfalls(graph, terms)
    checks.append(result("QA-PITFALL-01", "fail" if found else "pass",
                         "advice only: never blocks a release" if found else "", found))

    blocking = [c["id"] for c in checks if c["severity"] == "error" and c["status"] in ("fail", "not_run", "inconclusive")]
    return {"ok": not blocking, "blocking": blocking, "checks": checks, "robot": tc["version"] if tc["ok"] else None}


def shapes_bytes(svc, terms: list[str]) -> bytes:
    """The shapes of a release. The gate checks with the same ones, so what is shipped is what was checked."""
    cfg = svc.config()
    base = cfg["base_iri"]
    return generated_shapes(terms, cfg.get("languages", ["en", "fr"]), base + "gov/",
                            [base + t for t in svc._deprecations()])


def require_toolchain() -> None:
    tc = toolchain()
    if not tc["ok"]:
        raise ObaiError("missing_dependency", "; ".join(tc["problems"]))
