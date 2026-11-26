"""Software P-256 owner key for tests (stands in for the Secure Enclave key, which needs Touch ID).

Also runnable as a drop-in for the obai-owner-key helper protocol (create/public/sign), so the
CLI path can be tested end to end. A software key gains nothing by itself: the engine accepts only
signatures that verify against the key enrolled in the project.
"""
import base64
import json
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


class SoftKey:
    def __init__(self, private=None):
        self.private = private or ec.generate_private_key(ec.SECP256R1())

    @property
    def public_key(self) -> str:
        raw = self.private.public_key().public_bytes(serialization.Encoding.X962,
                                                     serialization.PublicFormat.UncompressedPoint)
        return base64.b64encode(raw).decode()

    def sign(self, message: bytes) -> str:
        return base64.b64encode(self.private.sign(message, ec.ECDSA(hashes.SHA256()))).decode()

    def pem(self) -> bytes:
        return self.private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption())


def enroll(svc, key: SoftKey, request_id="enroll"):
    return svc.enroll_owner_key(key.public_key, key.sign(svc.enroll_statement(key.public_key)),
                                origin="software test key", request_id=request_id)


def _main(argv):
    cmd, key_path = argv[1], Path(argv[argv.index("--key") + 1])
    if cmd == "create":
        k = SoftKey()
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_bytes(k.pem())
    else:
        k = SoftKey(serialization.load_pem_private_key(key_path.read_bytes(), None))
    if cmd in ("create", "public"):
        print(json.dumps({"public_key": k.public_key, "origin": "software test key"}))
    elif cmd == "sign":
        print(json.dumps({"signature": k.sign(sys.stdin.buffer.read())}))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
