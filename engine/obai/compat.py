"""Compatibility report between a release and its parent.

Classification (strongest wins):
  breaking  - a released term disappears or changes its logical meaning (type, domain, range,
              superclass/superproperty, asserted or inferred), or a consumer query of the parent
              release changes answer
  additive  - new terms only
  editorial - labels, definitions, translation status, governance annotations, generated shapes
  none      - no observable change

Inferred changes (releases only): HermiT, through ROBOT, classifies each release with the imports it
ships, and the named superclasses, superproperties and equivalents of every released term are compared.
This catches a term whose meaning changes because an import or another term did. It is not a comparison
of everything each release entails. If the reasoner cannot run, times out or fails, the report says so and
the release is blocked, as by the quality gate. Generated shapes are compared constraint by constraint; they apply
only to this ontology's own terms, never to consumer data, so a tighter shape is editorial.

Consumer queries are the parent bundle's own CQ queries and fixtures, rerun against the new ontology,
so a consumer's sample answers are checked as they were shipped.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import rdflib

from .service import run_oracle
from .util import inside

LOGICAL = {str(rdflib.RDF.type), str(rdflib.RDFS.domain), str(rdflib.RDFS.range), str(rdflib.RDFS.subClassOf),
           str(rdflib.RDFS.subPropertyOf)}
RANK = {"none": 0, "editorial": 1, "additive": 2, "breaking": 3}


def _terms(ttl: str, base: str) -> dict[str, dict[str, set]]:
    g = rdflib.Graph().parse(data=ttl, format="turtle")
    out: dict[str, dict[str, set]] = {}
    for s, p, o in g:
        if isinstance(s, rdflib.URIRef) and str(s).startswith(base) and "/" not in str(s)[len(base):]:
            out.setdefault(str(s), {}).setdefault(str(p), set()).add(o.n3())
    return out


SUPER = ((rdflib.RDFS.subClassOf, rdflib.OWL.equivalentClass),
         (rdflib.RDFS.subPropertyOf, rdflib.OWL.equivalentProperty))
TOP = {str(rdflib.OWL.Thing), str(rdflib.OWL.topObjectProperty)}
SHACL_TARGET = rdflib.URIRef("http://www.w3.org/ns/shacl#targetNode")


def inferred_supers(ttls: list[str], terms: set[str], timeout: float) -> tuple[str, set[tuple[str, str, str]]]:
    """(status, {(term, property, named superterm)}) after HermiT classifies the merged graphs.
    status: ok | not_run | inconclusive (timeout, inconsistent graph or reasoner failure)."""
    from .javarun import offline_problem
    from .quality import _robot, toolchain
    if not toolchain()["ok"] or offline_problem():
        return "not_run", set()
    g = rdflib.Graph()
    for ttl in ttls:
        g.parse(data=ttl, format="turtle")
    g.remove((None, rdflib.OWL.imports, None))  # imports are merged already; ROBOT never fetches
    with tempfile.TemporaryDirectory(prefix="obai-compat-") as tmp:
        work = Path(tmp)
        (work / "graph.ttl").write_text(g.serialize(format="turtle"), encoding="utf-8")
        outcome, _ = _robot(["reason", "--reasoner", "hermit", "--axiom-generators",
                             "SubClass EquivalentClass SubObjectProperty EquivalentObjectProperty",
                             "--input", "graph.ttl", "--output", "out.ttl"], work, timeout)
        if outcome != "ok" or not (work / "out.ttl").exists():
            return "inconclusive", set()
        g.parse(work / "out.ttl", format="turtle")  # asserted and inferred together
    found = set()
    for sub, eq in SUPER:
        for t in terms:
            seen, todo = set(), [rdflib.URIRef(t)]
            while todo:
                node = todo.pop()
                for o in [*g.objects(node, sub), *g.objects(node, eq), *g.subjects(eq, node)]:
                    if isinstance(o, rdflib.URIRef) and o not in seen:
                        seen.add(o)
                        todo.append(o)
            found |= {(t, str(sub), str(o)) for o in seen if str(o) != t and str(o) not in TOP}
    return "ok", found


def _inferred_changes(parent_dir: Path, old: dict, new: dict, new_ttl: str, imports: list[str],
                      timeout: float) -> tuple[str, list[dict]]:
    manifest = json.loads((parent_dir / "manifest.json").read_text(encoding="utf-8"))
    before_ttls = [(parent_dir / "ontology/core.ttl").read_text(encoding="utf-8")] + [
        inside(parent_dir, e["file"]).read_text(encoding="utf-8") for e in manifest["dependency_lock"]["imports"]]
    kept = set(old) & set(new)
    status, before = inferred_supers(before_ttls, kept, timeout)
    if status != "ok":
        return status, []
    status, after = inferred_supers([new_ttl, *imports], kept, timeout)
    if status != "ok":
        return status, []
    changes = []
    for t, p, o in sorted(before ^ after):
        node = rdflib.URIRef(o).n3()
        if (node in old[t].get(p, set())) != (node in new[t].get(p, set())):
            continue  # already reported as an asserted change
        gained = (t, p, o) in after
        added_term = gained and o in new and o not in old  # only says where a new term sits
        changes.append({"term": t, "change": "inferred gained" if gained else "inferred lost", "property": p,
                        "value": node, "class": "additive" if added_term else "breaking"})
    return "ok", changes


def _shape_changes(old_ttl: str, new_ttl: str) -> list[dict]:
    """Constraints added to or removed from the generated shapes (which terms they target is not a constraint)."""
    def constraints(ttl: str) -> set[tuple]:
        return {(str(s), str(p), o.n3()) for s, p, o in rdflib.Graph().parse(data=ttl, format="turtle")
                if p != SHACL_TARGET}
    a, b = constraints(old_ttl), constraints(new_ttl)
    return [{"term": s, "change": "shape constraint " + ("added" if (s, p, o) in b else "removed"), "property": p,
             "value": o, "class": "editorial"} for s, p, o in sorted(a ^ b)]


def compare(parent_dir: Path, new_ontology_ttl: str, base_iri: str, *, imports: list[str] | None = None,
            shapes: str | None = None, timeout: float = 120) -> dict:
    """`imports` (the Turtle of the imports the new release ships) turns the inferred comparison on; `shapes` (the
    new generated shapes) turns the shape comparison on."""
    parent_dir = Path(parent_dir)
    old = _terms((parent_dir / "ontology/core.ttl").read_text(encoding="utf-8"), base_iri)
    new = _terms(new_ontology_ttl, base_iri)
    changes = []
    for t in sorted(set(old) | set(new)):
        if t not in new:
            changes.append({"term": t, "change": "removed", "class": "breaking"})
            continue
        if t not in old:
            changes.append({"term": t, "change": "added", "class": "additive"})
            continue
        for p in sorted(set(old[t]) | set(new[t])):
            a, b = sorted(old[t].get(p, set())), sorted(new[t].get(p, set()))
            if a != b:
                changes.append({"term": t, "change": "modified", "property": p, "before": a, "after": b,
                                "class": "breaking" if p in LOGICAL else "editorial"})
    inferred = "not_analysed"
    if imports is not None:
        inferred, found = _inferred_changes(parent_dir, old, new, new_ontology_ttl, imports, timeout)
        changes += found
    parent_shapes = parent_dir / "ontology/shapes.ttl"
    compare_shapes = shapes is not None and parent_shapes.exists()
    if compare_shapes:
        changes += _shape_changes(parent_shapes.read_text(encoding="utf-8"), shapes)
    queries = []
    for exp_file in sorted((parent_dir / "expected").glob("*.json")):
        exp = json.loads(exp_file.read_text(encoding="utf-8"))
        query = (parent_dir / "queries" / f"{exp_file.stem}.rq").read_text(encoding="utf-8")
        for sc in exp["scenarios"]:
            if not sc.get("fixture"):
                continue
            fx = inside(parent_dir, sc["fixture"]).read_text(encoding="utf-8")
            expect = sc.get("expect", sc.get("expected_rows"))
            before = run_oracle((parent_dir / "ontology/core.ttl").read_text(encoding="utf-8"), fx, query,
                                exp["oracle"], expect)
            after = run_oracle(new_ontology_ttl, fx, query, exp["oracle"], expect)
            not_run = next((r["detail"] for r in (before, after) if r.get("not_run")), None)
            same = not not_run and before["status"] == after["status"] and before["rows"] == after["rows"]
            queries.append({"cq": exp_file.stem, "scenario": sc["scenario"], "before": before["status"],
                            "after": after["status"], "unchanged": same})
            if not same:
                changes.append({"term": f"{exp_file.stem}/{sc['scenario']}", "class": "breaking", "change":
                                f"consumer answer not compared ({not_run})" if not_run
                                else "consumer answer changed"})
    level = max((c["class"] for c in changes), key=lambda c: RANK[c], default="none")
    return {"parent": parent_dir.name, "classification": level, "changes": changes, "consumer_queries": queries,
            "inferred": inferred, "shapes": "ok" if compare_shapes else "not_analysed",
            "scope": "asserted changes and consumer queries"
                     + ("; inferred superterms and equivalents of released terms (HermiT)" if inferred == "ok"
                        else f"; inferred changes: {inferred.replace('_', ' ')}")
                     + ("; generated shapes" if compare_shapes else "; generated shapes: not analysed")}
