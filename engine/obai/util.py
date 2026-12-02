"""Small deterministic helpers shared by the engine."""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


class ObaiError(Exception):
    """Structured error returned by every interface.

    code is one of: policy_denied, schema_validation, stale_revision,
    unsupported_construct, missing_dependency, unavailable_provider,
    not_found, conflict, invalid_request, leak_detected, file_error, internal_error.
    """

    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict:
        out = {"error": self.code, "message": self.message}
        if self.details is not None:
            out["details"] = self.details
        return out


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def inside(folder: Path, name: Any) -> Path:
    """The file that a record names inside `folder`. The record can come from someone else (a release, a publication),
    so a name that is absolute, goes up with "..", or goes through a link is refused (BACKLOG 85). Use this for every
    file whose name comes from such a record, before anything is read."""
    parts = Path(name).parts if isinstance(name, str) and "\x00" not in name else ()
    if not parts or Path(name).is_absolute() or ".." in parts:
        raise ObaiError("policy_denied", f"{str(name)[:200]!r} is not the name of a file inside {Path(folder).name}: "
                                         "it leads outside that folder, or is not a file name")
    at = Path(folder)
    for part in parts:
        at = at / part
        if at.is_symlink():
            raise ObaiError("policy_denied", f"{at.relative_to(folder).as_posix()} is a link, and OntologyBuilder does "
                                             "not follow links")
    return at


def utf8(text: str) -> bytes:
    """Text as it is saved. Half of a character outside the basic plane (half an emoji, for example after a text was
    cut) cannot be: YAML would write it as an escape that its reader refuses, and the project could not be opened."""
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as e:
        raise ObaiError("schema_validation", f"a text contains half of a character (U+{ord(text[e.start]):04X}), often "
                                             "because it was cut; type it again. Nothing was saved") from None


def canonical_json(obj: Any) -> bytes:
    return utf8(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def digest(obj: Any) -> str:
    return sha256_bytes(canonical_json(obj))


# What XML 1.0 cannot contain, so no release (RDF/XML) can. Pasted text can have some of them: Word's soft line break
# is U+000B. A lone surrogate cannot be written as UTF-8 either.
_UNPUBLISHABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def unpublishable(text: Any) -> str | None:
    """The first character of a text that no release can contain, as U+XXXX (BACKLOG 102)."""
    m = _UNPUBLISHABLE.search(text) if isinstance(text, str) else None
    return f"U+{ord(m.group()):04X}" if m else None


class _Dumper(yaml.SafeDumper):
    """A YAML reader turns U+0085 into a newline unless it is escaped, so what was signed or hashed no longer matched
    (BACKLOG 102). Only texts with this character are written differently."""


def _represent_text(dumper, text):
    utf8(text)  # keys too
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style='"' if "\x85" in text else None)


_Dumper.add_representer(str, _represent_text)


def dump_yaml(obj: Any) -> bytes:
    return yaml.dump(obj, Dumper=_Dumper, sort_keys=True, allow_unicode=True, default_flow_style=False).encode("utf-8")


_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def parse_yaml(data: bytes) -> Any:
    return yaml.load(data.decode("utf-8"), Loader=_YAML_LOADER)  # noqa: S506 - a safe loader


def load_yaml(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.load(fh, Loader=_YAML_LOADER)  # noqa: S506 - a safe loader (C version when available)


def pretty_json(obj: Any) -> bytes:
    return utf8(json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n")


_ESCAPE = re.compile(r'\\(?:u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|(["\\/nrt]))')


def _unescape(m: re.Match) -> str:
    code = m.group(1) or m.group(2)
    if code:
        n = int(code, 16)
        return chr(n) if n < 0x110000 and not 0xD800 <= n < 0xE000 else m.group(0)
    return {"n": "\n", "r": "\r", "t": "\t"}.get(m.group(3), m.group(3))


def scan_text(data: bytes) -> str:
    """Everything a reader of the file could see, for the leak scans: the text as stored, and also with HTML/XML
    entities decoded and with JSON/Turtle escapes decoded, so an escaped character does not hide a match."""
    text = data.decode("utf-8", "replace")
    views = dict.fromkeys((text, html.unescape(text), _ESCAPE.sub(_unescape, text)))
    return "\0".join(views)


class Clock:
    """Wall clock. Fixture projects use FixedClock so the demo is reproducible."""

    def now(self) -> str:
        return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


class FixedClock(Clock):
    def __init__(self, value: str = "2026-11-26T12:00:00Z"):
        self.value = value

    def now(self) -> str:
        return self.value


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")


def check_id(value, what: str) -> str:
    """IDs that become file or path segments: letters, digits, '_' and '-', at most 40 characters."""
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ObaiError("schema_validation", f"{what} must match [A-Za-z0-9][A-Za-z0-9_-]{{0,39}}: {value!r}")
    return value


def obai_command() -> str:
    """How to run this engine in a terminal: the packaged app has no `obai` command, only its own engine program."""
    import shlex
    import sys
    return shlex.quote(sys.executable) if getattr(sys, "frozen", False) else "obai"


def file_error(e: OSError) -> ObaiError:
    """An error from the system as an ordinary error, so that the user sees the file and the reason (BACKLOG 70)."""
    reason = e.strerror or type(e).__name__
    names = [str(f) for f in (e.filename, e.filename2) if f is not None]
    if not names:  # not about a file, for example the network
        return ObaiError("file_error", f"the system refused the operation ({reason}); it may not have finished",
                         {"reason": reason})
    advice = (". macOS or a security program may protect this folder: choose another one"
              if isinstance(e, PermissionError) else "")
    # the change itself can already be saved, or be completed later from its journal
    return ObaiError("file_error", f"{' → '.join(names)}: {reason}. The operation may not have finished: check before "
                                   f"you try again{advice}",
                     {"files": names, "reason": reason, "refused": isinstance(e, PermissionError)})


def warning(kind: str, message: str, **details) -> ObaiError:
    """Something the owner can still choose to do, knowing what it causes: the app asks, then sends `anyway`; the
    terminal says to add --anyway. Never for a safety check: those have no way around them."""
    return ObaiError("conflict", message, {"warning": kind, **details})

