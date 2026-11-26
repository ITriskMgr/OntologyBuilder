"""Compatibility report between a release and its parent.

Classification (strongest wins):
  breaking  - a released term disappears or changes its logical meaning (type, domain, range,
              superclass/superproperty), or a consumer query of the parent release changes answer
  additive  - new terms only
  editorial - labels, definitions, translation status, governance annotations only
  none      - no observable change

Asserted changes are reported; inferred changes and tighter shapes are not analysed yet
(BACKLOG 21). Consumer queries are the parent bundle's own CQ queries and fixtures, rerun
against the new ontology, so a consumer's sample answers are checked as they were shipped.
"""
from __future__ import annotations

import json
from pathlib import Path

import rdflib

from .service import run_oracle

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


def compare(parent_dir: Path, new_ontology_ttl: str, base_iri: str) -> dict:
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
    queries = []
    for exp_file in sorted((parent_dir / "expected").glob("*.json")):
        exp = json.loads(exp_file.read_text(encoding="utf-8"))
        query = (parent_dir / "queries" / f"{exp_file.stem}.rq").read_text(encoding="utf-8")
        for sc in exp["scenarios"]:
            if not sc.get("fixture"):
                continue
            fx = (parent_dir / sc["fixture"]).read_text(encoding="utf-8")
            expect = sc.get("expect", sc.get("expected_rows"))
            before = run_oracle((parent_dir / "ontology/core.ttl").read_text(encoding="utf-8"), fx, query,
                                exp["oracle"], expect)
            after = run_oracle(new_ontology_ttl, fx, query, exp["oracle"], expect)
            same = before["status"] == after["status"] and before["rows"] == after["rows"]
            queries.append({"cq": exp_file.stem, "scenario": sc["scenario"], "before": before["status"],
                            "after": after["status"], "unchanged": same})
            if not same:
                changes.append({"term": f"{exp_file.stem}/{sc['scenario']}", "change": "consumer answer changed",
                                "class": "breaking"})
    level = max((c["class"] for c in changes), key=lambda c: RANK[c], default="none")
    return {"parent": parent_dir.name, "classification": level, "changes": changes, "consumer_queries": queries,
            "scope": "asserted changes and consumer queries; inferred changes and shapes not analysed"}
