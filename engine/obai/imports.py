"""Import lock: pinned, checksummed copies of external ontologies (mixed into ApplicationService).

    imports/lock.yaml            one entry per import: id, version, ontology/version IRI, file, sha256,
                                 licence, role (import | baseline)
    imports/<id>-<version>.ttl   the project's own copy (the original is read once, never modified)

A submitted design snapshots the lock; approving the design binds those checksums. Build and
check compare the lock, the files and the approved design; any mismatch names the dependency
and stops the build (QA-IMPORT-01). The deterministic build never fetches anything.
"""
from __future__ import annotations

import re
from pathlib import Path

import rdflib

from .util import ObaiError, digest, sha256_bytes

LOCK = "imports/lock.yaml"
OWL = rdflib.OWL
DECLARED = (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty, OWL.NamedIndividual)


class ImportsMixin:
    def lock(self) -> list[dict]:
        return (self.store.read_yaml(LOCK) or {}).get("imports", [])

    def add_import(self, path: str, *, import_id: str, version: str, license: str, role: str = "import",
                   companions_dir: str | None = None, request_id: str, expected_revision: int | None = None) -> dict:
        """Pin an ontology. A baseline may bring companions (queries/, fixtures/, expected/): its own
        downstream queries, pinned with checksums and rerun against baseline + extension (QA-BASELINE-01)."""
        if role not in ("import", "baseline"):
            raise ObaiError("schema_validation", "role must be import or baseline")
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", import_id):
            raise ObaiError("schema_validation", "import id: lowercase letters, digits and hyphens")
        if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+-]{0,31}", str(version)) or ".." in str(version):
            raise ObaiError("schema_validation", "version: letters, digits, '.', '+' and '-' only")
        src = Path(path).resolve()
        if not src.is_file():
            raise ObaiError("not_found", f"no file {path}")
        data = src.read_bytes()  # read once; the original is never modified
        g = rdflib.Graph().parse(data=data.decode("utf-8"), format="turtle")
        onts = list(g.subjects(rdflib.RDF.type, OWL.Ontology))
        if len(onts) != 1:
            raise ObaiError("unsupported_construct", "an import must declare exactly one owl:Ontology")
        ont = str(onts[0])
        viri = g.value(onts[0], OWL.versionIRI)
        base = self.config()["base_iri"]
        ns = ont.rsplit("/", 1)[0] + "/"
        if base.startswith(ns) or ns.startswith(base):
            raise ObaiError("conflict", f"import namespace {ns} overlaps the project namespace {base}; "
                                        "the project would mint IDs inside someone else's namespace")
        companions = {}
        if companions_dir:
            cdir = Path(companions_dir).resolve()
            for sub_ in ("queries", "fixtures", "expected"):
                for f in sorted((cdir / sub_).glob("*")) if (cdir / sub_).is_dir() else []:
                    if f.is_file():
                        companions[f"imports/{import_id}-{version}/{sub_}/{f.name}"] = f.read_bytes()
        entry = {"id": import_id, "version": version, "role": role, "ontology_iri": ont,
                 "version_iri": str(viri) if viri else None, "namespace": ns,
                 "file": f"imports/{import_id}-{version}.ttl", "sha256": sha256_bytes(data),
                 "license": license, "source_name": src.name,
                 "companions": [{"file": k, "sha256": sha256_bytes(v)} for k, v in sorted(companions.items())]}

        def fn(tx):
            entries = [e for e in self.lock() if e["id"] != import_id]
            old = next((e for e in self.lock() if e["id"] == import_id), None)
            if old == entry:
                return {"import": import_id, "status": "unchanged", "sha256": entry["sha256"]}
            tx.write(entry["file"], data)
            for k, v in companions.items():
                tx.write(k, v)
            tx.write_yaml(LOCK, {"imports": sorted(entries + [entry], key=lambda e: e["id"])})
            return {"import": import_id, "version": version, "sha256": entry["sha256"],
                    "status": "added" if old is None else "updated"}
        return self.mutate("import.add", request_id, expected_revision, fn)

    def lock_snapshot(self) -> list[dict]:
        """What a design records (and its approval binds)."""
        return [{**{k: e[k] for k in ("id", "version", "role", "version_iri", "sha256")},
                 "companions_digest": digest(e.get("companions", []))} for e in self.lock()]

    def locked_import_texts(self) -> list[str]:
        return [self.store.read_bytes(e["file"]).decode("utf-8") for e in self.lock()
                if self.store.exists(e["file"])]

    def import_problems(self) -> list[str]:
        out = []
        for e in self.lock():
            if not self.store.exists(e["file"]):
                out.append(f"{e['id']} {e['version']}: locked file {e['file']} is missing")
            elif sha256_bytes(self.store.read_bytes(e["file"])) != e["sha256"]:
                out.append(f"{e['id']} {e['version']}: {e['file']} does not match its locked checksum")
            for c in e.get("companions", []):
                if not self.store.exists(c["file"]) or sha256_bytes(self.store.read_bytes(c["file"])) != c["sha256"]:
                    out.append(f"{e['id']} {e['version']}: pinned companion {c['file']} is missing or changed")
        design = self.approved_design()
        if design is not None:
            d = self.store.read_yaml(f"design/revisions/{design['design']}@{design['revision']}.yaml")
            want = {(i["id"], i["version"], i["sha256"], i.get("companions_digest", digest([])))
                    for i in d.get("imports", [])}
            have = {(e["id"], e["version"], e["sha256"], digest(e.get("companions", []))) for e in self.lock()}
            for i in sorted(have - want):
                out.append(f"{i[0]} {i[1]}: locked but not in the approved design (approve a design that includes it)")
            for i in sorted(want - have):
                out.append(f"{i[0]} {i[1]}: in the approved design but not in the lock")
        return out

    def declared_external_iris(self) -> set[str]:
        out: set[str] = set()
        for text in self.locked_import_texts():
            g = rdflib.Graph().parse(data=text, format="turtle")
            for t in DECLARED:
                out.update(str(s) for s in g.subjects(rdflib.RDF.type, t) if isinstance(s, rdflib.URIRef))
        return out

    def catalog_xml(self) -> bytes:
        rows = "".join(f'  <uri name="{e["version_iri"] or e["ontology_iri"]}" uri="{e["file"]}"/>\n'
                       f'  <uri name="{e["ontology_iri"]}" uri="{e["file"]}"/>\n' for e in self.lock())
        return ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
                '<catalog prefer="public" xmlns="urn:oasis:names:tc:entity:xmlns:xml:catalog">\n'
                f"{rows}</catalog>\n").encode("utf-8")

    # ------------------------------------------------------------------ baselines (extension mode)
    def inspect_import(self, import_id: str) -> dict:
        """Read-only inventory: identifiers, counts, import closure, constructs the table model
        cannot round-trip (they make the module unowned: it is never regenerated), downstream queries."""
        e = next((x for x in self.lock() if x["id"] == import_id), None)
        if e is None:
            raise ObaiError("not_found", f"no import {import_id}")
        g = rdflib.Graph().parse(data=self.store.read_bytes(e["file"]).decode("utf-8"), format="turtle")
        kinds = {"classes": OWL.Class, "object_properties": OWL.ObjectProperty,
                 "datatype_properties": OWL.DatatypeProperty, "annotation_properties": OWL.AnnotationProperty,
                 "individuals": OWL.NamedIndividual}
        iris = {k: sorted(str(s) for s in g.subjects(rdflib.RDF.type, t) if isinstance(s, rdflib.URIRef))
                for k, t in kinds.items()}
        unsupported = sorted({f"{g.value(b, rdflib.RDF.type) or 'blank node'} (blank node) used by "
                              f"{s}" for s, p, b in g if isinstance(b, rdflib.BNode)})
        return {"id": e["id"], "version": e["version"], "role": e["role"], "ontology_iri": e["ontology_iri"],
                "version_iri": e["version_iri"], "namespace": e["namespace"], "sha256": e["sha256"],
                "counts": {k: len(v) for k, v in iris.items()}, "iris": iris,
                "imports_closure": sorted(str(o) for o in g.objects(None, OWL.imports)),
                "unsupported_constructs": unsupported,
                "ownership": "unowned pinned dependency (never regenerated)" if unsupported or e["role"] == "baseline"
                else "pinned dependency",
                "downstream_queries": [c["file"] for c in e.get("companions", []) if "/queries/" in c["file"]]}

    def baseline_query_results(self, release_graph_ttl: str) -> list[dict]:
        """Each baseline's own queries, rerun against baseline + extension with their pinned fixtures."""
        import json
        from .service import run_oracle
        out = []
        for e in self.lock():
            if e["role"] != "baseline":
                continue
            base = f"imports/{e['id']}-{e['version']}"
            for c in e.get("companions", []):
                if "/queries/" not in c["file"]:
                    continue
                name = Path(c["file"]).stem
                exp_rel, fx_rel = f"{base}/expected/{name}.json", f"{base}/fixtures/{name}.ttl"
                if not (self.store.exists(exp_rel) and self.store.exists(fx_rel)):
                    out.append({"query": f"{e['id']}/{name}", "status": "error", "detail": "fixture or expected answer missing"})
                    continue
                exp = json.loads(self.store.read_bytes(exp_rel))
                res = run_oracle(release_graph_ttl, self.store.read_bytes(fx_rel).decode("utf-8"),
                                 self.store.read_bytes(c["file"]).decode("utf-8"), exp["oracle"], exp["expect"])
                out.append({"query": f"{e['id']}/{name}", "status": res["status"], "detail": res["detail"]})
        return out
