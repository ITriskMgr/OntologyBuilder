"""Canonical Turtle writer.

Terms are tuples: ("iri", value) or ("lit", lexical, lang, datatype).
Output is byte-stable: prefixes sorted, the ontology header first, then
subjects, predicates (rdf:type first) and objects sorted by full value.
Blank nodes are not used in increment A.
"""
from __future__ import annotations

import re

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
XSD = "http://www.w3.org/2001/XMLSchema#"
_LOCAL = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


def iri(v: str) -> tuple:
    return ("iri", v)


def lit(v: str, lang: str | None = None, datatype: str | None = None) -> tuple:
    return ("lit", v, lang or "", datatype or "")


def _escape(s: str) -> str:
    return (s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            .replace("\r", "\\r").replace("\t", "\\t"))


class Writer:
    def __init__(self, prefixes: dict[str, str]):
        self.prefixes = dict(sorted(prefixes.items()))

    def term(self, t: tuple) -> str:
        if t[0] == "iri":
            v = t[1]
            for p, ns in sorted(self.prefixes.items(), key=lambda kv: -len(kv[1])):
                if v.startswith(ns) and _LOCAL.match(v[len(ns):]):
                    return f"{p}:{v[len(ns):]}"
            return f"<{v}>"
        _, value, lang, dt = t
        s = f'"{_escape(value)}"'
        if lang:
            return f"{s}@{lang}"
        if dt:
            return f"{s}^^{self.term(iri(dt))}"
        return s

    def serialize(self, triples: set[tuple], first_subject: str | None = None) -> bytes:
        by_s: dict[str, dict[str, set]] = {}
        for s, p, o in triples:
            by_s.setdefault(s, {}).setdefault(p, set()).add(o)
        lines = [f"@prefix {p}: <{ns}> ." for p, ns in self.prefixes.items()]
        subjects = sorted(by_s, key=lambda s: (s != first_subject, s))
        for s in subjects:
            lines.append("")
            preds = sorted(by_s[s], key=lambda p: (p != RDF_TYPE, p))
            chunks = []
            for p in preds:
                pname = "a" if p == RDF_TYPE else self.term(iri(p))
                objs = sorted(by_s[s][p], key=lambda o: (o[0], *o[1:]))
                chunks.append(f"    {pname} " + " ,\n        ".join(self.term(o) for o in objs))
            lines.append(self.term(iri(s)) + "\n" + " ;\n".join(chunks) + " .")
        return ("\n".join(lines) + "\n").encode("utf-8")
