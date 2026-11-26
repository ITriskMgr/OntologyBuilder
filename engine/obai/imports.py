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

from .util import ObaiError, sha256_bytes

LOCK = "imports/lock.yaml"
OWL = rdflib.OWL
DECLARED = (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty, OWL.NamedIndividual)


class ImportsMixin:
    def lock(self) -> list[dict]:
        return (self.store.read_yaml(LOCK) or {}).get("imports", [])

    def add_import(self, path: str, *, import_id: str, version: str, license: str, role: str = "import",
                   request_id: str, expected_revision: int | None = None) -> dict:
        if role not in ("import", "baseline"):
            raise ObaiError("schema_validation", "role must be import or baseline")
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", import_id):
            raise ObaiError("schema_validation", "import id: lowercase letters, digits and hyphens")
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
        entry = {"id": import_id, "version": version, "role": role, "ontology_iri": ont,
                 "version_iri": str(viri) if viri else None, "namespace": ns,
                 "file": f"imports/{import_id}-{version}.ttl", "sha256": sha256_bytes(data),
                 "license": license, "source_name": src.name}

        def fn(tx):
            entries = [e for e in self.lock() if e["id"] != import_id]
            old = next((e for e in self.lock() if e["id"] == import_id), None)
            if old == entry:
                return {"import": import_id, "status": "unchanged", "sha256": entry["sha256"]}
            tx.write(entry["file"], data)
            tx.write_yaml(LOCK, {"imports": sorted(entries + [entry], key=lambda e: e["id"])})
            return {"import": import_id, "version": version, "sha256": entry["sha256"],
                    "status": "added" if old is None else "updated"}
        return self.mutate("import.add", request_id, expected_revision, fn)

    def lock_snapshot(self) -> list[dict]:
        """What a design records (and its approval binds)."""
        return [{k: e[k] for k in ("id", "version", "role", "version_iri", "sha256")} for e in self.lock()]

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
        design = self.approved_design()
        if design is not None:
            d = self.store.read_yaml(f"design/revisions/{design['design']}@{design['revision']}.yaml")
            want = {(i["id"], i["version"], i["sha256"]) for i in d.get("imports", [])}
            have = {(e["id"], e["version"], e["sha256"]) for e in self.lock()}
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
