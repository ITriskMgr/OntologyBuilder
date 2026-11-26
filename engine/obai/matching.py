"""Candidate matching: lexical (always, deterministic) + semantic (MiniLM int8 arm64, if installed).

Used only for review hints ("possible existing identifier", "possible homonym"); never to merge.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def fold(s: str) -> str:
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s or "")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def trigrams(s: str) -> set:
    s = f"  {fold(s)} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


def lexical(a: str, b: str) -> float:
    ta, tb = trigrams(a), trigrams(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def _model_dir() -> Path | None:
    lock = REPO / "tools" / "models.lock"
    if not lock.exists():
        return None
    rev = next((ln.split("=", 1)[1] for ln in lock.read_text().splitlines() if ln.startswith("revision=")), "")
    d = REPO / ".tools" / "models" / f"minilm-{rev[:7]}"
    return d if (d / "model_qint8_arm64.onnx").exists() and (d / "tokenizer.json").exists() else None


@lru_cache(maxsize=1)
def _encoder():
    d = _model_dir()
    if d is None:
        return None
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(str(d / "tokenizer.json"))
    tok.enable_truncation(128)
    tok.enable_padding()
    sess = ort.InferenceSession(str(d / "model_qint8_arm64.onnx"), providers=["CPUExecutionProvider"])

    def encode(texts):
        enc = tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        out = sess.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        v = (out * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        return v / np.linalg.norm(v, axis=1, keepdims=True)
    return encode


def semantic_available() -> bool:
    return _encoder() is not None


def _label(p: dict) -> str:
    pl = p["revisions"][-1]["payload"] if "revisions" in p else p
    return " / ".join(x for x in [pl.get("name", ""), *(pl.get("labels") or {}).values()] if x)


def similar_terms(svc, prop: dict, proposals: dict, threshold_lex: float = 0.45, threshold_sem: float = 0.75) -> list:
    """Review hints for a new proposal: similar proposals and imported terms."""
    me = _label(prop)
    others = [(pid, _label(p)) for pid, p in proposals.items() if pid != prop["id"]]
    try:
        import rdflib
        for text in svc.locked_import_texts():
            g = rdflib.Graph().parse(data=text, format="turtle")
            for s, o in g.subject_objects(rdflib.RDFS.label):
                others.append((str(s), str(o)))
    except Exception:  # noqa: BLE001
        pass
    hints = []
    enc = _encoder()
    sems = None
    if enc is not None and others:
        v = enc([me] + [t for _, t in others])
        sems = (v[1:] @ v[0]).tolist()
    for i, (ref, text) in enumerate(others):
        lex = lexical(me, text)
        sem = sems[i] if sems is not None else None
        if lex >= threshold_lex or (sem is not None and sem >= threshold_sem):
            hints.append({"ref": ref, "lexical": round(lex, 3), "semantic": round(sem, 3) if sem is not None else None,
                          "method": "lexical+semantic(MiniLM-L12 int8)" if sem is not None else "lexical"})
    return sorted(hints, key=lambda h: -(h["semantic"] or h["lexical"]))[:5]
