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
from obai.util import file_error, obai_command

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
