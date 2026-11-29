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


def sign_flow(svc, key: "SoftKey", *, enroll_key=True, design=True, group=True):
    """The owner's decisions with a software stand-in key: enrol, accept ORSD and CQs, approve design and group."""
    if enroll_key:
        enroll(svc, key)
    o = svc.orsd_revisions()[-1]
    svc.accept_orsd(o["revision"], o["digest"], rationale="t", request_id=f"so-{o['revision']}",
                    signature=key.sign(svc.orsd_statement(o["revision"], o["digest"])))
    for cid in svc.cq_ids():
        r = svc.cq_revisions(cid)[-1]
        svc.accept_cq(cid, r["revision"], r["digest"], rationale="t", request_id=f"sc-{cid}-{r['revision']}",
                      signature=key.sign(svc.cq_statement(cid, r["revision"], r["digest"])))
    if design:
        d = svc.design_revisions()[-1]
        svc.approve_design(d["design"], d["revision"], d["digest"], rationale="t", request_id="sd",
                           signature=key.sign(svc.design_statement(d["design"], d["revision"], d["digest"])))
    if group:
        approve_group(svc, key, "sg")


def sign_safeguards(svc, key: "SoftKey", request_id: str = "ss"):
    """The owner's one signature over source rights, shapes/ and migration notes."""
    dg = svc.safeguards_status()["digest"]
    st = svc.statement_for("safeguards", digest=dg)
    return svc.accept_safeguards(dg, signature=key.sign(st["statement"].encode()), prev=st["prev"],
                                 request_id=request_id)


def approve_group(svc, key: "SoftKey", request_id: str, group: str = "terms/core"):
    v = svc.group_view(group)
    return svc.approve_group(group, v["members"], v["design"]["digest"], rationale="t", request_id=request_id,
                             signature=key.sign(svc.group_statement(group, v["members"], v["design"]["digest"])))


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
