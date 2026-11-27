"""Publication (increment E): public allowlist, clean publication repository, remote states, verification.

prepare_publication(version) stages a fresh tree from releases/<version> holding only allowlisted files, plus
CITATION.cff, .zenodo.json, LICENSE.md, an Apache .htaccess for persistent identifiers and a GitHub release
note. It scans every staged byte for exposure (local paths, user and host names, source paths and URLs,
restricted passage text, names of pending or rejected proposals, review notes), then commits the tree to a new
Git repository with a fixed author and date, so the same release always gives the same commit.

Every remote change is an owner decision: `publication.authorize` signs the version, destination, commit,
publication digest and approved-graph digest, plus whether a tag may be created. Revoking an approval
(graph changes), a new commit, another destination or a changed tree invalidates it. States per destination:
prepared → owner-authorized → submitted → externally-verified (or failed). Submissions keep a receipt per step,
and a retry resumes after the last verified step.

Destinations in this build: `folder` (a local directory) and `git` (a local bare repository). GitHub,
Zenodo and w3id are prepared only: their artefacts are built and checked, and submitting is refused.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path

from .docs import digest_files
from .util import ObaiError, check_id, dump_yaml, pretty_json, sha256_bytes

PUB_DIR = "publications"           # authoritative records (states, receipts)
WORK = "release-staging/publication"  # generated trees and repositories (rebuildable)
ALLOW = ("ontology/", "docs/", "queries/", "expected/", "fixtures/", "approvals/", "imports/", "catalog-v001.xml",
         "README.en.md", "README.fr.md", "compatibility.json", "MIGRATION.md", "manifest.json")
OPEN_LICENCES = ("CC0", "CC-BY", "CC BY", "MIT", "Apache", "BSD", "ODbL", "PDDL")
REMOTE_KINDS = ("github", "zenodo", "w3id")
LOCAL_KINDS = ("folder", "git")
AUTHOR = ("OntologyBuilder publication", "publication@ontologybuilder.invalid")


def _git(cwd: Path, *args: str, date: str | None = None, check: bool = True) -> str:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": AUTHOR[0], "GIT_AUTHOR_EMAIL": AUTHOR[1],
           "GIT_COMMITTER_NAME": AUTHOR[0], "GIT_COMMITTER_EMAIL": AUTHOR[1]}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T00:00:00Z"
    r = subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", "-c", "init.defaultBranch=main",
                        *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        raise ObaiError("unavailable_provider", f"git {args[0]} failed: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


class PublishMixin:
    # ------------------------------------------------------------------ public tree
    def _public_files(self, version: str) -> dict[str, bytes]:
        rel = self.store.path(f"releases/{version}")
        if not rel.is_dir():
            raise ObaiError("not_found", f"no release {version}; prepare it first")
        lock = {e["file"]: e for e in self.lock()}
        files, withheld = {}, []
        for p in sorted(rel.rglob("*")):
            if not p.is_file():
                continue
            r = p.relative_to(rel).as_posix()
            if not r.startswith(ALLOW) and r not in ALLOW:
                continue
            if r.startswith("imports/"):
                e = next((x for x in lock.values() if r == x["file"] or any(c["file"] == r for c in
                                                                           x.get("companions", []))), None)
                if e is None or not any(str(e.get("license", "")).startswith(o) for o in OPEN_LICENCES):
                    withheld.append(r)
                    continue
            files[r] = p.read_bytes()
        files["WITHHELD.json"] = pretty_json({"note": "files of the local release not published (import licence)",
                                              "files": withheld})
        return files

    def _publication_extras(self, version: str, files: dict[str, bytes]) -> dict[str, bytes]:
        cfg, meta = self.config(), self.publication_metadata()
        man = json.loads(files["manifest.json"])
        base, date = cfg["base_iri"], man["release_date"]
        lic, title = meta["licence"], meta["title"]
        out = {}
        cit = ["cff-version: 1.2.0", "message: If you use this ontology, please cite it as below.",
               f'title: "{title["en"]}"', f"version: {version}", f"date-released: {date}",
               f'license-url: "{lic["iri"]}"', "type: dataset", "authors:"]
        for c in meta["creators"]:
            cit.append(f'  - name: "{c["name"]}"')
            if c.get("orcid"):
                cit.append(f'    orcid: "{c["orcid"]}"')
        cit += [f'identifiers:', f'  - type: url', f'    value: "{base}{version}/core"', "keywords:"]
        cit += [f'  - "{k}"' for k in meta.get("keywords", [])] or ['  - "ontology"']
        out["CITATION.cff"] = ("\n".join(cit) + "\n").encode("utf-8")
        out[".zenodo.json"] = pretty_json({
            "title": f'{title["en"]} / {title["fr"]}', "upload_type": "dataset", "version": version,
            "publication_date": date, "license": lic.get("id", lic["iri"]),
            "description": "<p>" + meta.get("description", {}).get("en", title["en"]) + "</p><p lang=\"fr\">" +
                           meta.get("description", {}).get("fr", title["fr"]) + "</p>",
            "creators": [{"name": c["name"], **({"orcid": c["orcid"].rsplit("/", 1)[-1]} if c.get("orcid") else {})}
                         for c in meta["creators"]],
            "keywords": meta.get("keywords", []), "related_identifiers": [
                {"identifier": f"{base}{version}/core", "relation": "isIdenticalTo", "scheme": "url"}],
            "notes": "DOI pending until Zenodo assigns one; OntologyBuilder records a DOI only when assigned."})
        out["LICENSE.md"] = (f"# Licence\n\nThis ontology and its documentation are published under "
                             f"[{lic['name']}]({lic['iri']}).\n\nCe vocabulaire et sa documentation sont publiés "
                             f"sous [{lic['name']}]({lic['iri']}).\n").encode("utf-8")
        out["RELEASE_NOTES.md"] = (f"# {title['en']} {version}\n\n- Version IRI: {base}{version}/core\n"
                                   f"- Approved terms: {man['approvals']['approved_terms']}\n"
                                   f"- Compatibility: {man['compatibility']['classification']}\n"
                                   f"- Graph digest: `{man['graph_digest']}`\n"
                                   f"- Verify: `obai publish verify <folder>`\n").encode("utf-8")
        out[".htaccess"] = self.redirect_rules(version).encode("utf-8")
        return out

    def redirect_rules(self, version: str) -> str:
        """Apache rules for stable and version-specific IRIs with content negotiation (HTML, Turtle, JSON-LD,
        RDF/XML, N-Triples) and EN/FR for HTML. Paths are relative to the namespace's own folder, as w3id uses."""
        lines = ["# Persistent identifiers for this ontology (generated by OntologyBuilder).",
                 "# Deploy under the namespace folder (e.g. a w3id.org pull request) pointing at the site.",
                 "Options -MultiViews", "AddType text/turtle .ttl", "AddType application/ld+json .jsonld",
                 "AddType application/rdf+xml .owl", "AddType application/n-triples .nt", "RewriteEngine on"]
        accept = [("application/rdf\\+xml", "core.owl"), ("application/ld\\+json", "core.jsonld"),
                  ("application/n-triples", "core.nt"), ("text/turtle", "core.ttl")]
        for path, folder in ((f"{version}/core", f"{version}/ontology"), ("ontology/core", "latest/ontology")):
            for mime, f in accept:
                lines += [f"RewriteCond %{{HTTP_ACCEPT}} {mime}", f"RewriteRule ^{path}$ {folder}/{f} [R=303,L]"]
            docs = folder.replace("/ontology", "/docs")
            lines += ["RewriteCond %{HTTP:Accept-Language} ^fr", f"RewriteRule ^{path}$ {docs}/index-fr.html [R=303,L]",
                      f"RewriteRule ^{path}$ {docs}/index-en.html [R=303,L]"]
        lines += ["# Terms: Turtle for RDF clients, the documentation anchor otherwise",
                  "RewriteCond %{HTTP_ACCEPT} text/turtle", "RewriteRule ^([A-Za-z]+_[0-9]+)$ latest/ontology/core.ttl [R=303,L]",
                  "RewriteCond %{HTTP:Accept-Language} ^fr", "RewriteRule ^([A-Za-z]+_[0-9]+)$ latest/docs/index-fr.html#$1 [R=303,NE,L]",
                  "RewriteRule ^([A-Za-z]+_[0-9]+)$ latest/docs/index-en.html#$1 [R=303,NE,L]"]
        return "\n".join(lines) + "\n"

    def _exposure_scan(self, files: dict[str, bytes]) -> list[dict]:
        forbidden = {"/Users/", "/private/var/", "/var/folders/", str(Path.home()), str(self.store.root)}
        for v in (getpass.getuser(), socket.gethostname().split(".")[0]):
            if len(v) >= 4:
                forbidden.add(v)
        for r in self.sources():
            forbidden.add(r["origin"])
            forbidden.add(Path(r["origin"]).name)
        approved = {s["name"] for s in self.proposal_states() if s["status"] in ("approved", "deprecated")}
        for s in self.proposal_states():
            if s["name"] not in approved and len(s["name"]) >= 6:
                forbidden.add(s["name"])  # pending, rejected or superseded candidates stay internal
        for n in self.notes():
            if len(n.get("text", "")) >= 16:
                forbidden.add(n["text"])
        hits = []
        for name, data in files.items():
            text = data.decode("utf-8", "replace")
            for f in forbidden:
                if f and (f in text or f in name):
                    hits.append({"file": name, "match": f[:40]})
        try:  # restricted passage text (the release leak scan)
            self._leak_scan(files)
        except ObaiError as e:
            hits += [{"file": h["file"], "match": h["match"]} for h in (e.details or [])]
        return hits

    def prepare_publication(self, version: str, *, request_id: str, expected_revision: int | None = None) -> dict:
        check_id(version.replace(".", "-"), "version")
        files = self._public_files(version)
        files.update(self._publication_extras(version, files))
        hits = self._exposure_scan(files)
        if hits:
            raise ObaiError("leak_detected", "the publication tree would expose private material; nothing staged",
                            hits[:50])
        sums = "".join(f"{sha256_bytes(v)}  {k}\n" for k, v in sorted(files.items()))
        files["SHA256SUMS"] = sums.encode("utf-8")
        pub_digest = digest_files(files)
        man = json.loads(files["manifest.json"])
        work = self.store.path(f"{WORK}/{version}")
        if work.exists():
            shutil.rmtree(work)
        tree = work / "tree"
        for rel, data in files.items():
            p = tree / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        _git(tree, "init", "-q")
        _git(tree, "add", "-A")
        _git(tree, "commit", "-q", "-m", f"{man['title']['en']} {version}", date=man["release_date"])
        commit = _git(tree, "rev-parse", "HEAD")
        record = {"version": version, "commit": commit, "publication_digest": pub_digest,
                  "graph_digest": man["graph_digest"], "files": len(files), "release_date": man["release_date"],
                  "destinations": {}, "remote_prepared": {
                      "github": {"state": "prepared", "artefacts": ["RELEASE_NOTES.md", "docs/ (Pages)"]},
                      "zenodo": {"state": "prepared", "artefacts": [".zenodo.json", "CITATION.cff"], "doi": None},
                      "w3id": {"state": "prepared", "artefacts": [".htaccess"]}}}
        prev = self.store.read_yaml(f"{PUB_DIR}/{version}.yaml")
        if prev and prev.get("commit") == commit:
            record["destinations"] = prev.get("destinations", {})

        def fn(tx):
            tx.write_yaml(f"{PUB_DIR}/{version}.yaml", record)
            return {"publication": version, "commit": commit, "publication_digest": pub_digest, "files": len(files),
                    "tree": str(tree), "withheld": json.loads(files["WITHHELD.json"])["files"]}
        return self.mutate("publication.prepare", request_id, expected_revision, fn)

    def publication(self, version: str) -> dict:
        rec = self.store.read_yaml(f"{PUB_DIR}/{version}.yaml")
        if rec is None:
            raise ObaiError("not_found", f"publication {version} is not prepared")
        rec = dict(rec)
        for name, d in rec.get("destinations", {}).items():
            d["authorization_valid"] = self._authorization_problem(version, d, graph=False) is None  # graph: at submit
        return rec

    # ------------------------------------------------------------------ owner authorization
    @staticmethod
    def _destination(dest: dict) -> dict:
        kind = dest.get("kind")
        if kind in REMOTE_KINDS:
            return {"kind": kind, "target": str(dest.get("target", ""))[:200]}
        if kind not in LOCAL_KINDS:
            raise ObaiError("schema_validation", f"destination kind is one of {LOCAL_KINDS + REMOTE_KINDS}")
        target = str(Path(str(dest.get("target", ""))).expanduser().resolve())
        return {"kind": kind, "target": target}

    def publication_body(self, version: str, dest: dict, tag: bool = False) -> dict:
        rec = self.store.read_yaml(f"{PUB_DIR}/{version}.yaml")
        if rec is None:
            raise ObaiError("not_found", f"publication {version} is not prepared")
        return {"publication": {"version": version, "commit": rec["commit"], "digest": rec["publication_digest"],
                                "graph_digest": rec["graph_digest"]},
                "destination": self._destination(dest), "tag": bool(tag)}

    def authorize_publication(self, version: str, dest: dict, tag: bool = False, authority=None, *,
                              signature: str | None = None, prev: str | None = None, request_id: str,
                              expected_revision: int | None = None) -> dict:
        self._guard(authority, signature)
        body = self.publication_body(version, dest, tag)
        return self._record("publication.authorize", body, authority=authority, signature=signature, prev=prev,
                            rationale=f"publish {version} to {body['destination']['kind']}", request_id=request_id,
                            expected_revision=expected_revision)

    def _authorization_problem(self, version: str, d: dict, graph: bool = True) -> str | None:
        ev = next((e for e in self.valid_events() if e["id"] == d.get("authorization")), None)
        if ev is None:
            return "no valid owner authorization"
        rec = self.store.read_yaml(f"{PUB_DIR}/{version}.yaml")
        if ev["publication"]["commit"] != rec["commit"] or ev["publication"]["digest"] != rec["publication_digest"]:
            return "the publication changed since it was authorized"
        if graph and ev["publication"]["graph_digest"] != self.build()["graph_digest"]:
            return "approvals or metadata changed since it was authorized (the approved graph differs)"
        if ev["destination"] != d["destination"]:
            return "the destination differs from the authorized one"
        return None

    # ------------------------------------------------------------------ submission
    def submit_publication(self, version: str, authorization: str, *, request_id: str,
                           expected_revision: int | None = None) -> dict:
        ev = next((e for e in self.valid_events() if e["id"] == authorization and e["type"] == "publication.authorize"),
                  None)
        if ev is None:
            raise ObaiError("policy_denied", "publishing needs the owner's signed authorization of this exact "
                                             "publication and destination")
        dest = ev["destination"]
        if dest["kind"] in REMOTE_KINDS:
            raise ObaiError("policy_denied", f"{dest['kind']} submission is not enabled in this build: its artefacts "
                                             "are prepared and checked locally; enabling it is a separate owner decision")
        rec = self.store.read_yaml(f"{PUB_DIR}/{version}.yaml")
        name = f"{dest['kind']}:{dest['target']}"
        d = dict(rec.get("destinations", {}).get(name, {}), destination=dest, authorization=authorization)
        problem = self._authorization_problem(version, d)
        if problem:
            raise ObaiError("conflict", f"authorization {authorization} no longer applies: {problem}; authorize again")
        tree = self.store.path(f"{WORK}/{version}/tree")
        if not tree.is_dir() or _git(tree, "rev-parse", "HEAD", check=False) != rec["commit"]:
            raise ObaiError("missing_dependency", "the publication tree is missing or changed; prepare it again")
        receipts = list(d.get("receipts", []))
        done = {r["step"] for r in receipts if r.get("ok")}
        state, error = "submitted", None
        try:
            if dest["kind"] == "folder":
                if "copy" not in done:
                    target = Path(dest["target"])
                    if target.exists() and any(target.iterdir()) and not (target / "SHA256SUMS").exists():
                        raise ObaiError("conflict", f"{target} exists and is not an earlier copy of this publication")
                    for p in sorted(tree.rglob("*")):
                        if p.is_file() and ".git" not in p.relative_to(tree).parts:
                            q = target / p.relative_to(tree)
                            q.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(p, q)
                    receipts.append({"step": "copy", "ok": True, "time": self.clock.now()})
                rep = self.verify_publication(dest["target"])
                receipts.append({"step": "verify", "ok": rep["ok"], "time": self.clock.now(),
                                 "problems": rep["problems"][:20]})
                state = "externally-verified" if rep["ok"] else "failed"
            else:  # local bare git repository
                target = Path(dest["target"])
                if not (target / "HEAD").exists():
                    raise ObaiError("not_found", f"{target} is not a bare git repository (git init --bare)")
                if "push" not in done:
                    if os.environ.get("OBAI_TEST_FAIL_PUBLISH_STEP") == "push":
                        raise ObaiError("unavailable_provider", "simulated failure during push (test hook)")
                    _git(tree, "push", "-q", str(target), f"{rec['commit']}:refs/heads/main")
                    receipts.append({"step": "push", "ok": True, "commit": rec["commit"], "time": self.clock.now()})
                if ev["tag"] and "tag" not in done:
                    if os.environ.get("OBAI_TEST_FAIL_PUBLISH_STEP") == "tag":
                        raise ObaiError("unavailable_provider", "simulated failure before the tag (test hook)")
                    _git(tree, "tag", "-f", f"v{version}", rec["commit"])
                    _git(tree, "push", "-q", str(target), f"refs/tags/v{version}")
                    receipts.append({"step": "tag", "ok": True, "tag": f"v{version}", "time": self.clock.now()})
                heads = _git(target, "ls-remote", ".")
                ok = f"{rec['commit']}\trefs/heads/main" in heads and (
                    not ev["tag"] or f"{rec['commit']}\trefs/tags/v{version}" in heads)
                receipts.append({"step": "verify", "ok": ok, "time": self.clock.now()})
                state = "externally-verified" if ok else "failed"
        except ObaiError as e:
            state, error = "failed", e.message
            receipts.append({"step": "error", "ok": False, "message": e.message[:300], "time": self.clock.now()})

        def fn(tx):
            cur = tx.read_yaml(f"{PUB_DIR}/{version}.yaml")
            cur.setdefault("destinations", {})[name] = {"destination": dest, "authorization": authorization,
                                                        "state": state, "receipts": receipts}
            tx.write_yaml(f"{PUB_DIR}/{version}.yaml", cur)
            return {"publication": version, "destination": name, "state": state, "error": error,
                    "receipts": receipts}
        return self.mutate("publication.submit", request_id, expected_revision, fn)

    # ------------------------------------------------------------------ consumer verification
    @staticmethod
    def verify_publication(folder: str | Path) -> dict:
        """What a consumer checks: checksums, every format parses to the same graph, sample queries give the
        expected answers on every format, both documentation languages open offline."""
        import rdflib
        from rdflib.compare import isomorphic

        from .docs import DocsMixin
        from .release import verify_bundle
        root = Path(folder)
        rep = verify_bundle(root)
        withheld = set(json.loads((root / "WITHHELD.json").read_text())["files"]) if (root / "WITHHELD.json").exists() else set()
        problems = [p for p in rep["problems"] if not any(p.endswith(": " + w) for w in withheld)]
        files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                 if p.is_file() and ".git" not in p.relative_to(root).parts}
        g = rdflib.Graph().parse(data=files["ontology/core.ttl"].decode(), format="turtle")
        formats = {"ontology/core.owl": "xml", "ontology/core.jsonld": "json-ld", "ontology/core.nt": "nt"}
        for path, fmt in formats.items():
            if path not in files:
                problems.append(f"{path} missing")
                continue
            try:
                other = rdflib.Graph().parse(data=files[path].decode("utf-8", "replace"), format=fmt)
            except Exception as e:  # noqa: BLE001 - any parse failure is a consumer-visible problem
                problems.append(f"{path} does not parse ({type(e).__name__})")
                continue
            if not isomorphic(g, other):
                problems.append(f"{path} is not the same graph as core.ttl")
        problems += DocsMixin.docs_problems(files)
        for lang in ("en", "fr"):
            html = files.get(f"docs/index-{lang}.html", b"").decode("utf-8", "replace")
            for href in re.findall(r'href="([^"#:?]+)"', html):
                if not (root / "docs" / href).exists():
                    problems.append(f"docs/index-{lang}.html links to missing {href}")
        return {"ok": not problems and all(s.get("ok", True) for s in rep["scenarios"]), "problems": problems, "scenarios": rep["scenarios"],
                "formats": sorted(formats) + ["ontology/core.ttl"], "languages": ["en", "fr"]}
