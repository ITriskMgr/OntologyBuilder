"""Owner key: approvals are ECDSA P-256 signatures over canonical statements.

The owner's private key lives in the Secure Enclave (tools/owner-key, compiled by
scripts/setup.sh to .venv/bin/obai-owner-key). Signing requires user presence
(Touch ID or the login password). The engine only ever holds public keys: it
rebuilds the statement from the request and verifies the signature, so it does
not matter which process or engine instance carries the request.

What the engine cannot check: that an enrolled public key really is a Secure
Enclave key with a presence requirement. Enrollment is therefore trust-on-first-use,
pinned in the project's event log and shown as a fingerprint in status and releases;
the CLI and the app compare it with this Mac's local owner key.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from .util import ObaiError, canonical_json, sha256_bytes

REPO = Path(__file__).resolve().parents[2]
STATEMENT_VERSION = 1


# OBAI_OWNER_KEY_HELPER / OBAI_OWNER_KEY_FILE only choose WHICH signer and key file are used
# (tests point them at a software signer). They grant nothing: the engine accepts a signature
# only if it verifies against the project's enrolled public key.
def helper_path() -> Path:
    return Path(os.environ.get("OBAI_OWNER_KEY_HELPER") or REPO / ".venv" / "bin" / "obai-owner-key")


def local_key_path() -> Path:
    env = os.environ.get("OBAI_OWNER_KEY_FILE")
    return Path(env) if env else Path.home() / "Library" / "Application Support" / "OntologyBuilder" / "owner-key.json"


def statement(action: str, project_id: str, **fields) -> bytes:
    """The exact bytes the owner signs. Field order is canonical (sorted keys)."""
    return canonical_json({"v": STATEMENT_VERSION, "app": "OntologyBuilder AI", "action": action,
                           "project": project_id, **fields})


def fingerprint(public_key_b64: str) -> str:
    h = sha256_bytes(base64.b64decode(public_key_b64))[:24]
    return ":".join(h[i:i + 4] for i in range(0, 24, 4))


def load_public_key(public_key_b64: str) -> ec.EllipticCurvePublicKey:
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), base64.b64decode(public_key_b64))
    except Exception:  # noqa: BLE001
        raise ObaiError("schema_validation", "public key is not an uncompressed P-256 point") from None


def verify(public_key_b64: str, message: bytes, signature_b64: str) -> bool:
    try:
        load_public_key(public_key_b64).verify(base64.b64decode(signature_b64), message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


# ----------------------------------------------------------------------------- local helper
def helper_available() -> bool:
    h = helper_path()
    return h.exists() and os.access(h, os.X_OK)


def _helper(args: list[str], stdin: bytes | None = None) -> dict:
    if not helper_available():
        raise ObaiError("unavailable_provider", "the owner-key helper is not built; run scripts/setup.sh (needs swiftc)")
    r = subprocess.run([str(helper_path()), *args], input=stdin, capture_output=True, timeout=300)
    if r.returncode != 0:
        try:
            err = json.loads(r.stderr.decode("utf-8"))
        except ValueError:
            err = {"error": "helper_failed", "message": r.stderr.decode("utf-8", "replace")}
        code = "policy_denied" if err.get("error") == "presence_denied" else (
            "not_found" if err.get("error") == "not_found" else "unavailable_provider")
        raise ObaiError(code, err.get("message", "owner-key helper failed"))
    return json.loads(r.stdout.decode("utf-8"))


def create_local_key(path: Path | None = None) -> dict:
    return _helper(["create", "--key", str(path or local_key_path())])


def local_public_key(path: Path | None = None) -> dict | None:
    p = path or local_key_path()
    if not p.exists():
        return None
    return _helper(["public", "--key", str(p)])


def sign_with_local_key(message: bytes, reason: str, path: Path | None = None) -> str:
    """Ask the Secure Enclave to sign; macOS shows `reason` and asks for Touch ID or the password."""
    return _helper(["sign", "--key", str(path or local_key_path()), "--reason", reason], stdin=message)["signature"]


def self_test() -> dict:
    """End-to-end check of real Secure Enclave signing on this Mac with a throw-away key:
    create (no prompt) → sign a random nonce (Touch ID or password) → verify in the engine."""
    import secrets
    import shutil
    import tempfile
    d = Path(tempfile.mkdtemp(prefix="obai-selftest-"))
    try:
        key = d / "scratch-key.json"
        pub = create_local_key(key)
        nonce = canonical_json({"self_test": secrets.token_hex(16)})
        sig = sign_with_local_key(nonce, "OntologyBuilder self-test: confirm once to check Secure Enclave signing", key)
        ok = verify(pub["public_key"], nonce, sig)
        tampered = verify(pub["public_key"], nonce + b" ", sig)
        return {"ok": ok and not tampered, "origin": pub.get("origin"), "signature_verified": ok,
                "tampered_message_rejected": not tampered, "helper": str(helper_path()),
                "note": "scratch key deleted; your owner key was not used or changed"}
    finally:
        shutil.rmtree(d, ignore_errors=True)
