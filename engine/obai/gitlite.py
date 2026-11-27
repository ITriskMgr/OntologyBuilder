"""The few Git operations publication needs, without a git executable (a fresh Mac has only the developer-tools
stub, which opens an install dialog). Writes loose objects in Git's own format, so `git` reads the result and the
hashes equal what `git commit` would produce for the same files, author and date.

  commit_tree(repo, files, message, author, email, date) -> commit id   (repo: a .git directory, created if needed)
  push(src_repo, dst_bare, commit, ref)                              -> copies reachable objects, sets the ref
  read_ref(bare, ref)                                                -> commit id or None
"""
from __future__ import annotations

import hashlib
import os
import zlib
from datetime import datetime, timezone
from pathlib import Path


def _write_object(repo: Path, kind: str, body: bytes) -> str:
    data = f"{kind} {len(body)}".encode() + b"\0" + body
    oid = hashlib.sha1(data).hexdigest()  # noqa: S324 - Git's object id, not a security hash
    p = repo / "objects" / oid[:2] / oid[2:]
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(zlib.compress(data))
        os.replace(tmp, p)
    return oid


def _read_object(repo: Path, oid: str) -> tuple[str, bytes]:
    data = zlib.decompress((repo / "objects" / oid[:2] / oid[2:]).read_bytes())
    head, _, body = data.partition(b"\0")
    return head.split(b" ")[0].decode(), body


def init(repo: Path, bare: bool = False) -> Path:
    git = repo if bare else repo / ".git"
    for d in ("objects", "refs/heads", "refs/tags"):
        (git / d).mkdir(parents=True, exist_ok=True)
    if not (git / "HEAD").exists():
        (git / "HEAD").write_text("ref: refs/heads/main\n")
        (git / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = "
                                    f"{'true' if bare else 'false'}\n")
    return git


def _tree(repo: Path, entries: dict) -> str:
    rows = []
    for name, val in entries.items():
        if isinstance(val, dict):
            rows.append((name + "/", b"40000 " + name.encode() + b"\0" + bytes.fromhex(_tree(repo, val))))
        else:
            rows.append((name, b"100644 " + name.encode() + b"\0" + bytes.fromhex(_write_object(repo, "blob", val))))
    rows.sort(key=lambda r: r[0])  # Git orders directories as if their name ended with "/"
    return _write_object(repo, "tree", b"".join(r[1] for r in rows))


def commit_tree(git: Path, files: dict[str, bytes], message: str, author: str, email: str, date: str,
                parent: str | None = None, ref: str = "refs/heads/main") -> str:
    """Commit exactly `files` (posix paths → bytes) in the repository whose git directory is `git` (created if
    needed), with an optional parent, and point `ref` at it."""
    git = Path(git)
    if not (git / "HEAD").exists():
        init(git, bare=True)
    if parent and not (git / "objects" / parent[:2] / parent[2:]).exists():
        raise FileNotFoundError(f"parent commit {parent} is not in {git}")
    nested: dict = {}
    for path, data in files.items():
        cur = nested
        *dirs, leaf = path.split("/")
        for d in dirs:
            cur = cur.setdefault(d, {})
        cur[leaf] = data
    tree = _tree(git, nested)
    ts = int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp())
    who = f"{author} <{email}> {ts} +0000"
    parent_line = f"parent {parent}\n" if parent else ""
    body = f"tree {tree}\n{parent_line}author {who}\ncommitter {who}\n\n{message}\n".encode()
    oid = _write_object(git, "commit", body)
    (git / ref).parent.mkdir(parents=True, exist_ok=True)
    (git / ref).write_text(oid + "\n")
    return oid


def has(git: Path, oid: str) -> bool:
    return (Path(git) / "objects" / oid[:2] / oid[2:]).exists()


def ancestors(git: Path, oid: str) -> list[str]:
    """oid and its first-parent ancestors, newest first."""
    out = []
    while oid and has(git, oid):
        out.append(oid)
        _, body = _read_object(git, oid)
        nxt = None
        for line in body.split(b"\n"):
            if line.startswith(b"parent "):
                nxt = line.split(b" ")[1].decode()
                break
            if not line:
                break
        oid = nxt
    return out


def _reachable(repo: Path, oid: str, seen: set[str]) -> None:
    if oid in seen:
        return
    seen.add(oid)
    kind, body = _read_object(repo, oid)
    if kind == "commit":
        for line in body.split(b"\n"):
            if line.startswith((b"tree ", b"parent ")):
                _reachable(repo, line.split(b" ")[1].decode(), seen)
            if not line:
                break
    elif kind == "tree":
        i = 0
        while i < len(body):
            j = body.index(b"\0", i)
            _reachable(repo, body[j + 1:j + 21].hex(), seen)
            i = j + 21


def push(src_git: Path, dst_bare: Path, commit: str, ref: str) -> None:
    """Copy every object reachable from `commit` into a bare repository, then point `ref` at it."""
    if not (dst_bare / "HEAD").exists() or not (dst_bare / "objects").is_dir():
        raise FileNotFoundError(f"{dst_bare} is not a bare git repository")
    current = read_ref(dst_bare, ref)
    if current and current != commit:
        if ref.startswith("refs/tags/"):
            raise ValueError(f"{ref} already points at {current[:12]}; tags are never moved")
        if current not in ancestors(src_git, commit):
            raise ValueError(f"{ref} is at {current[:12]}, which is not an ancestor of {commit[:12]}; "
                             "refusing to overwrite history")
    seen: set[str] = set()
    _reachable(src_git, commit, seen)
    for oid in sorted(seen):
        src = src_git / "objects" / oid[:2] / oid[2:]
        dst = dst_bare / "objects" / oid[:2] / oid[2:]
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_suffix(".tmp")
            tmp.write_bytes(src.read_bytes())
            os.replace(tmp, dst)
    p = dst_bare / ref
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".lock")
    tmp.write_text(commit + "\n")
    os.replace(tmp, p)


def read_ref(bare: Path, ref: str) -> str | None:
    p = bare / ref
    if p.exists():
        return p.read_text().strip()
    packed = bare / "packed-refs"
    if packed.exists():
        for line in packed.read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split(" ")[0]
    return None
