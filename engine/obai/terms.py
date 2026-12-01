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
from .util import ObaiError, check_id, unpublishable

NAME = re.compile(r"[^\W\d_][\w-]{0,79}")  # letters of any language first; it is not part of the term's address
KINDS = ("class", "object_property")
LIVE = ("proposed", "approved", "changed-after-approval")
REFS = ("parent", "domain", "range")
LABEL_MAX, DEFINITION_MAX, EVIDENCE_MAX = 200, 4000, 20
EXCERPT, PAGE_MAX = 600, 50


# language[-Script][-REGION][-variant…], as in BCP 47: what rdflib, pyoxigraph and XML can all read
_LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z]{4})?(-([A-Za-z]{2}|[0-9]{3}))?(-([A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3}))*")


def bad_language(tag) -> bool:
    return not isinstance(tag, str) or not _LANGUAGE.fullmatch(tag)


def bad_translation(value) -> bool:
    """`translation` says how each text was translated, and each release contains it."""
    return value is not None and not (isinstance(value, dict) and all(
        not bad_language(k) and isinstance(v, str) and not unpublishable(v) for k, v in value.items()))


def _bad(message: str) -> ObaiError:
    return ObaiError("schema_validation", message)


def _same(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def is_external(ref) -> bool:
    return isinstance(ref, str) and ref.startswith(("http://", "https://"))


def release_problems(payload: dict, evidence: list, languages: list[str], kinds: dict[str, str]) -> list[dict]:
    """What would leave this proposal revision empty, or block every release after its approval (BACKLOG 87). An
    approval creates a permanent address, so these are refused before it. Less strict than `add_term` on purpose: a
    model run can give a term only a `context` passage, or a parent from an imported vocabulary, and it can be
    released. `kinds`: the kind of every proposal, by ID. Each problem has a code and a field, for the app's texts."""
    def problem(code: str, field: str, **more) -> dict:
        return {"code": code, "field": field, **more}
    out = []
    kind = payload.get("kind")
    if kind not in KINDS:
        out.append(problem("kind", "kind"))
    if not isinstance(payload.get("name"), str) or not payload["name"].strip():
        out.append(problem("missing", "name"))
    for field in ("labels", "definitions"):
        given = payload.get(field) if isinstance(payload.get(field), dict) else {}
        out += [problem("missing", f"{field}.{lang}") for lang in languages
                if not isinstance(given.get(lang), str) or not given[lang].strip()]
        out += [problem("character", f"{field}.{lang}", target=unpublishable(text))
                for lang, text in given.items() if unpublishable(text)]
        out += [problem("language", f"{field}.{lang}") for lang in given if bad_language(lang)]
    if bad_translation(payload.get("translation")):
        out.append(problem("translation", "translation"))
    if not evidence:
        out.append(problem("missing", "evidence"))
    for ref in REFS:
        target = payload.get(ref)
        if target in (None, ""):
            continue
        if ref != "parent" and kind == "class":
            out.append(problem("not_for_class", ref))
        elif is_external(target):
            continue  # member_problems checks that a locked import declares it
        elif not isinstance(target, str) or target not in kinds:
            out.append(problem("unknown", ref, target=str(target)[:80]))
        elif kinds[target] != (kind if ref == "parent" else "class"):
            out.append(problem("wrong_kind", ref, target=target))
    return out


LINK_CODES = ("not_for_class", "unknown", "wrong_kind")
WHY = {"kind": "its kind is not class or object_property", "missing": "it has no {field}",
       "not_for_class": "it is a class, so it cannot have a {field}",
       "unknown": "its {field} is not a proposal of this project ({target})",
       "wrong_kind": "its {field}, {target}, is of the wrong kind",
       "withheld": "it still has withheld text ({field}): write your own wording",
       "undeclared": "its {field}, {target}, is not declared in any locked import",
       "character": "its {field} contains a character that cannot be published ({target}): type that text again",
       "language": "the language of its {field} cannot be used in a release (use for example fr or fr-CA): remove it",
       "translation": "its {field} is not a short text for each language: remove it",
       "mismatch": "its saved {field} is not what its recorded hash was made for; save it again as a new revision",
       "unreadable": "its {field}, {target}, cannot be checked, because a locked import is missing or was changed",
       "not_approved": "its {field}, {target}, is not approved and is not in this group"}
# these were already refused at approval, but only after the owner had signed; their error codes are unchanged
ERRORS = {"withheld": "conflict", "mismatch": "conflict", "undeclared": "missing_dependency",
          "unreadable": "missing_dependency", "not_approved": "missing_dependency"}


def explain(p: dict) -> str:
    return WHY[p["code"]].format(field=p["field"], target=p.get("target", ""))


def check_languages(given: dict) -> None:
    """Languages and translation that are given now. Older content is only listed before an approval, so that another
    field can still be repaired. None removes a language, or the whole translation."""
    for field in ("labels", "definitions"):
        for lang in given[field] if isinstance(given.get(field), dict) else ():
            if bad_language(lang) and given[field][lang] is not None:
                raise _bad(f"{field}: {str(lang)[:40]!a} is not a language that a release can use (use for example fr or "
                           "fr-CA)")
    if bad_translation(given.get("translation")):
        raise _bad("translation: give a short text for each language")


def check_wellformed(payload: dict, kinds: dict[str, str], fields=("name", "labels", "definitions", *REFS)) -> None:
    """Refuse what no later edit should have to repair, whoever proposes it. A term can still be incomplete here
    (no French text or evidence yet): it can be completed before it is approved."""
    if "name" in fields and (not isinstance(payload.get("name"), str) or not payload["name"].strip()
                             or len(payload["name"]) > 200 or not payload["name"].isprintable()):
        raise _bad("a proposal needs a name: at most 200 characters, on one line")
    for field in ("labels", "definitions"):
        given = payload.get(field)
        if field in fields and (not isinstance(given, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in given.items())):
            raise _bad(f"{field}: give a text for each language")
    bad = [p for p in release_problems(payload, [True], [], kinds) if p["code"] in LINK_CODES and p["field"] in fields]
    if bad:
        raise _bad("; ".join(explain(p) for p in bad))


class TermsMixin:
    # ------------------------------------------------------------------ before an approval
    def proposal_kinds(self) -> dict[str, str]:
        return {p["id"]: p["revisions"][-1]["payload"].get("kind") for p in self._load_proposals()}

    def member_problems(self, members: list[dict]) -> list[dict]:
        """Every reason why these members cannot be approved together: those of release_problems, text still
        withheld, and links that the approval would leave without a target."""
        props = {p["id"]: p for p in self._load_proposals()}
        usable = {m.get("proposal") for m in members} | {s["proposal"] for s in self.proposal_states()
                                                         if s["approved_revision"] is not None}
        declared = None  # read only if a link needs it: every locked import has to be parsed
        kinds = {pid: p["revisions"][-1]["payload"].get("kind") for pid, p in props.items()}
        langs = list(self.config().get("languages") or ["en", "fr"])
        out = []
        for m in members:
            revs = props[m["proposal"]]["revisions"] if m.get("proposal") in props else []
            n = m.get("revision")
            if type(n) is not int or not 1 <= n <= len(revs):
                continue  # not what is stored: approval refuses it as changed
            rev = revs[n - 1]
            payload = rev["payload"]
            found = release_problems(payload, rev["evidence"], langs, kinds)
            if self._rev_hash(payload, rev["evidence"]) != rev["hash"]:
                found.append({"code": "mismatch", "field": "content"})
            wrong = {p["field"] for p in found}
            for field in ("labels", "definitions"):
                given = payload.get(field)
                found += [{"code": "withheld", "field": f"{field}.{lang}"} for lang, text in
                          (given.items() if isinstance(given, dict) else ()) if str(text).startswith(WITHHELD)]
            for ref in REFS:
                target = payload.get(ref)
                if target in (None, "") or ref in wrong:
                    continue
                if is_external(target):
                    declared = self.declared_external_iris() if declared is None else declared
                    if target not in declared:
                        found.append({"code": "unreadable" if self.unreadable_imports() else "undeclared",
                                      "field": ref, "target": target})
                elif target not in usable:
                    found.append({"code": "not_approved", "field": ref, "target": target})
            out += [{"proposal": m["proposal"], "name": str(payload.get("name") or ""), **p} for p in found]
        return out

    def require_complete(self, members: list[dict]) -> None:
        """Nothing that cannot be approved is signed: an approval creates a permanent address for each new term."""
        problems = self.member_problems(members)
        if problems:
            codes = [ERRORS.get(p["code"], "schema_validation") for p in problems]
            code = "schema_validation" if "schema_validation" in codes else codes[0]
            raise ObaiError(code, "nothing was approved, because some proposals are not ready: "
                            + "; ".join(f"{p['proposal']}: {explain(p)}" for p in problems[:20])
                            + ("; …" if len(problems) > 20 else "") + ". Correct or reject them first",
                            {"problems": problems})

    def add_evidence(self, pid: str, evidence: list[dict], *, by: str = "caller", request_id: str,
                     expected_revision: int | None = None) -> dict:
        """Add passages to a proposal, as a new revision. For an approved term this is a change that the owner must
        approve again. Without it, a term approved without evidence would block every release: not even its
        deprecation helps."""
        check_id(pid, "proposal id")
        if self.store.exists(f"{REQUESTS_DIR}/{request_id}.json"):
            return self.mutate("proposal.evidence", request_id, None, lambda tx: None)
        if expected_revision is None:  # a change made between these checks and the write is then refused
            expected_revision = self.store.revision()
        if self.store.read_yaml(f"src/proposals/{pid}.yaml") is None:
            raise ObaiError("not_found", f"no proposal {pid}")
        status = self._state_of(pid)["status"]
        if status not in LIVE:
            raise ObaiError("conflict", f"{pid} is {status}; evidence can be added only to a live proposal")
        new = self._anchored(self._checked_evidence(evidence, need_support=False))

        def fn(tx):
            prop = self.store.read_yaml(f"src/proposals/{pid}.yaml")
            last = prop["revisions"][-1]
            have = {(e["anchor"]["source"], e["anchor"]["text_sha256"], e["relation"]) for e in last["evidence"]}
            more = [e for e in new if (e["anchor"]["source"], e["anchor"]["text_sha256"], e["relation"]) not in have]
            if not more:
                return {"proposal": pid, "revision": last["revision"], "status": "unchanged"}
            self._add_revision(prop, last["payload"], last["evidence"] + more, {"evidence": by})
            tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
            return {"proposal": pid, "revision": prop["revisions"][-1]["revision"], "status": "proposed"}
        return self.mutate("proposal.evidence", request_id, expected_revision, fn)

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
            if unpublishable(text):
                raise _bad(f"{field}.{lang} contains a character that cannot be published ({unpublishable(text)}), often "
                           "an invisible one from pasted text; type it again")
            if not text or len(text) > limit or text.startswith(WITHHELD) or (one_line and not text.isprintable()):
                raise _bad(f"{field}.{lang} is required: at most {limit} characters" + (", on one line" if one_line else ""))
            out[lang] = text
        return out

    def _checked_refs(self, payload: dict, kind: str, saved: dict | None = None) -> dict[str, str]:
        """Links to live proposals, or to terms that a locked import declares, of the right kind. A link that is
        already in `saved` can also stay on a deprecated term, which is still in the ontology."""
        states = {s["proposal"]: s for s in self.proposal_states()}
        declared = None  # read only if a link needs it: every locked import has to be parsed
        out = {}
        for ref in REFS:
            pid = payload.get(ref)
            if pid in (None, ""):
                continue
            if ref != "parent" and kind != "object_property":
                raise _bad(f"only a property can have a {ref}")
            want = kind if ref == "parent" else "class"
            if is_external(pid):
                if declared is None:
                    declared, external = {}, self.external_terms()
                    for x in external["terms"]:
                        declared.setdefault(x["iri"], set()).add(x["kind"])
                if pid not in declared and external["unreadable"]:
                    raise ObaiError("missing_dependency", f"{ref}: {pid[:200]!r} cannot be checked, because a locked "
                                    f"import is missing or was changed: {', '.join(external['unreadable'])}. Import "
                                    "the same file again")
                if pid not in declared:
                    raise ObaiError("not_found", f"{ref}: no locked import declares {pid[:200]!r}")
                if want not in declared[pid]:
                    raise _bad(f"{ref}: {pid[:200]} must be a {want}")
                out[ref] = pid
                continue
            target = states.get(pid) if isinstance(pid, str) else None
            if target is None:
                raise ObaiError("not_found", f"{ref}: {str(pid)[:80]!r} is not a proposal of this project")
            kept = target["status"] == "deprecated" and (saved or {}).get(ref) == pid
            if target["status"] not in LIVE and not kept:
                raise ObaiError("conflict", f"{ref}: {pid} is {target['status']}")
            if target["kind"] != want:
                raise _bad(f"{ref}: {pid} must be a {want}, and it is a {target['kind']}")
            out[ref] = pid
        return out

    def _checked_evidence(self, evidence, need_support: bool = True) -> list[dict]:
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
        if need_support and not any(ev["relation"] == "supports" for ev in out):
            raise _bad("evidence: at least one passage must support the term")
        return out

    def change_links(self, pid: str, links: dict, *, by: str = "caller", request_id: str,
                     expected_revision: int | None = None) -> dict:
        """Replace the parent, domain and range of a proposal, as a new revision that the owner must approve. A link
        that is left out is removed. The checks are those of `add_term`, and a hierarchy cannot loop."""
        if self.store.exists(f"{REQUESTS_DIR}/{request_id}.json"):  # repeated: its first answer
            return self.mutate("proposal.revise", request_id, None, lambda tx: None)
        if expected_revision is None:  # a change made between the checks below and the write is then refused
            expected_revision = self.store.revision()
        state = self._state_of(pid)
        if state["status"] not in LIVE:
            raise ObaiError("conflict", f"{pid} is {state['status']}; its links can no longer be changed")
        if not isinstance(links, dict) or not set(links) <= set(REFS):
            raise _bad("the links are a parent, a domain and a range")
        latest = {p["id"]: p["revisions"][-1]["payload"] for p in self._load_proposals()}
        clean = self._checked_refs(links, state["kind"], latest[pid])
        parents = {p: payload.get("parent") for p, payload in latest.items()}
        seen, at = {pid}, clean.get("parent")
        while isinstance(at, str) and at in parents:  # an imported parent ends the walk
            if at == pid:
                raise _bad(f"parent: {clean['parent']} is {pid} itself or is below it, so the hierarchy would loop")
            if at in seen:
                break  # an older loop that does not include this term
            seen.add(at)
            at = parents[at]
        return self.revise_proposal(pid, {ref: clean.get(ref) for ref in REFS}, by=by, request_id=request_id,
                                    expected_revision=expected_revision)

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
