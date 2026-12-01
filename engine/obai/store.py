"""Project folder store: the git-friendly source of truth.

Every mutation goes through ProjectStore.transaction(), which
  * holds an exclusive project lock,
  * checks the caller's expected project revision,
  * returns the recorded result when a request ID is replayed,
  * stages all files, marks the journal committed, then replaces files,
  * recovers an interrupted transaction all-old or all-new, on open and before each write, always under the lock.

Nothing authoritative lives in .obai/ (index and lock only); deleting it is safe.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import sqlite3
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .util import ObaiError, canonical_json, dump_yaml, load_yaml, pretty_json, sha256_bytes, utf8

# 2: project_id + owner-key signatures; 3: event hash chain, ORSD/CQ revisions; 4: safeguards.accept events;
# 5: owner.handover events
SCHEMA_VERSION = 5
NEW_PROJECT_SCHEMA = 3  # the first event that needs it raises a project (governance.EVENT_SCHEMA)
JOURNAL_DIR = "meta/txn"
REQUESTS_DIR = "meta/requests"
# Authoritative files: edits to these outside OntologyBuilder stop the next write until reconciled.
AUTH_DIRS = ("requirements", "design", "sources", "src", "reviews", "runs", "imports", "prompt-registry", "shapes",
             "docs/migrations", "meta/requests", "publication", "publications", "benchmark")
TREE = ".obai/tree.json"  # last known (size, mtime_ns, sha256) per authoritative file; rebuildable baseline
LAST = ".obai/last.sqlite"  # last known content of each authoritative file, to show what an external edit changed
LAST_MAX = 512 * 1024  # larger files are compared by hash only


class Transaction:
    def __init__(self, store: "ProjectStore", command: str, request_id: str, revision: int):
        self.store = store
        self.command = command
        self.request_id = request_id
        self.base_revision = revision
        self.files: dict[str, bytes] = {}
        self.accepted: dict[str, str | None] = {}  # reconcile only: files accepted as they are (None = removed)
        self.result: Any = None

    def write(self, rel: str, data: bytes | str) -> None:
        if isinstance(data, str):
            data = utf8(data)
        rel = self.store.safe_rel(rel)
        self.files[rel] = data

    def write_yaml(self, rel: str, obj: Any) -> None:
        self.write(rel, dump_yaml(obj))

    def read_yaml(self, rel: str) -> Any:
        """Read through the transaction (staged content wins)."""
        if rel in self.files:
            import yaml
            return yaml.safe_load(self.files[rel].decode("utf-8"))
        return self.store.read_yaml(rel)


class ProjectStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        if not (self.root / "project.yaml").exists():
            raise ObaiError("not_found", f"no OntologyBuilder project at {self.root}")
        self._recover_on_open()
        cfg = self.project()
        if int(cfg.get("schema_version", 0)) > SCHEMA_VERSION:
            raise ObaiError("unsupported_construct", "project schema is newer than this engine; open read-only")

    # ---------- creation ----------
    @classmethod
    def create(cls, root: Path, config: dict) -> "ProjectStore":
        root = Path(root).resolve()
        if (root / "project.yaml").exists():
            raise ObaiError("conflict", f"a project already exists at {root}")
        root.mkdir(parents=True, exist_ok=True)
        cfg = dict(config)
        cfg["schema_version"] = NEW_PROJECT_SCHEMA
        cfg["revision"] = 0
        tmp = root / "project.yaml.tmp"
        tmp.write_bytes(dump_yaml(cfg))
        os.replace(tmp, root / "project.yaml")
        (root / ".gitignore").write_text(".obai/\nrelease-staging/\nprivate/\nmeta/txn/\n", encoding="utf-8")
        return cls(root)

    # ---------- paths ----------
    def safe_rel(self, rel: str) -> str:
        """Every project path is relative, has no '..' or empty segment, and resolves inside the root."""
        rel = str(rel)
        parts = Path(rel).parts
        if not rel or Path(rel).is_absolute() or any(p in ("..", "") for p in parts) or "\x00" in rel:
            raise ObaiError("policy_denied", f"path escapes the project: {rel!r}")
        at = self.root
        for part in parts:
            at = at / part
            if at.is_symlink():
                raise self._link_error(at.relative_to(self.root).as_posix())
        resolved = (self.root / rel).resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise ObaiError("policy_denied", f"path escapes the project: {rel!r}")
        return str(Path(*parts))

    def _link_error(self, rel: str) -> ObaiError:
        """Links are never followed, wherever they lead: a project can come from someone else, and a link could bring
        another file, or this project's private files, into a backup, a release or a model call (BACKLOG 75)."""
        return ObaiError("policy_denied", f"{rel} is a link, and OntologyBuilder does not follow links. Remove it from "
                                          f"the project at {self.root}, or replace it with the file itself",
                         {"link": rel})

    # ---------- reads ----------
    def path(self, rel: str) -> Path:
        return self.root / self.safe_rel(rel)

    def exists(self, rel: str) -> bool:
        return self.path(rel).exists()

    def read_yaml(self, rel: str) -> Any:
        p = self.path(rel)
        if not p.exists():
            return None
        return load_yaml(p)

    def read_bytes(self, rel: str) -> bytes:
        return self.path(rel).read_bytes()

    def project(self) -> dict:
        return load_yaml(self.root / "project.yaml")

    def revision(self) -> int:
        return int(self.project()["revision"])

    def list(self, rel_dir: str, suffix: str = "") -> list[str]:
        d = self.path(rel_dir)
        if not d.is_dir():
            return []
        return sorted(str(Path(rel_dir) / p.name) for p in d.iterdir() if p.is_file() and p.name.endswith(suffix))

    def files(self, rel_dir: str = "", skip: Callable[[str], bool] = lambda rel: False
              ) -> Iterator[tuple[str, os.stat_result]]:
        """Every regular file in a project folder and its subfolders, with its status. Any link is refused, and other
        special files (a pipe, a socket) are left out. Read what a folder contains with this, `list` or `folder`,
        never with glob, rglob or os.walk, which follow links to files."""
        base = self.path(rel_dir) if rel_dir else self.root
        if not base.is_dir():
            return
        todo = [(base, rel_dir)]
        while todo:
            at, rel_at = todo.pop()
            with os.scandir(at) as entries:
                for e in sorted(entries, key=lambda x: x.name):
                    rel = f"{rel_at}/{e.name}" if rel_at else e.name
                    if skip(rel):
                        continue
                    if e.is_symlink():
                        raise self._link_error(rel)
                    if e.is_dir(follow_symlinks=False):
                        todo.append((Path(e.path), rel))
                    elif e.is_file(follow_symlinks=False):
                        yield rel, e.stat(follow_symlinks=False)

    def folder(self, rel_dir: str) -> Path:
        """A project folder whose files can be read directly: no link anywhere in it."""
        for _ in self.files(rel_dir):
            pass
        return self.path(rel_dir)

    # ---------- locking ----------
    @contextmanager
    def _lock(self, wait: bool = True) -> Iterator[bool]:
        """The project's write lock, for threads and processes. With wait=False: False when someone else has it.
        Each call opens the file again, so a thread that already has the lock must not wait for it."""
        self._check_layout()  # first: opening the lock file could create or change a file elsewhere through a link
        lock_dir = self.root / ".obai"
        lock_dir.mkdir(exist_ok=True)
        fd = os.open(lock_dir / "lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o666)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                try:
                    yield True
                finally:  # not left to close(): a process started meanwhile may still have a copy of the descriptor
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    @contextmanager
    def frozen(self) -> Iterator[dict[str, str]]:
        """The hash of every authoritative file, with the project lock held and interrupted changes finished: inside
        this block, OntologyBuilder changes nothing, in any program. Another editor still can. Never call `mutate` or
        `frozen` in it: the lock cannot be taken twice."""
        with self._lock():
            self.recover()
            yield {rel: sha256_bytes((self.root / rel).read_bytes()) for rel in sorted(self._scan())}

    # ---------- recovery ----------
    def _check_layout(self) -> None:
        """A project can come from someone else (a folder, a clone, a backup). The store writes and deletes in these
        folders, so a link there could make it change files outside the project: refuse before touching anything."""
        def inside(d: Path) -> list[Path]:
            try:
                return [] if d.is_symlink() else list(d.iterdir())
            except (FileNotFoundError, NotADirectoryError):  # absent, or another writer just finished with it
                return []
        obai, jdir = self.root / ".obai", self.root / JOURNAL_DIR
        suspects = [self.root / "project.yaml", obai, *inside(obai), jdir.parent]
        if not jdir.parent.is_symlink():
            suspects.append(jdir)
            for txn in inside(jdir):
                suspects += [txn, *inside(txn)]
                if not txn.is_symlink():
                    suspects += inside(txn / "files")
        for p in suspects:
            if p.is_symlink():
                raise ObaiError("policy_denied", f"{p.relative_to(self.root).as_posix()} is a link; OntologyBuilder does "
                                                 f"not use the project at {self.root}, because it could change files "
                                                 "outside it")

    def _recover_on_open(self) -> None:
        """Opening a project must not touch a change that is still being written (BACKLOG 76). A journal whose writer
        is gone can be recovered at once: the system released its lock. If the lock is taken, leave the journal alone:
        its writer finishes it, or the writer that has the lock recovers it first. Opening never waits, and without
        a journal it neither takes the lock nor creates its file."""
        self._check_layout()
        jdir = self.root / JOURNAL_DIR
        if jdir.is_dir() and any(jdir.iterdir()):
            with self._lock(wait=False) as held:
                if held:
                    self.recover(opening=True)

    def recover(self, opening: bool = False) -> list[str]:
        """Finish committed journals, discard uncommitted ones. The caller has the project lock: without it, this
        could remove or finish a change that is still being written. `opening`: a list of our own files that still
        cannot be written (a full disk) waits for the next write, and the project can be read meanwhile."""
        self._check_layout()
        done = []
        jdir = self.root / JOURNAL_DIR
        if not jdir.is_dir():
            return done
        for txn in sorted(jdir.iterdir()):
            manifest = txn / "manifest.json"
            if (txn / "COMMITTED").exists() and manifest.exists():
                try:
                    files = json.loads(manifest.read_text(encoding="utf-8"))
                except ValueError:
                    files = None
                if not isinstance(files, list) or not all(isinstance(rel, str) for rel in files):
                    raise ObaiError("schema_validation", f"the interrupted change {txn.name} in {self.root} cannot be "
                                                         "read; nothing was changed")
                files = [self.safe_rel(rel) for rel in files]
                want = self._journal_hashes(txn)  # {}: written before 0.1.91
                moved = set()
                for i, rel in enumerate(files):  # every path was checked before the first file moves
                    staged = txn / "files" / str(i)
                    if staged.exists():
                        dest = self.root / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(staged, dest)
                        moved.add(rel)
                # Record what is ours before the journal goes. A file that was already in place is ours only if it
                # still has its hash: otherwise it was edited, or removed, outside since then.
                ours, differ = {}, {}
                for rel in files:
                    p = self.root / rel
                    data = p.read_bytes() if p.exists() else None
                    if data is not None and (rel in moved or rel not in want or sha256_bytes(data) == want[rel]):
                        ours[rel] = data
                    elif rel in want:
                        differ[rel] = want[rel]
                try:
                    self._remember(ours, differ)
                except OSError:
                    if not opening:
                        raise
                    done.append(f"{txn.name} is in place; its list waits")
                    continue
                done.append(f"rolled forward {txn.name}")
            else:
                done.append(f"discarded {txn.name}")
            shutil.rmtree(txn, ignore_errors=True)
        return done

    @staticmethod
    def _journal_hashes(txn: Path) -> dict[str, str]:
        p = txn / "hashes.json"
        if not p.exists():
            return {}
        try:
            want = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            want = None
        if not isinstance(want, dict) or not all(isinstance(v, str) for v in want.values()):
            raise ObaiError("schema_validation", f"the interrupted change {txn.name} cannot be read; nothing was changed")
        return want

    # ---------- writes ----------
    def mutate(self, command: str, request_id: str, expected_revision: int | None,
               fn: Callable[[Transaction], Any]) -> Any:
        """Run fn inside a transaction and return its result.

        Replaying a completed request ID returns the recorded result without calling fn.
        """
        if not request_id or not re.fullmatch(r"[A-Za-z0-9._@:-]{1,128}", request_id):
            raise ObaiError("invalid_request", "a request ID (letters, digits, . _ @ : -) is required for every write")
        with self._lock():
            self.recover()
            prior = self.read_yaml(f"{REQUESTS_DIR}/{request_id}.json")
            if prior is not None:
                if prior.get("command") != command:
                    raise ObaiError("conflict", f"request ID {request_id} was already used for {prior.get('command')}")
                return prior["result"]
            if command != "store.reconcile":
                ext = self.external_changes()
                if ext:
                    raise ObaiError("conflict", f"{len(ext)} project file(s) changed outside OntologyBuilder; review "
                                                "them (obai reconcile) before writing",
                                    {"external_changes": ext[:200], "action": "reconcile"})
            current = self.revision()
            if expected_revision is not None and int(expected_revision) != current:
                raise ObaiError("stale_revision", f"expected project revision {expected_revision}, found {current}",
                                {"expected": expected_revision, "current": current})
            tx = Transaction(self, command, request_id, current)
            tx.result = fn(tx)
            cfg = tx.read_yaml("project.yaml")  # staged edits to project.yaml win
            cfg["revision"] = current + 1
            tx.write("project.yaml", dump_yaml(cfg))
            record = {"command": command, "request_id": request_id, "revision": current + 1, "result": tx.result,
                      # what this revision left on disk: edits are still detected if .obai/ is deleted
                      "files": {**tx.accepted, **{rel: sha256_bytes(data) for rel, data in sorted(tx.files.items())
                                                  if self._is_auth(rel)}}}
            tx.write(f"{REQUESTS_DIR}/{request_id}.json", pretty_json(record))
            self._commit(tx)
            return tx.result

    def _commit(self, tx: Transaction) -> None:
        name = f"{tx.base_revision + 1:06d}-{canonical_json(tx.request_id).hex()[:16]}"
        txn = self.root / JOURNAL_DIR / name
        (txn / "files").mkdir(parents=True, exist_ok=True)
        rels = sorted(tx.files)
        for i, rel in enumerate(rels):
            p = txn / "files" / str(i)
            with open(p, "wb") as fh:
                fh.write(tx.files[rel])
                fh.flush()
                os.fsync(fh.fileno())
        # what each file must be: `recover` cannot otherwise tell our change from a later outside edit
        (txn / "hashes.json").write_text(json.dumps({rel: sha256_bytes(tx.files[rel]) for rel in rels}), encoding="utf-8")
        (txn / "manifest.json").write_text(json.dumps(rels), encoding="utf-8")
        # Commit point: once COMMITTED exists the transaction will be rolled forward.
        with open(txn / "COMMITTED", "w") as fh:
            fh.write("1")
            fh.flush()
            os.fsync(fh.fileno())
        if os.environ.get("OBAI_TEST_CRASH_AFTER_COMMIT_MARK") == tx.command:
            os._exit(87)  # test hook: simulate a crash between commit mark and replacement
        for i, rel in enumerate(rels):
            dest = self.root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(txn / "files" / str(i), dest)
        try:
            self._remember({rel: tx.files[rel] for rel in rels})
        except OSError:
            return  # The change is saved. Its journal stays, so `recover` finishes the list of our own files, compared
            #         with the hashes above. Without the list, files added outside would be trusted (BACKLOG 103).
        shutil.rmtree(txn, ignore_errors=True)

    # ---------- external edits ----------
    def _is_auth(self, rel: str) -> bool:
        return rel == "project.yaml" or any(rel == d or rel.startswith(d + "/") for d in AUTH_DIRS)

    def _scan(self) -> dict[str, list]:
        out = {}
        for d in AUTH_DIRS:
            for rel, st in self.files(d):
                out[rel] = [st.st_size, st.st_mtime_ns]
        st = self.path("project.yaml").stat()
        out["project.yaml"] = [st.st_size, st.st_mtime_ns]
        return out

    def _load_tree(self) -> dict | None:
        p = self.root / TREE
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        except (OSError, ValueError):
            return None

    def _save_tree(self, tree: dict) -> None:
        p = self.root / TREE
        p.parent.mkdir(exist_ok=True)
        tmp = p.with_name("tree.json.tmp")
        tmp.write_text(json.dumps(tree, sort_keys=True), encoding="utf-8")
        os.replace(tmp, p)

    def baseline(self) -> dict:
        """Trust the current files (after a reconcile or a restore, and in fixtures)."""
        tree, contents = {}, {}
        for rel, v in self._scan().items():
            data = (self.root / rel).read_bytes()
            tree[rel] = v + [sha256_bytes(data)]
            contents[rel] = data
        self._save_tree(tree)
        self._keep(contents, replace_all=True)
        return tree

    def _recorded_hashes(self) -> dict[str, str | None]:
        """The last hash each request record gives for a file (None = its removal was accepted). Records written
        before 0.1.44 have no hashes, so a file not written since then is missing here."""
        records = []
        for rel in self.list(REQUESTS_DIR, ".json"):
            try:
                rec = json.loads(self.read_bytes(rel))
                records.append((int(rec["revision"]), rec.get("files") or {}))
            except (ValueError, KeyError, TypeError):
                continue  # unreadable record: nothing to compare with
        out: dict[str, str | None] = {}
        for _rev, files in sorted(records, key=lambda r: r[0]):
            out.update(files)
        return out

    def _rebuild_tree(self) -> dict:
        """No baseline (first open, a fresh clone, or .obai/ was deleted): trust the current files, except that a
        file the request records describe must still match them (BACKLOG 38)."""
        tree = self.baseline()
        differ = []
        for rel, want in self._recorded_hashes().items():
            have = tree.get(rel)
            if want is None:
                if have is not None:  # its removal was accepted, and it is back
                    del tree[rel]
                    differ.append(rel)
            elif have is None or have[2] != want:
                tree[rel] = [-1, -1, want]  # never equal to a real size and time, so it is compared by hash
                differ.append(rel)
        if differ:
            self._save_tree(tree)
            self._forget(differ)  # the current content is not the last known one
        return tree

    # ---------- last known content (a convenience: the hashes above decide what changed)
    @contextmanager
    def _last_db(self) -> Iterator[sqlite3.Connection]:
        p = self.root / LAST
        p.parent.mkdir(exist_ok=True)
        con = sqlite3.connect(p, timeout=10)
        try:
            with con:
                con.execute("CREATE TABLE IF NOT EXISTS last (rel TEXT PRIMARY KEY, sha TEXT, body BLOB)")
                yield con
        finally:
            con.close()

    def _keep(self, contents: dict[str, bytes], replace_all: bool = False) -> None:
        try:
            with self._last_db() as con:
                if replace_all:
                    con.execute("DELETE FROM last")
                for rel, data in contents.items():
                    if len(data) <= LAST_MAX:
                        con.execute("INSERT OR REPLACE INTO last VALUES (?, ?, ?)",
                                    (rel, sha256_bytes(data), zlib.compress(data, 1)))
                    else:
                        con.execute("DELETE FROM last WHERE rel = ?", (rel,))
        except sqlite3.Error:  # damaged: start again (only the display of differences is lost)
            (self.root / LAST).unlink(missing_ok=True)

    def _forget(self, rels: list[str]) -> None:
        try:
            with self._last_db() as con:
                con.executemany("DELETE FROM last WHERE rel = ?", [(r,) for r in rels])
        except sqlite3.Error:
            (self.root / LAST).unlink(missing_ok=True)

    def last_content(self, rel: str) -> bytes | None:
        """The content OntologyBuilder last wrote or accepted, or None when it was not kept."""
        tree = self._load_tree() or {}
        if rel not in tree or not (self.root / LAST).exists():
            return None
        try:
            with self._last_db() as con:
                row = con.execute("SELECT body FROM last WHERE rel = ? AND sha = ?", (rel, tree[rel][2])).fetchone()
            data = zlib.decompress(row[0]) if row else None
        except (sqlite3.Error, zlib.error):
            return None
        return data if data is not None and sha256_bytes(data) == tree[rel][2] else None

    def _remember(self, written: dict[str, bytes], differ: dict[str, str] | None = None) -> None:
        """`differ`: the hash of what we wrote, for files that have changed since: they stay outside edits."""
        tree = self._load_tree()
        if tree is None:
            return  # rebuilt, and checked against the request records, before the next write
        written = {rel: data for rel, data in written.items() if self._is_auth(rel)}
        for rel, data in written.items():
            st = (self.root / rel).stat()
            tree[rel] = [st.st_size, st.st_mtime_ns, sha256_bytes(data)]
        changed = {rel: sha for rel, sha in (differ or {}).items() if self._is_auth(rel)}
        for rel, sha in changed.items():
            tree[rel] = [-1, -1, sha]  # never equal to a real size and time, so it is compared by hash
        self._save_tree(tree)
        self._keep(written)
        self._forget(list(changed))

    def external_changes(self) -> list[dict]:
        """Files added, removed or modified outside OntologyBuilder since its last write (content compared
        by hash when size or time differ)."""
        tree = self._load_tree()
        if tree is None:
            tree = self._rebuild_tree()
        now = self._scan()
        changes = []
        for rel in sorted(set(tree) | set(now)):
            if rel not in now:
                changes.append({"file": rel, "change": "removed"})
            elif rel not in tree:
                changes.append({"file": rel, "change": "added"})
            elif now[rel] != tree[rel][:2]:
                if sha256_bytes((self.root / rel).read_bytes()) != tree[rel][2]:
                    changes.append({"file": rel, "change": "modified"})
                else:
                    tree[rel] = now[rel] + [tree[rel][2]]  # touched, same content
        if not changes:
            self._save_tree(tree)
            if not (self.root / LAST).exists():  # a project last used before 0.1.44: keep its contents from now on
                self._keep({rel: (self.root / rel).read_bytes() for rel in tree})
        return changes
