"""Create a project, or open an existing one, for the desktop app (BACKLOG 73).

The shell's main process calls these with a folder the owner chose in a native dialog (or opened before); the
renderer never sends a path. Both return only after the project opened correctly, so the caller can keep the
project that is already open when anything fails. A project made here is never a fixture: the scripted fixture owner
can decide only in fixture projects.
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from pathlib import Path

from .util import ObaiError, load_yaml

# An IRI goes unescaped into Turtle and SPARQL, so spaces, quotes, angle brackets and the like are refused.
BASE_IRI = re.compile(r"https?://[^\s<>\"{}|\\^`/?#]+(?:/[^\s<>\"{}|\\^`?#]*)?[/#]")
IGNORED = {".DS_Store"}  # Finder writes this in folders it shows


@contextmanager
def _file_errors(what: str, root: Path):
    try:
        yield
    except PermissionError as e:
        raise ObaiError("policy_denied", f"could not {what}: macOS or another program refused access to "
                                         f"{e.filename or root} ({e.strerror}). Choose another folder, for example "
                                         "one directly in your home folder.") from None
    except OSError as e:
        raise ObaiError("invalid_request", f"could not {what}: {e.strerror or type(e).__name__} "
                                           f"({e.filename or root})") from None


def _line(value, what: str, limit: int, default: str | None = None) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text and default is not None:
        return default
    if not text or len(text) > limit or not text.isprintable():
        raise ObaiError("schema_validation", f"{what} is required: one line, at most {limit} characters")
    return text


def _folder(path) -> Path:
    if not isinstance(path, str) or not Path(path).is_absolute() or "\x00" in path:
        raise ObaiError("invalid_request", "a full folder path is required")
    return Path(path).resolve()


def open_project(path: str) -> Path:
    """Check that this folder is a project this version can use, then open it."""
    root = _folder(path)
    with _file_errors("open the project", root):
        if not (root / "project.yaml").is_file():
            raise ObaiError("not_found", f"{root} is not an OntologyBuilder project: it has no project.yaml file")
        try:  # read it before anything else: opening a project can finish an interrupted change
            cfg = load_yaml(root / "project.yaml")
        except OSError:
            raise
        except Exception:  # noqa: BLE001 - YAML or text that cannot be read
            cfg = None
        if not isinstance(cfg, dict) or not isinstance(cfg.get("project_id"), str) \
                or not isinstance(cfg.get("schema_version"), int) or not isinstance(cfg.get("name"), str):
            raise ObaiError("schema_validation", f"the project.yaml file in {root} is not an OntologyBuilder project "
                                                 "that this version can open")
        from .service import ApplicationService
        try:
            ApplicationService(root).status()
        except (ObaiError, OSError):
            raise
        except Exception as e:  # noqa: BLE001 - a damaged project must not replace the one that is open
            raise ObaiError("schema_validation", f"the project at {root} is damaged and cannot be opened "
                                                 f"({type(e).__name__})") from None
    return root


def create_project(path: str, *, name, base_iri, owner=None, data_origin=None) -> Path:
    """Create a project in a new or empty folder that is not inside another project."""
    name = _line(name, "the project name", 120)
    owner = _line(owner, "the owner name", 120, "Project owner")
    data_origin = _line(data_origin, "the origin of the data", 300, "not declared")
    base_iri = _line(base_iri, "the base address", 300)
    if any(x in text for text in (name, owner, data_origin) for x in ("/Users/", str(Path.home()))):
        raise ObaiError("schema_validation", "the project name, the owner name and the origin of the data are in every "
                                             "release, so they cannot contain a local path")
    if not BASE_IRI.fullmatch(base_iri):
        raise ObaiError("schema_validation", "the base address must start with http:// or https://, end with / or #, "
                                             "and contain no spaces, quotes or angle brackets")
    root = _folder(path)
    with _file_errors("create the project", root):
        if root.exists() and (not root.is_dir() or any(p.name not in IGNORED for p in root.iterdir())):
            raise ObaiError("conflict", f"{root} already exists and is not empty; choose a new or empty folder")
        outer = next((p for p in root.parents if (p / "project.yaml").exists()), None)
        if outer is not None:
            raise ObaiError("policy_denied", f"{root} is inside another project ({outer}); choose a folder outside it")
        from .service import ApplicationService
        ApplicationService.init_project(root, name, base_iri, owner=owner, fixture=False, data_origin=data_origin)
    return open_project(str(root))
