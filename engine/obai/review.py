"""Review workflow (increment D): reviewer notes, split/merge, owner rejections and deprecations.

Two kinds of record:
- Reviewer actions (comment, grade, request changes, recommend, split, merge) are named but unsigned. Anyone
  may type a reviewer name; the record carries no authority and is shown as "unverified name".
- Owner decisions (reject, deprecate, apply a workbook import) are signed events in reviews/events/, like
  approvals. Current status is always derived by replaying valid events.

src/approvals.tsv is a projection of the event log, regenerated after every owner decision.
"""
from __future__ import annotations

import csv
import io
import json
import re

from .util import ObaiError, check_id, digest, unpublishable

NOTES_DIR = "reviews/notes"
APPROVALS_TSV = "src/approvals.tsv"
NOTE_TYPES = ("comment", "grade", "request_changes", "recommend")
GRADES = ("exact", "defensible", "wrong", "missing", "ambiguous", "out-of-scope")
RECOMMEND = ("approve", "reject")


def payload_hash(payload: dict) -> str:
    return digest(payload)


def check_reviewer(name: str) -> str:
    name = (name or "").strip()
    if not name or len(name) > 80 or any(c in name for c in "\t\n\r"):
        raise ObaiError("schema_validation", "a reviewer name (1–80 characters, one line) is required")
    return name


class ReviewMixin:
    # ================================================================== reviewer notes (unsigned)
    def notes(self, proposal: str | None = None) -> list[dict]:
        out = [self.store.read_yaml(p) for p in self.store.list(NOTES_DIR, ".yaml")]
        return [n for n in out if proposal is None or n["proposal"] == proposal]

    def _note_record(self, tx, proposal: dict, ntype: str, *, reviewer: str, text: str = "", value: str = "",
                     origin: dict | None = None) -> dict:
        last = proposal["revisions"][-1]
        existing = self.store.list(NOTES_DIR, ".yaml") + [r for r in tx.files if r.startswith(NOTES_DIR + "/")]
        nums = [int(re.sub(r"\D", "", p.rsplit("/", 1)[-1]) or 0) for p in existing]
        nid = f"N-{(max(nums) + 1 if nums else 1):06d}"
        note = {"id": nid, "proposal": proposal["id"], "revision": last["revision"], "hash": last["hash"],
                "type": ntype, "value": value, "text": text, "reviewer": {"name": reviewer, "verified": False},
                "time": self.clock.now(), "origin": origin or {"direct": True}}
        tx.write_yaml(f"{NOTES_DIR}/{nid}.yaml", note)
        return note

    @staticmethod
    def _check_note(ntype: str, value: str, text: str) -> None:
        if ntype not in NOTE_TYPES:
            raise ObaiError("schema_validation", f"note type must be one of {NOTE_TYPES}")
        if ntype == "grade" and value not in GRADES:
            raise ObaiError("schema_validation", f"grade must be one of {GRADES}")
        if ntype == "recommend" and value not in RECOMMEND:
            raise ObaiError("schema_validation", "recommend approve or reject")
        if ntype in ("comment", "request_changes") and not text.strip():
            raise ObaiError("schema_validation", f"a {ntype} needs text")
        if len(text) > 4000:
            raise ObaiError("schema_validation", "note text is limited to 4,000 characters")

    def add_note(self, pid: str, ntype: str, *, reviewer: str, text: str = "", value: str = "", request_id: str,
                 expected_revision: int | None = None) -> dict:
        """Comment, grade, request changes or recommend. Named, unsigned, no authority."""
        check_id(pid, "proposal id")
        reviewer = check_reviewer(reviewer)
        self._check_note(ntype, value, text)
        prop = self.store.read_yaml(f"src/proposals/{pid}.yaml")
        if prop is None:
            raise ObaiError("not_found", f"no proposal {pid}")

        def fn(tx):
            n = self._note_record(tx, prop, ntype, reviewer=reviewer, text=text, value=value)
            return {"note": n["id"], "proposal": pid, "revision": n["revision"]}
        return self.mutate("review.note", request_id, expected_revision, fn)

    # ================================================================== split and merge (unsigned proposals)
    def split_proposal(self, pid: str, parts: list[dict], *, reviewer: str, rationale: str = "", request_id: str,
                       expected_revision: int | None = None) -> dict:
        """Replace a not-yet-approved proposal by two or more new proposals. Approved terms are deprecated
        with a replacement instead (an owner decision); a minted IRI is never recycled."""
        check_id(pid, "proposal id")
        reviewer = check_reviewer(reviewer)
        if len(parts) < 2:
            raise ObaiError("schema_validation", "a split needs at least two parts")
        st = self._state_of(pid)
        if st["approved_revision"] is not None:
            raise ObaiError("policy_denied", f"{pid} has been approved; deprecate it with a replacement instead")
        if st["status"] == "superseded":
            raise ObaiError("conflict", f"{pid} was already split or merged")
        prop = self.store.read_yaml(f"src/proposals/{pid}.yaml")
        last = prop["revisions"][-1]
        names = {s["name"] for s in self.proposal_states()}
        for part in parts:
            for k in ("name", "labels", "definitions"):
                if not part.get(k):
                    raise ObaiError("schema_validation", f"each part needs {k}")
            if part["name"] in names:
                raise ObaiError("conflict", f"a proposal named {part['name']} exists")
            names.add(part["name"])

        def fn(tx):
            from .service import _next_id
            ids = [p["id"] for p in self._load_proposals()]
            made = []
            for part in parts:
                nid = _next_id(ids, "P")
                ids.append(nid)
                payload = {"kind": part.get("kind", last["payload"]["kind"]), "name": part["name"],
                           "labels": part["labels"], "definitions": part["definitions"], "translation": {}}
                for ref in ("parent", "domain", "range"):
                    if part.get(ref) or last["payload"].get(ref):
                        payload[ref] = part.get(ref) or last["payload"][ref]
                new = {"id": nid, "group": prop["group"], "revisions": []}
                self._add_revision(new, payload, last["evidence"], {"split_from": f"{pid}@{last['revision']}",
                                                                     "by": reviewer})
                tx.write_yaml(f"src/proposals/{nid}.yaml", new)
                made.append(nid)
            prop["identity"] = {"op": "split", "into": made, "from_revision": last["revision"],
                                "reviewer": {"name": reviewer, "verified": False}, "time": self.clock.now(),
                                "rationale": rationale}
            tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
            return {"split": pid, "into": made}
        return self.mutate("review.split", request_id, expected_revision, fn)

    def merge_proposals(self, pids: list[str], into: str, *, reviewer: str, rationale: str = "", request_id: str,
                        expected_revision: int | None = None) -> dict:
        """Merge not-yet-approved proposals into one of them; the target gains the others' evidence."""
        reviewer = check_reviewer(reviewer)
        for p in pids + [into]:
            check_id(p, "proposal id")
        others = [p for p in dict.fromkeys(pids) if p != into]
        if not others:
            raise ObaiError("schema_validation", "name at least one proposal to merge into the target")
        for p in others + [into]:
            st = self._state_of(p)
            if st["status"] == "superseded":
                raise ObaiError("conflict", f"{p} was already split or merged")
            if p != into and st["approved_revision"] is not None:
                raise ObaiError("policy_denied", f"{p} has been approved; deprecate it with a replacement instead")
        props = {p: self.store.read_yaml(f"src/proposals/{p}.yaml") for p in others + [into]}
        tgt = props[into]
        if any(props[o]["revisions"][-1]["payload"]["kind"] != tgt["revisions"][-1]["payload"]["kind"] for o in others):
            raise ObaiError("schema_validation", "only proposals of the same kind can be merged")

        def fn(tx):
            last = tgt["revisions"][-1]
            evs = list(last["evidence"])
            for o in others:
                for ev in props[o]["revisions"][-1]["evidence"]:
                    if ev not in evs:
                        evs.append(ev)
            if evs != last["evidence"]:
                self._add_revision(tgt, json.loads(json.dumps(last["payload"])), evs,
                                   {"merged_from": [f"{o}@{props[o]['revisions'][-1]['revision']}" for o in others],
                                    "by": reviewer})
                tx.write_yaml(f"src/proposals/{into}.yaml", tgt)
            for o in others:
                props[o]["identity"] = {"op": "merge", "into": into,
                                        "from_revision": props[o]["revisions"][-1]["revision"],
                                        "reviewer": {"name": reviewer, "verified": False}, "time": self.clock.now(),
                                        "rationale": rationale}
                tx.write_yaml(f"src/proposals/{o}.yaml", props[o])
            return {"merged": others, "into": into, "revision": tgt["revisions"][-1]["revision"]}
        return self.mutate("review.merge", request_id, expected_revision, fn)

    # ================================================================== owner decisions (signed)
    def reject_proposals(self, members: list[dict], reason: str, authority=None, *, signature: str | None = None,
                         prev: str | None = None, request_id: str, expected_revision: int | None = None) -> dict:
        """Owner decision: reject these exact proposal revisions. An unchanged suggestion stays rejected."""
        self._guard(authority, signature)
        if not reason.strip():
            raise ObaiError("schema_validation", "a rejection needs a reason")
        shown = self._members(members)
        if not shown:
            raise ObaiError("invalid_request", "nothing to reject")
        states = {s["proposal"]: s for s in self.proposal_states()}
        for m in shown:
            s = states.get(m["proposal"])
            if s is None:
                raise ObaiError("not_found", f"no proposal {m['proposal']}")
            if (s["latest_revision"], s["latest_hash"]) != (m["revision"], m["hash"]):
                raise ObaiError("conflict", f"{m['proposal']} changed since it was shown; nothing was rejected")
            if s["approved_revision"] is not None:
                raise ObaiError("policy_denied", f"{m['proposal']} has an approved revision; deprecate the term instead")
        return self._record("proposal.reject", {"members": shown, "reason": reason.strip()}, authority=authority,
                            signature=signature, prev=prev, rationale=reason.strip(), request_id=request_id,
                            expected_revision=expected_revision,
                            after=lambda tx, e: {"rejected": [m["proposal"] for m in shown]})

    def deprecate_term(self, term_id: str, note: str, replacement: str | None = None, authority=None, *,
                       signature: str | None = None, prev: str | None = None, request_id: str,
                       expected_revision: int | None = None) -> dict:
        """Owner decision: mark an approved term deprecated (it stays in the ontology, flagged, with an optional
        approved replacement). Its IRI is never reused."""
        self._guard(authority, signature)
        body = self.deprecation_body(term_id, replacement, note)
        return self._record("term.deprecate", body, authority=authority, signature=signature, prev=prev,
                            rationale=note.strip(), request_id=request_id, expected_revision=expected_revision,
                            after=lambda tx, e: {"deprecated": term_id, "replacement": replacement})

    def deprecation_body(self, term_id: str, replacement: str | None, note: str) -> dict:
        ids = {r["id"]: r for r in self.ids()}
        if term_id not in ids:
            raise ObaiError("not_found", f"{term_id} is not an approved term")
        if replacement is not None and (replacement not in ids or replacement == term_id):
            raise ObaiError("missing_dependency", "a replacement must be another approved term")
        deps = self._deprecations()
        if term_id in deps:
            raise ObaiError("conflict", f"{term_id} is already deprecated")
        if replacement in deps:
            raise ObaiError("conflict", f"the replacement {replacement} is itself deprecated")
        if not (note or "").strip():
            raise ObaiError("schema_validation", "a deprecation needs a note for consumers")
        if unpublishable(note):  # a signed note can never be changed, and each release contains it
            raise ObaiError("schema_validation", "the note contains a character that cannot be published "
                                                 f"({unpublishable(note)}), often an invisible one from pasted text; "
                                                 "type it again. Nothing was signed or recorded")
        self._require_releasable(ids[term_id], note)
        return {"term": {"id": term_id, "proposal": ids[term_id]["proposal"]}, "replacement": replacement,
                "note": note.strip(), "version": self.config()["version"]}

    def _require_releasable(self, row: dict, note: str) -> None:
        """A deprecation is never undone, its note never changes, and a correction of its term can no longer be
        approved. So neither may hold what every release refuses (its content, or the leak scan)."""
        from .terms import explain, release_problems
        prop = self.store.read_yaml(f"src/proposals/{row['proposal']}.yaml")
        rev = prop["revisions"][self._state_of(row["proposal"])["approved_revision"] - 1]
        payload = rev["payload"]
        problems = release_problems(payload, rev["evidence"], list(self.config().get("languages") or ["en", "fr"]),
                                    self.proposal_kinds())
        first = "correct the term and approve it again first. Nothing was signed or recorded"
        if problems:
            raise ObaiError("conflict", f"{row['id']} cannot be deprecated, because no release can contain it: "
                                        f"{'; '.join(map(explain, problems[:10]))}: {first}", {"problems": problems})
        texts = json.dumps({k: payload.get(k) for k in ("labels", "definitions", "translation")}, ensure_ascii=False)
        for what, text, then in (("the note", note, "write it without this text. Nothing was signed or recorded"),
                                 (row["id"], texts, first)):
            try:
                self._leak_scan({what: text.encode("utf-8")})
            except ObaiError as e:
                if not isinstance(e.details, list):  # the scan could not run: refuse, as a release does
                    raise
                found = ", ".join(sorted({str(x["match"]) for x in e.details})[:5])
                raise ObaiError("leak_detected", f"{what} contains a local path, the address of a registered source or "
                                                 f"restricted text, which no release can contain ({found}): {then}",
                                e.details) from None

    def _deprecations(self) -> dict[str, dict]:
        return {e["term"]["id"]: e for e in self.valid_events() if e["type"] == "term.deprecate"}

    def _rejected_payloads(self, events=None) -> dict[str, set[str]]:
        """proposal → payload hashes the owner rejected (directly or through an applied workbook)."""
        out: dict[str, set[str]] = {}
        props = {}

        def payload_of(pid, rev):
            if pid not in props:
                props[pid] = self.store.read_yaml(f"src/proposals/{pid}.yaml")
            p = props[pid]
            return payload_hash(p["revisions"][rev - 1]["payload"]) if p and len(p["revisions"]) >= rev else None
        for e in events if events is not None else self.valid_events():
            rows = []
            if e["type"] == "proposal.reject":
                rows = e["members"]
            elif e["type"] == "workbook.apply":
                rows = [r for r in e["rows"] if r["action"] == "reject"]
            for m in rows:
                h = payload_of(m["proposal"], m["revision"])
                if h:
                    out.setdefault(m["proposal"], set()).add(h)
        return out

    # ================================================================== projection
    def approvals_projection(self, events: list[dict]) -> bytes:
        cols = ["event", "type", "time", "reviewer", "authority", "proposal", "revision", "hash", "action", "detail"]
        buf = io.StringIO()
        w = csv.writer(buf, delimiter="\t", lineterminator="\n")
        w.writerow(cols)
        for e in events:
            base = [e["id"], e["type"], e["time"], e["reviewer"]["name"], e["reviewer"]["authority"]]
            if e["type"] == "proposal.approve":
                minted = {m["proposal"]: m["id"] for m in e.get("minted", [])}
                for m in e["members"]:
                    w.writerow(base + [m["proposal"], m["revision"], m["hash"], "approve",
                                       minted.get(m["proposal"], "")])
            elif e["type"] == "proposal.reject":
                for m in e["members"]:
                    w.writerow(base + [m["proposal"], m["revision"], m["hash"], "reject", e["reason"][:200]])
            elif e["type"] == "workbook.apply":
                for r in e["rows"]:
                    w.writerow(base + [r["proposal"], r["revision"], r["hash"], r["action"],
                                       f"{e['import']['id']} row {r['row']}"])
            elif e["type"] == "term.deprecate":
                w.writerow(base + [e["term"]["proposal"], "", "", "deprecate",
                                   f"{e['term']['id']} → {e['replacement'] or 'no replacement'}"])
            else:
                w.writerow(base + ["", "", "", e["type"].split(".")[-1], ""])
        return buf.getvalue().encode("utf-8")

    def _state_of(self, pid: str) -> dict:
        """One proposal's state without reading every proposal file."""
        check_id(pid, "proposal id")
        p = self.store.read_yaml(f"src/proposals/{pid}.yaml")
        if p is None:
            raise ObaiError("not_found", f"no proposal {pid}")
        return self._state_row(p, self._state_context())
