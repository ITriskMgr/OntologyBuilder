"""OntologyBuilder AI engine.

Business rules live here. The CLI (obai.cli), the local HTTP API (obai.api)
and the Electron shell all call the same ApplicationService (obai.service).
"""
from pathlib import Path

_VERSION_FILE = Path(__file__).resolve().parents[2] / "VERSION"
__version__ = _VERSION_FILE.read_text(encoding="utf-8").strip() if _VERSION_FILE.exists() else "0.0.0"
