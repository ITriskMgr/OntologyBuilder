"""BACKLOG 108 to 110: blank nodes of several imports, local addresses, owner names, outside changes and old staging."""
import os
import time

import pytest
import rdflib
from conftest import build_demo

from obai.ops import _diff
from obai.service import ApplicationService
from obai.testing import accept_requirements, fixture_owner
from obai.util import ObaiError

O = "@prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"


def test_the_checks_read_the_exact_text_of_every_import(tmp_path):
    """BACKLOG 108 (open): a first fix joined the imports again with rdflib, which rewrites some values: a date lost its
    time zone, and a good release could be refused. The gate must check what is shipped."""
    svc = build_demo(tmp_path / "p", approve=False)
    for name in ("one", "two"):
        ns = f"https://{name}.example/{name}/"
        p = tmp_path / f"{name}.ttl"
        p.write_text(O + f'<{ns}onto> a owl:Ontology ; owl:versionInfo "2020-01-02Z"^^<http://www.w3.org/2001/XMLSchema#date> '
                         f'. <{ns}A> a owl:Class ; rdfs:comment "0aFF _:{name}" ; rdfs:seeAlso _:{name} . _:{name} rdfs:label "x" .')
        svc.add_import(str(p), import_id=name, version="1", license="CC0-1.0", request_id=name)
    d = svc.design_revisions()[-1]
    svc.fork_design(d["design"], d["revision"], {}, request_id="fork")
    owner = fixture_owner(svc)
    accept_requirements(svc, owner)
    d = svc.design_revisions()[-1]
    svc.approve_design(d["design"], d["revision"], d["digest"], owner, rationale="t", request_id="d")
    v = svc.group_view("terms/core")
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="g")
    svc.build()
    assert len(svc.locked_import_texts()) == 3
    assert svc.release_graph() == svc.store.read_bytes("ontology/core.ttl").decode("utf-8") + "".join(
        "\n" + t for t in svc.locked_import_texts())


@pytest.mark.parametrize("text", [
    "@base <file:///Users/someone/> .\n" + O + "<https://v.example/v/onto> a owl:Ontology . <Thing> a owl:Class .",
    O + "<https://v.example/v/onto> a owl:Ontology ; rdfs:seeAlso <file:///Users/someone/x> .",
    O + "<https://v.example/v/onto> a owl:Ontology ; rdfs:seeAlso <FILE:///Users/someone/x> ."])
def test_a_vocabulary_with_a_path_on_a_mac_is_refused(tmp_path, text):
    svc = build_demo(tmp_path / "p")
    p = tmp_path / "v.ttl"
    p.write_text(text)
    with pytest.raises(ObaiError) as e:
        svc.add_import(str(p), import_id="voc", version="1", license="CC0-1.0", request_id="i")
    assert e.value.code == "schema_validation" and "path on a Mac" in e.value.message
    assert [x["id"] for x in svc.lock()] == ["obuv"]


@pytest.mark.parametrize("field,bad", [("name", "A\x0bB"), ("owner", "A\x0bB"), ("name", "A\x00"), ("owner", "A\x00"),
                                       ("name", "A\ud83dB"), ("owner", "A\ud83dB"), ("data_origin", "A\ud83dB")])
def test_the_terminal_refuses_a_name_that_stops_every_release(tmp_path, field, bad):
    given = {"name": "N", "owner": "O", "data_origin": "Public files", field: bad}
    with pytest.raises(ObaiError) as e:
        ApplicationService.init_project(tmp_path / "p", given["name"], "https://example.org/n/", owner=given["owner"],
                                        data_origin=given["data_origin"])
    assert e.value.code == "schema_validation" and not (tmp_path / "p").exists()


@pytest.mark.parametrize("char", ["\x85", "\u2028", "\x0b", "\r"])
def test_a_changed_line_character_is_shown(char):
    """`splitlines` took it for a newline, so the list of outside changes showed no difference."""
    d = _diff(f"a{char}b\n".encode(), b"a\nb\n")
    assert "-a" in d["diff"] and "+a" in d["diff"]
    assert _diff(b"a\nb\n", b"a\nb\n")["diff"] == ""  # control
    assert _diff(b"a\nb\n", b"a\nc\n")["diff"].splitlines()[-2:] == ["-b", "+c"] or \
        "-b" in _diff(b"a\nb\n", b"a\nc\n")["diff"]


def test_old_staging_folders_are_removed_and_recent_ones_are_not(tmp_path):
    """One is left if a release is killed. Another release can still use a recent one."""
    svc = build_demo(tmp_path / "p")
    root = svc.store.path("release-staging")
    old, recent, other, publication = (root / n for n in ("0.0.9-0123abcd", "0.1.0-89abcdef", "notes", "publication"))
    for d in (old, recent, other, publication):
        (d / "ontology").mkdir(parents=True)
        (d / "ontology/core.ttl").write_text("x")
    for d in (old, other, publication):
        os.utime(d, (time.time() - 3 * 86400,) * 2)
    assert svc.prepare_release()["status"] == "prepared"
    assert not old.exists() and all((d / "ontology/core.ttl").exists() for d in (recent, other, publication))


@pytest.mark.parametrize("where", ["the folder itself", "inside it", "one folder up"])
def test_removing_staging_folders_never_reaches_outside_the_project(tmp_path, where):
    """A project can come from someone else, so a link there could lead to any folder. Both the removal of old
    folders and the one at the end of each release must stay inside."""
    svc = build_demo(tmp_path / "p")
    root = svc.store.path("release-staging")
    outside = tmp_path / "outside"
    for name in ("0.0.9-0123abcd", "0.1.0-0123abcd", "0.1.0", "plain"):
        (outside / name).mkdir(parents=True)
        (outside / name / "kept.txt").write_text("x")
        os.utime(outside / name, (time.time() - 3 * 86400,) * 2)
    os.utime(outside, (time.time() - 3 * 86400,) * 2)
    before = sorted(str(p.relative_to(outside)) for p in outside.rglob("*"))
    if where == "the folder itself":
        root.symlink_to(outside)
    elif where == "inside it":
        root.mkdir(exist_ok=True)
        (root / "0.0.8-0123abcd").symlink_to(outside)
    else:  # an old staging folder that holds a link: the link may go, but not what it leads to
        (root / "0.0.8-0123abcd").mkdir(parents=True)
        (root / "0.0.8-0123abcd" / "link").symlink_to(outside)
        os.utime(root / "0.0.8-0123abcd", (time.time() - 3 * 86400,) * 2)
    try:
        status = svc.prepare_release()["status"]
    except ObaiError as e:
        status = e.code
    assert sorted(str(p.relative_to(outside)) for p in outside.rglob("*")) == before
    assert status == ("policy_denied" if where == "the folder itself" else "prepared")
    assert where != "the folder itself" or not svc.store.path("releases").joinpath("0.1.0").exists()


def test_a_vocabulary_with_another_local_name_can_be_released(tmp_path):
    """The release scan accepts it, and so did 0.1.92: `file:` alone is not a path on a Mac."""
    svc = build_demo(tmp_path / "p")
    p = tmp_path / "v.ttl"
    p.write_text(O + "<https://v.example/v/onto> a owl:Ontology ; rdfs:seeAlso <file:original.owl> .")
    assert svc.add_import(str(p), import_id="voc", version="1", license="CC0-1.0", request_id="i")["status"] == "added"


def test_an_import_locked_by_an_older_version_can_be_put_back(tmp_path, monkeypatch):
    """Its content would be refused today, but it is the content that was approved."""
    from obai import imports
    svc = build_demo(tmp_path / "p")
    p = tmp_path / "v.ttl"
    p.write_text(O + "<https://v.example/v/onto> a owl:Ontology ; rdfs:seeAlso <relative> .")
    real = imports.read_vocabulary
    with monkeypatch.context() as m:
        m.setattr(imports, "read_vocabulary", lambda *a: (None, "https://v.example/v/onto", None))
        svc.add_import(str(p), import_id="voc", version="1", license="CC0-1.0", request_id="i")
    assert imports.read_vocabulary is real
    svc.store.path("imports/voc-1.ttl").write_text("damaged {")
    svc.reconcile(request_id="r")
    given = {"import_id": "voc", "version": "1", "license": "CC0-1.0"}
    assert svc.add_import(str(p), **given, request_id="again")["status"] == "repaired"
    assert svc.add_import(str(p), **given, request_id="again2")["status"] == "unchanged"
    for other in ({**given, "version": "2"}, {**given, "import_id": "voc2"}):  # controls: it is checked as anything new
        with pytest.raises(ObaiError) as e:
            svc.add_import(str(p), **other, request_id="new" + other["import_id"])
        assert "relative address" in e.value.message


def test_an_added_or_removed_file_shows_only_its_own_lines():
    assert _diff(b"", b"one\ntwo\n")["diff"].splitlines()[2:] == ["@@ -0,0 +1,2 @@", "+one", "+two"]
    assert _diff(b"one\ntwo\n", b"")["diff"].splitlines()[2:] == ["@@ -1,2 +0,0 @@", "-one", "-two"]
    assert _diff(b"", b"\n")["diff"].splitlines()[-1] == "+"


def test_a_staging_folder_that_disappears_meanwhile_does_not_stop_a_release(tmp_path, monkeypatch):
    svc = build_demo(tmp_path / "p")
    old = svc.store.path("release-staging/0.0.9-0123abcd")
    old.mkdir(parents=True)
    from pathlib import Path
    real = Path.stat

    def stat(self, **k):
        out = real(self, **k)
        if self.name == old.name and not k.get("follow_symlinks", True) is False:
            stat.calls += 1
            if stat.calls > 1:
                raise FileNotFoundError(2, "gone", str(self))
        return out
    stat.calls = 0
    monkeypatch.setattr(Path, "stat", stat)
    assert svc.prepare_release()["status"] == "prepared"

