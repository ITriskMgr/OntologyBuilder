"""Project folder store: the git-friendly source of truth.

Every mutation goes through ProjectStore.transaction(), which
  * holds an exclusive project lock,
  * checks the caller's expected project revision,
  * returns the recorded result when a request ID is replayed,
  * stages all files, marks the journal committed, then replaces files,
  * recovers an interrupted transaction all-old or all-new on open.

Nothing authoritative lives in .obai/ (index and lock only); deleting it is safe.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .util import ObaiError, canonical_json, dump_yaml, load_yaml, pretty_json

SCHEMA_VERSION = 3  # 2: project_id + owner-key signatures; 3: event hash chain, ORSD/CQ revisions
JOURNAL_DIR = "meta/txn"
REQUESTS_DIR = "meta/requests"
# Authoritative files: edits to these outside OntologyBuilder stop the next write until reconciled.
AUTH_DIRS = ("requirements", "design", "sources", "src", "reviews", "runs", "imports", "prompt-registry", "shapes",
             "docs/migrations", "meta/requests", "publication", "publications", "benchmark")
TREE = ".obai/tree.json"  # last known (size, mtime_ns, sha256) per authoritative file; rebuildable baseline


class Transaction:
    def __init__(self, store: "ProjectStore", command: str, request_id: str, revision: int):
        self.store = store
        self.command = command
        self.request_id = request_id
        self.base_revision = revision
        self.files: dict[str, bytes] = {}
        self.result: Any = None

    def write(self, rel: str, data: bytes | str) -> None:
        if isinstance(data, str):
            data = data.encode("utf-8")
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
        self.recover()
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
        cfg["schema_version"] = SCHEMA_VERSION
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
        resolved = (self.root / rel).resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise ObaiError("policy_denied", f"path escapes the project: {rel!r}")
        return str(Path(*parts))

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

    # ---------- locking ----------
    @contextmanager
    def _lock(self) -> Iterator[None]:
        lock_dir = self.root / ".obai"
        lock_dir.mkdir(exist_ok=True)
        with open(lock_dir / "lock", "a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    # ---------- recovery ----------
    def recover(self) -> list[str]:
        """Finish committed journals, discard uncommitted ones."""
        done = []
        jdir = self.root / JOURNAL_DIR
        if not jdir.is_dir():
            return done
        for txn in sorted(jdir.iterdir()):
            manifest = txn / "manifest.json"
            if (txn / "COMMITTED").exists() and manifest.exists():
                files = json.loads(manifest.read_text(encoding="utf-8"))
                for i, rel in enumerate(files):
                    staged = txn / "files" / str(i)
                    if staged.exists():
                        dest = self.root / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(staged, dest)
                # every file of a committed transaction is ours: record it before the journal goes
                self._remember({rel: (self.root / rel).read_bytes() for rel in files if (self.root / rel).exists()})
                done.append(f"rolled forward {txn.name}")
            else:
                done.append(f"discarded {txn.name}")
            shutil.rmtree(txn, ignore_errors=True)
        return done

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
            record = {"command": command, "request_id": request_id, "revision": current + 1, "result": tx.result}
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
        shutil.rmtree(txn, ignore_errors=True)
        self._remember({rel: tx.files[rel] for rel in rels})

    # ---------- external edits ----------
    def _is_auth(self, rel: str) -> bool:
        return rel == "project.yaml" or any(rel == d or rel.startswith(d + "/") for d in AUTH_DIRS)

    def _scan(self) -> dict[str, list]:
        out = {}
        for d in AUTH_DIRS:
            base = self.root / d
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames.sort()
                for f in filenames:
                    p = Path(dirpath) / f
                    st = p.stat()
                    out[str(p.relative_to(self.root))] = [st.st_size, st.st_mtime_ns]
        st = (self.root / "project.yaml").stat()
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
        """Trust the current files (first open, or after .obai/ was deleted)."""
        import hashlib
        tree = {rel: v + [hashlib.sha256((self.root / rel).read_bytes()).hexdigest()]
                for rel, v in self._scan().items()}
        self._save_tree(tree)
        return tree

    def _remember(self, written: dict[str, bytes]) -> None:
        import hashlib
        tree = self._load_tree()
        if tree is None:
            self.baseline()
            return
        for rel, data in written.items():
            if self._is_auth(rel):
                st = (self.root / rel).stat()
                tree[rel] = [st.st_size, st.st_mtime_ns, hashlib.sha256(data).hexdigest()]
        self._save_tree(tree)

    def external_changes(self) -> list[dict]:
        """Files added, removed or modified outside OntologyBuilder since its last write (content compared
        by hash when size or time differ)."""
        import hashlib
        tree = self._load_tree()
        if tree is None:
            self.baseline()
            return []
        now = self._scan()
        changes = []
        for rel in sorted(set(tree) | set(now)):
            if rel not in now:
                changes.append({"file": rel, "change": "removed"})
            elif rel not in tree:
                changes.append({"file": rel, "change": "added"})
            elif now[rel] != tree[rel][:2]:
                if hashlib.sha256((self.root / rel).read_bytes()).hexdigest() != tree[rel][2]:
                    changes.append({"file": rel, "change": "modified"})
                else:
                    tree[rel] = now[rel] + [tree[rel][2]]  # touched, same content
        if not changes:
            self._save_tree(tree)
        return changes
