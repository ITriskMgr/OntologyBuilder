"""Who else is using this project now, so that the app, the terminal and the agent server can warn (0.1.69).

While one of them uses a project, it holds a lock on a small file in .obai. The system releases the lock when the
program ends or crashes, so nothing is left to clean up. This only warns. It never blocks anything, and it is separate
from the write lock. No warning does not prove that nobody else is there: it cannot see versions before 0.1.69,
programs that edit the files directly, or a project whose folder cannot be written to.
"""
from __future__ import annotations

import fcntl
import os

from .store import ProjectStore

KINDS = {"app": "the app", "terminal": "the terminal", "agent": "an agent"}
SLOTS = 8  # of each kind at the same time; one more is not announced, but still sees the others

BACKUP_WARNING = ("WARNING: if you received this project from someone else, do not share this backup: it could contain "
                  "more than you expect.")
RESTORE_WARNING = ("WARNING: restore only your own backups. A project prepared by someone else could make "
                   "OntologyBuilder read other files on this Mac.")


class Session:
    def __init__(self, store: ProjectStore, kind: str):
        if kind not in KINDS:
            raise ValueError(kind)
        self.root = store.root
        self._fd: int | None = None
        self._name = ""
        store._check_layout()  # before any file is opened: a link could lead elsewhere
        try:
            (self.root / ".obai").mkdir(exist_ok=True)
            for n in range(SLOTS):
                name = f"session-{kind}-{n}"
                fd = os.open(self.root / ".obai" / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:  # someone else has this one
                    os.close(fd)
                    continue
                self._fd, self._name = fd, name
                break
        except OSError:
            pass  # for example a folder that cannot be written to: not announced

    def others(self) -> list[str]:
        """The kinds of program that use the project now, apart from this session."""
        found = set()
        for kind in KINDS:
            for n in range(SLOTS):
                name = f"session-{kind}-{n}"
                if name == self._name and self._fd is not None:
                    continue
                try:
                    fd = os.open(self.root / ".obai" / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                except OSError:
                    continue  # never used, or not a plain file
                try:
                    # shared, so that two programs looking at the same time do not mistake each other for a user
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except BlockingIOError:
                    found.add(kind)
                finally:
                    os.close(fd)
        return sorted(found)

    def warning(self) -> str | None:
        others = self.others()
        if not others:
            return None
        return (f"WARNING: this project is also in use by {' and '.join(KINDS[k] for k in others)}. Do not use it in "
                "two places at the same time: changes could be wrongly reported as made outside OntologyBuilder, and "
                "what is shown could mix old and new information. Finish there first.")

    def close(self) -> None:
        if self._fd is not None:
            fd, self._fd = self._fd, None
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - the interpreter may already be shutting down
            pass
