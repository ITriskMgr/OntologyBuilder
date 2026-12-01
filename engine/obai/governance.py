"""Owner decisions, the event chain and requirement revisions (mixed into ApplicationService).

Event log (reviews/events/EV-nnnn.yaml) is a hash chain: every event records `prev`, the
SHA-256 of the previous event FILE's bytes ("genesis" for the first). IDs must be contiguous.
Every owner decision is signed over a canonical statement that includes `prev`, so a decision
is bound to its exact position in the history. Group approvals also sign the term IDs they
mint. Accepted content (ORSD, CQ and design revisions, approved proposal revisions) is
re-hashed on every read; a changed file invalidates the decision that accepted it.

Release manifests record the chain head; the next release must descend from it (truncation
of events after a release is detected then; before the first release it is not, BACKLOG 17).
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from . import ownerkey
from .authority import AUTHORITY_FIXTURE, AUTHORITY_SIGNED, require_owner
from .util import ObaiError, check_id, digest, dump_yaml, parse_yaml, sha256_bytes

EVENTS_DIR = "reviews/events"
GENESIS = "genesis"
ORSD_DIR = "requirements/orsd"
CQ_DIR = "requirements/cq"
ENROLL_AUTHORITY = "owner-key-enrollment"
EVENT_SCHEMA = {"safeguards.accept": 4, "owner.handover": 5}  # the first schema that knows the event type


def _num(rel: str) -> int:
    try:
        return int(Path(rel).stem.split("-")[1])
    except (IndexError, ValueError):
        return -1


class GovernanceMixin:
    # ================================================================== event chain
    def _event_files(self) -> list[str]:
        return sorted(self.store.list(EVENTS_DIR, ".yaml"), key=_num)

    def events(self) -> list[dict]:
        """Raw event records in sequence. Use valid_events() for anything that decides status."""
        return [self.store.read_yaml(p) for p in self._event_files()]

    def _event_hashes(self) -> list[str]:
        return [sha256_bytes(self.store.read_bytes(p)) for p in self._event_files()]

    def chain_head(self) -> dict:
        hs = self._event_hashes()
        return {"head": hs[-1] if hs else GENESIS, "length": len(hs)}

    def _chain_break(self) -> tuple[int | None, list[dict]]:
        """Index (0-based) of the first broken event, and the problems."""
        prev, problems, first = GENESIS, [], None
        for i, p in enumerate(self._event_files()):
            e = self.store.read_yaml(p) or {}
            want = f"EV-{i + 1:04d}"
            msg = None
            if Path(p).stem != want or e.get("id") != want:
                msg = "event IDs are not a contiguous sequence (inserted, removed or renamed)"
            elif e.get("prev") != prev:
                msg = "event does not follow the previous one (replayed, reordered or edited)"
            if msg:
                problems.append({"event": Path(p).stem, "problem": msg})
                first = i if first is None else first
            prev = sha256_bytes(self.store.read_bytes(p))
        return first, problems

    def _next_event(self) -> tuple[str, str]:
        hs = self._event_hashes()
        return f"EV-{len(hs) + 1:04d}", (hs[-1] if hs else GENESIS)

    # ================================================================== statements
    def project_id(self) -> str:
        pid = self.config().get("project_id")
        if not pid:
            raise ObaiError("unsupported_construct", "this project predates owner keys (no project_id); recreate it")
        return pid

    def _statement(self, action: str, prev: str, **fields) -> bytes:
        return ownerkey.statement(action, self.project_id(), prev=prev, **fields)

    @staticmethod
    def _statement_fields(etype: str, e: dict) -> dict:
        if etype == "owner.enroll":
            return {"public_key": e["public_key"]}
        if etype == "orsd.accept":
            return {"orsd": e["orsd"]}
        if etype == "cq.accept":
            return {"cq": e["cq"]}
        if etype == "design.approve":
            return {"design": e["design"]}
        if etype == "proposal.approve":
            return {"group": e["group"], "design": e["design"]["digest"], "members": e["members"], "mint": e["minted"]}
        if etype == "run.authorize":
            return {"run_plan": e["run_plan"]}
        if etype == "proposal.reject":
            return {"members": e["members"], "reason": e["reason"]}
        if etype == "term.deprecate":
            return {"term": e["term"], "replacement": e["replacement"], "note": e["note"], "version": e["version"]}
        if etype == "workbook.apply":
            return {"import": e["import"], "rows": e["rows"]}
        if etype == "publication.authorize":
            return {"publication": e["publication"], "destination": e["destination"], "tag": e["tag"]}
        if etype == "safeguards.accept":
            return {"safeguards": e["safeguards"]}
        if etype == "owner.handover":
            return {"old_key": e["old_key"], "public_key": e["public_key"]}
        raise ObaiError("unsupported_construct", f"unknown event type {etype}")

    def _event_statement(self, e: dict) -> bytes:
        return self._statement(e["type"], e["prev"], **self._statement_fields(e["type"], e))

    @staticmethod
    def _members(members: list[dict]) -> list[dict]:
        return sorted(({"proposal": m["proposal"], "revision": int(m["revision"]), "hash": m["hash"]}
                       for m in members), key=lambda m: m["proposal"])

    def mint_plan(self, members: list[dict]) -> list[dict]:
        """The opaque IDs an approval of these members would mint (signed as part of the statement)."""
        cfg = self.config()
        minted = {r["proposal"]: r for r in self.ids()}
        n = max([int(r["id"].rsplit("_", 1)[1]) for r in minted.values()] or [0])
        plan = []
        for m in self._members(members):
            if m["proposal"] not in minted:
                n += 1
                plan.append({"proposal": m["proposal"], "id": f"{cfg['id_prefix']}_{n:07d}",
                             "first_version": cfg["version"]})
        return plan

    def statement_for(self, kind: str, **p) -> dict:
        """The exact bytes an owner signs, plus the context (prev, mint) the approval must repeat."""
        prev = p.get("prev") or self.chain_head()["head"]
        extra: dict = {}
        if kind == "enroll":
            msg = self._statement("owner.enroll", prev, public_key=p["public_key"])
        elif kind == "orsd":
            msg = self._statement("orsd.accept", prev, orsd={"revision": int(p["revision"]), "digest": p["digest"]})
        elif kind == "cq":
            msg = self._statement("cq.accept", prev, cq={"id": p["cq"], "revision": int(p["revision"]),
                                                         "digest": p["digest"]})
        elif kind == "design":
            msg = self._statement("design.approve", prev, design={"id": p["design"], "revision": int(p["revision"]),
                                                                  "digest": p["digest"]})
        elif kind == "group":
            self.require_complete(self._members(p["members"]))  # before the owner is asked to sign
            mint = self.mint_plan(p["members"])
            msg = self._statement("proposal.approve", prev, group=p["group"], design=p["design_digest"],
                                  members=self._members(p["members"]), mint=mint)
            extra["mint"] = mint
        elif kind == "safeguards":
            msg = self._statement("safeguards.accept", prev,
                                  safeguards=self.safeguards_body(p["digest"])["safeguards"])
        elif kind == "handover":
            ownerkey.load_public_key(p["public_key"])
            key = self.owner_key()
            if key is None:
                raise ObaiError("missing_dependency", "no owner key is enrolled, so there is none to hand over")
            msg = self._statement("owner.handover", prev, old_key=key["fingerprint"], public_key=p["public_key"])
        elif kind == "run":
            self.require_safeguards(("rights",), "a cloud run")  # before the owner is asked to sign the run
            msg = self._statement("run.authorize", prev, run_plan=self._run_plan_body(p))
        elif kind == "reject":
            msg = self._statement("proposal.reject", prev, members=self._members(p["members"]),
                                  reason=p["reason"].strip())
        elif kind == "deprecate":
            msg = self._statement("term.deprecate", prev, **self.deprecation_body(p["term"], p.get("replacement"),
                                                                                  p["note"]))
        elif kind == "apply":
            msg = self._statement("workbook.apply", prev, **self.apply_body(p["import"], p.get("rows")))
        elif kind == "publish":
            msg = self._statement("publication.authorize", prev,
                                  **self.publication_body(p["version"], p["destination"], p.get("tag", False)))
        else:
            raise ObaiError("invalid_request", "kind must be enroll, orsd, cq, design, group, run, reject, "
                                               "deprecate, apply, publish, safeguards or handover")
        signed = json.loads(msg)
        self._require_recordable(signed["action"], signed, ("proposal.approve", "proposal.reject", "workbook.apply"))
        return {"statement": msg.decode("utf-8"), "sha256": sha256_bytes(msg), "prev": prev, **extra}

    @staticmethod
    def _require_saved_exactly(obj: dict) -> None:
        plain = json.loads(json.dumps(obj))
        try:
            same = parse_yaml(dump_yaml(plain)) == plain
        except yaml.YAMLError:
            same = False
        if not same:
            raise ObaiError("schema_validation", "a text of this decision contains a character that cannot be saved "
                                                 "exactly; nothing was signed or recorded. Type the text again instead "
                                                 "of pasting it")

    def _require_recordable(self, etype: str, body: dict, checked: tuple[str, ...] | None = None) -> None:
        """Nothing is signed or recorded that the next verification would refuse: a recorded event is never removed,
        so every later build would stop. `checked`: the types whose content is compared here (None: all)."""
        self._require_saved_exactly(body)
        if checked is not None and etype not in checked:
            return
        for m in body.get("members") or body.get("rows") or []:
            revs = (self.store.read_yaml(f"src/proposals/{m['proposal']}.yaml") or {}).get("revisions", [])
            n = m["revision"]
            if type(n) is not int or not 1 <= n <= len(revs) or revs[n - 1]["hash"] != m["hash"]:
                raise ObaiError("conflict", f"{m['proposal']} changed since it was shown; nothing was signed or "
                                            "recorded. Review it again")
        problem = self._content_problem({**body, "type": etype})
        if problem:
            raise ObaiError("conflict", f"{problem}, so this decision would not be valid; nothing was signed or "
                                        "recorded. Save the proposal again as a new revision, then review it")

    # convenience wrappers (CLI, tests): statement bytes against the current chain head
    def enroll_statement(self, public_key: str) -> bytes:
        return self.statement_for("enroll", public_key=public_key)["statement"].encode("utf-8")

    def orsd_statement(self, revision: int, orsd_digest: str) -> bytes:
        return self.statement_for("orsd", revision=revision, digest=orsd_digest)["statement"].encode("utf-8")

    def cq_statement(self, cq_id: str, revision: int, cq_digest: str) -> bytes:
        return self.statement_for("cq", cq=cq_id, revision=revision, digest=cq_digest)["statement"].encode("utf-8")

    def design_statement(self, design_id: str, revision: int, design_digest: str) -> bytes:
        return self.statement_for("design", design=design_id, revision=revision,
                                  digest=design_digest)["statement"].encode("utf-8")

    def group_statement(self, group: str, members: list[dict], design_digest: str) -> bytes:
        return self.statement_for("group", group=group, members=members,
                                  design_digest=design_digest)["statement"].encode("utf-8")

    # ================================================================== verification
    def owner_keys(self) -> list[dict]:
        """Every key that has been the owner's, oldest first: the first valid enrollment, then each valid handover.
        `index` is the position of the event that brought the key in; it decides the events after it."""
        first_break, _ = self._chain_break()
        keys: list[dict] = []
        for i, e in enumerate(self.events()):
            if first_break is not None and i >= first_break:
                break
            if (e["type"] == "owner.enroll" and not keys and self._enroll_ok(e)) or \
                    (e["type"] == "owner.handover" and keys and self._handover_problem(e, keys) is None):
                keys.append({"public_key": e["public_key"], "fingerprint": e["fingerprint"], "origin": e["origin"],
                             "event": e["id"], "index": i})
        return keys

    def owner_key(self) -> dict | None:
        """The current owner key."""
        keys = self.owner_keys()
        return keys[-1] if keys else None

    @staticmethod
    def _key_at(keys: list[dict], index: int) -> dict | None:
        """The owner key when event `index` was recorded (a handover is decided by the key before it)."""
        return next((k for k in reversed(keys) if k["index"] < index), None)

    def _handover_problem(self, e: dict, keys: list[dict]) -> str | None:
        """Both keys must have signed the same statement; only the key in force can hand over, to a key never used."""
        old = keys[-1]
        try:
            fp = ownerkey.fingerprint(e["public_key"])
            message = self._event_statement(e)
        except (KeyError, ValueError, TypeError):
            return "handover record is incomplete"
        if e.get("reviewer", {}).get("authority") != AUTHORITY_SIGNED or e["reviewer"].get("key") != old["fingerprint"] \
                or e["old_key"] != old["fingerprint"]:
            return "handover was not decided by the owner key in force"
        if e.get("fingerprint") != fp or any(k["public_key"] == e["public_key"] for k in keys):
            return "handover to a key that does not match its fingerprint or was used before"
        if not ownerkey.verify(old["public_key"], message, e.get("signature", "")):
            return "handover is not signed by the owner key in force"
        if not ownerkey.verify(e["public_key"], message, e.get("new_key_signature", "")):
            return "handover is not signed by the new key"
        return None

    def _enroll_ok(self, e: dict) -> bool:
        return ownerkey.verify(e["public_key"], self._event_statement(e), e.get("signature", ""))

    def _content_problem(self, e: dict) -> str | None:
        t = e["type"]
        if t == "safeguards.accept":
            c = e.get("content")
            ok = isinstance(c, dict) and all(isinstance(c.get(p), dict) for p in ("rights", "shapes", "notes")) \
                and self._safeguards_digests(c) == e["safeguards"]
            return None if ok else "the signed safeguards content changed"
        if t == "orsd.accept":
            d = self.store.read_yaml(f"{ORSD_DIR}/r{e['orsd']['revision']}.yaml")
            return None if d is not None and digest(d) == e["orsd"]["digest"] else "accepted ORSD revision changed"
        if t == "cq.accept":
            c = self._cq_content(e["cq"]["id"], e["cq"]["revision"])
            return None if c is not None and c["digest"] == e["cq"]["digest"] else "accepted CQ revision changed"
        if t == "design.approve":
            d = self.store.read_yaml(f"design/revisions/{e['design']['id']}@{e['design']['revision']}.yaml")
            return None if d is not None and digest(d) == e["design"]["digest"] else "approved design revision changed"
        if t == "workbook.apply":
            imp = self.store.read_yaml(f"reviews/imports/{e['import']['id']}.yaml")
            if imp is None or imp.get("digest") != e["import"]["digest"] or self.import_digest(imp) != imp["digest"]:
                return "applied workbook import record changed"
        if t in ("proposal.approve", "proposal.reject", "workbook.apply"):
            for m in e["members"] if t != "workbook.apply" else e["rows"]:
                p = self.store.read_yaml(f"src/proposals/{m['proposal']}.yaml")
                revs = (p or {}).get("revisions", [])
                if len(revs) < m["revision"] or revs[m["revision"] - 1]["hash"] != m["hash"] \
                        or self._rev_hash(revs[m["revision"] - 1]["payload"], revs[m["revision"] - 1]["evidence"]) != m["hash"]:
                    return f"approved proposal {m['proposal']}@{m['revision']} changed"
        return None

    def _event_problem(self, e: dict, keys: list[dict], index: int) -> str | None:
        auth = e.get("reviewer", {}).get("authority")
        if e["type"] == "owner.enroll":
            return None if self._enroll_ok(e) else "enrollment signature invalid"
        key = self._key_at(keys, index)
        if e["type"] == "owner.handover":
            return self._handover_problem(e, [k for k in keys if k["index"] < index]) if key else \
                "handover without an enrolled owner key before it"
        if auth == AUTHORITY_SIGNED:
            if key is None:
                return "signed decision without an enrolled owner key before it"
            if e.get("reviewer", {}).get("key") != key["fingerprint"]:
                return "signed by a different key than the owner key at that point"
            if not ownerkey.verify(key["public_key"], self._event_statement(e), e.get("signature", "")):
                return "signature does not match the recorded decision (tampered or wrong key)"
        elif auth == AUTHORITY_FIXTURE:
            if not self.config().get("fixture"):
                return "scripted fixture decision on a non-fixture project"
        else:
            return f"unsigned decision ({auth}) is not accepted"
        return self._content_problem(e)

    def event_problems(self) -> list[dict]:
        first_break, problems = self._chain_break()
        keys = self.owner_keys()
        for i, e in enumerate(self.events()):
            if first_break is not None and i >= first_break:
                break
            p = self._event_problem(e, keys, i)
            if p:
                problems.append({"event": e["id"], "problem": p})
        return problems

    def valid_events(self) -> list[dict]:
        first_break, _ = self._chain_break()
        keys = self.owner_keys()
        out = []
        for i, e in enumerate(self.events()):
            if first_break is not None and i >= first_break:
                break
            if self._event_problem(e, keys, i) is None:
                out.append(e)
        return out

    def ids(self) -> list[dict]:
        """Minted term IDs, derived from signed approval events (src/ids.tsv is only a projection)."""
        out = []
        props = {}
        for e in self.valid_events():
            if e["type"] == "proposal.approve":
                for m in e.get("minted", []):
                    if m["proposal"] not in props:
                        p = self.store.read_yaml(f"src/proposals/{m['proposal']}.yaml")
                        props[m["proposal"]] = p["revisions"][0]["payload"]["kind"] if p else ""
                    out.append({"id": m["id"], "kind": props[m["proposal"]], "proposal": m["proposal"],
                                "first_version": m["first_version"]})
        return out

    # ================================================================== deciding
    def _guard(self, authority, signature) -> None:
        """Refuse early (before any content checks) when no owner authority is offered at all."""
        if signature is None:
            if authority is None:
                raise ObaiError("policy_denied", "owner decisions need the owner's signature (Touch ID or password)")
            owner = require_owner(authority)
            if owner.kind == AUTHORITY_FIXTURE and not self.config().get("fixture"):
                raise ObaiError("policy_denied", "the scripted fixture owner is valid only on fixture projects")

    def _approval_reviewer(self, authority, signature: str | None, message: bytes) -> tuple[dict, dict]:
        if signature is not None:
            key = self.owner_key()
            if key is None:
                raise ObaiError("missing_dependency", "no owner key is enrolled for this project; run `obai owner enroll`")
            if not ownerkey.verify(key["public_key"], message, signature):
                raise ObaiError("policy_denied", "the signature does not match this decision and the enrolled owner key")
            return ({"name": self.config()["owner"]["name"], "authority": AUTHORITY_SIGNED, "key": key["fingerprint"]},
                    {"signature": signature, "statement_sha256": sha256_bytes(message)})
        if authority is None:
            raise ObaiError("policy_denied", "owner decisions need the owner's signature (Touch ID or password)")
        owner = require_owner(authority)
        if owner.kind == AUTHORITY_FIXTURE and not self.config().get("fixture"):
            raise ObaiError("policy_denied", "the scripted fixture owner is valid only on fixture projects")
        return owner.record(), {}

    def _record(self, etype: str, body: dict, *, authority, signature, prev, rationale, request_id,
                expected_revision, reviewer_override=None, after=None) -> dict:
        head = self.chain_head()["head"]
        prev = prev or head
        if prev != head:
            raise ObaiError("conflict", "another decision was recorded since this one was prepared; review it again",
                            {"prepared_against": prev, "current_head": head})
        self._require_recordable(etype, body)
        message = self._statement(etype, prev, **self._statement_fields(etype, body))
        if reviewer_override is not None:
            reviewer, proof = reviewer_override(message)
        else:
            reviewer, proof = self._approval_reviewer(authority, signature, message)

        def fn(tx):
            eid, prev_now = self._next_event()
            if prev_now != prev:
                raise ObaiError("conflict", "another decision was recorded meanwhile; review it again")
            event = {"id": eid, "type": etype, "prev": prev, **body, "project_revision": tx.base_revision,
                     "reviewer": reviewer, **proof, "time": self.clock.now(), "rationale": rationale}
            self._require_saved_exactly(event)  # also what is not signed: the rationale and the reviewer
            tx.write_yaml(f"{EVENTS_DIR}/{eid}.yaml", event)
            tx.write("src/approvals.tsv", self.approvals_projection(self.events() + [event]))  # projection only
            need = EVENT_SCHEMA.get(etype, 0)  # an engine that does not know this event must not open the project
            cfg = tx.read_yaml("project.yaml")
            if int(cfg.get("schema_version", 0)) < need:
                cfg["schema_version"] = need
                tx.write_yaml("project.yaml", cfg)
            res = {"event": eid}
            if after:
                res.update(after(tx, event))
            return res
        return self.mutate(etype, request_id, expected_revision, fn)

    def enroll_owner_key(self, public_key: str, signature: str, *, origin: str = "undeclared", prev: str | None = None,
                         request_id: str, expected_revision: int | None = None) -> dict:
        """Trust on first use: the first enrolled key becomes the project's owner key (BACKLOG 11).
        The signature proves possession (and, for a Secure Enclave key, presence)."""
        ownerkey.load_public_key(public_key)
        if self.owner_key() is not None:
            raise ObaiError("conflict", "an owner key is already enrolled; only that key can hand over to a new one "
                                        "(obai owner handover-request on the new Mac)")

        def pop(message: bytes):
            if not ownerkey.verify(public_key, message, signature):
                raise ObaiError("policy_denied", "the enrollment signature does not match the public key")
            return ({"name": self.config()["owner"]["name"], "authority": ENROLL_AUTHORITY},
                    {"signature": signature})
        body = {"public_key": public_key, "fingerprint": ownerkey.fingerprint(public_key), "origin": origin}
        res = self._record("owner.enroll", body, authority=None, signature=signature, prev=prev, rationale="enrollment",
                           request_id=request_id, expected_revision=expected_revision, reviewer_override=pop)
        return {**res, "fingerprint": body["fingerprint"]}

    def hand_over_owner_key(self, public_key: str, new_key_signature: str, *, signature: str, prev: str,
                            origin: str = "undeclared", request_id: str, expected_revision: int | None = None) -> dict:
        """The key in force hands over to a new key (a planned move to a new Mac). Both sign the same statement, bound
        to the current history. There is no path without the old key: a lost key cannot be replaced (BACKLOG 12)."""
        ownerkey.load_public_key(public_key)
        keys = self.owner_keys()
        if not keys:
            raise ObaiError("missing_dependency", "no owner key is enrolled, so there is none to hand over")
        if not signature or not new_key_signature:
            raise ObaiError("policy_denied", "a handover needs the signatures of both the current and the new owner key")
        if any(k["public_key"] == public_key for k in keys):
            raise ObaiError("conflict", "that key is, or was, this project's owner key; hand over to a new key")
        body = {"old_key": keys[-1]["fingerprint"], "public_key": public_key,
                "fingerprint": ownerkey.fingerprint(public_key), "origin": origin,
                "new_key_signature": new_key_signature}
        message = self._statement("owner.handover", prev, **self._statement_fields("owner.handover", body))
        if not ownerkey.verify(public_key, message, new_key_signature):
            raise ObaiError("policy_denied", "the new key's signature does not match this project, its current owner key "
                                             "and its current history; make a new request on the new Mac")
        res = self._record("owner.handover", body, authority=None, signature=signature, prev=prev,
                           rationale="owner key handed over", request_id=request_id,
                           expected_revision=expected_revision)
        return {**res, "old_fingerprint": body["old_key"], "fingerprint": body["fingerprint"]}

    # ================================================================== paid-run authorization
    @staticmethod
    def _run_plan_body(p: dict) -> dict:
        return {"plan_digest": p["plan_digest"], "provider": p["provider"], "model": p["model"],
                "budget_usd": round(float(p["budget_usd"]), 4)}

    def authorize_run(self, plan: dict, authority=None, *, signature: str | None = None, prev: str | None = None,
                      request_id: str, expected_revision: int | None = None) -> dict:
        """Owner decision: allow this exact cloud plan (provider, model, passages) up to this budget."""
        self._guard(authority, signature)
        self.require_safeguards(("rights",), "a cloud run")
        body = {"run_plan": self._run_plan_body({"plan_digest": plan["plan_digest"],
                                                 "provider": plan["provider"]["provider"],
                                                 "model": plan["provider"]["model"], "budget_usd": plan["budget_usd"]})}
        return self._record("run.authorize", body, authority=authority, signature=signature, prev=prev,
                            rationale="paid run authorized", request_id=request_id,
                            expected_revision=expected_revision)

    def run_authorization(self, event_id: str) -> dict | None:
        return next((e["run_plan"] for e in self.valid_events() if e["id"] == event_id and e["type"] == "run.authorize"),
                    None)

    # ================================================================== ORSD revisions
    def save_orsd(self, orsd: dict, *, request_id: str, expected_revision: int | None = None) -> dict:
        """Save a draft revision (anyone may draft; only the owner accepts)."""
        for key in ("decision", "use_cases", "requirements", "languages"):
            if key not in orsd:
                raise ObaiError("schema_validation", f"ORSD needs {key}")

        def fn(tx):
            latest = self.orsd()
            body = {k: v for k, v in orsd.items() if k != "revision"}
            if latest is not None and {k: v for k, v in latest.items() if k != "revision"} == body:
                return {"orsd_revision": latest["revision"], "digest": digest(latest), "status": "unchanged",
                        "findings": self._orsd_findings(latest)}
            rev = (latest or {}).get("revision", 0) + 1
            data = {**body, "revision": rev}
            tx.write_yaml(f"{ORSD_DIR}/r{rev}.yaml", data)
            return {"orsd_revision": rev, "digest": digest(data), "status": "draft",
                    "findings": self._orsd_findings(data)}
        return self.mutate("orsd.save", request_id, expected_revision, fn)

    def _orsd_files(self) -> list[str]:
        return sorted(self.store.list(ORSD_DIR, ".yaml"), key=lambda p: int(Path(p).stem[1:]))

    def orsd(self) -> dict | None:
        """Latest revision (draft or accepted)."""
        files = self._orsd_files()
        return self.store.read_yaml(files[-1]) if files else None

    def orsd_revisions(self) -> list[dict]:
        accepted = {e["orsd"]["revision"] for e in self.valid_events() if e["type"] == "orsd.accept"}
        out = []
        for p in self._orsd_files():
            d = self.store.read_yaml(p)
            out.append({"revision": d["revision"], "digest": digest(d),
                        "status": "accepted" if d["revision"] in accepted else "draft"})
        return out

    def accepted_orsd(self) -> dict | None:
        acc = [r for r in self.orsd_revisions() if r["status"] == "accepted"]
        return self.store.read_yaml(f"{ORSD_DIR}/r{acc[-1]['revision']}.yaml") if acc else None

    def accept_orsd(self, revision: int, orsd_digest: str, authority=None, *, signature: str | None = None,
                    prev: str | None = None, rationale: str = "", request_id: str,
                    expected_revision: int | None = None) -> dict:
        self._guard(authority, signature)
        cur = next((r for r in self.orsd_revisions() if r["revision"] == int(revision)), None)
        if cur is None:
            raise ObaiError("not_found", f"no ORSD revision {revision}")
        if cur["digest"] != orsd_digest:
            raise ObaiError("conflict", "the ORSD revision changed since it was shown")
        body = {"orsd": {"revision": int(revision), "digest": orsd_digest}}
        return self._record("orsd.accept", body, authority=authority, signature=signature, prev=prev,
                            rationale=rationale or "ORSD accepted", request_id=request_id,
                            expected_revision=expected_revision)

    # ================================================================== CQ revisions
    def save_cq(self, cq: dict, query_template: str, fixtures: dict[str, str], *, request_id: str,
                expected_revision: int | None = None) -> dict:
        """Save a draft CQ revision: question, oracle, scenarios, bindings, query and fixtures."""
        cid = check_id(cq.get("id"), "CQ id")
        for key in ("question", "oracle", "scenarios", "bindings"):
            if key not in cq:
                raise ObaiError("schema_validation", f"CQ needs {key}")
        for name in fixtures:
            if not isinstance(name, str) or not __import__("re").fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name) \
                    or ".." in name:
                raise ObaiError("schema_validation", f"bad fixture name {name!r}")

        def fn(tx):
            revs = self._cq_revision_numbers(cid)
            body = {k: v for k, v in cq.items() if k != "revision"}
            if revs:
                last = self._cq_content(cid, revs[-1])
                if ({k: v for k, v in last["cq"].items() if k != "revision"} == body and
                        last["query"] == query_template and last["fixtures"] == fixtures):
                    return {"cq": cid, "revision": revs[-1], "digest": last["digest"], "status": "unchanged"}
            rev = (revs[-1] if revs else 0) + 1
            base = f"{CQ_DIR}/{cid}/r{rev}"
            tx.write_yaml(f"{base}/cq.yaml", {**body, "revision": rev})
            tx.write(f"{base}/query.rq", query_template)
            for name, text in sorted(fixtures.items()):
                tx.write(f"{base}/fixtures/{name}", text)
            content = {"cq": {**body, "revision": rev}, "query": query_template, "fixtures": dict(fixtures)}
            return {"cq": cid, "revision": rev, "digest": digest(content), "status": "draft"}
        return self.mutate("cq.save", request_id, expected_revision, fn)

    add_cq = save_cq

    def cq_ids(self) -> list[str]:
        d = self.store.path(CQ_DIR)
        return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.is_dir() else []

    def _cq_revision_numbers(self, cid: str) -> list[int]:
        d = self.store.path(f"{CQ_DIR}/{cid}")
        if not d.is_dir():
            return []
        return sorted(int(p.name[1:]) for p in d.iterdir() if p.is_dir() and p.name[1:].isdigit())

    def _cq_content(self, cid: str, rev: int) -> dict | None:
        check_id(cid, "CQ id")
        base = self.store.path(f"{CQ_DIR}/{cid}/r{rev}")
        if not (base / "cq.yaml").exists():
            return None
        cq = self.store.read_yaml(f"{CQ_DIR}/{cid}/r{rev}/cq.yaml")
        # a query file removed outside OntologyBuilder reads as empty: an accepted revision then counts as changed
        qp = self.store.path(f"{CQ_DIR}/{cid}/r{rev}/query.rq")
        query = qp.read_text(encoding="utf-8") if qp.exists() else ""
        fx = self.store.folder(f"{CQ_DIR}/{cid}/r{rev}/fixtures")
        fixtures = {p.name: p.read_text(encoding="utf-8") for p in sorted(fx.iterdir()) if p.is_file()} if fx.is_dir() else {}
        content = {"cq": cq, "query": query, "fixtures": fixtures}
        return {"id": cid, "revision": rev, **content, "digest": digest(content)}

    def cq_revisions(self, cid: str) -> list[dict]:
        accepted = {e["cq"]["revision"] for e in self.valid_events()
                    if e["type"] == "cq.accept" and e["cq"]["id"] == cid}
        out = []
        for rev in self._cq_revision_numbers(cid):
            c = self._cq_content(cid, rev)
            out.append({"cq": cid, "revision": rev, "digest": c["digest"],
                        "status": "accepted" if rev in accepted else "draft"})
        return out

    def accepted_cqs(self) -> list[dict]:
        """The latest owner-accepted revision of each CQ: the only ones checks and releases use."""
        out = []
        for cid in self.cq_ids():
            acc = [r for r in self.cq_revisions(cid) if r["status"] == "accepted"]
            if acc:
                out.append(self._cq_content(cid, acc[-1]["revision"]))
        return out

    def cq_status(self) -> list[dict]:
        out = []
        for cid in self.cq_ids():
            revs = self.cq_revisions(cid)
            acc = [r["revision"] for r in revs if r["status"] == "accepted"]
            out.append({"cq": cid, "latest_revision": revs[-1]["revision"] if revs else None,
                        "accepted_revision": acc[-1] if acc else None,
                        "pending_draft": bool(revs) and (not acc or revs[-1]["revision"] > acc[-1])})
        return out

    def accept_cq(self, cq_id: str, revision: int, cq_digest: str, authority=None, *, signature: str | None = None,
                  prev: str | None = None, rationale: str = "", request_id: str,
                  expected_revision: int | None = None) -> dict:
        self._guard(authority, signature)
        cur = next((r for r in self.cq_revisions(cq_id) if r["revision"] == int(revision)), None)
        if cur is None:
            raise ObaiError("not_found", f"no {cq_id} revision {revision}")
        if cur["digest"] != cq_digest:
            raise ObaiError("conflict", "the CQ revision changed since it was shown")
        body = {"cq": {"id": cq_id, "revision": int(revision), "digest": cq_digest}}
        return self._record("cq.accept", body, authority=authority, signature=signature, prev=prev,
                            rationale=rationale or "CQ accepted", request_id=request_id,
                            expected_revision=expected_revision)
