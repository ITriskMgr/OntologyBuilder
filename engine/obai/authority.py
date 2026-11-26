"""Who may decide: the owner's signature, or the scripted fixture owner on fixture projects.

Owner decisions (design approval, term-group approval) are accepted only with
* an ECDSA signature by the project's enrolled owner key over the canonical statement
  (obai.ownerkey). The owner key lives in the Secure Enclave and every signature needs
  user presence (Touch ID or the login password). The engine verifies the signature
  itself, so it makes no difference which CLI, HTTP engine or process carries it; or
* obai.testing.fixture_owner - scripted test-fixture owner, valid only on projects whose
  project.yaml says fixture: true. Not reachable from any obai subcommand, flag or
  environment variable, and refused by build on non-fixture projects.

No name, flag, environment variable or engine start-up option grants owner authority.

Remaining limits:
* BACKLOG 11 - enrollment is trust-on-first-use: the engine cannot prove an enrolled public
  key is a Secure Enclave key with a presence requirement, so on a project with no enrolled
  key any process can enrol a key it controls and then approve.
* BACKLOG 17 - direct file edits by a same-user process: the event hash chain (0.1.8) catches
  replayed, reordered, inserted and edited events, and accepted content is re-hashed on read.
  Deleting the newest events is caught only by the next release (it must descend from the
  chain head the previous release recorded); before the first release it is not caught.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .util import ObaiError

_SEAL = object()

AUTHORITY_SIGNED = "owner-key-signed"
AUTHORITY_FIXTURE = "fixture-scripted"


@dataclass(frozen=True)
class OwnerAuthority:
    """Only the scripted fixture owner uses this object; real owners sign."""
    reviewer: str
    kind: str
    _seal: object

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise ObaiError("policy_denied", "owner authority cannot be constructed directly")

    def record(self) -> dict:
        return {"name": self.reviewer, "authority": self.kind}


def require_owner(authority) -> OwnerAuthority:
    if not isinstance(authority, OwnerAuthority) or authority._seal is not _SEAL:
        raise ObaiError("policy_denied", "this action requires the project owner's signature")
    return authority


def _fixture(owner_name: str) -> OwnerAuthority:
    return OwnerAuthority(owner_name, AUTHORITY_FIXTURE, _SEAL)


def confirm_on_terminal(summary: str, digest: str, owner_name: str, tty_path: str = "/dev/tty") -> None:
    """CLI courtesy gate before the Touch ID prompt: show what is approved and ask for the
    first 8 characters of the digest on the controlling terminal. It keeps non-interactive
    callers from raising surprise Touch ID dialogs; the signature is the actual authority."""
    try:
        fd = os.open(tty_path, os.O_RDWR | os.O_NOCTTY)
    except OSError:
        raise ObaiError("policy_denied", "owner approval needs an interactive terminal; none is attached") from None
    try:
        if not os.isatty(fd):
            raise ObaiError("policy_denied", "owner approval needs an interactive terminal")
        prompt = (summary.rstrip() + "\n" +
                  f"Type the first 8 characters of the digest {digest[:8]}… to continue as {owner_name} "
                  "(Touch ID or your password follows): ")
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
