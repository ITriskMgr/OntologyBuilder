"""Rebuild the recorded-provider file from hand-authored responses.

Usage: .venv/bin/python scripts/make_recording.py
Keys each response by prompt version + SHA-256 of the exact normalized passage text.
"""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from obai.provider import request_key, validate_response  # noqa: E402
from obai.sources import normalize_markdown  # noqa: E402

DEMO = ROOT / "examples" / "dependency-demo"
spec = yaml.safe_load((DEMO / "recordings" / "responses.yaml").read_text(encoding="utf-8"))
entries = []
for p in spec["passages"]:
    blocks = normalize_markdown((DEMO / "sources" / p["source"]).read_bytes())
    match = [b for b in blocks if b["kind"] == "paragraph" and b["text"].startswith(p["starts_with"])]
    if len(match) != 1:
        raise SystemExit(f"{p['source']}: {len(match)} passages start with {p['starts_with']!r}")
    validate_response(p["response"])
    entries.append({"request_key": request_key(spec["prompt_version"], match[0]["text_sha256"]),
                    "source_hint": f"{p['source']}#{match[0]['block']}", "response": p["response"]})
out = {"provider": "recorded",
       "label": "RECORDED FIXTURE — hand-authored synthetic responses, not language-model output",
       "origin": "examples/dependency-demo/recordings/responses.yaml via scripts/make_recording.py",
       "prompt_version": spec["prompt_version"], "entries": entries}
(DEMO / "recordings" / f"{spec['prompt_version']}.json").write_text(
    json.dumps(out, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
print(f"wrote {len(entries)} recorded responses")
