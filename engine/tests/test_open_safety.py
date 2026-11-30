"""0.1.63 (BACKLOG 74): opening a project that comes from someone else never writes, moves or deletes outside it.
Every trap is built in a temporary folder, and aims only at other files in that folder."""
import io
import json
import zipfile

import pytest
from conftest import build_demo

from obai.ops import OpsMixin
from obai.service import ApplicationService
from obai.util import ObaiError, sha256_bytes


def _project(tmp_path):
    ApplicationService.init_project(tmp_path / "p", "Trap", "https://example.org/trap/")
    (tmp_path / "outside" / "docs").mkdir(parents=True)
    (tmp_path / "outside" / "docs" / "keep.txt").write_text("keep me")
    (tmp_path / "outside" / "file.txt").write_text("keep me")
    return tmp_path / "p"


def _snapshot(tmp_path):
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted((tmp_path / "outside").rglob("*")) if p.is_file()}


def _journal(root, rels, contents, name="000001-x"):
    txn = root / "meta/txn" / name
    (txn / "files").mkdir(parents=True)
    for i, data in enumerate(contents):
        (txn / "files" / str(i)).write_text(data)
    (txn / "manifest.json").write_text(json.dumps(rels))
    (txn / "COMMITTED").write_text("1")
    return txn


def _refused(root, *codes):
    with pytest.raises(ObaiError) as e:
        ApplicationService(root)
    assert e.value.code in codes, e.value
    return e.value.message


@pytest.mark.parametrize("bad", ["../outside/file.txt", "../outside/new.txt", "ABSOLUTE", "src/../../outside/file.txt"])
def test_an_interrupted_change_cannot_write_outside_the_project(tmp_path, bad):
    root = _project(tmp_path)
    target = str(tmp_path / "outside/file.txt") if bad == "ABSOLUTE" else bad
    before = _snapshot(tmp_path)
    _journal(root, ["src/first.txt", target], ["first", "overwritten"])
    assert "escapes the project" in _refused(root, "policy_denied")
    assert _snapshot(tmp_path) == before
    assert not (root / "src/first.txt").exists()  # checked as a whole: the good file did not move either


@pytest.mark.parametrize("bad", ["{", '{"a": 1}', "[1]", "null"])
def test_an_unreadable_manifest_is_refused(tmp_path, bad):
    root = _project(tmp_path)
    txn = _journal(root, [], ["x"])
    (txn / "manifest.json").write_text(bad)
    _refused(root, "schema_validation", "policy_denied")
    assert (txn / "files/0").exists()


@pytest.mark.parametrize("link,to", [
    ("meta/txn", "outside"), ("meta", "outside"), (".obai", "outside"), (".obai/lock", "outside/file.txt"),
    (".obai/tree.json.tmp", "outside/file.txt"), ("meta/txn/000001-x", "outside/docs"),
    ("meta/txn/000001-x/files", "outside/docs"), ("meta/txn/000001-x/files/0", "outside/file.txt")])
def test_a_link_in_the_stores_own_folders_is_refused_and_nothing_outside_changes(tmp_path, link, to):
    root = _project(tmp_path)
    before = _snapshot(tmp_path)
    at = root / link
    at.parent.mkdir(parents=True, exist_ok=True)
    if link.startswith("meta/txn/000001-x/"):
        txn = root / "meta/txn/000001-x"
        (txn / "manifest.json").write_text(json.dumps(["src/stolen.txt"]))
        (txn / "COMMITTED").write_text("1")
    at.symlink_to(tmp_path / to)
    assert "is a link" in _refused(root, "policy_denied")
    assert _snapshot(tmp_path) == before and at.is_symlink() and not (root / "src/stolen.txt").exists()


def test_a_link_added_while_the_project_is_open_stops_the_next_write(tmp_path):
    root = _project(tmp_path)
    svc = ApplicationService(root)
    before = _snapshot(tmp_path)
    (root / "meta").mkdir(exist_ok=True)
    (root / "meta/txn").symlink_to(tmp_path / "outside")
    with pytest.raises(ObaiError) as e:
        svc.save_orsd({"decision": {}, "use_cases": [], "requirements": [], "languages": ["en"]}, request_id="w")
    assert e.value.code == "policy_denied" and _snapshot(tmp_path) == before


def test_a_backup_cannot_carry_an_interrupted_change(tmp_path):
    """restore() writes the zip's files, then opens the project: a journal in the zip would be applied."""
    svc = build_demo(tmp_path / "src")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/file.txt").write_text("keep me")
    svc.backup(str(tmp_path / "ok.zip"))
    with zipfile.ZipFile(tmp_path / "ok.zip") as z:
        files = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(files["manifest.json"])
    for rel, data in {"meta/txn/1/manifest.json": b'["../outside/file.txt"]', "meta/txn/1/COMMITTED": b"1",
                      "meta/txn/1/files/0": b"overwritten"}.items():
        files["project/" + rel] = data
        manifest["files"][rel] = sha256_bytes(data)
    files["manifest.json"] = json.dumps(manifest).encode()
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    (tmp_path / "bad.zip").write_bytes(bio.getvalue())
    with pytest.raises(ObaiError):
        OpsMixin.restore(str(tmp_path / "bad.zip"), str(tmp_path / "restored"))
    assert (tmp_path / "outside/file.txt").read_text() == "keep me"
    assert OpsMixin.restore(str(tmp_path / "ok.zip"), str(tmp_path / "good"))["event_problems"] == []  # control


def test_a_normal_interrupted_change_is_still_finished(tmp_path):
    root = _project(tmp_path)
    _journal(root, ["src/a.txt", "requirements/b.txt"], ["A", "B"])
    ApplicationService(root)
    assert (root / "src/a.txt").read_text() == "A" and (root / "requirements/b.txt").read_text() == "B"
    assert not any((root / "meta/txn").iterdir())
