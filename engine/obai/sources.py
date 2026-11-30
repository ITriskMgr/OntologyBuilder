"""Source registry, rights permissions and passage anchors.

Sources are registered in place (files, folder roots) or as URL leads/snapshots; originals are
never modified. A passage anchor binds an exact source revision (byte hash), a reproducible
format-specific locator (obai.normalize) and the hash of the passage text.

Rights (spec part 6) are stored separately per source and follow derived content:
    perm_retain        may OntologyBuilder keep passage text / snapshots in private storage?
    perm_quote         may passages be quoted internally (review screens, proposals)?
    perm_transmit      to which processors may passage text be sent: none | local | any | a,b (provider ids)
    perm_redistribute  may passage text appear in public projections (releases)?
    confidential       yes → never sent to a cloud processor, whatever perm_transmit says
Unknown rights default to a reference only (retain no, quote no, transmit none) pending owner review.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from . import normalize as N
from .util import ObaiError

REGISTRY = "sources/registry.tsv"
REGISTRY_FIELDS = ["source_id", "revision", "title", "type", "format", "origin", "sha256", "language", "rights",
                   "confidential", "authority", "normalizer", "status", "duplicate_of", "perm_retain", "perm_quote",
                   "perm_transmit", "perm_redistribute", "retrieved", "note"]
AUTHORITIES = ("primary", "secondary", "tertiary", "internal")  # what a correction accepts; older records can differ
RIGHTS = {"reusable", "quote-limited", "identifiers-only", "private", "unknown"}
PRESETS = {
    "reusable": {"perm_retain": "yes", "perm_quote": "yes", "perm_transmit": "any", "perm_redistribute": "yes"},
    "quote-limited": {"perm_retain": "yes", "perm_quote": "yes", "perm_transmit": "any", "perm_redistribute": "no"},
    "identifiers-only": {"perm_retain": "yes", "perm_quote": "no", "perm_transmit": "local", "perm_redistribute": "no"},
    "private": {"perm_retain": "yes", "perm_quote": "no", "perm_transmit": "local", "perm_redistribute": "no"},
    "unknown": {"perm_retain": "no", "perm_quote": "no", "perm_transmit": "none", "perm_redistribute": "no"},
}
NORMALIZER = N.VERSION
guess_language = N.guess_language


def read_registry(store) -> list[dict]:
    if not store.exists(REGISTRY):
        return []
    text = store.read_bytes(REGISTRY).decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
    for r in rows:  # projects registered before 0.1.17: derive permissions from the rights preset
        for k, v in PRESETS.get(r.get("rights") or "unknown", PRESETS["unknown"]).items():
            if not r.get(k):
                r[k] = v
        r.setdefault("format", "md")
        r["format"] = r["format"] or "md"
    return rows


def registry_bytes(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=REGISTRY_FIELDS, delimiter="\t", lineterminator="\n")
    w.writeheader()
    for r in sorted(rows, key=lambda r: (r["source_id"], int(r["revision"]))):
        w.writerow({k: r.get(k, "") for k in REGISTRY_FIELDS})
    return buf.getvalue().encode("utf-8")


def normalize_markdown(data: bytes) -> list[dict]:
    return N.markdown(data)["blocks"]


def permissions(rights: str, confidential: bool, overrides: dict | None = None) -> dict:
    validate_rights(rights)
    perms = dict(PRESETS[rights])
    for k, v in (overrides or {}).items():
        if k not in perms:
            raise ObaiError("schema_validation", f"unknown permission {k}")
        perms[k] = v
    if confidential and perms["perm_transmit"] not in ("none", "local"):
        perms["perm_transmit"] = "local"  # confidential material never leaves for a cloud processor
    return perms


def may_transmit(row: dict, provider_id: str, provider_local: bool) -> bool:
    t = row.get("perm_transmit") or "none"
    if t == "none":
        return False
    if row.get("confidential") == "yes" and not provider_local:
        return False
    if provider_local:
        return True
    if t == "any":
        return True
    return provider_id in {x.strip() for x in t.split(",")}


def anchor_for(source_id: str, revision: int, source_sha: str, block: dict) -> dict:
    loc = dict(block.get("locator") or {})
    loc.setdefault("block", block["block"])
    out = {"source": source_id, "revision": revision, "source_sha256": source_sha, "locator": loc,
           "text_sha256": block["text_sha256"], "language": block.get("language", "")}
    if block.get("ocr"):
        out["ocr"] = block["ocr"]
    return out


def verify_anchor(path: Path, anchor: dict, fmt: str = "md") -> bool:
    """The registered bytes still hash the same and the locator still yields the same passage."""
    from .util import sha256_bytes
    data = Path(path).read_bytes()
    if sha256_bytes(data) != anchor["source_sha256"]:
        return False
    loc = anchor["locator"]
    if fmt == "md" and "char_start" in loc:
        text = data.decode("utf-8")
        return sha256_bytes(text[loc["char_start"]:loc["char_end"]].encode("utf-8")) == anchor["text_sha256"]
    blocks = N.normalize(data, fmt, ocr=bool(loc.get("ocr")))["blocks"]
    b = next((x for x in blocks if x["block"] == loc.get("block")), None)
    return b is not None and b["text_sha256"] == anchor["text_sha256"]


def validate_rights(rights: str) -> None:
    if rights not in RIGHTS:
        raise ObaiError("schema_validation", f"rights must be one of {sorted(RIGHTS)}")


def is_confidential(row: dict) -> bool:
    return str(row.get("confidential", "")).strip().lower() in ("yes", "true", "1")


def is_quotable(row: dict) -> bool:
    """May its text be shown inside the project (review screens, internal workbooks)?"""
    return row.get("perm_quote") == "yes" and not is_confidential(row)


def is_restricted(row: dict) -> bool:
    """Restricted sources may never have their text in a public projection."""
    return row.get("perm_redistribute", "no") != "yes" or row.get("confidential") == "yes"
