"""Who is calling: owner authority versus agent/caller.

Approval and design acceptance require an OwnerAuthority. Three constructors exist:

* cli_tty_owner     - interactive terminal (/dev/tty) and the typed first 8 characters
                      of the approval digest. Non-interactive callers are refused.
* shell_owner       - the engine was started with --session-from-stdin and the caller
                      presented the owner secret it supplied on stdin. The Electron shell
                      does this after a Touch ID prompt, but the engine cannot observe Touch
                      ID, so the authority is recorded as "touchid-unverified".
* obai.testing.fixture_owner - scripted test-fixture owner, valid only on projects whose
                      project.yaml says fixture: true. Not reachable from any obai
                      subcommand, flag or environment variable.

What is proven: the approve commands refuse non-interactive callers whatever name, flag
or environment variable they pass, and the HTTP owner routes refuse callers without the
secret of the engine they talk to. What is NOT prevented (BACKLOG 3 and 9): a same-user
process can fake a terminal (`script`, a pty), or start its own `obai serve
--session-from-stdin` with a secret it chose and approve through it. These controls stop
impersonation and accidental agent approval; they are not a defence against a hostile
process running as the owner.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .util import ObaiError

_SEAL = object()

AUTHORITY_TTY = "cli-tty-typed-digest"
AUTHORITY_SHELL = "desktop-shell-session-touchid-unverified"
AUTHORITY_FIXTURE = "fixture-scripted"


@dataclass(frozen=True)
class OwnerAuthority:
    reviewer: str
    kind: str
    _seal: object

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise ObaiError("policy_denied", "owner authority cannot be constructed directly")

    def record(self) -> dict:
        return {"name": self.reviewer, "authority": self.kind}


def _make(reviewer: str, kind: str) -> OwnerAuthority:
    return OwnerAuthority(reviewer, kind, _SEAL)


def require_owner(authority) -> OwnerAuthority:
    if not isinstance(authority, OwnerAuthority) or authority._seal is not _SEAL:
        raise ObaiError("policy_denied", "this action requires the project owner (interactive local session)")
    return authority


def cli_tty_owner(owner_name: str, summary: str, digest: str, tty_path: str = "/dev/tty") -> OwnerAuthority:
    """Ask on the controlling terminal for the first 8 characters of the digest."""
    try:
        fd = os.open(tty_path, os.O_RDWR | os.O_NOCTTY)
    except OSError:
        raise ObaiError("policy_denied", "owner approval needs an interactive terminal; none is attached") from None
    try:
        if not os.isatty(fd):
            raise ObaiError("policy_denied", "owner approval needs an interactive terminal")
        prompt = (summary.rstrip() + "\n" +
                  f"Type the first 8 characters of the digest {digest[:8]}… to approve as {owner_name}: ")
        os.write(fd, prompt.encode("utf-8"))
        raw = b""
        while not raw.endswith(b"\n") and len(raw) < 256:
            chunk = os.read(fd, 1)
            if not chunk:
                break
            raw += chunk
        answer = raw.decode("utf-8", "replace").strip()
    finally:
        os.close(fd)
    if answer != digest[:8]:
        raise ObaiError("policy_denied", "typed digest did not match; nothing was approved")
    return _make(owner_name, AUTHORITY_TTY)


def shell_owner(owner_name: str) -> OwnerAuthority:
    """Called only by obai.api after the shell's owner proof matched the pipe-delivered secret."""
    return _make(owner_name, AUTHORITY_SHELL)


def _fixture(owner_name: str) -> OwnerAuthority:
    return _make(owner_name, AUTHORITY_FIXTURE)
