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
from html import escape
from pathlib import Path

import rdflib

from .util import ObaiError, digest, sha256_bytes, warning

LOCK = "imports/lock.yaml"
OWL = rdflib.OWL
DECLARED = (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty, OWL.NamedIndividual)
NO_BASE = "http://no-base.invalid/"  # what a relative address becomes; without it, rdflib uses the current folder
# rdflib only warns about these, then cannot write them: the build would stop after the owner has signed. A surrogate
# cannot be written as UTF-8 either.
NOT_IN_ADDRESS = re.compile(r"[\s<>\"{}|\\^`\x00-\x20\x7f-\x9f\ud800-\udfff]")
SURROGATE = re.compile(r"[\ud800-\udfff]")


# What names a blank node in Turtle (_:name), read in the text: the checks read the imports as one text (BACKLOG 108)
BLANK_NAME = re.compile(r"(?<![\w:])_:([A-Za-z0-9_](?:[A-Za-z0-9_.\-]*[A-Za-z0-9_\-])?)")


def blank_names(text: str) -> set[str]:
    return set(BLANK_NAME.findall(text))


def read_vocabulary(name: str, data: bytes) -> tuple[rdflib.Graph, str, str | None]:
    """(graph, ontology address, version address) of a file that can come from anyone. Everything that a later build
    could not use, or that would depend on this Mac, is refused before anything is written."""
    def bad(why: str) -> ObaiError:
        return ObaiError("schema_validation", f"{name}: {why}")
    if data.startswith(b"\xef\xbb\xbf"):  # BACKLOG 109: refused, with what to do
        raise bad("it starts with an invisible mark, a UTF-8 byte order mark (BOM), which the checks cannot read. Save "
                  "it again as UTF-8 without a BOM (for example in TextEdit or BBEdit), then import it again")
    try:
        g = rdflib.Graph().parse(data=data.decode("utf-8"), format="turtle", publicID=NO_BASE)
    except Exception as e:  # noqa: BLE001 - whatever the parser raises: the file comes from outside
        raise bad(f"this is not a Turtle file in UTF-8 ({type(e).__name__})") from None
    nodes = {n for triple in g for n in triple}
    for node in nodes | {n.datatype for n in nodes if isinstance(n, rdflib.Literal) and n.datatype}:
        if isinstance(node, rdflib.URIRef):
            if str(node).startswith(NO_BASE):
                raise bad("it has a relative address (<...> or a prefix without http://) but no @base, so nothing says "
                          "what this address is")
            if str(node).lower().startswith("file:") and "/Users/" in str(node):
                raise bad(f"it contains a path on a Mac ({str(node)[:200]!a}), which no release can contain")
            if NOT_IN_ADDRESS.search(str(node)):
                raise bad(f"the address {str(node)[:200]!a} contains a character that an address cannot have")
        elif isinstance(node, rdflib.Literal) and SURROGATE.search(str(node)):
            raise bad("a text contains a character that cannot be saved")
    onts = list(g.subjects(rdflib.RDF.type, OWL.Ontology))
    if len(onts) != 1:
        raise ObaiError("unsupported_construct", "an import must declare exactly one owl:Ontology")
    versions = list(g.objects(onts[0], OWL.versionIRI))
    if len(versions) > 1:
        raise bad("its ontology has more than one owl:versionIRI")
    for what, node in (("ontology", onts[0]), *(("version", v) for v in versions)):
        if not isinstance(node, rdflib.URIRef) or not str(node).startswith(("http://", "https://", "urn:")):
            raise bad(f"its {what} needs an address that starts with http://, https:// or urn:")
    return g, str(onts[0]), str(versions[0]) if versions else None


class ImportsMixin:
    def lock(self) -> list[dict]:
        return (self.store.read_yaml(LOCK) or {}).get("imports", [])

    def add_import(self, path: str, *, import_id: str, version: str, license: str, role: str = "import",
                   companions_dir: str | None = None, replace: bool = True, keep_role: bool = False,
                   anyway: bool = False, request_id: str, expected_revision: int | None = None) -> dict:
        """Pin an ontology. With `replace=False`, another content or version under the same ID is refused. With
        `keep_role`, so is an import that would change role: a baseline would lose its own queries. A baseline may bring companions (queries/, fixtures/, expected/): its own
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
        # the very content that is locked under this ID and version (perhaps by an older version) can be put back
        same = next((e for e in self.lock() if (e["id"], e["version"], e["sha256"]) ==
                     (import_id, version, sha256_bytes(data))), None)
        ont, viri = (same["ontology_iri"], same["version_iri"]) if same else read_vocabulary(src.name, data)[1:]
        if not same and not anyway:
            shared = self._shared_blank_names(data.decode("utf-8"), import_id)
            if shared:
                names = sorted({n for _, ns in shared for n in ns})
                raise warning("blank_nodes", f"{src.name} names blank nodes as another import does ("
                                             f"{', '.join('_:' + n for n in names[:5])}, in {', '.join(i for i, _ in shared)}). "
                                             "The checks read the imports together, so these nodes would be taken as "
                                             "the same one, and the checks could be wrong (BACKLOG 108). The release "
                                             "files themselves are not affected. Rename them in one file if you can",
                              names=names, imports=[i for i, _ in shared])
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
                 "version_iri": viri, "namespace": ns,
                 "file": f"imports/{import_id}-{version}.ttl", "sha256": sha256_bytes(data),
                 "license": license, "source_name": src.name,
                 "companions": [{"file": k, "sha256": sha256_bytes(v)} for k, v in sorted(companions.items())]}

        def fn(tx):
            entries = [e for e in self.lock() if e["id"] != import_id]
            old = next((e for e in self.lock() if e["id"] == import_id), None)
            if old is not None and keep_role and old["role"] != role:
                raise ObaiError("conflict", f"{import_id} is a {old['role']}, so it cannot be replaced by an {role} "
                                            "here; use the terminal (obai import add)")
            mine = {entry["file"], *companions}
            for e in entries:  # IDs and versions can contain hyphens, so two of them can give the same file name
                if mine & {e["file"], *(c["file"] for c in e.get("companions", []))}:
                    raise ObaiError("conflict", f"its files would have the same names as those of {e['id']} "
                                                f"{e['version']}; choose another ID or version")
            damaged = old == entry and (self._import_graph(old) is None or any(
                not self.store.exists(c["file"]) or sha256_bytes(self.store.read_bytes(c["file"])) != c["sha256"]
                for c in old.get("companions", [])))
            if damaged:  # the same import again: put back what was damaged
                tx.write(entry["file"], data)
                for k, v in companions.items():
                    tx.write(k, v)
                return {"import": import_id, "version": version, "sha256": entry["sha256"], "status": "repaired"}
            if old == entry:
                return {"import": import_id, "version": version, "status": "unchanged", "sha256": entry["sha256"]}
            if old is not None and not replace:
                raise ObaiError("conflict", f"an import with the ID {import_id} exists ({old['version']}); choose "
                                            "another ID, or replace it")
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

    def _import_graph(self, e: dict) -> rdflib.Graph | None:
        """A locked import, or None if it is missing, is not the locked file, or cannot be read."""
        if not self.store.exists(e["file"]):
            return None
        data = self.store.read_bytes(e["file"])
        if sha256_bytes(data) != e["sha256"]:
            return None
        try:
            return rdflib.Graph().parse(data=data.decode("utf-8"), format="turtle", publicID=NO_BASE)
        except Exception:  # noqa: BLE001 - an import added by an older version can be anything
            return None

    def _can_be_imported(self, node) -> bool:
        """Never an address of this project: a vocabulary can mention it, and its own checks would not be made."""
        return (isinstance(node, rdflib.URIRef) and not NOT_IN_ADDRESS.search(str(node))
                and not str(node).startswith((NO_BASE, self.config()["base_iri"])))

    def _shared_blank_names(self, text: str, import_id: str | None = None) -> list[tuple[str, list[str]]]:
        mine = blank_names(text)
        out = []
        for e in self.lock():
            if e["id"] != import_id and self.store.exists(e["file"]):
                both = sorted(mine & blank_names(self.store.read_bytes(e["file"]).decode("utf-8", "replace")))
                if both:
                    out.append((e["id"], both))
        return out

    def import_warnings(self) -> list[str]:
        """Pairs of locked imports that name blank nodes in the same way (BACKLOG 108): shown, never refused."""
        out = []
        lock = self.lock()
        for i, e in enumerate(lock):
            if not self.store.exists(e["file"]):
                continue
            for a, names in self._shared_blank_names(self.store.read_bytes(e["file"]).decode("utf-8", "replace"), e["id"]):
                if a > e["id"]:
                    out.append(f"{e['id']} and {a} both name blank nodes {', '.join('_:' + n for n in names[:5])}: "
                               "the checks may take them as the same node (BACKLOG 108)")
        return sorted(out)

    def unreadable_imports(self) -> list[str]:
        return [f"{e['id']} {e['version']}" for e in self.lock() if self._import_graph(e) is None]

    def declared_external_iris(self) -> set[str]:
        out: set[str] = set()
        for e in self.lock():
            g = self._import_graph(e)
            for t in DECLARED if g is not None else ():
                out.update(str(s) for s in g.subjects(rdflib.RDF.type, t) if self._can_be_imported(s))
        return out

    def external_terms(self) -> dict:
        """terms: the classes and object properties that a term of this project can have a link to. unreadable: the
        locked imports that cannot be used, so a link to one of their terms can be neither checked nor offered."""
        out: dict[tuple[str, str], dict] = {}
        unreadable = []
        for e in self.lock():
            g = self._import_graph(e)
            if g is None:
                unreadable.append(f"{e['id']} {e['version']}")
                continue
            for kind, rdf_type in (("class", OWL.Class), ("object_property", OWL.ObjectProperty)):
                for s in g.subjects(rdflib.RDF.type, rdf_type):
                    if self._can_be_imported(s) and str(s).startswith(("http://", "https://")):
                        labels = {lb.language or "": str(lb) for lb in g.objects(s, rdflib.RDFS.label)
                                  if isinstance(lb, rdflib.Literal) and not SURROGATE.search(str(lb))}
                        out.setdefault((str(s), kind), {"iri": str(s), "kind": kind, "labels": labels,
                                                        "import": e["id"]})
        return {"terms": [out[k] for k in sorted(out)], "unreadable": unreadable}

    def catalog_xml(self) -> bytes:
        rows = "".join(f'  <uri name="{escape(iri)}" uri="{e["file"]}"/>\n' for e in self.lock()
                       for iri in (e["version_iri"] or e["ontology_iri"], e["ontology_iri"]))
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
