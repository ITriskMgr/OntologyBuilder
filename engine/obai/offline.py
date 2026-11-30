"""Queries, SHACL rules and RDF formats that can come from someone else run in a separate process that cannot use the
network (BACKLOG 86). A project, an import, a release or a publication can contain:
  * a SPARQL query with SERVICE: pyoxigraph (and rdflib, for SHACL targets and rules) contacts the server it names,
    which can send it data;
  * JSON-LD with an @context address: rdflib fetches it, or reads it when it is a file.

Two layers, and neither replaces the other:
  1. uses_service() and has_context() refuse these, so the report can say why. They only read text.
  2. The guarantee: macOS's sandbox (javarun.run_offline). The helper also checks by itself that the network is
     denied before it reads its task, and does nothing otherwise. The sandbox also denies writing files, and reading
     the user's files (home folder, other disks, temporary folders) except the program's own. When the caller is
     already in a sandbox that denies the network, only the network is guaranteed.
There is no way to run these steps without the helper: if it cannot run, they fail.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .javarun import network_denied, run_offline
from .util import ObaiError

TIMEOUT = 300  # seconds for each task
READY = "OBAI-OFFLINE-READY"
SERVICE_REFUSED = "not run: SERVICE is not allowed, because a query must never use the network"

# Strings, addresses, comments, variables, prefixed names and language tags are skipped; what is left is keywords.
_TOKEN = re.compile(
    r'"""(?:[^"\\]|\\.|"(?!""))*"""' r"|'''(?:[^'\\]|\\.|'(?!''))*'''"
    r'|"(?:[^"\\\n\r]|\\.)*"' r"|'(?:[^'\\\n\r]|\\.)*'"
    r'|<[^<>"{}|^`\\\x00-\x20]*>|#[^\n\r]*|[?$]\w+|[\w.-]*:(?:[\w.:%-]|\\.)*|@[A-Za-z-]+|(?P<service>\bSERVICE\b)',
    re.IGNORECASE | re.DOTALL)
_ESCAPE = re.compile(r"\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})")


def uses_service(query: str) -> bool:
    """True when SERVICE is used as a keyword, also when it is written with \\u escapes, which some engines accept."""
    def plain(m: re.Match) -> str:
        n = int(m.group(1) or m.group(2), 16)
        return chr(n) if n < 0x110000 else m.group(0)
    return any(m.group("service") for text in {query, _ESCAPE.sub(plain, query)} for m in _TOKEN.finditer(text))


def has_context(doc: Any) -> bool:
    """True when parsed JSON-LD has an @context key at any depth. OntologyBuilder's own JSON-LD never has one."""
    todo = [doc]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            if "@context" in x:
                return True
            todo.extend(x.values())
        elif isinstance(x, list):
            todo.extend(x)
    return False


class TaskFailed(Exception):
    """The helper ran with the network denied, but this task did not give a result."""


# ---------------------------------------------------------------- caller

def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "offline-worker"]
    return [sys.executable, "-I", "-B", "-m", "obai.offline"]


def _sandbox() -> list[str]:
    if getattr(sys, "frozen", False):
        own = [Path(sys.executable).resolve().parent, Path(sys._MEIPASS).resolve()]
    else:
        engine = Path(__file__).resolve().parents[1]
        own = [Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(), engine, engine.parent / "VERSION"]
    args = ["-D", f"HOME={Path.home().resolve()}"]
    for i, p in enumerate(own):
        args += ["-D", f"OWN{i}={p}"]  # as parameters: a path is never part of the rules' text
    allowed = " ".join(f'(subpath (param "OWN{i}"))' for i in range(len(own)))
    return [*args, "-p", '(version 1)(allow default)(deny network*)'
            '(deny file-write*)(allow file-write* (literal "/dev/null"))'
            '(deny file-read-data (subpath (param "HOME")) (subpath "/Users") (subpath "/Volumes")'
            ' (subpath "/private/tmp") (subpath "/private/var/folders"))'
            f"(allow file-read-data {allowed})"]


def call(task: str, **args: Any) -> Any:
    """Run one task in the helper. Raises TaskFailed, or ObaiError when the network cannot be denied."""
    with tempfile.TemporaryDirectory(prefix="obai-offline-") as t:
        try:
            r, _how = run_offline(_command(), Path(t), TIMEOUT, sandbox=_sandbox(),
                                  stdin=json.dumps({"task": task, "args": args}))
        except subprocess.TimeoutExpired:
            raise TaskFailed(f"stopped after {TIMEOUT} s") from None
    first, _, rest = r.stdout.partition("\n")
    if first != READY:
        raise ObaiError("missing_dependency", "queries and quality rules were not run: the helper that runs them with "
                                              f"the network denied did not start ({(r.stderr or '').strip()[-300:]})")
    try:
        out = json.loads(rest)
    except ValueError:
        raise TaskFailed(f"the helper stopped before it gave a result (code {r.returncode})") from None
    if "failed" in out:
        raise TaskFailed(out["failed"])
    return out["result"]


def problem() -> str | None:
    """Why the helper cannot be used, or None (for `obai doctor`)."""
    try:
        res = call("oracle", ontology="<http://x/a> <http://x/b> <http://x/c> .", fixture="",
                   query="ASK { ?s ?p ?o }", oracle={"kind": "ask"}, expect={"boolean": True})
    except (ObaiError, TaskFailed, OSError) as e:
        return str(e)
    return None if res["status"] == "passed" else f"unexpected answer: {res['detail']}"


# ---------------------------------------------------------------- tasks (only in the helper)

def _oracle(ontology: str, fixture: str, query: str, oracle: dict, expect: Any) -> dict:
    import pyoxigraph as ox
    kind = oracle.get("kind", "rows")
    try:
        store = ox.Store()
        store.load(ontology.encode("utf-8"), ox.RdfFormat.TURTLE)
        store.load(fixture.encode("utf-8"), ox.RdfFormat.TURTLE)
        res = store.query(query)
        if kind == "ask":
            if not isinstance(res, ox.QueryBoolean):
                raise ValueError("an ASK oracle needs an ASK query")
            got = bool(res)
            same = got is bool(expect["boolean"])
            return {"status": "passed" if same else "failed", "rows": [[got]],
                    "detail": "exact match" if same else f"expected {expect['boolean']}, got {got}"}
        cols = oracle["columns"]
        rows = [[sol[c].value if sol[c] is not None else None for c in cols] for sol in res]
    except Exception as exc:  # noqa: BLE001 - reported as an execution error, never as pass/fail
        return {"status": "error", "rows": None, "detail": str(exc)}
    if kind == "count":
        try:
            got = float(rows[0][0]) if rows and rows[0][0] is not None else None
        except (TypeError, ValueError):
            return {"status": "error", "rows": rows, "detail": "count oracle: the value is not numeric"}
        tol = float(expect.get("tolerance", 0))
        same = got is not None and abs(got - float(expect["count"])) <= tol
        return {"status": "passed" if same else "failed", "rows": rows,
                "detail": "within tolerance" if same else f"expected {expect['count']}±{tol:g}, got {got}"}
    expected_rows = expect["rows"]
    if oracle.get("ordered"):
        same = rows == expected_rows
    else:
        same = sorted(map(tuple, rows)) == sorted(map(tuple, expected_rows))
    return {"status": "passed" if same else "failed", "rows": rows,
            "detail": "exact match" if same else f"expected {expected_rows}, got {rows}"}


def _shacl(data: str, shapes: str) -> list[str]:
    import rdflib
    from pyshacl import validate
    sh = "http://www.w3.org/ns/shacl#"
    conforms, report, text = validate(rdflib.Graph().parse(data=data, format="nt"),
                                      shacl_graph=rdflib.Graph().parse(data=shapes, format="turtle"),
                                      advanced=True, inference="none", allow_warnings=False)
    if not isinstance(report, rdflib.Graph):  # pySHACL could not apply the shapes: never a pass
        raise ValueError(str(text or report)[:300])
    if conforms:
        return []
    out = []
    for r in report.subjects(rdflib.RDF.type, rdflib.URIRef(sh + "ValidationResult")):
        focus = report.value(r, rdflib.URIRef(sh + "focusNode"))
        src = report.value(r, rdflib.URIRef(sh + "sourceShape"))
        msg = report.value(r, rdflib.URIRef(sh + "resultMessage"))
        name = str(src).rsplit("/", 1)[-1] if isinstance(src, rdflib.URIRef) else "shape"
        out.append(f"{focus} {name}: {msg}" if msg else f"{focus} {name}")
    return out


def _same_graph(ttl: str, other: str, format: str) -> str:
    import rdflib
    from rdflib.compare import isomorphic
    g = rdflib.Graph().parse(data=ttl, format="turtle")
    try:
        parsed = rdflib.Graph().parse(data=other, format=format)
    except Exception as e:  # noqa: BLE001 - any parse failure is a problem of that file
        return f"does not parse ({type(e).__name__})"
    return "same" if isomorphic(g, parsed) else "different"


TASKS = {"oracle": _oracle, "shacl": _shacl, "same_graph": _same_graph}


def worker() -> int:
    if not network_denied():
        print("the network is not denied; nothing was run", file=sys.stderr)
        return 3
    os.chdir("/")  # rdflib asks for the current folder, and the sandbox denies reading the temporary one
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT, TIMEOUT + 5))  # also ends a task whose caller is gone
    answer = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # what a library prints is not part of the answer
    answer.write(READY + "\n")
    answer.flush()
    try:
        import rdflib.plugins.sparql as sparql
        sparql.SPARQL_LOAD_GRAPHS = False  # FROM never loads a file or an address
        req = json.loads(sys.stdin.buffer.read())
        out = {"result": TASKS[req["task"]](**req["args"])}
    except Exception as e:  # noqa: BLE001
        out = {"failed": f"{type(e).__name__}: {str(e)[:300]}"}
    answer.write(json.dumps(out))
    answer.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(worker())
