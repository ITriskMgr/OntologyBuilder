"""Publication metadata and bilingual documentation (increment E).

Metadata (publication/metadata.yaml): licence (required before a release), creators, EN/FR title and
description, keywords. It goes into the ontology header, the docs, CITATION.cff and the Zenodo metadata.

Documentation: WIDOCO (pinned in tools/widoco.lock, run on the bundled Java with the network denied) writes
EN and FR pages. Its output is normalised so a rebuild gives the same bytes: no WebVOWL, no clock time, no
remote images or scripts, and the engine's own canonical serialisations replace WIDOCO's.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from .javarun import run_java
from .util import ObaiError, sha256_bytes, unpublishable

META = "publication/metadata.yaml"
LICENCES = {
    "CC-BY-4.0": ("https://creativecommons.org/licenses/by/4.0/", "Creative Commons Attribution 4.0 International"),
    "CC0-1.0": ("https://creativecommons.org/publicdomain/zero/1.0/", "CC0 1.0 Universal"),
    "CC-BY-SA-4.0": ("https://creativecommons.org/licenses/by-sa/4.0/",
                     "Creative Commons Attribution-ShareAlike 4.0 International"),
}
ORCID = re.compile(r"^https://orcid\.org/\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


def widoco_jar() -> tuple[Path | None, str]:
    from .runtime import read_lock, runtime_dir, sha256_file
    lock = dict(ln.split("=", 1) for ln in read_lock("widoco.lock") if "=" in ln and not ln.startswith("#"))
    if not lock:
        return None, "tools/widoco.lock missing"
    jar = runtime_dir() / "widoco" / lock["version"] / "widoco.jar"
    if not jar.exists():
        return None, f"WIDOCO {lock['version']} not found (run scripts/setup.sh)"
    if sha256_file(str(jar)) != lock["sha256"]:
        return None, "widoco.jar does not match tools/widoco.lock"
    return jar, lock["version"]


class DocsMixin:
    # ------------------------------------------------------------------ metadata
    def publication_metadata(self) -> dict | None:
        return self.store.read_yaml(META)

    def set_publication_metadata(self, meta: dict, *, request_id: str, expected_revision: int | None = None) -> dict:
        lic = meta.get("licence") or {}
        if isinstance(lic, str):
            if lic not in LICENCES:
                raise ObaiError("schema_validation", f"licence must be one of {sorted(LICENCES)} or {{iri, name}}")
            lic = {"id": lic, "iri": LICENCES[lic][0], "name": LICENCES[lic][1]}
        if not (isinstance(lic, dict) and str(lic.get("iri", "")).startswith("https://") and lic.get("name")):
            raise ObaiError("schema_validation", "an ontology licence is required: a preset "
                                                 f"({', '.join(sorted(LICENCES))}) or an https IRI with a name")
        creators = meta.get("creators") or []
        if not creators or not all(isinstance(c, dict) and str(c.get("name", "")).strip() for c in creators):
            raise ObaiError("schema_validation", "name at least one creator")
        for c in creators:
            if c.get("orcid") and not ORCID.match(c["orcid"]):
                raise ObaiError("schema_validation", f"{c['orcid']} is not an ORCID IRI (https://orcid.org/…)")
        title = meta.get("title") or {}
        if not title.get("en") or not title.get("fr"):
            raise ObaiError("schema_validation", "the title is needed in English and French")
        texts = [lic.get("name"), *(c.get(k) for c in creators for k in ("name", "affiliation")), *title.values(),
                 *(meta.get("description") or {}).values(), *(meta.get("keywords") or [])]
        char = next((x for x in map(unpublishable, texts) if x), None)
        if char:
            raise ObaiError("schema_validation", f"a text contains a character that cannot be published ({char}), often "
                                                 "an invisible one from pasted text; type it again")
        clean = {"licence": {k: lic[k] for k in ("id", "iri", "name") if lic.get(k)},
                 "creators": [{k: c[k] for k in ("name", "orcid", "affiliation") if c.get(k)} for c in creators],
                 "title": {"en": title["en"], "fr": title["fr"]},
                 "description": {k: v for k, v in (meta.get("description") or {}).items() if k in ("en", "fr")},
                 "keywords": [str(k)[:60] for k in (meta.get("keywords") or [])][:20]}
        if meta.get("site_base"):
            if not re.fullmatch(r"https://[^\s\"']+", str(meta["site_base"])):
                raise ObaiError("schema_validation", "site_base is the https URL where the published site is hosted")
            clean["site_base"] = str(meta["site_base"]).rstrip("/") + "/"

        def fn(tx):
            tx.write_yaml(META, clean)
            return {"metadata": clean}
        return self.mutate("publication.metadata", request_id, expected_revision, fn)

    def release_date(self) -> str:
        """Deterministic: the date of the latest owner decision (UTC)."""
        times = [e["time"] for e in self.valid_events()]
        return max(times)[:10] if times else "1970-01-01"

    # ------------------------------------------------------------------ formats
    @staticmethod
    def serializations(ttl: bytes) -> dict[str, bytes]:
        """RDF/XML, JSON-LD and N-Triples from the canonical Turtle; each must parse back isomorphic."""
        import rdflib

        from . import offline
        g = rdflib.Graph().parse(data=ttl.decode("utf-8"), format="turtle")
        bad = sorted(f"{s} ({p}): {unpublishable(str(o))}" for s, p, o in g
                     if isinstance(o, rdflib.Literal) and unpublishable(str(o)))
        if bad:
            raise ObaiError("conflict", "some texts contain a character that cannot be published. Type them again, then "
                                        f"approve them again: {'; '.join(bad[:10])}", bad)
        out = {"core.owl": _rdfxml(g), "core.jsonld": _jsonld(g),
               # one triple per "\n" only: splitlines also cuts inside a text, for example at U+0085 or U+2028
               "core.nt": "".join(sorted(x + "\n" for x in g.serialize(format="nt").split("\n") if x)).encode("utf-8")}
        for name, data in out.items():
            fmt = {"core.owl": "xml", "core.jsonld": "json-ld", "core.nt": "nt"}[name]
            try:
                same = offline.call("same_graph", ttl=ttl.decode("utf-8"), other=data.decode("utf-8"), format=fmt)
            except offline.TaskFailed as e:
                same = str(e)
            if same != "same":
                raise ObaiError("conflict", f"{name} does not round-trip to the same graph ({same})")
        return out

    # ------------------------------------------------------------------ documentation
    def widoco_docs(self, ttl: bytes, formats: dict[str, bytes], version: str, parent: str | None) -> dict:
        """EN and FR pages from WIDOCO; returns {"files": {path: bytes}, "status", "detail", "version"}."""
        jar, ver = widoco_jar()
        if jar is None:
            return {"files": {}, "status": "not_run", "detail": ver, "version": None}
        from .quality import toolchain
        java = toolchain()["java"]
        if not java:
            return {"files": {}, "status": "not_run", "detail": "Java 17 not found", "version": ver}
        date = self.release_date()
        # WIDOCO reads licence, title, creators, versions and prefix from the ontology header (build adds them)
        with tempfile.TemporaryDirectory(prefix="obai-widoco-") as tmp:
            t = Path(tmp)
            (t / "core.ttl").write_bytes(ttl)
            args = ["-jar", str(jar), "-ontFile", str(t / "core.ttl"),
                   "-outFolder", str(t / "out"), "-getOntologyMetadata", "-lang", "en-fr",
                   "-rewriteAll", "-uniteSections", "-noPlaceHolderText", "-includeAnnotationProperties"]
            try:
                r, note = run_java(java, args, t, 300)
            except ObaiError as e:  # the network cannot be denied
                return {"files": {}, "status": "not_run", "detail": e.message, "version": ver}
            except subprocess.TimeoutExpired:
                return {"files": {}, "status": "inconclusive", "detail": "WIDOCO timed out", "version": ver}
            out = t / "out" / "doc" if (t / "out" / "doc").is_dir() else t / "out"  # -getOntologyMetadata uses doc/
            if r.returncode != 0 or not (out / "index-en.html").exists() or not (out / "index-fr.html").exists():
                log = (r.stderr or "") + (r.stdout or "")
                errs = [ln for ln in log.splitlines() if "ERROR" in ln or "Exception" in ln or "\tat " in ln][:8]
                return {"files": {}, "status": "fail", "detail": " | ".join(errs) or log[-600:], "version": ver}
            files = {}
            for p in sorted(out.rglob("*")):
                if p.is_file() and not p.relative_to(out).parts[0] == "webvowl":
                    files["docs/" + p.relative_to(out).as_posix()] = p.read_bytes()
        files = self._normalise_docs(files, formats, ttl, date, str(t), version)
        return {"files": files, "status": "pass", "detail": f"WIDOCO {ver}, EN and FR, {note}", "version": ver}

    @staticmethod
    def _normalise_docs(files: dict[str, bytes], formats: dict[str, bytes], ttl: bytes, date: str,
                        tmp: str, version: str) -> dict[str, bytes]:
        out = {}
        # the engine's canonical serialisations, under WIDOCO's link names
        canon = {"docs/ontology.ttl": ttl, "docs/ontology.owl": formats["core.owl"],
                 "docs/ontology.jsonld": formats["core.jsonld"], "docs/ontology.nt": formats["core.nt"]}
        for path, data in files.items():
            if path in canon:
                out[path] = canon[path]
                continue
            if path.endswith((".html", ".md", ".ttl")):
                s = data.decode("utf-8")
                s = re.sub(r'"datePublished":"[^"]*"', f'"datePublished":"{date}"', s)
                s = re.sub(r'<script[^>]*src="https?://[^"]*"[^>]*>\s*</script>', "", s)  # no remote scripts
                s = re.sub(r'<img src="https://img\.shields\.io/badge/[^"]*" alt="([^"]*)" ?/?>', r"\1", s)
                s = re.sub(r'<span><a href="http://oops\.linkeddata\.es[^<]*</a>\s*</span>', "", s)
                s = re.sub(r'"image":"http://vowl\.visualdataweb\.org[^"]*",\s*', "", s)
                # WIDOCO calls every page a draft in English, and its French template splits "Dernière"
                banner = f"Spécification de l'ontologie, version {version}" if path.endswith("index-fr.html") \
                    else f"Ontology specification, version {version}"
                s = s.replace("<span>Ontology Specification Draft</span>", f"<span>{banner}</span>")
                s = re.sub(r"Derni(è|&egrave;) re\b", r"Derni\1re", s)
                s = s.replace(tmp, "")
                data = s.encode("utf-8")
            out[path] = data
        for path in canon:
            out.setdefault(path, canon[path])
        return out

    @staticmethod
    def docs_problems(files: dict[str, bytes]) -> list[str]:
        """Offline and bilingual: both index pages exist, no page loads anything from the network."""
        problems = []
        for lang in ("en", "fr"):
            if f"docs/index-{lang}.html" not in files:
                problems.append(f"docs/index-{lang}.html missing")
        for path, data in files.items():
            if path.endswith(".html"):
                s = data.decode("utf-8", "replace")
                for m in re.finditer(r'<(?:script|img|link|iframe)[^>]+(?:src|href)="(https?://[^"]+)"', s):
                    problems.append(f"{path} loads {m.group(1)}")
        return problems


def _sorted_triples(g):
    import rdflib
    if any(isinstance(t, rdflib.BNode) for tr in g for t in tr):
        raise ObaiError("unsupported_construct", "blank nodes are not expected in the canonical graph")
    return sorted(g, key=lambda t: (str(t[0]), str(t[1]), t[2].n3()))


def _jsonld(g) -> bytes:
    """Expanded JSON-LD, one node object per subject, everything sorted (deterministic across runs)."""
    import json

    import rdflib
    nodes: dict[str, dict] = {}
    for s, p, o in _sorted_triples(g):
        n = nodes.setdefault(str(s), {"@id": str(s)})
        if p == rdflib.RDF.type:
            n.setdefault("@type", []).append(str(o))
            continue
        if isinstance(o, rdflib.Literal):
            v = {"@value": str(o)}
            if o.language:
                v["@language"] = o.language
            elif o.datatype:
                v["@type"] = str(o.datatype)
        else:
            v = {"@id": str(o)}
        n.setdefault(str(p), []).append(v)
    return (json.dumps([nodes[k] for k in sorted(nodes)], indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _rdfxml(g) -> bytes:
    """RDF/XML with one rdf:Description per subject, sorted, fixed namespace prefixes (deterministic)."""
    import rdflib
    from xml.sax.saxutils import escape, quoteattr
    triples = _sorted_triples(g)
    spaces: dict[str, str] = {}

    def qname(iri: str) -> str:
        cut = max(iri.rfind("#"), iri.rfind("/")) + 1
        ns, local = iri[:cut], iri[cut:]
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*$", local):
            raise ObaiError("unsupported_construct", f"{iri} cannot be written as an RDF/XML property")
        if ns not in spaces:
            spaces[ns] = f"ns{len(spaces)}"
        return f"{spaces[ns]}:{local}"
    for ns in sorted({str(p)[:max(str(p).rfind("#"), str(p).rfind("/")) + 1] for _, p, _ in triples}):
        spaces[ns] = f"ns{len(spaces)}"
    body, cur = [], None
    for s, p, o in triples:
        if s != cur:
            if cur is not None:
                body.append("  </rdf:Description>")
            body.append(f"  <rdf:Description rdf:about={quoteattr(str(s))}>")
            cur = s
        q = qname(str(p))
        if isinstance(o, rdflib.Literal):
            attr = f" xml:lang={quoteattr(o.language)}" if o.language else (
                f" rdf:datatype={quoteattr(str(o.datatype))}" if o.datatype else "")
            body.append(f"    <{q}{attr}>{escape(str(o), {chr(13): '&#13;'})}</{q}>")
        else:
            body.append(f"    <{q} rdf:resource={quoteattr(str(o))}/>")
    if cur is not None:
        body.append("  </rdf:Description>")
    head = ['<?xml version="1.0" encoding="utf-8"?>',
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"' +
            "".join(f"\n    xmlns:{pfx}={quoteattr(ns)}" for ns, pfx in sorted(spaces.items(), key=lambda kv: kv[1])) + ">"]
    return ("\n".join(head + body + ["</rdf:RDF>"]) + "\n").encode("utf-8")


def digest_files(files: dict[str, bytes]) -> str:
    return sha256_bytes("".join(f"{sha256_bytes(v)}  {k}\n" for k, v in sorted(files.items())).encode())
