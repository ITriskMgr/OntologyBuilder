"""Source registration (in place, read-only) and Markdown normalization with locators.

Increment A supports Markdown only; other SRC-01 formats arrive in increment C.
A passage anchor binds an exact source revision (byte hash) and a reproducible
locator (section, block, character offsets) plus the hash of the passage text.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from .util import ObaiError, sha256_bytes

REGISTRY = "sources/registry.tsv"
REGISTRY_FIELDS = ["source_id", "revision", "title", "type", "origin", "sha256", "language", "rights",
                   "confidential", "authority", "normalizer", "status"]
RIGHTS = {"reusable", "quote-limited", "identifiers-only", "private"}
NORMALIZER = "markdown-blocks@1"
_LANG_HINT = re.compile(r"[àâçéèêëîïôûùüÿœ]|\b(l'|le|la|les|de|du|des|est|comme|une?)\b", re.I)


def read_registry(store) -> list[dict]:
    if not store.exists(REGISTRY):
        return []
    text = store.read_bytes(REGISTRY).decode("utf-8")
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def registry_bytes(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=REGISTRY_FIELDS, delimiter="\t", lineterminator="\n")
    w.writeheader()
    for r in sorted(rows, key=lambda r: (r["source_id"], int(r["revision"]))):
        w.writerow({k: r.get(k, "") for k in REGISTRY_FIELDS})
    return buf.getvalue().encode("utf-8")


def guess_language(text: str) -> str:
    return "fr" if len(_LANG_HINT.findall(text)) >= 2 else "en"


def normalize_markdown(data: bytes) -> list[dict]:
    """Split Markdown into heading and paragraph blocks with exact character offsets."""
    text = data.decode("utf-8")
    blocks: list[dict] = []
    heading_path: list[str] = []
    section = ""
    pos = 0
    para_start = None
    para_lines: list[str] = []

    def flush(end: int) -> None:
        nonlocal para_start, para_lines
        if para_start is not None:
            body = text[para_start:end].rstrip("\n")
            blocks.append({"kind": "paragraph", "section": section, "heading_path": list(heading_path),
                           "char_start": para_start, "char_end": para_start + len(body),
                           "language": guess_language(body), "text": body})
        para_start, para_lines = None, []

    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush(pos)
            level = len(m.group(1))
            title = m.group(2).strip()
            heading_path[:] = heading_path[: level - 1] + [title]
            num = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s", title)
            section = num.group(1) if num else section
            blocks.append({"kind": "heading", "section": section, "heading_path": list(heading_path),
                           "char_start": pos, "char_end": pos + len(line.rstrip("\n")), "language": "",
                           "text": stripped})
        elif not stripped:
            flush(pos)
        else:
            if para_start is None:
                para_start = pos
            para_lines.append(line)
        pos += len(line)
    flush(pos)
    for i, b in enumerate(blocks, start=1):
        b["block"] = i
        b["text_sha256"] = sha256_bytes(b["text"].encode("utf-8"))
    return blocks


def anchor_for(source_id: str, revision: int, source_sha: str, block: dict) -> dict:
    return {"source": source_id, "revision": revision, "source_sha256": source_sha,
            "locator": {"section": block["section"], "block": block["block"],
                        "char_start": block["char_start"], "char_end": block["char_end"]},
            "text_sha256": block["text_sha256"], "language": block["language"]}


def verify_anchor(path: Path, anchor: dict) -> bool:
    """Re-read the registered file and check that the locator still yields the same passage."""
    data = Path(path).read_bytes()
    if sha256_bytes(data) != anchor["source_sha256"]:
        return False
    text = data.decode("utf-8")
    loc = anchor["locator"]
    return sha256_bytes(text[loc["char_start"]:loc["char_end"]].encode("utf-8")) == anchor["text_sha256"]


def validate_rights(rights: str) -> None:
    if rights not in RIGHTS:
        raise ObaiError("schema_validation", f"rights must be one of {sorted(RIGHTS)}")


def is_restricted(row: dict) -> bool:
    """Restricted sources may never have their text in a public projection."""
    return row["rights"] in {"identifiers-only", "private"} or row["confidential"] == "yes"
