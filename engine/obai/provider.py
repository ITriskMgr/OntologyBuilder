"""LLM provider interface and the deterministic recorded provider used offline and in CI.

The recorded provider replays hand-authored synthetic responses keyed by the
prompt version and the exact passage text hash. It never opens a network
connection and reports itself as recorded, not as a model.
"""
from __future__ import annotations

import json
from pathlib import Path

from .util import ObaiError, sha256_bytes

PROMPT_DIR = Path(__file__).parent / "prompts"
KINDS = {"class", "object_property"}
CONFIDENCE = {"high", "medium", "low"}
RELATIONS = {"supports", "contradicts", "context"}


def load_prompt(version: str) -> tuple[str, str]:
    p = PROMPT_DIR / f"{version}.md"
    if not p.exists():
        raise ObaiError("not_found", f"unknown prompt version {version}")
    text = p.read_text(encoding="utf-8")
    return text, sha256_bytes(text.encode("utf-8"))


def request_key(prompt_version: str, passage_text_sha256: str) -> str:
    return sha256_bytes(f"{prompt_version}\n{passage_text_sha256}".encode("utf-8"))


def validate_response(resp: dict) -> None:
    """Schema check for term-extraction@1 output. Raises schema_validation."""
    def bad(msg):
        raise ObaiError("schema_validation", f"provider output: {msg}")

    if not isinstance(resp, dict) or not isinstance(resp.get("candidates"), list):
        bad("candidates must be a list")
    for c in resp["candidates"]:
        for k in ("name", "kind", "labels", "definitions", "relation", "confidence", "rationale"):
            if k not in c:
                bad(f"candidate missing {k}")
        if c["kind"] not in KINDS:
            bad(f"unsupported kind {c['kind']}")
        if "parent" in c and not (isinstance(c["parent"], str) and c["parent"].startswith(("http://", "https://"))):
            bad("parent must be an absolute IRI")
        if c["confidence"] not in CONFIDENCE or c["relation"] not in RELATIONS:
            bad("bad confidence or relation")
        for field in ("labels", "definitions"):
            if not isinstance(c[field], dict) or "en" not in c[field]:
                bad(f"{field} needs at least en")
    if not isinstance(resp.get("unresolved", []), list):
        bad("unresolved must be a list")


class RecordedProvider:
    id = "recorded"
    capabilities = {"json_mode": True, "local": True, "network": False, "max_context": None}

    def __init__(self, recording_path: Path):
        self.path = Path(recording_path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if data.get("provider") != "recorded":
            raise ObaiError("unavailable_provider", "file is not a recorded-provider recording")
        self.label = data["label"]
        self.origin = data["origin"]
        self.recording_sha256 = sha256_bytes(self.path.read_bytes())
        self.entries = {e["request_key"]: e["response"] for e in data["entries"]}

    def describe(self) -> dict:
        return {"provider": self.id, "label": self.label, "origin": self.origin, "model": "none (recorded)",
                "local": True, "network": False, "recorded": True, "recording_sha256": self.recording_sha256}

    def complete(self, prompt_version: str, prompt_text: str, passage: dict) -> dict:
        """Replay the response for this prompt version and exact passage text."""
        key = request_key(prompt_version, passage["text_sha256"])
        if key not in self.entries:
            raise ObaiError("unavailable_provider", "no recorded response for this passage and prompt version",
                            {"request_key": key})
        resp = self.entries[key]
        validate_response(resp)
        return resp
