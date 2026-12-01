"""BACKLOG 70: an error about a file reaches the app as an ordinary error, with the file and the reason."""
import errno
import hashlib
import sys
import time
from pathlib import Path

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient

from obai.api import EngineState, create_app
from obai.util import ObaiError, file_error, obai_command

TOKEN = "t" * 48


def _client(tmp_path):
    svc = build_demo(tmp_path / "p")
    state = EngineState(tmp_path, svc.store.root, TOKEN)
    c = TestClient(create_app(state))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return svc, c


def test_a_backup_to_a_folder_that_refuses_writing_says_so(tmp_path):
    _, c = _client(tmp_path)
    closed = tmp_path / "closed"
    closed.mkdir()
    closed.chmod(0o500)
    try:
        r = c.post("/api/backup", json={"path": str(closed / "b.zip"), "request_id": "b"})
    finally:
        closed.chmod(0o700)
    body = r.json()
    assert r.status_code == 500 and body["error"] == "file_error"
    # the chosen file was tried too, and it is the one that is named
    assert body["details"] == {"files": [str((closed / "b.zip").resolve())], "reason": "Permission denied", "refused": True}
    assert "choose another one" in body["message"] and str(closed.name) in body["message"]
    assert not list(closed.iterdir())


@pytest.fixture
def refused_beside(monkeypatch):
    """A stand-in for the answer seen on the owner's Mac: EPERM on the file beside the chosen one."""
    real, names = Path.write_bytes, []

    def refuse(self, data):
        if self.name.endswith(".zip.tmp"):
            names.append(self.name)
            raise PermissionError(errno.EPERM, "Operation not permitted", str(self))
        return real(self, data)
    monkeypatch.setattr(Path, "write_bytes", refuse)
    return names


def test_a_new_backup_is_written_directly_when_the_second_file_is_refused(tmp_path, refused_beside):
    svc, c = _client(tmp_path)
    r = c.post("/api/backup", json={"path": str(tmp_path / "b.zip"), "request_id": "b"})
    assert r.status_code == 200 and refused_beside == ["b.zip.tmp"]
    out = tmp_path / "b.zip"
    assert hashlib.sha256(out.read_bytes()).hexdigest() == r.json()["sha256"] and not (tmp_path / "b.zip.tmp").exists()
    restored = svc.restore(str(out), str(tmp_path / "restored"))
    assert (tmp_path / "restored").is_dir() and restored


def test_an_earlier_backup_is_never_overwritten_directly(tmp_path, refused_beside):
    _, c = _client(tmp_path)
    old, link = tmp_path / "old.zip", tmp_path / "link.zip"
    old.write_bytes(b"an earlier backup")
    link.symlink_to(tmp_path / "nowhere.zip")
    r = c.post("/api/backup", json={"path": str(old), "request_id": "b"})
    assert r.status_code == 500 and r.json()["details"]["reason"] == "Operation not permitted"
    assert old.read_bytes() == b"an earlier backup"
    from obai.ops import OpsMixin
    with pytest.raises(PermissionError):
        OpsMixin._write_backup(link, b"x")
    assert not (tmp_path / "nowhere.zip").exists()


def test_a_direct_write_that_fails_leaves_nothing(tmp_path, refused_beside, monkeypatch):
    from obai.ops import OpsMixin
    out = tmp_path / "b.zip"
    monkeypatch.setattr(Path, "read_bytes", lambda self: b"something else")
    with pytest.raises(OSError, match="read back"):
        OpsMixin._write_backup(out, b"data")
    assert not out.exists()


def test_another_kind_of_error_is_not_tried_again(tmp_path, monkeypatch):
    from obai.ops import OpsMixin

    def full(self, data):
        raise OSError(errno.ENOSPC, "No space left on device", str(self))
    monkeypatch.setattr(Path, "write_bytes", full)
    with pytest.raises(OSError, match="No space left"):
        OpsMixin._write_backup(tmp_path / "b.zip", b"data")
    assert not (tmp_path / "b.zip").exists()


def test_other_errors_are_not_called_permission_errors():
    full = file_error(OSError(errno.ENOSPC, "No space left on device", "/x/b.zip.tmp"))
    assert full.code == "file_error" and full.details["refused"] is False
    assert "No space left on device" in full.message and "choose another" not in full.message
    assert "may not have finished" in full.message and "was not finished" not in full.message  # it can be saved already
    two = file_error(FileExistsError(errno.EEXIST, "File exists", "/a", None, "/b"))
    assert two.details["files"] == ["/a", "/b"]
    no_file = file_error(TimeoutError("timed out"))
    assert no_file.details == {"reason": "TimeoutError"} and "file" not in no_file.message


def test_a_build_that_meets_a_file_error_ends(tmp_path, monkeypatch):
    """Before, the job stayed "running" for ever, and the app kept waiting for it."""
    from obai.service import ApplicationService

    def broken(self):
        raise OSError(errno.ENOSPC, "No space left on device", "/x/core.ttl")
    _, c = _client(tmp_path)
    monkeypatch.setattr(ApplicationService, "build", broken)
    job = c.post("/api/jobs/pipeline").json()["job"]
    for _ in range(100):
        j = c.get(f"/api/jobs/{job}").json()
        if j["state"] != "running":
            break
        time.sleep(0.05)
    assert j["state"] == "failed" and j["error"]["error"] == "file_error"
    assert j["steps"][0]["status"] == "failed" and c.get("/api/health").json()["working"] is False


@pytest.mark.parametrize("frozen", [False, True])
def test_the_command_for_a_missing_key_can_be_run(monkeypatch, tmp_path, frozen):
    """BACKLOG 69: the packaged app has no `obai` command, only its own engine program."""
    monkeypatch.setattr(sys, "executable", "/Applications/Onto Builder.app/Contents/Resources/obai-engine/obai-engine")
    if frozen:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
    want = "'/Applications/Onto Builder.app/Contents/Resources/obai-engine/obai-engine'" if frozen else "obai"
    assert obai_command() == want


# ---------------------------------------------------------------- BACKLOG 103: an error after the change was saved
def _no_space(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device", "/x/tree.json.tmp")


def _note(c, rid):
    return c.post("/api/proposals/P-0001/notes", json={"type": "comment", "reviewer": "R", "text": "A note.",
                                                       "request_id": rid})


def _changes(svc):
    from obai.service import ApplicationService
    return [(x["file"], x["change"]) for x in ApplicationService(svc.store.root).store.external_changes()]


@pytest.fixture
def full_once(tmp_path, monkeypatch):
    """A note is saved, but the list of OntologyBuilder's own files cannot be written afterwards (a full disk)."""
    svc, c = _client(tmp_path)
    from obai.store import ProjectStore
    assert _changes(svc) == []
    before = svc.store.revision()
    with monkeypatch.context() as m:
        m.setattr(ProjectStore, "_save_tree", _no_space)
        m.setattr(ProjectStore, "external_changes", lambda self: [])  # it saves the same list before the write
        assert _note(c, "n1").status_code == 200  # reported as saved
        assert c.get("/api/status").status_code == 200  # the project can be opened while the disk is full
    assert svc.store.revision() == before + 1 and len(svc.notes("P-0001")) == 1
    return svc, c


def test_a_change_that_is_saved_is_reported_as_saved(full_once):
    svc, c = full_once
    assert _changes(svc) == []  # its own files are not reported as outside changes
    assert not list(svc.store.path("meta/txn").iterdir())  # and the journal is gone
    assert _note(c, "n2").status_code == 200 and len(svc.notes("P-0001")) == 2


def test_the_next_write_finishes_it_too(full_once):
    svc, c = full_once
    svc.add_note("P-0001", "comment", reviewer="R", text="By the same program.", request_id="n2")
    assert len(svc.notes("P-0001")) == 2 and _changes(svc) == []


@pytest.mark.parametrize("edit", ["added shapes", "added question", "changed", "changed note", "removed"])
def test_an_outside_edit_is_still_found_after_such_an_error(full_once, edit):
    """A first version removed the list: a file added outside was then trusted."""
    svc, c = full_once
    note = svc.store.list("reviews/notes", ".yaml")[-1]  # written by the change itself
    rel = {"added shapes": "shapes/extra.ttl", "added question": "requirements/cq/CQ-999/r1/cq.yaml",
           "changed": "src/proposals/P-0002.yaml", "changed note": note, "removed": "src/proposals/P-0002.yaml"}[edit]
    path = svc.store.path(rel)
    if edit == "removed":
        path.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((path.read_text() if path.exists() else "") + "\n# edited\n")
    want = [(rel, {"added": "added", "changed": "modified", "removed": "removed"}[edit.split()[0]])]
    assert _changes(svc) == want
    assert _note(c, "n2").status_code == 409
    assert _changes(svc) == want  # still there


def test_an_outside_edit_of_a_file_without_a_recorded_hash_is_still_found(tmp_path, monkeypatch):
    """Request records made before 0.1.44 have no hashes."""
    import json
    svc, c = _client(tmp_path)
    for rel in svc.store.list("meta/requests", ".json"):
        p = svc.store.path(rel)
        rec = json.loads(p.read_text())
        rec.pop("files", None)
        p.write_text(json.dumps(rec))
    svc.store.baseline()
    from obai.store import ProjectStore
    with monkeypatch.context() as m:
        m.setattr(ProjectStore, "_save_tree", _no_space)
        m.setattr(ProjectStore, "external_changes", lambda self: [])
        assert _note(c, "n1").status_code == 200
    path = svc.store.path("src/proposals/P-0002.yaml")
    path.write_text(path.read_text() + "\n# edited\n")
    assert _changes(svc) == [("src/proposals/P-0002.yaml", "modified")]


def test_a_damaged_hash_file_of_a_journal_is_not_trusted(full_once):
    """A journal can come from someone else: then nothing is taken as ours without its hash."""
    svc, _ = full_once
    from obai.store import ProjectStore
    txn = next(svc.store.path("meta/txn").iterdir(), None)
    if txn is None:
        pytest.skip("already finished")
    for bad in ("[]", "{", '{"a": 1}'):
        (txn / "hashes.json").write_text(bad)
        with pytest.raises(ObaiError) as e:
            ProjectStore(svc.store.root)
        assert e.value.code == "schema_validation"


def test_an_error_before_the_change_is_saved_changes_nothing(tmp_path, monkeypatch):
    svc, c = _client(tmp_path)
    import os
    before = svc.store.revision()
    with monkeypatch.context() as m:
        m.setattr(os, "fsync", _no_space)
        assert _note(c, "n1").status_code == 500
    assert svc.store.revision() == before and svc.notes("P-0001") == []
    assert _note(c, "n1").status_code == 200 and len(svc.notes("P-0001")) == 1  # the same request can be sent again


# ---------------------------------------------------------------- a job always ends
def _ended(c, job):
    for _ in range(100):
        j = c.get(f"/api/jobs/{job}").json()
        if j["state"] != "running":
            break
        time.sleep(0.05)
    return j


def test_a_build_that_meets_any_error_ends_and_gives_no_private_text(tmp_path, monkeypatch, capfd):
    from obai.service import ApplicationService

    def broken(self):
        raise RuntimeError("SECRET TEXT")
    _, c = _client(tmp_path)
    monkeypatch.setattr(ApplicationService, "check", broken)
    j = _ended(c, c.post("/api/jobs/pipeline").json()["job"])
    assert j["state"] == "failed" and j["error"]["error"] == "internal_error" and "RuntimeError" in j["error"]["message"]
    assert "SECRET" not in str(j) and [s["status"] for s in j["steps"]] == ["done", "failed", "pending", "pending"]
    assert "RuntimeError" in capfd.readouterr().err  # the engine's own log still says where
    assert c.get("/api/health").json()["working"] is False


def test_a_run_that_meets_any_error_ends(tmp_path, monkeypatch):
    from obai.service import ApplicationService

    def broken(self, *_a, **_k):
        raise RuntimeError("SECRET TEXT")
    _, c = _client(tmp_path)
    monkeypatch.setattr(ApplicationService, "start_run", broken)
    r = c.post("/api/runs", json={"provider": "recorded", "request_id": "run"})
    assert r.status_code == 200, r.text
    j = _ended(c, r.json()["job"])
    assert j["state"] == "failed" and j["error"]["error"] == "internal_error" and "SECRET" not in str(j)
