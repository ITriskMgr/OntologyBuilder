"""Increment E: metadata and licence gate, formats, bilingual docs, publication tree, owner-authorized local
destinations with receipts, consumer verification, redirect rules. All local: no network, no accounts."""
import json
import subprocess
from pathlib import Path

import pytest
import rdflib

from conftest import build_demo
from obai import redirects
from obai.publish import PublishMixin
from obai.testing import fixture_owner
from obai.util import ObaiError


@pytest.fixture
def released(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.prepare_release()
    return svc


def test_a_release_needs_a_licence_and_creators(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.store.path("publication/metadata.yaml").unlink()
    svc.reconcile(request_id="rm-meta")
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "policy_denied" and "licence" in e.value.message
    with pytest.raises(ObaiError):
        svc.set_publication_metadata({"licence": "WTFPL", "creators": [{"name": "x"}],
                                      "title": {"en": "a", "fr": "b"}}, request_id="m0")
    with pytest.raises(ObaiError):
        svc.set_publication_metadata({"licence": "CC-BY-4.0", "creators": [{"name": "x", "orcid": "0000"}],
                                      "title": {"en": "a", "fr": "b"}}, request_id="m1")


def test_formats_round_trip_and_header_carries_the_metadata(released):
    rel = released.store.path("releases/0.1.0/ontology")
    g = rdflib.Graph().parse(rel / "core.ttl", format="turtle")
    for f, fmt in (("core.owl", "xml"), ("core.jsonld", "json-ld"), ("core.nt", "nt")):
        assert rdflib.compare.isomorphic(g, rdflib.Graph().parse(rel / f, format=fmt))
    onto = rdflib.URIRef("https://example.org/ob/ontology/core")
    dct = rdflib.Namespace("http://purl.org/dc/terms/")
    assert (onto, dct.license, rdflib.URIRef("https://creativecommons.org/publicdomain/zero/1.0/")) in g
    assert {str(t.language) for t in g.objects(onto, dct.title)} == {"en", "fr"}


def test_bilingual_docs_are_offline_and_dated_by_the_release(released):
    d = released.store.path("releases/0.1.0/docs")
    en, fr = (d / "index-en.html").read_text(), (d / "index-fr.html").read_text()
    assert "Licence" in fr and "License" in en and 'id="OB_0000001"' in en
    assert '"datePublished":"' + released.release_date() + '"' in en
    files = {f"docs/{p.relative_to(d).as_posix()}": p.read_bytes() for p in d.rglob("*") if p.is_file()}
    assert released.docs_problems(files) == []
    assert (d / "ontology.ttl").read_bytes() == released.store.read_bytes("releases/0.1.0/ontology/core.ttl")


def test_publication_tree_is_clean_and_reproducible(released, tmp_path):
    a = released.prepare_publication("0.1.0", request_id="p1")
    other = build_demo(tmp_path / "other")
    other.prepare_release()
    b = other.prepare_publication("0.1.0", request_id="p1")
    assert a["commit"] == b["commit"]  # same release, same files, fixed author and date
    tree = Path(a["tree"])
    names = {p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert {"CITATION.cff", ".zenodo.json", "LICENSE.md", ".htaccess", "docs/index-fr.html",
            "ontology/core.jsonld", "approvals/approvals.json"} <= names
    blob = b"".join((tree / n).read_bytes() for n in names)
    for needle in (b"CANARY-OBAI-7F3Q-RESTRICTED", b"/Users/", b"background-note.md", str(released.store.root).encode()):
        assert needle not in blob
    zen = json.loads((tree / ".zenodo.json").read_text())
    assert zen["license"] == "CC0-1.0" and "DOI pending" in zen["notes"]


def test_exposure_scan_names_what_would_leak(released):
    pending = released.propose_term({"kind": "class", "name": "SecretPendingThing", "labels": {"en": "x"},
                                     "definitions": {"en": "x"}}, request_id="pp")
    assert pending
    hits = released._exposure_scan({"a.txt": b"see SecretPendingThing", "b.txt": str(Path.home()).encode(),
                                    "c.txt": b"from agent-a-manifest.md"})
    assert {h["file"] for h in hits} == {"a.txt", "b.txt", "c.txt"}


def _authorize(svc, dest, tag=False, rid="a"):
    return svc.authorize_publication("0.1.0", dest, tag, fixture_owner(svc), request_id=rid)["event"]


def test_folder_destination_needs_authorization_and_is_verified(released, tmp_path):
    released.prepare_publication("0.1.0", request_id="p")
    with pytest.raises(ObaiError) as e:
        released.authorize_publication("0.1.0", {"kind": "folder", "target": str(tmp_path / "s")}, request_id="x")
    assert e.value.code == "policy_denied"
    with pytest.raises(ObaiError):
        released.submit_publication("0.1.0", "EV-9999", request_id="s0")
    ev = _authorize(released, {"kind": "folder", "target": str(tmp_path / "site")})
    res = released.submit_publication("0.1.0", ev, request_id="s1")
    assert res["state"] == "externally-verified"
    rep = PublishMixin.verify_publication(tmp_path / "site")
    assert rep["ok"] and rep["scenarios"] and set(rep["languages"]) == {"en", "fr"}
    (tmp_path / "site/ontology/core.nt").write_text("<a> <b> <c> .\n")
    assert not PublishMixin.verify_publication(tmp_path / "site")["ok"]


def test_git_destination_with_tag_resumes_from_its_receipt(released, tmp_path, monkeypatch):
    released.prepare_publication("0.1.0", request_id="p")
    from obai import gitlite
    remote = gitlite.init(tmp_path / "remote.git", bare=True)
    ev = _authorize(released, {"kind": "git", "target": str(remote)}, tag=True)
    monkeypatch.setenv("OBAI_TEST_FAIL_PUBLISH_STEP", "tag")
    first = released.submit_publication("0.1.0", ev, request_id="s1")
    assert first["state"] == "failed" and [r["step"] for r in first["receipts"]] == ["push", "error"]
    monkeypatch.delenv("OBAI_TEST_FAIL_PUBLISH_STEP")
    second = released.submit_publication("0.1.0", ev, request_id="s2")
    steps = [r["step"] for r in second["receipts"]]
    assert second["state"] == "externally-verified" and steps.count("push") == 1 and "tag" in steps
    assert gitlite.read_ref(remote, "refs/tags/v0.1.0") == gitlite.read_ref(remote, "refs/heads/main")


def test_no_tag_without_its_own_authorization(released, tmp_path):
    released.prepare_publication("0.1.0", request_id="p")
    from obai import gitlite
    remote = gitlite.init(tmp_path / "r.git", bare=True)
    ev = _authorize(released, {"kind": "git", "target": str(remote)}, tag=False)
    assert released.submit_publication("0.1.0", ev, request_id="s")["state"] == "externally-verified"
    assert gitlite.read_ref(remote, "refs/heads/main") and not any((remote / "refs/tags").iterdir())


def test_changes_after_authorization_invalidate_it(released, tmp_path):
    released.prepare_publication("0.1.0", request_id="p")
    ev = _authorize(released, {"kind": "folder", "target": str(tmp_path / "site")})
    meta = released.publication_metadata()
    released.set_publication_metadata({**meta, "licence": "CC-BY-4.0"}, request_id="m2")  # approved graph changes
    with pytest.raises(ObaiError) as e:
        released.submit_publication("0.1.0", ev, request_id="s")
    assert e.value.code == "conflict" and "changed" in e.value.message
    assert not (tmp_path / "site").exists()


def test_remote_destinations_are_prepared_but_never_submitted(released):
    released.prepare_publication("0.1.0", request_id="p")
    for kind in ("github", "zenodo", "w3id"):
        ev = _authorize(released, {"kind": kind, "target": "test"}, rid=f"a-{kind}")
        with pytest.raises(ObaiError) as e:
            released.submit_publication("0.1.0", ev, request_id=f"s-{kind}")
        assert e.value.code == "policy_denied" and "not enabled" in e.value.message
    rec = released.publication("0.1.0")
    assert {k: v["state"] for k, v in rec["remote_prepared"].items()} == {"github": "prepared", "zenodo": "prepared",
                                                                          "w3id": "prepared"}


def test_redirect_rules_negotiate_formats_languages_and_versions(released):
    rules = redirects.parse(released.redirect_rules("0.1.0"))
    cases = {("ontology/core", "text/turtle", ""): "latest/ontology/core.ttl",
             ("ontology/core", "application/rdf+xml", ""): "latest/ontology/core.owl",
             ("ontology/core", "text/html", "fr-CA,fr;q=0.9"): "latest/docs/index-fr.html",
             ("ontology/core", "text/html", "en"): "latest/docs/index-en.html",
             ("0.1.0/core", "application/ld+json", ""): "0.1.0/ontology/core.jsonld",
             ("0.1.0/core", "application/n-triples", ""): "0.1.0/ontology/core.nt",
             ("OB_0000001", "text/html", "fr"): "latest/docs/index-fr.html#OB_0000001",
             ("OB_0000001", "text/turtle", ""): "latest/ontology/core.ttl"}
    for (path, accept, lang), want in cases.items():
        assert redirects.resolve(rules, path, accept, lang) == (303, want), (path, accept, lang)
    assert redirects.resolve(rules, "nothing/here", "text/html") is None


def test_gitlite_commits_are_real_git_commits(tmp_path):
    """Same files, author and date: gitlite's commit id equals git's, and git accepts the repository."""
    import shutil as sh
    from obai import gitlite
    if not sh.which("git"):
        pytest.skip("no git to compare with")
    files = {"a.txt": b"one\n", "docs/index-en.html": b"<p>x</p>\n", "docs/sub/z.ttl": b"<a> <b> <c> .\n",
             "docs-x.txt": b"ordering check\n", ".htaccess": b"RewriteEngine on\n"}
    oid = gitlite.commit_tree(tmp_path / "lite", files, "msg", "A U Thor", "a@example.invalid", "2026-11-26")
    real = tmp_path / "real"
    real.mkdir()
    for k, v in files.items():
        (real / k).parent.mkdir(parents=True, exist_ok=True)
        (real / k).write_bytes(v)
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "A U Thor", "GIT_AUTHOR_EMAIL": "a@example.invalid", "GIT_COMMITTER_NAME": "A U Thor",
           "GIT_COMMITTER_EMAIL": "a@example.invalid", "GIT_AUTHOR_DATE": "2026-11-26T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-11-26T00:00:00Z"}
    run = lambda *a, cwd=real: subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *a],  # noqa: E731
                                             cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout.strip()
    run("init", "-q")
    run("add", "-A")
    run("commit", "-q", "-m", "msg")
    assert run("rev-parse", "HEAD") == oid
    run("fsck", "--strict", cwd=tmp_path / "lite")
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, env=env)
    gitlite.push(tmp_path / "lite" / ".git", bare, oid, "refs/tags/v1")
    assert run("rev-parse", "v1", cwd=bare) == oid
    run("fsck", "--strict", cwd=bare)
