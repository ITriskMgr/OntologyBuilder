"""Where bundled runtime pieces live (increment D): Java, ROBOT and the MiniLM model.

Packaged app: Contents/Resources/runtime/{jre, robot/<version>/robot.jar, models/minilm-<rev>/}, found next to
the frozen engine (Resources/obai-engine/obai-engine). Development checkout: .tools/ (filled by setup.sh) and
the system Java 17. OBAI_RUNTIME_DIR overrides both. Every piece is checked against its lock before use;
nothing is ever downloaded at run time.
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FROZEN = bool(getattr(sys, "frozen", False))
BASE = Path(sys._MEIPASS) if FROZEN else REPO  # where tools/*.lock and VERSION are


def runtime_dir() -> Path:
    env = os.environ.get("OBAI_RUNTIME_DIR")
    if env:
        return Path(env)
    if FROZEN:
        return Path(sys.executable).resolve().parents[1] / "runtime"
    return REPO / ".tools"


def bundled_java() -> Path | None:
    p = runtime_dir() / "jre" / "bin" / "java"
    return p if p.exists() else None


def read_lock(name: str) -> list[str]:
    p = BASE / "tools" / name
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


@lru_cache(maxsize=4)
def sha256_file(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def model_files() -> tuple[str, list[dict]]:
    lines = read_lock("models.lock")
    rev = next((ln.split("=", 1)[1] for ln in lines if ln.startswith("revision=")), "")
    files = []
    for ln in lines:
        if ln.startswith("file="):
            name, url, sha, size = ln.split("=", 1)[1].split("|")
            files.append({"name": name, "sha256": sha, "size": int(size)})
    return rev, files


def model_dir(verify: bool = True) -> tuple[Path | None, str]:
    """The pinned MiniLM folder if present and (optionally) checksum-verified; else (None, reason)."""
    rev, files = model_files()
    if not rev:
        return None, "tools/models.lock missing"
    d = runtime_dir() / "models" / f"minilm-{rev[:7]}"
    for f in files:
        p = d / f["name"]
        if not p.exists():
            return None, f"{f['name']} not found in {d}"
        if verify and (p.stat().st_size != f["size"] or sha256_file(str(p)) != f["sha256"]):
            return None, f"{f['name']} does not match tools/models.lock"
    return d, "ok"


def doctor() -> dict:
    """Runtime diagnostics: what this engine will use, and whether each piece matches its lock."""
    import platform
    import sqlite3
    import subprocess
    from . import __version__
    from .quality import toolchain
    tc = toolchain()
    java_version = ""
    if tc["java"]:
        try:
            r = subprocess.run([tc["java"], "-version"], capture_output=True, text=True, timeout=20)
            java_version = (r.stderr or r.stdout).splitlines()[0] if (r.stderr or r.stdout) else ""
        except (OSError, subprocess.TimeoutExpired) as e:
            java_version = f"error: {type(e).__name__}"
    md, why = model_dir()
    try:
        import rapidocr  # noqa: F401
        import onnxruntime
        ocr = f"rapidocr + onnxruntime {onnxruntime.__version__}"
    except Exception as e:  # noqa: BLE001
        ocr = f"unavailable: {type(e).__name__}"
    from .docs import widoco_jar
    wjar, wver = widoco_jar()
    from . import offline
    queries = offline.problem()
    checks = {"java": bool(tc["java"]) and "error" not in java_version, "robot": tc["ok"], "minilm": md is not None,
              "ocr": not ocr.startswith("unavailable"), "widoco": wjar is not None, "offline_queries": queries is None}
    return {"obai": __version__, "frozen": FROZEN, "runtime_dir": str(runtime_dir()),
            "macos": platform.mac_ver()[0], "machine": platform.machine(), "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version, "java": {"path": tc["java"], "version": java_version,
                                                       "bundled": bundled_java() is not None},
            "robot": {"version": tc["version"], "jar": tc["jar"], "ok": tc["ok"], "problems": tc["problems"]},
            "minilm": {"dir": str(md) if md else None, "status": why}, "ocr": ocr, "checks": checks,
            "widoco": {"jar": str(wjar) if wjar else None, "status": wver if wjar else wver},
            "offline_queries": queries or "run with the network denied",
            "ok": all(checks.values())}
