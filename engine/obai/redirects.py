"""Local redirect harness: interprets the subset of Apache mod_rewrite that OntologyBuilder generates
(RewriteCond on %{HTTP_ACCEPT} / %{HTTP:Accept-Language}, RewriteRule with [R=303,L,NE]) so persistent
identifiers and content negotiation can be checked before anything is deployed (w3id or any Apache host).

The interpreter reads the .htaccess file itself, so it tests the rules that would be deployed, not a copy.
`serve(site, layout)` maps the namespace onto a local folder layout: <version>/ and latest/ each hold the
publication tree (ontology/ and docs/).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Rule:
    conds: list[tuple[str, re.Pattern]] = field(default_factory=list)
    pattern: re.Pattern | None = None
    target: str = ""
    flags: set[str] = field(default_factory=set)


def parse(htaccess: str) -> list[Rule]:
    rules, pending = [], []
    for line in htaccess.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts[0] == "RewriteCond":
            var, rx = parts[1], parts[2]
            name = {"%{HTTP_ACCEPT}": "accept", "%{HTTP:Accept-Language}": "language"}.get(var)
            if name is None:
                raise ValueError(f"unsupported condition variable {var}")
            pending.append((name, re.compile(rx, re.I)))
        elif parts[0] == "RewriteRule":
            flags = set(parts[3].strip("[]").split(",")) if len(parts) > 3 else set()
            rules.append(Rule(pending, re.compile(parts[1]), parts[2], flags))
            pending = []
    return rules


def resolve(rules: list[Rule], path: str, accept: str = "", language: str = "") -> tuple[int, str] | None:
    """(status, location) for a request path relative to the namespace folder, or None if no rule applies."""
    headers = {"accept": accept, "language": language}
    for r in rules:
        m = r.pattern.match(path)
        if not m:
            continue
        if all(rx.search(headers[name]) for name, rx in r.conds):
            target = re.sub(r"\$(\d)", lambda g: m.group(int(g.group(1))), r.target)
            status = int(next((f.split("=")[1] for f in r.flags if f.startswith("R=")), "302"))
            return status, target
    return None
