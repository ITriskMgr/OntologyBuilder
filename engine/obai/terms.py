"""Add a term by hand, in the desktop app (BACKLOG 78), and list the passages that can support it.

`propose_term` (the terminal and agents) accepts terms that can be approved but never released, and an approval
creates a permanent address. This way checks, before anything is written, what the quality gate needs: every project
language, at least one passage that supports the term, and links of the right kind to live terms of this project. It
only proposes: the owner's signed approval is still needed, as for every other proposal.
"""
from __future__ import annotations

import re
import unicodedata

from . import sources as S
from .provider import RELATIONS
from .runs_merge import WITHHELD
from .store import REQUESTS_DIR
from .util import ObaiError

NAME = re.compile(r"[^\W\d_][\w-]{0,79}")  # letters of any language first; it is not part of the term's address
KINDS = ("class", "object_property")
LIVE = ("proposed", "approved", "changed-after-approval")
REFS = ("parent", "domain", "range")
LABEL_MAX, DEFINITION_MAX, EVIDENCE_MAX = 200, 4000, 20
EXCERPT, PAGE_MAX = 600, 50


def _bad(message: str) -> ObaiError:
    return ObaiError("schema_validation", message)


def _same(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


class TermsMixin:
    # ------------------------------------------------------------------ passages
    def _open_source(self, sid) -> dict:
        row = next((r for r in self.sources() if r["source_id"] == sid), None) if isinstance(sid, str) else None
        if row is None:
            raise ObaiError("not_found", f"no source {str(sid)[:40]!r}")
        if sid not in self.available_sources():
            raise ObaiError("missing_dependency", f"{sid} cannot be used: its content is missing, or has changed since "
                                                  "it was registered")
        return row

    def _usable_blocks(self, row: dict) -> list[dict]:
        """Passages that can be evidence: not headings, not empty (as for a model run)."""
        return [b for b in self._blocks(row["source_id"], int(row["revision"]))
                if b["kind"] != "heading" and b.get("text", "").strip()]

    def source_passages(self, sid: str, *, offset: int = 0, limit: int = 20, q: str = "") -> dict:
        """One page of a source's passages. Text, headings and search only when the source may be quoted inside the
        project, as in a workbook; otherwise only the numbers that say where each passage is."""
        offset, limit = max(0, int(offset)), min(max(1, int(limit)), PAGE_MAX)
        row = self._open_source(sid)
        quotable = S.is_quotable(row)
        blocks = self._usable_blocks(row)
        q = _same(str(q)[:100].strip()) if quotable else ""  # a search would also reveal the text it looks in
        found = [b for b in blocks if q in _same(b["text"])] if q else blocks
        items = []
        for b in found[offset:offset + limit]:
            loc = {**(b.get("locator") or {}), "block": b["block"]}
            item = {"block": b["block"], "language": b.get("language", ""),
                    "locator": {k: v for k, v in sorted(loc.items()) if quotable or isinstance(v, int)}}
            if quotable:
                item.update(text=b["text"][:EXCERPT], cut=len(b["text"]) > EXCERPT,
                            heading=" › ".join(str(h) for h in b.get("heading_path") or [])[:200])
            items.append(item)
        return {"source": sid, "revision": int(row["revision"]), "quotable": quotable, "total": len(found),
                "offset": offset, "limit": limit, "items": items}

    # ------------------------------------------------------------------ add a term
    def _checked_texts(self, payload: dict, field: str, limit: int, one_line: bool) -> dict[str, str]:
        langs = list(self.config().get("languages") or ["en", "fr"])
        given = payload.get(field)
        if not isinstance(given, dict) or set(given) != set(langs):
            raise _bad(f"{field}: give exactly these languages: {', '.join(langs)}")
        out = {}
        for lang in langs:
            text = given[lang].strip() if isinstance(given[lang], str) else ""
            if not text or len(text) > limit or text.startswith(WITHHELD) or (one_line and not text.isprintable()):
                raise _bad(f"{field}.{lang} is required: at most {limit} characters" + (", on one line" if one_line else ""))
            out[lang] = text
        return out

    def _checked_refs(self, payload: dict, kind: str) -> dict[str, str]:
        states = {s["proposal"]: s for s in self.proposal_states()}
        out = {}
        for ref in REFS:
            pid = payload.get(ref)
            if pid in (None, ""):
                continue
            if ref != "parent" and kind != "object_property":
                raise _bad(f"only a property can have a {ref}")
            target = states.get(pid) if isinstance(pid, str) else None
            if target is None:
                raise ObaiError("not_found", f"{ref}: {str(pid)[:80]!r} is not a proposal of this project (terms of an "
                                             "imported vocabulary can be used only in the terminal)")
            if target["status"] not in LIVE:
                raise ObaiError("conflict", f"{ref}: {pid} is {target['status']}")
            want = kind if ref == "parent" else "class"
            if target["kind"] != want:
                raise _bad(f"{ref}: {pid} must be a {want}, and it is a {target['kind']}")
            out[ref] = pid
        return out

    def _checked_evidence(self, evidence) -> list[dict]:
        if not isinstance(evidence, list) or not 1 <= len(evidence) <= EVIDENCE_MAX:
            raise _bad(f"evidence: choose 1 to {EVIDENCE_MAX} passages")
        out, seen, blocks = [], set(), {}
        for ev in evidence:
            if not isinstance(ev, dict) or not set(ev) <= {"source", "block", "relation"} \
                    or not isinstance(ev.get("source"), str) or type(ev.get("block")) is not int:
                raise _bad("evidence: each passage needs a source, a block number and a relation")
            if ev.get("relation") not in RELATIONS:
                raise _bad(f"evidence: the relation is one of {', '.join(sorted(RELATIONS))}")
            sid, block = ev["source"], ev["block"]
            if (sid, block) in seen:
                raise _bad(f"evidence: {sid} block {block} is given twice")
            seen.add((sid, block))
            if sid not in blocks:
                blocks[sid] = {b["block"] for b in self._usable_blocks(self._open_source(sid))}
            if block not in blocks[sid]:
                raise ObaiError("not_found", f"evidence: {sid} has no passage {block}")
            out.append({"source": sid, "block": block, "relation": ev["relation"]})
        if not any(ev["relation"] == "supports" for ev in out):
            raise _bad("evidence: at least one passage must support the term")
        return out

    def add_term(self, payload: dict, *, evidence: list[dict], request_id: str,
                 expected_revision: int | None = None) -> dict:
        """Propose a complete term in terms/core, the group that the app can approve."""
        if self.store.exists(f"{REQUESTS_DIR}/{request_id}.json"):  # repeated: its first answer, not "this name exists"
            return self.mutate("proposal.add", request_id, None, lambda tx: None)
        if expected_revision is None:  # a change made between the checks below and the write is then refused
            expected_revision = self.store.revision()
        if not isinstance(payload, dict) or not set(payload) <= {"kind", "name", "labels", "definitions", *REFS}:
            raise _bad("a term has a kind, a name, labels, definitions, and optionally a parent, a domain and a range")
        kind = payload.get("kind")
        if kind not in KINDS:
            raise _bad("the kind is class or object_property")
        name = unicodedata.normalize("NFC", payload["name"].strip()) if isinstance(payload.get("name"), str) else ""
        if not NAME.fullmatch(name):
            raise _bad("the name starts with a letter and contains only letters, digits, - and _ (at most 80, no spaces)")
        taken = next((s for s in self.proposal_states() if _same(s["name"]) == _same(name)), None)
        if taken is not None:
            raise ObaiError("conflict", f"a proposal with this name exists ({taken['proposal']}, {taken['status']}); "
                                        "revise it, or choose another name")
        clean = {"kind": kind, "name": name, "labels": self._checked_texts(payload, "labels", LABEL_MAX, True),
                 "definitions": self._checked_texts(payload, "definitions", DEFINITION_MAX, False),
                 **self._checked_refs(payload, kind)}
        return self.propose_term(clean, evidence=self._checked_evidence(evidence), group="terms/core", by="app",
                                 request_id=request_id, expected_revision=expected_revision)
