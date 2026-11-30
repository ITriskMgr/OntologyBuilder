"""Benchmark harness (increment F): rebuild part of a hand-built ontology from its source corpus and compare.

The benchmark workspace is an ordinary OntologyBuilder project (never a fixture) kept outside the repository.
`benchmark/` inside it holds the frozen inputs and the results:

  reference.json   terms of the reference slice (labels, definitions, parents, domain/range, module), extracted
                   read-only from the reference ontology, with the SHA-256 of every file it came from
  manifest.yaml    frozen inputs: reference digest, corpus digest, prompt version and hash, OntologyBuilder version,
                   independence flag and tuning log (any change made after seeing results is recorded and clears
                   the flag, as in CRGO's blind-test log)
  runs/RUN-n.json  per-run alignment (private: term names and labels of both sides)
  report.md/.json  comparison of runs; public-metrics.json carries counts only

Benchmark runs never merge: candidates are read from each run's private cache, so runs stay independent.

Alignment (no reviewer): a candidate matches a reference term
  exact      a normalised name or label (EN or FR, incl. alternative labels; case, accents, punctuation and plural
             -s folded) is equal, same kind family
  close      lexical (trigram) similarity >= 0.78, or semantic (MiniLM) >= 0.85, same kind family
Strict recall = reference terms with an exact match / eligible reference terms; lenient adds close matches.
"Alignment precision" (matched candidates / all candidates) is an automatic upper-bound-style indicator, not the
reviewed precision the spec asks for, which stays pending until a human grades a sample.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from .util import ObaiError, digest, sha256_bytes

KIND = {"Class": "class", "ObjectProperty": "object_property", "DatatypeProperty": "datatype_property"}
ELIGIBLE = ("class", "object_property")  # what term-extraction@1 can propose
LEXICAL_CLOSE, SEMANTIC_CLOSE = 0.78, 0.85
RULES = {"version": "align@2", "lexical_close": LEXICAL_CLOSE, "semantic_close": SEMANTIC_CLOSE,
         "exact": "EN/FR labels and alternative labels; case, accents, punctuation and plural -s folded",
         "family": "class vs property"}


def _norm(s: str) -> str:
    from .matching import fold
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s or "")
    words = re.sub(r"[^a-z0-9à-ÿ]+", " ", fold(s).lower()).split()
    # plural folding: "releases" = "release" (not "ss" endings such as "process")
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words)


def extract_reference(onto_dir: Path, modules: list[str]) -> dict:
    """Read-only extraction of the reference slice: one module file per name (e.g. crgo-core.ttl)."""
    import rdflib
    from rdflib.namespace import OWL, RDF, RDFS, SKOS
    onto_dir = Path(onto_dir)
    files, terms = {}, {}
    for m in modules:
        candidates = sorted(onto_dir.glob(f"*-{m}.ttl")) or sorted(onto_dir.glob(f"{m}.ttl"))
        if len(candidates) != 1:
            raise ObaiError("not_found", f"module {m!r}: expected one file *-{m}.ttl in {onto_dir}")
        f = candidates[0]
        data = f.read_bytes()
        files[f.name] = sha256_bytes(data)
        g = rdflib.Graph().parse(data=data.decode("utf-8"), format="turtle")
        for kind_iri, kind in KIND.items():
            for s in g.subjects(RDF.type, OWL[kind_iri]):
                if not isinstance(s, rdflib.URIRef) or (s, OWL.deprecated, rdflib.Literal(True)) in g:
                    continue
                labels = {str(o.language or ""): str(o) for o in g.objects(s, RDFS.label)}
                if not labels.get("en"):
                    continue
                alt = sorted(str(o) for o in g.objects(s, SKOS.altLabel))
                defs = {str(o.language or ""): str(o) for o in g.objects(s, SKOS.definition)}
                ref = lambda p: sorted(str(o) for o in g.objects(s, p) if isinstance(o, rdflib.URIRef))  # noqa: E731
                terms[str(s)] = {"iri": str(s), "kind": kind, "module": m,
                                 "labels": {k: v for k, v in labels.items() if k in ("en", "fr")}, "alt": alt,
                                 "definitions": {k: v for k, v in defs.items() if k in ("en", "fr")},
                                 "parents": ref(RDFS.subClassOf) + ref(RDFS.subPropertyOf),
                                 "domain": ref(RDFS.domain), "range": ref(RDFS.range)}
    ordered = [terms[k] for k in sorted(terms)]
    counts = {k: sum(1 for t in ordered if t["kind"] == k) for k in KIND.values()}
    return {"files": files, "modules": modules, "terms": ordered, "counts": counts,
            "digest": digest({"files": files, "terms": ordered})}


def _keys(labels: dict, alt: list, name: str = "") -> set[str]:
    keys = {_norm(v) for v in labels.values() if v} | {_norm(a) for a in alt if a}
    if name:
        keys.add(_norm(name))
    return {k for k in keys if k}


def _family(kind: str) -> str:
    return "property" if kind.endswith("property") else "class"


def align(reference: dict, candidates: list[dict], semantic: bool = True) -> dict:
    """candidates: [{name, kind, labels, definitions?, confidence?, passage?}] → alignment and metrics."""
    from .matching import lexical
    refs = reference["terms"]
    eligible = [r for r in refs if r["kind"] in ELIGIBLE]
    by_key: dict[tuple[str, str], list[str]] = {}
    for r in eligible:
        for k in _keys(r["labels"], r["alt"]):
            by_key.setdefault((_family(r["kind"]), k), []).append(r["iri"])
    enc = None
    if semantic:
        try:
            from .matching import _encoder
            enc = _encoder()
        except Exception:  # noqa: BLE001 - semantic matching is optional
            enc = None
    ref_text = {r["iri"]: r["labels"].get("en", "") for r in eligible}
    ref_vecs = None
    if enc is not None and eligible:
        ref_vecs = enc([ref_text[r["iri"]] for r in eligible])
    matches, unmatched = [], []
    # dedupe candidates by normalised name (the same term proposed from several passages counts once)
    seen: dict[tuple[str, str], dict] = {}
    for c in candidates:
        k = (_family(c.get("kind", "class")), _norm(c["name"]))
        if k[1] and k not in seen:
            seen[k] = c
    cands = list(seen.values())
    cand_vecs = enc([c["labels"].get("en") or c["name"] for c in cands]) if enc is not None and cands else None
    for i, c in enumerate(cands):
        fam = _family(c["kind"])
        hit = set()
        for k in _keys(c.get("labels", {}), [], c["name"]):
            hit |= set(by_key.get((fam, k), []))
        if hit:
            matches.append({"candidate": c["name"], "reference": sorted(hit), "how": "exact",
                            "confidence": c.get("confidence", "")})
            continue
        best, how, score = None, None, 0.0
        for j, r in enumerate(eligible):
            if _family(r["kind"]) != fam:
                continue
            lx = max((lexical(c["labels"].get("en") or c["name"], v) for v in [r["labels"].get("en", "")] + r["alt"]
                      if v), default=0.0)
            sm = float(cand_vecs[i] @ ref_vecs[j]) if cand_vecs is not None else 0.0
            if lx >= LEXICAL_CLOSE and lx > score:
                best, how, score = r["iri"], "close-lexical", lx
            if sm >= SEMANTIC_CLOSE and sm > score:
                best, how, score = r["iri"], "close-semantic", sm
        if best:
            matches.append({"candidate": c["name"], "reference": [best], "how": how, "score": round(score, 3),
                            "confidence": c.get("confidence", "")})
        else:
            unmatched.append({"candidate": c["name"], "kind": c["kind"], "confidence": c.get("confidence", "")})
    exact_refs = {r for m in matches if m["how"] == "exact" for r in m["reference"]}
    any_refs = {r for m in matches for r in m["reference"]}
    one_to_many = [m for m in matches if len(m["reference"]) > 1]

    def rate(n, d):
        return {"n": n, "of": d, "rate": round(n / d, 3) if d else None}
    per_kind, per_module = {}, {}
    for kind in ELIGIBLE:
        rs = [r["iri"] for r in eligible if r["kind"] == kind]
        per_kind[kind] = {"recall_strict": rate(len(exact_refs & set(rs)), len(rs)),
                          "recall_lenient": rate(len(any_refs & set(rs)), len(rs))}
    for m in reference["modules"]:
        rs = [r["iri"] for r in eligible if r["module"] == m]
        per_module[m] = {"recall_strict": rate(len(exact_refs & set(rs)), len(rs)),
                         "recall_lenient": rate(len(any_refs & set(rs)), len(rs))}
    bands = {}
    for band in ("high", "medium", "low", ""):
        cs = [c for c in cands if c.get("confidence", "") == band]
        if cs:
            names = {c["name"] for c in cs}
            bands[band or "unstated"] = rate(sum(1 for m in matches if m["candidate"] in names), len(cs))
    # structure: for a matched property whose candidate domain (or range) names a matched candidate class, does
    # that class map to the reference property's domain (or range)? term-extraction@1 has no parent field, so
    # class hierarchy cannot be compared.
    ref_by = {r["iri"]: r for r in eligible}
    cand_by = {c["name"]: c for c in cands}
    cand_to_ref = {m["candidate"]: m["reference"][0] for m in matches}
    checked = agree = 0
    for m in matches:
        c = cand_by[m["candidate"]]
        for field in ("domain", "range"):
            target = c.get(field)
            if target and target in cand_to_ref:
                checked += 1
                agree += cand_to_ref[target] in ref_by.get(m["reference"][0], {}).get(field, [])
    fr = sum(1 for m in matches if cand_by[m["candidate"]].get("labels", {}).get("fr"))
    families = {}
    all_fams = sorted({c.get("family") for c in candidates if c.get("family")})
    for fam in all_fams:  # recall from each source family alone (calibration vs held-out)
        names = {_norm(c["name"]) for c in candidates if c.get("family") == fam}
        refs_f = {r for m in matches if _norm(m["candidate"]) in names for r in m["reference"]}
        families[fam] = rate(len(refs_f), len(eligible))
    return {
        "reference": {"eligible": len(eligible), "by_kind": reference["counts"],
                      "not_eligible": {"datatype_property": reference["counts"].get("datatype_property", 0),
                                       "why": "term-extraction@1 proposes classes and object properties only"}},
        "candidates": {"distinct": len(cands), "raw": len(candidates)},
        "recall_strict": rate(len(exact_refs), len(eligible)), "recall_lenient": rate(len(any_refs), len(eligible)),
        "alignment_precision": rate(len(matches), len(cands)),
        "per_kind": per_kind, "per_module": per_module, "per_confidence_band": bands,
        "domain_range_agreement": rate(agree, checked),
        "class_hierarchy": "not compared: term-extraction@1 proposes no parent",
        "recall_by_source_family": families, "rules": RULES,
        "french_label_on_matches": rate(fr, len(matches)),
        "one_to_many": len(one_to_many), "semantic_matching": enc is not None,
        "thresholds": {"lexical": LEXICAL_CLOSE, "semantic": SEMANTIC_CLOSE},
        "reviewed_precision": "pending (grading deferred by the owner)",
        "matches": matches, "unmatched_candidates": unmatched,
        "missed_reference": sorted(set(ref_by) - any_refs),
    }


class BenchmarkMixin:
    BENCH = "benchmark"

    def benchmark_manifest(self) -> dict | None:
        return self.store.read_yaml(f"{self.BENCH}/manifest.yaml")

    def benchmark_init(self, reference_dir: str, modules: list[str], corpus: list[str], *, rights: str,
                       name: str, prompt_version: str = "term-extraction@1", families: dict | None = None,
                       calibration: str = "", disclosure: str = "", refreeze: bool = False, request_id: str) -> dict:
        if self.config().get("fixture") and not name.startswith("synthetic"):
            raise ObaiError("policy_denied", "a real benchmark runs in an ordinary project, not a fixture")
        if self.benchmark_manifest():
            cache = self.store.path("private/run-cache")
            has_runs = cache.is_dir() and any(cache.iterdir())
            if not refreeze or has_runs:
                raise ObaiError("conflict", "this workspace already has a frozen benchmark"
                                + (" with runs; it can no longer be re-frozen" if has_runs else ""))
        t0 = time.perf_counter()
        ref = extract_reference(Path(reference_dir), modules)
        t_ref = time.perf_counter() - t0
        registered, t0 = [], time.perf_counter()
        fam_of = {}
        for i, path in enumerate(corpus):
            r = self.register_source(path, title=Path(path).stem, rights=rights, confidential=False,
                                     authority="primary", request_id=f"{request_id}-src-{i}")
            sid = r.get("source") or r.get("source_id")
            registered.append(sid)
            fam = next((f for pfx, f in (families or {}).items() if str(Path(path).resolve()).startswith(pfx)), None)
            fam_of[sid] = fam or Path(path).parent.name
        t_ingest = time.perf_counter() - t0
        _, prompt_hash = self.prompt(prompt_version)
        manifest = {"name": name, "reference": {"dir_name": Path(reference_dir).name, "modules": modules,
                                                 "files": ref["files"], "digest": ref["digest"],
                                                 "counts": ref["counts"]},
                    "corpus": {"sources": len(registered), "digest": self.corpus_digest(), "rights": rights},
                    "prompt": {"version": prompt_version, "sha256": prompt_hash},
                    "obai_version": __import__("obai").__version__, "independent": True, "tuning_log": [],
                    "alignment_rules": RULES, "source_families": fam_of,
                    "calibration": calibration or "none declared: no tuning planned; any tuning makes the benchmark "
                                                  "not independent",
                    "corpus_disclosure": disclosure or "none",
                    "refrozen": bool(refreeze),
                    "timings": {"reference_extract_s": round(t_ref, 2), "corpus_ingest_s": round(t_ingest, 2),
                                "passages": len(self._passages())}}

        def fn(tx):
            tx.write(f"{self.BENCH}/reference.json", json.dumps(ref, indent=1, ensure_ascii=False, sort_keys=True))
            tx.write_yaml(f"{self.BENCH}/manifest.yaml", manifest)
            return {"benchmark": name, "reference_terms": ref["counts"], "sources": len(registered),
                    "passages": manifest["timings"]["passages"], "timings": manifest["timings"]}
        return self.mutate("benchmark.init", f"{request_id}-init-{uuid.uuid4().hex[:8]}", None, fn)

    def benchmark_reference(self) -> dict:
        p = self.store.path(f"{self.BENCH}/reference.json")
        if not p.exists():
            raise ObaiError("not_found", "no frozen benchmark in this workspace (obai benchmark init)")
        return json.loads(p.read_text(encoding="utf-8"))

    def benchmark_frozen_problems(self) -> list[str]:
        m = self.benchmark_manifest()
        problems = []
        if m["corpus"]["digest"] != self.corpus_digest():
            problems.append("the corpus changed since the benchmark was frozen")
        if self.prompt(m["prompt"]["version"])[1] != m["prompt"]["sha256"]:
            problems.append("the prompt changed since the benchmark was frozen")
        if digest({"files": self.benchmark_reference()["files"], "terms": self.benchmark_reference()["terms"]}) \
                != m["reference"]["digest"]:
            problems.append("the frozen reference file changed")
        return problems

    def benchmark_estimate(self, provider, budget_usd: float | None = None) -> dict:
        plan = self.plan_run(provider, prompt_version=self.benchmark_manifest()["prompt"]["version"],
                             budget_usd=budget_usd)
        return {k: plan[k] for k in ("provider", "estimate", "price", "budget_usd", "data_classes_sent")
                if k in plan} | {"passages": len(plan["planned"]), "withheld": len(plan["withheld"])}

    def _run_candidates(self, rid: str) -> list[dict]:
        cache = self.store.folder(self._run_dir(rid))
        if not cache.is_dir():
            raise ObaiError("not_found", f"no run {rid}")
        fams = (self.benchmark_manifest() or {}).get("source_families", {})
        src_of = {p["key"]: p["row"]["source_id"] for p in self._passages()}
        out = []
        for f in sorted(cache.glob("*.json")):
            if f.name in ("state.json", "summary.json"):
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
            sid = src_of.get(f.stem)
            for c in d.get("response", {}).get("candidates", []):
                out.append({**c, "passage": f.stem, "source": sid, "family": fams.get(sid)})
        return out

    def benchmark_align(self, rid: str, *, request_id: str, semantic: bool = True) -> dict:
        problems = self.benchmark_frozen_problems()
        res = align(self.benchmark_reference(), self._run_candidates(rid), semantic=semantic)
        cache = self.store.folder(self._run_dir(rid))
        st = json.loads((cache / "state.json").read_text())
        summ = json.loads((cache / "summary.json").read_text()) if (cache / "summary.json").exists() else {}
        res["run"] = {"id": rid, "status": st.get("status"), "spent_usd": st.get("spent_usd"),
                      "failures": len(st.get("failures", [])), "provider": summ.get("provider"),
                      "usage": summ.get("usage"), "passages": summ.get("passages"),
                      "stop_detail": summ.get("stop_detail")}
        res["engine"] = __import__("obai").__version__
        res["frozen_problems"] = problems
        res["independent"] = self.benchmark_manifest()["independent"] and not problems

        def fn(tx):
            tx.write(f"{self.BENCH}/runs/{rid}.json", json.dumps(res, indent=1, ensure_ascii=False, sort_keys=True))
            return {k: res[k] for k in ("recall_strict", "recall_lenient", "alignment_precision", "candidates",
                                        "independent", "frozen_problems")}
        return self.mutate("benchmark.align", request_id, None, fn)

    def benchmark_tuning(self, note: str, *, request_id: str) -> dict:
        """Record a change made after seeing results (prompt, settings, corpus): the benchmark is no longer
        independent from then on."""
        if not note.strip():
            raise ObaiError("schema_validation", "describe the change")
        m = dict(self.benchmark_manifest())

        def fn(tx):
            m["independent"] = False
            m["tuning_log"] = list(m.get("tuning_log", [])) + [{"time": self.clock.now(), "note": note.strip()}]
            tx.write_yaml(f"{self.BENCH}/manifest.yaml", m)
            return {"independent": False, "tuning_log": m["tuning_log"]}
        return self.mutate("benchmark.tuning", request_id, None, fn)

    def benchmark_report(self, *, request_id: str) -> dict:
        m = self.benchmark_manifest()
        runs = {}
        d = self.store.folder(f"{self.BENCH}/runs")
        for f in sorted(d.glob("*.json")) if d.is_dir() else []:
            runs[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        rows = []
        for rid, r in runs.items():
            prov = (r["run"].get("provider") or {})
            rows.append({"run": rid, "provider": prov.get("provider"), "model": prov.get("model"),
                         "local": prov.get("local"), "status": r["run"]["status"],
                         "cost_usd": r["run"]["spent_usd"], "failures": r["run"]["failures"],
                         "candidates": r["candidates"]["distinct"], "recall_strict": r["recall_strict"]["rate"],
                         "recall_lenient": r["recall_lenient"]["rate"],
                         "alignment_precision": r["alignment_precision"]["rate"],
                         "passages_done": (r["run"].get("passages") or {}).get("done"),
                         "passages_planned": (r["run"].get("passages") or {}).get("planned"),
                         "rules": r.get("rules", {}).get("version", "align@1"),
                         "domain_range_agreement": r.get("domain_range_agreement", {}).get("rate"),
                         "french_labels": r["french_label_on_matches"]["rate"], "independent": r["independent"]})
        # A run that did no work (every call failed, or it stopped before its first passage) is not a result:
        # it is named under the table and left out of the rows and of the provider comparison.
        empty = [r for r in rows if not r["passages_done"] and not r["candidates"]]
        rows = [r for r in rows if r not in empty]
        runs = {rid: r for rid, r in runs.items() if rid in {x["run"] for x in rows}}
        skipped = [{"run": r["run"], "status": r["status"], "failures": r["failures"]} for r in empty]
        agreement = None
        rule_versions = {r["rules"] for r in rows}
        if len(rule_versions) > 1:
            agreement = {"refused": f"runs were aligned under different rules {sorted(rule_versions)}; re-align them"}
        elif len(runs) >= 2:
            a, b = list(runs.values())[-2:]
            sa = {x for mm in a["matches"] for x in mm["reference"]}
            sb = {x for mm in b["matches"] for x in mm["reference"]}
            agreement = {"recovered_by_both": len(sa & sb), "only_" + a["run"]["id"]: len(sa - sb),
                         "only_" + b["run"]["id"]: len(sb - sa),
                         "jaccard": round(len(sa & sb) / len(sa | sb), 3) if sa | sb else None}
        public = {"benchmark": m["name"], "reference": m["reference"]["counts"], "modules": m["reference"]["modules"],
                  "corpus_sources": m["corpus"]["sources"], "prompt": m["prompt"], "independent": m["independent"],
                  "tuning_changes": len(m.get("tuning_log", [])), "runs": rows, "skipped_runs": skipped,
                  "provider_agreement": agreement,
                  "reviewed_precision": "pending (grading deferred)", "obai_version": m["obai_version"],
                  "corpus_disclosure": m.get("corpus_disclosure"), "calibration": m.get("calibration")}
        lines = [f"# Benchmark report — {m['name']}", "",
                 f"Reference: {', '.join(m['reference']['modules'])} ({m['reference']['counts']}); corpus: "
                 f"{m['corpus']['sources']} sources; prompt {m['prompt']['version']}; independent: "
                 f"{'yes' if m['independent'] else 'NO (tuned after seeing results)'}.", "",
                 f"Calibration and held-out: {m.get('calibration', 'not declared')}", "",
                 "| Run | Provider | Model | Status | Passages | Cost US$ | Failures | Candidates | Recall strict | "
                 "Recall lenient | Alignment precision | Domain/range | FR labels | Rules |",
                 "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| {r['run']} | {r['provider']} | {r['model']} | {r['status']} | {r['passages_done']}/"
                         f"{r['passages_planned']} | {r['cost_usd']} | {r['failures']} | {r['candidates']} | "
                         f"{r['recall_strict']} | {r['recall_lenient']} | {r['alignment_precision']} | "
                         f"{r['domain_range_agreement']} | {r['french_labels']} | {r['rules']} |")
        if not rows:
            lines.append("| — | no runs yet (the owner starts them with scripts/benchmark-run.sh) |" + " |" * 12)
        if skipped:
            lines += ["", "Left out, no passage done: " + "; ".join(
                f"{x['run']} ({x['status']}, {x['failures']} failed calls)" for x in skipped) + "."]
        lines += ["", "Alignment precision is automatic and is not the reviewed precision, which stays pending until "
                      "a human grades a stratified sample. Datatype properties are outside term-extraction@1 and are "
                      "reported, not counted, in recall.", ""]
        if agreement:
            lines.append(f"Provider agreement on recovered reference terms: {agreement}")
        report = {"public": public, "runs": runs}

        def fn(tx):
            tx.write(f"{self.BENCH}/report.md", "\n".join(lines) + "\n")
            tx.write(f"{self.BENCH}/public-metrics.json", json.dumps(public, indent=2, sort_keys=True))
            return public
        return self.mutate("benchmark.report", request_id, None, fn)
