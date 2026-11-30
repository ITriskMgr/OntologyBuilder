"""0.1.68 (BACKLOG 76): opening a project never touches a change that another thread or process is still writing.
The writer is stopped at a chosen point with events, not sleeps, and every wait has a limit, so a deadlock fails."""
import fcntl
import json
import os
import subprocess
import sys
import threading
from contextlib import contextmanager

import pytest

from obai.service import ApplicationService
from obai.store import ProjectStore
from obai.util import ObaiError

WAIT = 30  # seconds
CONTENT = {"src/a.txt": "A", "src/b.txt": "B", "src/c.txt": "C"}


@pytest.fixture
def root(tmp_path):
    ApplicationService.init_project(tmp_path / "p", "Busy", "https://example.org/busy/")
    return tmp_path / "p"


def _journal_files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in (root / "meta/txn").rglob("*") if p.is_file()}


def _hand_made_journal(root):
    txn = root / "meta/txn/000001-x"
    (txn / "files").mkdir(parents=True)
    (txn / "files/0").write_text("A")
    (txn / "manifest.json").write_text(json.dumps(["src/a.txt"]))
    (txn / "COMMITTED").write_text("1")


@contextmanager
def _paused_writer(root, monkeypatch, stage):
    """A write stopped in its own thread: before the commit mark, or when some files are replaced and others not."""
    store = ProjectStore(root)
    reached, go, out = threading.Event(), threading.Event(), {}
    real_fsync, real_replace, moved = os.fsync, os.replace, []

    def pause():
        reached.set()
        if not go.wait(WAIT):
            raise TimeoutError("the test did not let the writer go on")

    def fsync(fd):
        real_fsync(fd)
        if stage == "journal" and threading.current_thread() is writer and not reached.is_set():
            pause()

    def replace(a, b):
        if threading.current_thread() is writer and "/meta/txn/" in str(a):
            moved.append(b)
            if stage == "replace" and len(moved) == 2:
                pause()
        return real_replace(a, b)

    def write():
        def fn(tx):
            for rel, text in CONTENT.items():
                tx.write(rel, text)
            return "written"
        try:
            out["result"] = store.mutate("test.write", "w1", 0, fn)
        except BaseException as e:  # noqa: BLE001 - the test looks at it
            out["error"] = repr(e)

    writer = threading.Thread(target=write, daemon=True)
    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    try:
        writer.start()
        assert reached.wait(WAIT), out
        assert (root / "meta/txn").is_dir() and _journal_files(root)
        assert bool(list((root / "meta/txn").glob("*/COMMITTED"))) == (stage == "replace")
        yield out
    finally:
        go.set()
        writer.join(WAIT)
        assert not writer.is_alive()


def _open_in_a_thread(root):
    out = {}

    def run():
        try:
            out["revision"] = ApplicationService(root).store.revision()
        except BaseException as e:  # noqa: BLE001
            out["error"] = repr(e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(WAIT)
    assert not t.is_alive(), "opening the project waited for the writer"
    return out


def _open_in_a_process(root):
    r = subprocess.run([sys.executable, "-c", "import sys; from pathlib import Path\n"
                        "from obai.service import ApplicationService\n"
                        "print(ApplicationService(Path(sys.argv[1])).store.revision())", str(root)],
                       capture_output=True, text=True, timeout=WAIT * 2)
    return {"revision": int(r.stdout)} if r.returncode == 0 else {"error": r.stderr[-400:]}


@pytest.mark.parametrize("opener", [_open_in_a_thread, _open_in_a_process])
@pytest.mark.parametrize("stage", ["journal", "replace"])
def test_opening_leaves_a_change_being_written_alone(root, monkeypatch, stage, opener):
    with _paused_writer(root, monkeypatch, stage) as out:
        before = _journal_files(root)
        opened = opener(root)
        after = _journal_files(root)
    assert out == {"result": "written"}
    assert "error" not in opened, opened
    assert after == before
    store = ProjectStore(root)
    assert {rel: (root / rel).read_text() for rel in CONTENT} == CONTENT
    assert store.revision() == 1 and not any((root / "meta/txn").iterdir()) and store.external_changes() == []


@pytest.mark.parametrize("stage", ["journal", "replace"])
def test_control_recovering_at_that_moment_would_break_the_write(root, monkeypatch, stage):
    """The pauses above are real: what opening did before (recover without the lock) makes the write fail."""
    with _paused_writer(root, monkeypatch, stage) as out:
        ProjectStore.recover(_bare(root))
    assert "FileNotFoundError" in out.get("error", ""), out


def _bare(root):
    store = ProjectStore.__new__(ProjectStore)
    store.root = root.resolve()
    return store


@contextmanager
def _lock_held(root):
    (root / ".obai").mkdir(exist_ok=True)
    with open(root / ".obai/lock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def test_while_the_lock_is_held_the_journal_waits_for_its_owner_then_is_finished(root):
    _hand_made_journal(root)
    before = _journal_files(root)
    with _lock_held(root):
        assert _open_in_a_thread(root) == {"revision": 0}
        assert _journal_files(root) == before and not (root / "src/a.txt").exists()
    ApplicationService(root)  # the owner is gone (as after a crash): the next opening finishes the change
    assert (root / "src/a.txt").read_text() == "A" and not any((root / "meta/txn").iterdir())


def test_a_long_write_does_not_delay_opening(root):
    with _lock_held(root):
        assert _open_in_a_thread(root) == {"revision": 0}


def test_opening_to_read_does_not_create_the_lock_file(root):
    (root / ".obai/lock").unlink(missing_ok=True)
    ProjectStore(root)
    assert not (root / ".obai/lock").exists()


@pytest.mark.parametrize("link,target", [(".obai/lock", "there.txt"), (".obai/lock", "not-there.txt"), (".obai", "")])
def test_a_link_is_refused_before_the_lock_file_is_opened(root, tmp_path, link, target):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "there.txt").write_text("keep me")
    store = ProjectStore(root)
    (root / ".obai").mkdir(exist_ok=True)
    _hand_made_journal(root)
    if link == ".obai":
        (root / ".obai").rename(tmp_path / "old-obai")
        (root / ".obai").symlink_to(outside)
    else:
        (root / ".obai/lock").unlink(missing_ok=True)
        (root / ".obai/lock").symlink_to(outside / target)
    for use in (lambda: ProjectStore(root), lambda: store.mutate("test.write", "w1", None, lambda tx: None)):
        with pytest.raises(ObaiError) as e:
            use()
        assert e.value.code == "policy_denied" and "is a link" in e.value.message
    assert {p.name: p.read_text() for p in outside.iterdir()} == {"there.txt": "keep me"}
    assert _journal_files(root) and not (root / "src/a.txt").exists()


def test_many_openings_during_many_writes(root):
    """Threads, as in the desktop app: a store for each request, while a job writes."""
    stop, errors, opened = threading.Event(), [], [0]

    def open_all_the_time():
        while not stop.is_set():
            try:
                ProjectStore(root).revision()
                opened[0] += 1
            except BaseException as e:  # noqa: BLE001
                errors.append(repr(e))
                return
    readers = [threading.Thread(target=open_all_the_time, daemon=True) for _ in range(4)]
    for t in readers:
        t.start()
    try:
        for n in range(40):
            ProjectStore(root).mutate("test.write", f"w{n}", n,
                                      lambda tx, n=n: [tx.write(f"src/f{i}.txt", f"{n}-{i}") for i in range(5)] and n)
    finally:
        stop.set()
        for t in readers:
            t.join(WAIT)
    assert errors == [] and opened[0] > 0 and not any(t.is_alive() for t in readers)
    store = ProjectStore(root)
    assert store.revision() == 40 and {(root / f"src/f{i}.txt").read_text() for i in range(5)} == {f"39-{i}" for i in range(5)}
    assert store.external_changes() == [] and not any((root / "meta/txn").iterdir())
