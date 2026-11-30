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

Destinations in this build: `folder` (a local directory) and `git` (a local bare repository). Git objects are
written by obai.gitlite, so no git executable (or developer tools) is needed. GitHub,
Zenodo and w3id are prepared only: their artefacts are built and checked, and submitting is refused.
"""
from __future__ import annotations

import getpass
import json
import os
import posixpath
import re
import shutil
import socket
from pathlib import Path

from . import gitlite
from .docs import digest_files
from .util import ObaiError, check_id, dump_yaml, inside, pretty_json, scan_text, sha256_bytes

PUB_DIR = "publications"           # authoritative records (states, receipts)
WORK = "release-staging/publication"  # generated trees (rebuildable)
HISTORY = "private/publication/history.git"  # publication commits, one per version, each the child of the last
ALLOW = ("ontology/", "docs/", "queries/", "expected/", "fixtures/", "approvals/", "imports/", "catalog-v001.xml",
         "README.en.md", "README.fr.md", "compatibility.json", "MIGRATION.md", "manifest.json")
OPEN_LICENCES = ("CC0", "CC-BY", "CC BY", "MIT", "Apache", "BSD", "ODbL", "PDDL")
REMOTE_KINDS = ("github", "zenodo", "w3id")
GENERIC_NAMES = {"license.md", "license.txt", "readme.md", "index.html", "changelog.md", "manifest.json",
                 "notes.md", "data.csv"}
LOCAL_KINDS = ("folder", "git")
AUTHOR = ("OntologyBuilder publication", "publication@ontologybuilder.invalid")


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else x for x in re.split(r"[.-]", v))


class PublishMixin:
    # ------------------------------------------------------------------ public tree
    def _public_files(self, version: str) -> dict[str, bytes]:
        rel = self.store.path(f"releases/{version}")
        if not rel.is_dir():
            raise ObaiError("not_found", f"no release {version}; prepare it first")
        lock = {e["file"]: e for e in self.lock()}
        files, withheld = {}, []
        for full in sorted(f for f, _ in self.store.files(f"releases/{version}")):
            p = self.store.path(full)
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
        site = (meta.get("site_base") or "").rstrip("/")
        out["w3id/.htaccess"] = (self.redirect_rules(version, site + "/" if site else "SITE_BASE/") +
                                 ("" if site else "# SITE_BASE: set publication metadata site_base to the URL where "
                                                  "the site is hosted before submitting to w3id.\n")).encode("utf-8")
        return out

    RULES_HEADER = "# Persistent identifiers for this ontology (generated by OntologyBuilder)."

    def redirect_rules(self, version: str | None = None, site_base: str = "") -> str:
        """Apache rules for stable, version-specific and term IRIs with content negotiation (HTML, Turtle, JSON-LD,
        RDF/XML, N-Triples) and EN/FR for HTML. Targets follow the published site layout (<version>/, latest/);
        `site_base` makes them absolute (w3id needs that), empty keeps them relative to the namespace folder."""
        b = site_base
        lines = [self.RULES_HEADER,
                 "# Relative targets: deploy at the root of the published site. Absolute targets: a w3id.org folder.",
                 "Options -MultiViews", "AddType text/turtle .ttl", "AddType application/ld+json .jsonld",
                 "AddType application/rdf+xml .owl", "AddType application/n-triples .nt", "RewriteEngine on"]
        accept = [("application/rdf\\+xml", "core.owl"), ("application/ld\\+json", "core.jsonld"),
                  ("application/n-triples", "core.nt"), ("text/turtle", "core.ttl")]
        for pattern, folder in (("([0-9]+\\.[0-9]+\\.[0-9]+)/core", "$1"), ("ontology/core", "latest")):
            for mime, f in accept:
                lines += [f"RewriteCond %{{HTTP_ACCEPT}} {mime}", f"RewriteRule ^{pattern}$ {b}{folder}/ontology/{f} [R=303,L]"]
            lines += ["RewriteCond %{HTTP:Accept-Language} ^fr",
                      f"RewriteRule ^{pattern}$ {b}{folder}/docs/index-fr.html [R=303,L]",
                      f"RewriteRule ^{pattern}$ {b}{folder}/docs/index-en.html [R=303,L]"]
        lines += ["# Terms: Turtle for RDF clients, the documentation anchor otherwise",
                  "RewriteCond %{HTTP_ACCEPT} text/turtle",
                  f"RewriteRule ^([A-Za-z]+_[0-9]+)$ {b}latest/ontology/core.ttl [R=303,L]",
                  "RewriteCond %{HTTP:Accept-Language} ^fr",
                  f"RewriteRule ^([A-Za-z]+_[0-9]+)$ {b}latest/docs/index-fr.html#$1 [R=303,NE,L]",
                  f"RewriteRule ^([A-Za-z]+_[0-9]+)$ {b}latest/docs/index-en.html#$1 [R=303,NE,L]"]
        return "\n".join(lines) + "\n"

    def _exposure_scan(self, files: dict[str, bytes]) -> list[dict]:
        forbidden = {"/Users/", "/private/var/", "/var/folders/", str(Path.home()), str(self.store.root)}
        for v in (getpass.getuser(), socket.gethostname().split(".")[0]):
            if len(v) >= 4:
                forbidden.add(v)
        for r in self.sources():
            forbidden.add(r["origin"])
            base = Path(r["origin"].rstrip("/")).name
            if len(base) >= 8 and base.lower() not in GENERIC_NAMES:  # e.g. not "LICENSE.md" or "index.html"
                forbidden.add(base)
        approved = {s["name"] for s in self.proposal_states() if s["status"] in ("approved", "deprecated")}
        words = set()
        for s in self.proposal_states():
            # pending, rejected or superseded candidates stay internal; single dictionary words ("Release") are
            # too common to scan for, so only multi-word camel-case names are checked, as whole words
            if s["name"] not in approved and re.fullmatch(r"[A-Za-z][a-z0-9]+(?:[A-Z][a-z0-9]*)+", s["name"]):
                words.add(s["name"])
        for n in self.notes():
            if len(n.get("text", "")) >= 16:
                forbidden.add(n["text"])
        hits = []
        word_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, words))) + r")\b") if words else None
        for name, data in files.items():
            text = scan_text(data)
            for f in forbidden:
                if f and (f in text or f in name):
                    hits.append({"file": name, "match": f[:40]})
            if word_re:
                hits += [{"file": name, "match": m} for m in sorted(set(word_re.findall(text)))]
        try:  # restricted passage text (the release leak scan)
            self._leak_scan(files)
        except ObaiError as e:
            if not e.details:  # the scan could not run (a restricted source cannot be read): refuse, as releases do
                raise
            hits += [{"file": h["file"], "match": h["match"]} for h in e.details]
        return hits

    def prepare_publication(self, version: str, *, request_id: str, expected_revision: int | None = None) -> dict:
        check_id(version.replace(".", "-"), "version")
        self.require_safeguards(("rights",), "preparing a publication")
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
        parent_version = self.parent_release(version)
        parent = (self.store.read_yaml(f"{PUB_DIR}/{parent_version}.yaml") or {}).get("commit") if parent_version else None
        repo = self.store.path(HISTORY)
        if parent and not gitlite.has(repo, parent):
            raise ObaiError("missing_dependency", f"the publication history for {parent_version} is missing "
                                                  f"({HISTORY}); restore it from a backup that includes private files")
        commit = gitlite.commit_tree(repo, files, f"{man['title']['en']} {version}", AUTHOR[0], AUTHOR[1],
                                     man["release_date"], parent=parent, ref=f"refs/heads/v{version}")
        record = {"version": version, "commit": commit, "parent_commit": parent, "publication_digest": pub_digest,
                  "release_digest": self._release_digest(version),
                  "graph_digest": man["graph_digest"], "files": len(files), "release_date": man["release_date"],
                  "destinations": {}, "remote_prepared": {
                      "github": {"state": "prepared", "artefacts": ["RELEASE_NOTES.md", "docs/ (Pages)"]},
                      "zenodo": {"state": "prepared", "artefacts": [".zenodo.json", "CITATION.cff"], "doi": None},
                      "w3id": {"state": "prepared", "artefacts": ["w3id/.htaccess"],
                               "needs_site_base": not (self.publication_metadata() or {}).get("site_base")}}}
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
            d["authorization_valid"] = self._authorization_problem(version, d) is None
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
                                "release_digest": rec["release_digest"], "graph_digest": rec["graph_digest"]},
                "destination": self._destination(dest), "tag": bool(tag)}

    def authorize_publication(self, version: str, dest: dict, tag: bool = False, authority=None, *,
                              signature: str | None = None, prev: str | None = None, request_id: str,
                              expected_revision: int | None = None) -> dict:
        self._guard(authority, signature)
        body = self.publication_body(version, dest, tag)
        return self._record("publication.authorize", body, authority=authority, signature=signature, prev=prev,
                            rationale=f"publish {version} to {body['destination']['kind']}", request_id=request_id,
                            expected_revision=expected_revision)

    def _release_digest(self, version: str) -> str:
        rel = self.store.folder(f"releases/{version}")
        return digest_files({p.relative_to(rel).as_posix(): p.read_bytes() for p in rel.rglob("*") if p.is_file()})

    def _authorization_problem(self, version: str, d: dict) -> str | None:
        """Valid while the release bundle, the publication tree and commit, the destination and the event chain
        are exactly what was signed. Later work on the project (new approvals, a version bump, metadata for the
        next release) does not touch an existing release, so it does not void the authorization."""
        if self.event_problems():
            return "the decision history no longer verifies"
        ev = next((e for e in self.valid_events() if e["id"] == d.get("authorization")), None)
        if ev is None:
            return "no valid owner authorization"
        rec = self.store.read_yaml(f"{PUB_DIR}/{version}.yaml")
        if ev["publication"]["commit"] != rec["commit"] or ev["publication"]["digest"] != rec["publication_digest"]:
            return "the publication changed since it was authorized"
        if not self.store.exists(f"releases/{version}") or \
                ev["publication"]["release_digest"] != self._release_digest(version):
            return "the release bundle changed since it was authorized"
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
        tree = self.store.folder(f"{WORK}/{version}/tree")
        repo = self.store.path(HISTORY)
        if not tree.is_dir() or digest_files(self._tree_files(tree)) != rec["publication_digest"] \
                or not gitlite.has(repo, rec["commit"]):
            raise ObaiError("missing_dependency", "the publication tree or its history is missing or changed; "
                                                  "prepare it again")
        receipts = list(d.get("receipts", []))
        done = {r["step"] for r in receipts if r.get("ok")}
        state, error = "submitted", None
        try:
            if dest["kind"] == "folder":
                target = Path(dest["target"])
                self._check_site_root(target)
                vdir = target / version
                if "copy-version" not in done:
                    if (vdir / "SHA256SUMS").exists():
                        if (vdir / "SHA256SUMS").read_bytes() != (tree / "SHA256SUMS").read_bytes():
                            raise ObaiError("conflict", f"{vdir} holds a different {version}; published versions "
                                                        "are never changed (publish a new version)")
                    else:
                        self._copy_tree(tree, vdir)
                    receipts.append({"step": "copy-version", "ok": True, "path": version, "time": self.clock.now()})
                latest = target / "latest"
                cur = json.loads((latest / "manifest.json").read_text())["release"] if (latest / "manifest.json").exists() else None
                if "copy-latest" not in done and (cur is None or _vkey(version) >= _vkey(cur)):
                    self._replace_tree(tree, latest)
                    receipts.append({"step": "copy-latest", "ok": True, "time": self.clock.now()})
                if "rules" not in done:
                    rules = target / ".htaccess"
                    if rules.exists() and not rules.read_text(errors="replace").startswith(self.RULES_HEADER):
                        raise ObaiError("conflict", f"{rules} exists and was not written by OntologyBuilder")
                    rules.write_text(self.redirect_rules(version), encoding="utf-8")
                    receipts.append({"step": "rules", "ok": True, "time": self.clock.now()})
                problems = []
                for sub in [vdir] + ([latest] if (latest / "manifest.json").exists() and json.loads(
                        (latest / "manifest.json").read_text())["release"] == version else []):
                    rep = self.verify_publication(sub)
                    problems += [f"{sub.name}: {p}" for p in rep["problems"]] + ([] if rep["ok"] else [f"{sub.name}: failed"])
                receipts.append({"step": "verify", "ok": not problems, "time": self.clock.now(), "problems": problems[:20]})
                state = "externally-verified" if not problems else "failed"
            else:  # local bare git repository
                target = Path(dest["target"])
                if not target.exists() or (target.is_dir() and not any(target.iterdir())):
                    gitlite.init(target, bare=True)  # the authorized target is new or empty: make it a bare repository
                if not (target / "HEAD").exists():
                    raise ObaiError("not_found", f"{target} is not a bare git repository and is not empty")
                if "push" not in done:
                    if os.environ.get("OBAI_TEST_FAIL_PUBLISH_STEP") == "push":
                        raise ObaiError("unavailable_provider", "simulated failure during push (test hook)")
                    try:
                        gitlite.push(repo, target, rec["commit"], "refs/heads/main")
                    except ValueError as e:
                        raise ObaiError("conflict", str(e)) from None
                    receipts.append({"step": "push", "ok": True, "commit": rec["commit"], "time": self.clock.now()})
                if ev["tag"] and "tag" not in done:
                    if os.environ.get("OBAI_TEST_FAIL_PUBLISH_STEP") == "tag":
                        raise ObaiError("unavailable_provider", "simulated failure before the tag (test hook)")
                    try:
                        gitlite.push(repo, target, rec["commit"], f"refs/tags/v{version}")
                    except ValueError as e:
                        raise ObaiError("conflict", str(e)) from None
                    receipts.append({"step": "tag", "ok": True, "tag": f"v{version}", "time": self.clock.now()})
                head = gitlite.read_ref(target, "refs/heads/main")
                ok = head is not None and rec["commit"] in gitlite.ancestors(target, head) and (
                    not ev["tag"] or gitlite.read_ref(target, f"refs/tags/v{version}") == rec["commit"])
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

    @staticmethod
    def _tree_files(tree: Path) -> dict[str, bytes]:
        return {p.relative_to(tree).as_posix(): p.read_bytes() for p in tree.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(tree).parts}

    def _check_site_root(self, target: Path) -> None:
        if not target.exists() or not any(target.iterdir()):
            return
        ours = (target / ".htaccess").exists() and (target / ".htaccess").read_text(errors="replace").startswith(
            self.RULES_HEADER)
        if not ours:
            raise ObaiError("conflict", f"{target} is not empty and is not a site published by OntologyBuilder")

    def _copy_tree(self, tree: Path, dest: Path) -> None:
        for rel, data in sorted(self._tree_files(tree).items()):
            q = dest / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(data)

    def _replace_tree(self, tree: Path, dest: Path) -> None:
        """Make dest hold exactly the tree: remove files a previous copy listed that the new one lacks."""
        old = dest / "SHA256SUMS"
        new_files = self._tree_files(tree)
        if old.exists():
            for line in old.read_text().splitlines():
                rel = line.partition("  ")[2]
                p = (dest / rel).resolve()
                if rel and rel not in new_files and dest.resolve() in p.parents and p.is_file():
                    p.unlink()
        self._copy_tree(tree, dest)

    # ------------------------------------------------------------------ consumer verification
    @staticmethod
    def verify_publication(folder: str | Path) -> dict:
        """What a consumer checks: checksums, every format parses to the same graph, sample queries give the
        expected answers on every format, both documentation languages open offline."""
        from .docs import DocsMixin
        from .release import verify_bundle
        root = Path(folder)
        rep = verify_bundle(root)
        if rep.get("refused"):  # nothing more is read, and WITHHELD.json cannot hide why
            return {"ok": False, "refused": True, "problems": rep["problems"], "scenarios": [], "formats": [],
                    "languages": []}
        withheld = set(json.loads((root / "WITHHELD.json").read_text())["files"]) if (root / "WITHHELD.json").exists() else set()
        problems = [p for p in rep["problems"] if not any(p.endswith(": " + w) for w in withheld)]
        files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                 if p.is_file() and ".git" not in p.relative_to(root).parts}
        from . import offline
        ttl = files["ontology/core.ttl"].decode()
        formats = {"ontology/core.owl": "xml", "ontology/core.jsonld": "json-ld", "ontology/core.nt": "nt"}
        for path, fmt in formats.items():
            if path not in files:
                problems.append(f"{path} missing")
                continue
            text = files[path].decode("utf-8", "replace")
            if fmt == "json-ld":
                try:
                    if offline.has_context(json.loads(text)):
                        problems.append(f"{path} has an @context, which can name an address or a file; it was not read")
                        continue
                except (ValueError, RecursionError) as e:
                    problems.append(f"{path} does not parse ({type(e).__name__})")
                    continue
            try:
                same = offline.call("same_graph", ttl=ttl, other=text, format=fmt)
            except offline.TaskFailed as e:
                same = f"could not be compared with core.ttl ({e})"
            if same == "different":
                problems.append(f"{path} is not the same graph as core.ttl")
            elif same != "same":
                problems.append(f"{path} {same}")
        problems += DocsMixin.docs_problems(files)
        for lang in ("en", "fr"):
            html = files.get(f"docs/index-{lang}.html", b"").decode("utf-8", "replace")
            for href in re.findall(r'href="([^"#:?]+)"', html):
                target = posixpath.normpath(posixpath.join("docs", href))
                if target == ".":
                    continue  # the publication's own folder
                try:  # the page can come from someone else: never look for a file outside the publication
                    there = inside(root, target).exists()
                except ObaiError:
                    problems.append(f"docs/index-{lang}.html links to a place outside the publication: {href}")
                    continue
                if not there:
                    problems.append(f"docs/index-{lang}.html links to missing {href}")
        return {"ok": not problems and all(s.get("ok", True) for s in rep["scenarios"]), "problems": problems, "scenarios": rep["scenarios"],
                "formats": sorted(formats) + ["ontology/core.ttl"], "languages": ["en", "fr"]}
