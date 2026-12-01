"""ApplicationService: the one place where business rules live.

The CLI, the HTTP API (and so the Electron shell) and the tests call these
methods. Writes take an expected project revision and a request ID.
Owner-only actions take an OwnerAuthority (see obai.authority).
"""
from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import rdflib
import rdflib.compare

from . import __version__
from . import sources as S
from . import ownerkey
from .authority import AUTHORITY_FIXTURE, AUTHORITY_SIGNED
from .governance import GovernanceMixin
from .corpus import CorpusMixin
from .editing import EditingMixin
from .runs import RunsMixin
from .review import ReviewMixin
from .terms import REFS, TermsMixin, check_languages, check_wellformed
from .workbooks import WorkbooksMixin
from .ops import OpsMixin
from .safeguards import PARTS, SafeguardsMixin
from .views import ViewsMixin
from .docs import DocsMixin
from .publish import PublishMixin
from .benchmark import BenchmarkMixin
from .imports import ImportsMixin
from .provider import RELATIONS, load_prompt
from .turtle import RDF_TYPE, XSD, Writer, iri, lit
from .util import (Clock, FixedClock, ObaiError, check_id, digest, dump_yaml, load_yaml, pretty_json, sha256_bytes,
                   scan_text, sha256_file, unpublishable, utf8)

OWL = "http://www.w3.org/2002/07/owl#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
DCTERMS = "http://purl.org/dc/terms/"
VANN = "http://purl.org/vocab/vann/"
DCT = "http://purl.org/dc/terms/"

IDS_PATH = "src/ids.tsv"
APPROVALS_TSV = "src/approvals.tsv"
ONTOLOGY_OUT = "ontology/core.ttl"
SHAPES_OUT = "ontology/shapes.ttl"
TABLES_OUT = "ontology/tables"  # read-only tables of the approved terms, rewritten by every build (never read back)
QUALITY_OUT = "reports/quality.json"
DATA_ORIGIN = ("Synthetic fixture: original EN/FR text written for OntologyBuilder AI tests. "
               "Vocabulary candidates come from the recorded provider (hand-authored, not model output).")

GOV_PROPS = ["governanceStatus", "approvedBy", "approvalAuthority", "approvalDate", "approvalEvent",
             "evidenceSource", "proposalRevision", "introducedIn", "translationStatus", "designRevision"]
RELEASE_EVENT_TYPES = {"orsd.accept", "cq.accept", "design.approve", "proposal.approve", "term.deprecate"}
GOV_LABELS_FR = {"governanceStatus": "statut de gouvernance", "approvedBy": "approuvé par",
                 "approvalAuthority": "autorité d'approbation", "approvalDate": "date d'approbation",
                 "approvalEvent": "événement d'approbation", "evidenceSource": "source de preuve",
                 "proposalRevision": "révision de la proposition", "introducedIn": "introduit dans",
                 "translationStatus": "statut de traduction", "designRevision": "révision de la conception",
                 "deprecationNote": "note de dépréciation", "deprecatedIn": "déprécié dans",
                 "deprecationEvent": "événement de dépréciation"}


def _tsv(rows: list[dict], fields: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, delimiter="\t", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    return buf.getvalue().encode("utf-8")


def _read_tsv(store, rel: str) -> list[dict]:
    if not store.exists(rel):
        return []
    return list(csv.DictReader(io.StringIO(store.read_bytes(rel).decode("utf-8")), delimiter="\t"))


def _next_id(existing: list[str], prefix: str, width: int = 4) -> str:
    nums = [int(x.split("-")[-1]) for x in existing if re.match(rf"^{prefix}-\d+$", x)]
    return f"{prefix}-{(max(nums) + 1 if nums else 1):0{width}d}"


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class ApplicationService(GovernanceMixin, ImportsMixin, EditingMixin, CorpusMixin, RunsMixin, ReviewMixin,
                         WorkbooksMixin, OpsMixin, ViewsMixin, DocsMixin, PublishMixin,
                         BenchmarkMixin, SafeguardsMixin, TermsMixin):
    def __init__(self, root: Path | str, clock: Clock | None = None):
        from .store import ProjectStore
        self.store = ProjectStore(Path(root))
        cfg = self.store.project()
        if int(cfg.get("schema_version", 0)) < 3:
            raise ObaiError("unsupported_construct",
                            f"{self.store.root} was made by OntologyBuilder 0.1.0–0.1.7 (project schema "
                            f"{cfg.get('schema_version')}); this version needs schema 3 (event chain). Recreate it.")
        self.clock = clock or (FixedClock() if cfg.get("fixture") else Clock())

    # ======================================================================
    # project
    # ======================================================================
    @staticmethod
    def init_project(root: Path | str, name: str, base_iri: str, owner: str = "Project owner",
                     fixture: bool = False, version: str = "0.1.0", id_prefix: str = "OB",
                     data_origin: str | None = None) -> dict:
        from .store import ProjectStore
        if not base_iri.endswith(("/", "#")):
            raise ObaiError("schema_validation", "base IRI must end with / or #")
        utf8("".join(x for x in (name, owner, data_origin) if x))  # refused before the folder is made
        for text in (name, owner):  # they are in the ontology of every release
            if unpublishable(text):
                raise ObaiError("schema_validation", "the project name or the owner name contains a character that "
                                                     f"cannot be published ({unpublishable(text)})")
        project_id = digest({"fixture": name})[:32] if fixture else uuid.uuid4().hex
        ProjectStore.create(Path(root), {
            "project_id": project_id, "name": name, "base_iri": base_iri, "owner": {"name": owner}, "fixture": bool(fixture),
            "version": version, "id_prefix": id_prefix, "languages": ["en", "fr"],
            "profile": "obai-local-test@1", "app_version": __version__,
            "data_origin": data_origin or "not declared"})
        return {"project": str(Path(root).resolve()), "fixture": bool(fixture), "revision": 0}

    def config(self) -> dict:
        return self.store.project()

    def mutate(self, command, request_id, expected_revision, fn):
        return self.store.mutate(command, request_id, expected_revision, fn)

    # ======================================================================
    # requirements
    # ======================================================================
    @staticmethod
    def _orsd_findings(orsd: dict) -> list[dict]:
        out = []
        consumer = orsd.get("consumer") or {}
        if not consumer.get("id") or not consumer.get("name"):
            out.append({"id": "ORSD-F-CONSUMER", "severity": "error",
                        "message": "The ORSD names no consumer; every mandatory use case needs one."})
        for uc in orsd.get("use_cases", []):
            if not uc.get("cqs"):
                out.append({"id": f"ORSD-F-{uc.get('id')}-CQ", "severity": "error",
                            "message": f"Use case {uc.get('id')} has no competency question."})
        return out

    # ======================================================================
    # sources
    # ======================================================================
    def sources(self) -> list[dict]:
        latest: dict[str, dict] = {}
        for r in S.read_registry(self.store):
            latest[r["source_id"]] = r
        return [latest[k] for k in sorted(latest)]

    def corpus_digest(self) -> str:
        return digest([[r["source_id"], r["revision"], r["sha256"]] for r in self.sources()])

    # ======================================================================
    # design (ODS)
    # ======================================================================
    def submit_design(self, design: dict, *, parent: str | None = None, request_id: str,
                      expected_revision: int | None = None) -> dict:
        orsd = self.orsd()
        if orsd is None:
            raise ObaiError("missing_dependency", "save an ORSD before submitting a design")
        did = check_id(design.get("id"), "design id")
        for key in ("sections", "decisions", "trace"):
            if key not in design:
                raise ObaiError("schema_validation", f"design needs {key}")

        def fn(tx):
            existing = self.store.list("design/revisions", ".yaml")
            revs = [int(Path(p).stem.split("@")[1]) for p in existing if Path(p).stem.startswith(did + "@")]
            rev = max(revs) + 1 if revs else 1
            data = dict(design)
            data.update({"revision": rev, "parent": parent or (f"{did}@{rev - 1}" if rev > 1 else None),
                         "orsd": {"revision": orsd["revision"], "digest": digest(orsd)},
                         "corpus": {"digest": self.corpus_digest()}, "profile": self.config()["profile"],
                         "imports": self.lock_snapshot()})
            tx.write_yaml(f"design/revisions/{did}@{rev}.yaml", data)
            tx.write(f"design/revisions/{did}@{rev}.md", self._render_design(data))
            return {"design": did, "revision": rev, "digest": digest(data), "status": "in_review"}
        return self.mutate("design.submit", request_id, expected_revision, fn)

    @staticmethod
    def _render_design(d: dict) -> str:
        lines = [f"# {d['id']}@{d['revision']} — {d.get('title', {}).get('en', '')}",
                 f"# {d['id']}@{d['revision']} — {d.get('title', {}).get('fr', '')} {{lang=fr}}", "",
                 f"- ORSD revision: {d['orsd']['revision']} (`{d['orsd']['digest'][:12]}`)",
                 f"- Corpus snapshot: `{d['corpus']['digest'][:12]}`", f"- Profile: {d['profile']}",
                 f"- Parent: {d['parent'] or 'none'}", ""]
        for key, sec in d["sections"].items():
            lines.append(f"## {key} {{#{key}}}")
            if isinstance(sec, dict) and ("en" in sec or "fr" in sec):
                lines += [f"- **en**: {sec.get('en', '')}", f"- **fr**: {sec.get('fr', '')}"]
            else:
                lines.append("```yaml\n" + dump_yaml(sec).decode("utf-8") + "```")
            lines.append("")
        lines.append("## Decisions {#decisions}")
        for dec in d["decisions"]:
            lines.append(f"- **{dec['id']}** — {dec['text']['en']} / {dec['text']['fr']}")
        lines.append("\n## Trace {#trace}")
        for t in d["trace"]:
            lines.append(f"- {t['requirement']} → {t['decision']} → {t['cq']}")
        return "\n".join(lines) + "\n"

    def design_revisions(self) -> list[dict]:
        out = []
        events = self.valid_events()
        files = self.store.list("design/revisions", ".yaml")
        files.sort(key=lambda p: (Path(p).stem.split("@")[0], int(Path(p).stem.split("@")[1])))
        for p in files:
            d = self.store.read_yaml(p)
            dg = digest(d)
            approved = any(e["type"] == "design.approve" and e["design"]["digest"] == dg for e in events)
            out.append({"design": d["id"], "revision": d["revision"], "digest": dg,
                        "status": "approved" if approved else "in_review"})
        return out

    def approved_design(self) -> dict | None:
        approved = [d for d in self.design_revisions() if d["status"] == "approved"]
        return approved[-1] if approved else None

    def approve_design(self, design_id: str, revision: int, design_digest: str, authority=None, *,
                       signature: str | None = None, prev: str | None = None, rationale: str, request_id: str,
                       expected_revision: int | None = None) -> dict:
        """Owner decision over an exact design revision, which must build on the accepted ORSD."""
        self._guard(authority, signature)
        cur = next((d for d in self.design_revisions() if d["design"] == design_id and d["revision"] == revision), None)
        if cur is None:
            raise ObaiError("not_found", f"no design {design_id}@{revision}")
        if cur["digest"] != design_digest:
            raise ObaiError("conflict", "the design changed since it was shown; review the new digest",
                            {"shown": design_digest, "current": cur["digest"]})
        d = self.store.read_yaml(f"design/revisions/{design_id}@{revision}.yaml")
        acc = self.accepted_orsd()
        if acc is None or digest(acc) != d["orsd"]["digest"]:
            raise ObaiError("missing_dependency", "the design must build on the owner-accepted ORSD revision; "
                                                  "accept the ORSD first (or resubmit the design against it)")
        body = {"design": {"id": design_id, "revision": int(revision), "digest": design_digest}}
        res = self._record("design.approve", body, authority=authority, signature=signature, prev=prev,
                           rationale=rationale, request_id=request_id, expected_revision=expected_revision)
        return {**res, "design": f"{design_id}@{revision}", "status": "approved"}

    # ======================================================================
    # extraction and proposals
    # ======================================================================
    def run_extraction(self, provider, *, prompt_version: str = "term-extraction@1", request_id: str,
                       expected_revision: int | None = None, budget_usd: float | None = None,
                       price_override: dict | None = None) -> dict:
        """Plan, run and merge one extraction stage (see obai.runs). A replayed request ID returns its result."""
        prior = self.store.read_yaml(f"meta/requests/{request_id}.json")
        if prior is not None and prior.get("command") == "extract.run":
            return prior["result"]["summary"]
        res = self.start_run(provider, prompt_version=prompt_version, budget_usd=budget_usd,
                             price_override=price_override, request_id=request_id,
                             expected_revision=expected_revision)
        if res.get("status") != "merged":
            return res
        m = res["merged"]
        return {"run": res["run"], "created": m["created"], "revised": m["revised"], "reused": m["reused"],
                "unresolved": len(m["unresolved"]), "findings": m["findings"], "passages": res["passages"],
                "withheld": res["withheld"], "cost": res["cost"], "status": "merged",
                "plan": {"provider": res["provider"]}}

    @staticmethod
    def _rev_hash(payload: dict, evidence: list) -> str:
        return digest({"payload": payload, "evidence": sorted(evidence, key=lambda e: json.dumps(e, sort_keys=True))})

    def _add_revision(self, prop: dict, payload: dict, evidence: list, origin: dict) -> None:
        rev = len(prop["revisions"]) + 1
        prop["revisions"].append({"revision": rev, "payload": payload, "evidence": evidence, "origin": origin,
                                  "hash": self._rev_hash(payload, evidence)})

    def _load_proposals(self) -> list[dict]:
        return [self.store.read_yaml(p) for p in self.store.list("src/proposals", ".yaml")]

    def propose_term(self, payload: dict, *, evidence: list[dict] | None = None, group: str = "terms/core",
                     by: str = "caller", request_id: str, expected_revision: int | None = None) -> dict:
        """Author a proposal directly (owner, editor or agent). It stays proposed until the owner approves.

        payload: kind (class|object_property), name, labels, definitions, optional translation, parent,
        domain, range (proposal IDs or IRIs declared in a locked import).
        evidence: [{"source": "SRC-001", "block": n, "relation": "supports|contradicts|context"}].
        """
        for k in ("kind", "name", "labels", "definitions"):
            if not isinstance(payload, dict) or k not in payload:
                raise ObaiError("schema_validation", f"a proposal needs {k}")
        if payload["kind"] not in ("class", "object_property"):
            raise ObaiError("unsupported_construct", "increment B proposes classes and object properties only")
        check_wellformed(payload, self.proposal_kinds())
        check_languages(payload)
        if not {"en"} <= set(payload["labels"]):
            raise ObaiError("schema_validation", "labels need at least en")
        evs = self._anchored(evidence)
        names = {p["revisions"][-1]["payload"]["name"] for p in self._load_proposals()}
        if payload["name"] in names:
            raise ObaiError("conflict", f"a proposal named {payload['name']} exists; revise it instead")

        def fn(tx):
            pid = _next_id([p["id"] for p in self._load_proposals()], "P")
            prop = {"id": pid, "group": group, "revisions": []}
            clean = {k: payload[k] for k in ("kind", "name", "labels", "definitions", "translation", "parent",
                                             "domain", "range") if payload.get(k) is not None}
            clean.setdefault("translation", {})
            self._add_revision(prop, clean, evs, {"manual": by})
            tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
            return {"proposal": pid, "revision": 1, "status": "proposed"}
        return self.mutate("proposal.add", request_id, expected_revision, fn)

    def _anchored(self, evidence: list[dict] | None) -> list[dict]:
        """Evidence as it is stored: an anchor to each passage, never its text."""
        rows = {r["source_id"]: r for r in self.sources()}
        evs = []
        for ev in evidence or []:
            if not isinstance(ev, dict) or not isinstance(ev.get("source"), str) or type(ev.get("block")) is not int:
                raise ObaiError("schema_validation", "evidence: each passage needs a source and a block number")
            if ev.get("relation", "supports") not in RELATIONS:
                raise ObaiError("schema_validation", f"evidence: the relation is one of {', '.join(sorted(RELATIONS))}")
            r = rows.get(ev["source"])
            if r is None:
                raise ObaiError("not_found", f"no source {ev['source']}")
            block = next((b for b in self._blocks(r["source_id"], int(r["revision"])) if b["block"] == ev["block"]), None)
            if block is None:
                raise ObaiError("not_found", f"{ev['source']} has no block {ev['block']}")
            evs.append({"anchor": S.anchor_for(r["source_id"], int(r["revision"]), r["sha256"], block),
                        "relation": ev.get("relation", "supports"), "kind": "documented",
                        "quote_policy": "private-pointer" if S.is_restricted(r) else "quote-internal"})
        return evs

    def revise_proposal(self, pid: str, changes: dict, *, by: str = "caller", request_id: str,
                        expected_revision: int | None = None) -> dict:
        """Propose a new revision (any caller may propose; only the owner approves). An empty parent, domain or
        range removes that link. None removes the text of one language, or the whole translation."""
        allowed = {"labels", "definitions", "translation", "domain", "range", "parent"}
        if not set(changes) <= allowed:
            raise ObaiError("unsupported_construct", f"increment A can revise only {sorted(allowed)}")
        check_id(pid, "proposal id")
        prop = self.store.read_yaml(f"src/proposals/{pid}.yaml")
        if prop is None:
            raise ObaiError("not_found", f"no proposal {pid}")

        def fn(tx):
            last = prop["revisions"][-1]
            payload = json.loads(json.dumps(last["payload"]))
            for k, v in changes.items():
                if k in REFS and v in (None, ""):
                    payload.pop(k, None)
                elif k == "translation" and v is None:
                    payload[k] = {}
                elif isinstance(v, dict):
                    old = payload.get(k) if isinstance(payload.get(k), dict) else {}
                    payload[k] = {lang: text for lang, text in {**old, **v}.items() if text is not None}
                else:
                    payload[k] = v
            check_languages(changes)
            check_wellformed(payload, self.proposal_kinds(), tuple(changes))  # what is changed now, not older content
            if self._rev_hash(payload, last["evidence"]) == last["hash"]:
                return {"proposal": pid, "revision": last["revision"], "status": "unchanged"}
            self._add_revision(prop, payload, last["evidence"], {"edit": by})
            tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
            return {"proposal": pid, "revision": prop["revisions"][-1]["revision"], "status": "proposed"}
        return self.mutate("proposal.revise", request_id, expected_revision, fn)

    # ======================================================================
    # review and approval
    # ======================================================================
    def proposal_states(self) -> list[dict]:
        """Status by replay: proposed, approved, changed-after-approval, rejected (this payload was rejected by
        the owner), superseded (split or merged away), deprecated (approved term flagged by the owner)."""
        ctx = self._state_context()
        return [self._state_row(p, ctx) for p in self._load_proposals()]

    def _state_context(self) -> dict:
        """Everything a proposal's status depends on besides its own file (events, notes, minted IDs)."""
        events = self.valid_events()
        approved: dict[str, dict] = {}
        for e in events:
            if e["type"] == "proposal.approve":
                for m in e["members"]:
                    approved[m["proposal"]] = {**m, "event": e["id"], "reviewer": e["reviewer"], "time": e["time"]}
        notes: dict[str, list] = {}
        for n in self.notes():
            notes.setdefault(n["proposal"], []).append(n)
        return {"approved": approved, "rejected": self._rejected_payloads(events),
                "deprecated": {e["term"]["proposal"]: e for e in events if e["type"] == "term.deprecate"},
                "minted": {r["proposal"]: r for r in self.ids()}, "notes": notes}

    def _state_row(self, p: dict, ctx: dict) -> dict:
        from .review import payload_hash
        approved, rejected, deprecated = ctx["approved"], ctx["rejected"], ctx["deprecated"]
        minted, notes = ctx["minted"], ctx["notes"]
        last = p["revisions"][-1]
        a = approved.get(p["id"])
        if p["id"] in deprecated:
            status = "deprecated"
        elif a is not None and a["revision"] == last["revision"]:
            status = "approved"
        elif p.get("identity"):
            status = "superseded"
        elif payload_hash(last["payload"]) in rejected.get(p["id"], set()):
            status = "rejected"
        elif a is not None:
            status = "changed-after-approval"
        else:
            status = "proposed"
        mine = [n for n in notes.get(p["id"], []) if n["hash"] == last["hash"]]
        return {"proposal": p["id"], "group": p["group"], "name": last["payload"]["name"],
                    "kind": last["payload"]["kind"], "latest_revision": last["revision"], "latest_hash": last["hash"],
                    "approved_revision": a["revision"] if a else None, "status": status,
                    "term_id": minted.get(p["id"], {}).get("id"), "labels": last["payload"]["labels"],
                    "identity": p.get("identity"),
                    "notes": len(notes.get(p["id"], [])),
                    "changes_requested": any(n["type"] == "request_changes" for n in mine),
                    "recommended": sorted({n["value"] for n in mine if n["type"] == "recommend"}),
                    "replacement": (deprecated.get(p["id"]) or {}).get("replacement")}

    def group_view(self, group: str) -> dict:
        """The frozen view an owner approves: pending members with exact revisions and hashes."""
        design = self.approved_design()
        members = [{"proposal": st["proposal"], "revision": st["latest_revision"], "hash": st["latest_hash"]}
                   for st in self.proposal_states() if st["group"] == group
                   and st["status"] in ("proposed", "changed-after-approval")]
        view = {"group": group, "design": design, "members": members, "mint": self.mint_plan(members)}
        view["approval_digest"] = digest({"group": group, "design": design["digest"] if design else None,
                                          "members": members, "mint": view["mint"]})
        view["problems"] = self.member_problems(members)  # why it cannot be approved yet; not part of what is signed
        return view

    def approve_group(self, group: str, members: list[dict], design_digest: str, authority=None, *,
                      signature: str | None = None, prev: str | None = None, rationale: str, request_id: str,
                      expected_revision: int | None = None) -> dict:
        """Owner decision over the exact members shown; the signed statement also fixes the minted IDs."""
        self._guard(authority, signature)
        design = self.approved_design()
        if design is None:
            raise ObaiError("missing_dependency", "approve a design revision before approving terms")
        if design["digest"] != design_digest:
            raise ObaiError("conflict", "approval was prepared against a different design revision")
        view = self.group_view(group)
        shown = self._members(members)
        if not shown:
            raise ObaiError("invalid_request", "no members to approve")
        if shown != view["members"]:
            changed = [m for m in view["members"] if m not in shown] + [m for m in shown if m not in view["members"]]
            raise ObaiError("conflict", "the group changed since it was shown; nothing was approved",
                            {"changed": changed})
        self.require_complete(shown)
        props = {p["id"]: p for p in self._load_proposals()}
        body = {"group": group,
                "design": {"id": design["design"], "revision": design["revision"], "digest": design["digest"]},
                "members": shown, "minted": view["mint"]}

        def after(tx, event):
            ids = self.ids() + [{"id": m["id"], "kind": props[m["proposal"]]["revisions"][0]["payload"]["kind"],
                                 "proposal": m["proposal"], "first_version": m["first_version"]} for m in event["minted"]]
            tx.write(IDS_PATH, _tsv(ids, ["id", "kind", "proposal", "first_version"]))  # projection only
            return {"approved": [m["proposal"] for m in shown], "minted": event["minted"]}
        return self._record("proposal.approve", body, authority=authority, signature=signature, prev=prev,
                            rationale=rationale, request_id=request_id, expected_revision=expected_revision,
                            after=after)

    @staticmethod
    def _is_external_ref(ref: str) -> bool:
        return ref.startswith(("http://", "https://"))

    # ======================================================================
    # deterministic build
    # ======================================================================
    def _approved_terms(self) -> list[dict]:
        problems = self.event_problems()
        if problems:
            raise ObaiError("policy_denied", "approval events failed verification; build stopped", problems)
        events = self.events()
        props = {p["id"]: p for p in self._load_proposals()}
        minted = {r["proposal"]: r for r in self.ids()}
        approval: dict[str, tuple[dict, dict]] = {}
        for e in events:
            if e["type"] == "proposal.approve":
                for m in e["members"]:
                    approval[m["proposal"]] = (m, e)
        terms = []
        for pid in sorted(approval):
            m, e = approval[pid]
            rev = props[pid]["revisions"][m["revision"] - 1]
            if rev["hash"] != m["hash"]:
                raise ObaiError("conflict", f"{pid}@{m['revision']} no longer matches its approval hash")
            terms.append({"proposal": pid, "revision": m["revision"], "payload": rev["payload"],
                          "evidence": rev["evidence"], "event": e, "id": minted[pid]["id"],
                          "first_version": minted[pid]["first_version"]})
        return terms

    def term_iri(self, pid: str) -> str | None:
        row = next((r for r in self.ids() if r["proposal"] == pid), None)
        return self.config()["base_iri"] + row["id"] if row else None

    def build(self) -> dict:
        cfg = self.config()
        problems = self.event_problems()
        if problems:
            raise ObaiError("policy_denied", "approval events failed verification; build stopped", problems)
        design = self.approved_design()
        if design is None:
            raise ObaiError("missing_dependency", "no approved design revision")
        imp = self.import_problems()
        if imp:
            raise ObaiError("missing_dependency", "import lock problem; build stopped", imp)
        base, ver = cfg["base_iri"], cfg["version"]
        gov = base + "gov/"
        onto = base + "ontology/core"
        terms = self._approved_terms()
        iri_of = {t["proposal"]: base + t["id"] for t in terms}
        deprecated = self._deprecations()
        T: set[tuple] = set()
        add = lambda s, p, o: T.add((s, p, o))  # noqa: E731
        add(onto, RDF_TYPE, iri(OWL + "Ontology"))
        add(onto, OWL + "versionIRI", iri(f"{base}{ver}/core"))
        add(onto, OWL + "versionInfo", lit(ver))
        add(onto, RDFS + "label", lit(f"{cfg['name']} — core", "en"))
        add(onto, RDFS + "label", lit(f"{cfg['name']} — noyau", "fr"))
        add(onto, gov + "designRevision", lit(f"{design['design']}@{design['revision']} sha256:{design['digest']}"))
        meta = self.publication_metadata()
        if meta:  # publication metadata: licence, title, description, creators, prior version
            add(onto, DCTERMS + "license", iri(meta["licence"]["iri"]))
            for lang, text in sorted(meta["title"].items()):
                add(onto, DCTERMS + "title", lit(text, lang))
            for lang, text in sorted(meta.get("description", {}).items()):
                add(onto, DCTERMS + "description", lit(text, lang))
            for c in meta["creators"]:
                add(onto, DCTERMS + "creator", iri(c["orcid"]) if c.get("orcid") else lit(c["name"]))
            parent = self.parent_release(ver)
            if parent:
                add(onto, OWL + "priorVersion", iri(f"{base}{parent}/core"))
            for p in ("license", "title", "description", "creator"):
                add(DCTERMS + p, RDF_TYPE, iri(OWL + "AnnotationProperty"))
            add(onto, VANN + "preferredNamespacePrefix", lit(cfg.get("id_prefix", "ob").lower()))
            add(onto, VANN + "preferredNamespaceUri", lit(base))
            for p in ("preferredNamespacePrefix", "preferredNamespaceUri"):
                add(VANN + p, RDF_TYPE, iri(OWL + "AnnotationProperty"))
        for e in self.lock():
            add(onto, OWL + "imports", iri(e["version_iri"] or e["ontology_iri"]))
        add(SKOS + "definition", RDF_TYPE, iri(OWL + "AnnotationProperty"))  # OWL 2 DL: declare it
        for gp in GOV_PROPS:
            add(gov + gp, RDF_TYPE, iri(OWL + "AnnotationProperty"))
            add(gov + gp, RDFS + "label", lit(re.sub(r"(?<!^)([A-Z])", r" \1", gp).lower(), "en"))
            add(gov + gp, RDFS + "label", lit(GOV_LABELS_FR[gp], "fr"))
        for t in terms:
            s, pl, e = base + t["id"], t["payload"], t["event"]
            add(s, RDF_TYPE, iri(OWL + ("Class" if pl["kind"] == "class" else "ObjectProperty")))
            add(s, RDFS + "isDefinedBy", iri(onto))
            for lang, text in pl["labels"].items():
                add(s, RDFS + "label", lit(text, lang))
            for lang, text in pl["definitions"].items():
                add(s, SKOS + "definition", lit(text, lang))
            parent_pred = RDFS + ("subClassOf" if pl["kind"] == "class" else "subPropertyOf")
            for ref, pred in (("domain", RDFS + "domain"), ("range", RDFS + "range"), ("parent", parent_pred)):
                if pl.get(ref):
                    target = pl[ref] if self._is_external_ref(pl[ref]) else iri_of.get(pl[ref])
                    if target is None:
                        raise ObaiError("missing_dependency", f"{t['proposal']} {ref} is not approved")
                    add(s, pred, iri(target))
            dep = deprecated.get(t["id"])
            if dep:  # flagged, never removed: consumers see the note and the replacement
                add(s, OWL + "deprecated", lit("true", datatype=XSD + "boolean"))
                add(s, gov + "governanceStatus", lit("deprecated"))
                add(s, gov + "deprecationNote", lit(dep["note"], "en"))
                add(s, gov + "deprecatedIn", lit(dep["version"]))
                add(s, gov + "deprecationEvent", lit(dep["id"]))
                if dep["replacement"]:
                    add(s, DCTERMS + "isReplacedBy", iri(base + dep["replacement"]))
            else:
                add(s, gov + "governanceStatus", lit("approved"))
            add(s, gov + "approvedBy", lit(e["reviewer"]["name"]))
            add(s, gov + "approvalAuthority", lit(e["reviewer"]["authority"]))
            add(s, gov + "approvalDate", lit(e["time"][:10], datatype=XSD + "date"))
            add(s, gov + "approvalEvent", lit(e["id"]))
            add(s, gov + "proposalRevision", lit(f"{t['proposal']}@{t['revision']}"))
            add(s, gov + "introducedIn", lit(t["first_version"]))
            for lang, st in sorted((pl.get("translation") or {}).items()):
                add(s, gov + "translationStatus", lit(f"{lang}:{st}"))
            for ev in t["evidence"]:  # logical source IDs only: never paths or passages
                add(s, gov + "evidenceSource", lit(f"{ev['anchor']['source']}@{ev['anchor']['revision']}"))
        if deprecated:
            for gp in ("deprecationNote", "deprecatedIn", "deprecationEvent"):
                add(gov + gp, RDF_TYPE, iri(OWL + "AnnotationProperty"))
                add(gov + gp, RDFS + "label", lit(re.sub(r"(?<!^)([A-Z])", r" \1", gp).lower(), "en"))
                add(gov + gp, RDFS + "label", lit(GOV_LABELS_FR[gp], "fr"))
            add(DCTERMS + "isReplacedBy", RDF_TYPE, iri(OWL + "AnnotationProperty"))
        prefixes = {"owl": OWL, "rdfs": RDFS, "skos": SKOS, "xsd": XSD, "gov": gov, "ob": base}
        if deprecated or meta:
            prefixes["dcterms"] = DCTERMS
        if meta:
            prefixes["vann"] = VANN
        writer = Writer(prefixes)
        ttl = writer.serialize(T, first_subject=onto)
        # Self-check: the canonical text parses back to an isomorphic graph.
        try:
            g1 = rdflib.Graph().parse(data=ttl.decode("utf-8"), format="turtle")
        except Exception:  # noqa: BLE001 - approved with an older version; what is listed before an approval explains it
            raise ObaiError("conflict", "the ontology cannot be read back; build stopped" + self._unusable(terms)) from None
        g2 = rdflib.Graph()
        for s, p, o in T:
            g2.add((rdflib.URIRef(s), rdflib.URIRef(p),
                    rdflib.URIRef(o[1]) if o[0] == "iri" else
                    rdflib.Literal(o[1], lang=o[2] or None, datatype=rdflib.URIRef(o[3]) if o[3] else None)))
        if not rdflib.compare.isomorphic(g1, g2):
            raise ObaiError("conflict", "canonical Turtle does not round-trip; build stopped")
        _atomic_write(self.store.path(ONTOLOGY_OUT), ttl)
        from .quality import shapes_bytes
        _atomic_write(self.store.path(SHAPES_OUT), shapes_bytes(self, sorted(base + t["id"] for t in terms)))
        for name, data in self._term_tables(terms, iri_of, deprecated).items():
            _atomic_write(self.store.path(f"{TABLES_OUT}/{name}"), data)
        pending = [s for s in self.proposal_states()  # what the release does not include (a deprecated term is in it)
                   if s["status"] != "approved" and not (s["status"] == "deprecated"
                                                         and s["approved_revision"] == s["latest_revision"])]
        return {"ontology": ONTOLOGY_OUT, "graph_digest": sha256_bytes(ttl), "triples": len(T),
                "approved_terms": len(terms), "pending_excluded": [p["proposal"] for p in pending],
                "design": f"{design['design']}@{design['revision']}"}

    @staticmethod
    def _unusable(terms: list[dict]) -> str:
        """Names the approved terms that no release can contain, and the way out."""
        from .terms import explain, release_problems
        found = [f"{t['id']} ({t['proposal']}): {explain(p)}" for t in terms
                 for p in release_problems(t["payload"], [True], [], {})
                 if p["code"] in ("character", "language", "translation")]
        return f": {'; '.join(found[:10])}. Correct these terms, then approve them again" if found else ""

    @staticmethod
    def _term_tables(terms: list[dict], iri_of: dict[str, str], deprecated: dict) -> dict[str, bytes]:
        """classes.tsv, properties.tsv and labels.tsv of the approved terms, for reading and for git diffs.
        Proposals and signed approval events stay the only source (BACKLOG 4): nothing reads these files back."""
        rows: dict[str, list[dict]] = {"class": [], "object_property": []}
        texts = []
        for t in sorted(terms, key=lambda t: t["id"]):
            pl = t["payload"]
            status = "deprecated" if t["id"] in deprecated else "approved"
            rows[pl["kind"]].append({
                "id": t["id"], "name": pl["name"], "status": status, "first_version": t["first_version"],
                "proposal": f"{t['proposal']}@{t['revision']}", "event": t["event"]["id"],
                **{ref: iri_of.get(pl[ref], pl[ref]) for ref in ("parent", "domain", "range") if pl.get(ref)}})
            texts += [{"id": t["id"], "lang": lang, "kind": kind, "text": text, "status": status}
                      for field, kind in (("labels", "label"), ("definitions", "definition"))
                      for lang, text in sorted(pl[field].items())]
        common = ["id", "name", "status", "first_version", "parent"]
        return {"classes.tsv": _tsv(rows["class"], [*common, "proposal", "event"]),
                "properties.tsv": _tsv(rows["object_property"], [*common, "domain", "range", "proposal", "event"]),
                "labels.tsv": _tsv(texts, ["id", "lang", "kind", "text", "status"])}

    # ======================================================================
    # competency questions (exact oracle)
    # ======================================================================
    def _bindings(self, cq: dict) -> dict[str, str | None]:
        return {name: self.term_iri(pid) for name, pid in cq["bindings"].items()}

    @staticmethod
    def materialize(template: str, bindings: dict[str, str | None]) -> str | None:
        if any(v is None for v in bindings.values()):
            return None
        out = template
        for name, value in bindings.items():
            out = out.replace("{{" + name + "}}", f"<{value}>")
        return out

    def release_graph(self) -> str:
        """The graph the gate checks and the release ships: the built module plus locked imports."""
        return self.store.read_bytes(ONTOLOGY_OUT).decode("utf-8") + "".join(
            "\n" + t for t in self.locked_import_texts())

    def check(self, inject: str = "") -> dict:
        """Run the full quality gate. `inject` is extra Turtle for defect-injection tests only."""
        ttl = self.store.path(ONTOLOGY_OUT)
        if not ttl.exists():
            raise ObaiError("missing_dependency", "run obai build first")
        ontology = ttl.read_text(encoding="utf-8")
        registered = self.available_sources()
        acc = self.accepted_orsd()
        report = {"cqs": [], "ok": True, "orsd_findings": self._orsd_findings(acc or self.orsd() or {}),
                  "orsd_accepted": acc["revision"] if acc else None, "cq_status": self.cq_status()}
        if acc is None:
            report["ok"] = False
        design = self.approved_design()
        if acc is not None and design is not None:
            d = self.store.read_yaml(f"design/revisions/{design['design']}@{design['revision']}.yaml")
            if d["orsd"]["digest"] != digest(acc):
                report["design_orsd_mismatch"] = (f"the approved design {design['design']}@{design['revision']} builds on "
                                                  f"ORSD r{d['orsd']['revision']}, but the accepted ORSD is "
                                                  f"r{acc['revision']}; approve a design revision built on it")
                report["ok"] = False
        for st in report["cq_status"]:
            if st["accepted_revision"] is None:
                report["ok"] = False  # an unaccepted CQ cannot serve as a test oracle
        for content in self.accepted_cqs():
            cq, cid = content["cq"], content["id"]
            b = self._bindings(cq)
            query = self.materialize(content["query"], b)
            results = []
            for sc in cq["scenarios"]:
                missing = sorted((set(cq.get("requires_sources", [])) - registered) |
                                 set(sc.get("simulate_missing_sources", [])))
                if query is None:
                    res = {"status": "draft_stub", "rows": None, "detail": "a bound term is not approved yet"}
                elif missing:
                    res = {"status": "blocked_missing_data", "rows": None,
                           "detail": f"source coverage unknown: {', '.join(missing)} unavailable or changed; zero rows would not "
                                     f"establish zero dependencies"}
                else:
                    fx = self.materialize(content["fixtures"][sc["fixture"]], b)
                    res = run_oracle(ontology, fx, query, cq["oracle"], sc["expect"])
                ok = res["status"] == sc.get("expect_status", "passed") and not res.get("not_run")
                results.append({"scenario": sc["id"], "role": sc.get("role", "positive"),
                                "expected_status": sc.get("expect_status", "passed"), **res, "check_ok": ok})
                report["ok"] &= ok
            report["cqs"].append({"cq": cid, "revision": content["revision"], "query": query, "scenarios": results})
        from . import quality
        fixtures = []
        for content in self.accepted_cqs():
            b = self._bindings(content["cq"])
            for sc in content["cq"]["scenarios"]:
                if sc.get("fixture") and sc.get("role", "positive") == "positive" and \
                        sc.get("expect_status", "passed") == "passed" and None not in b.values():
                    fixtures.append(self.materialize(content["fixtures"][sc["fixture"]], b))
        terms = [self.config()["base_iri"] + r["id"] for r in self.ids()]
        graph = self.release_graph()
        gate = quality.run_gate(self, graph, terms, report, inject=inject, fixtures=fixtures,
                                import_problems=self.import_problems(),
                                baseline_results=self.baseline_query_results(graph + "\n" + inject))
        report["gate"] = gate
        report["ok"] = bool(report["ok"] and gate["ok"])
        _atomic_write(self.store.path(QUALITY_OUT), pretty_json(report))
        return report

    # ======================================================================
    # release bundle
    # ======================================================================
    def set_version(self, version: str, *, request_id: str, expected_revision: int | None = None) -> dict:
        """Set the version the next release will carry (must be newer than every existing release)."""
        if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", version):
            raise ObaiError("schema_validation", "version must look like 1.2.3")
        if any(_version_key(v) >= _version_key(version) for v in self.releases()):
            raise ObaiError("conflict", f"version {version} is not newer than every existing release")

        def fn(tx):
            cfg = tx.read_yaml("project.yaml")
            old = cfg["version"]
            cfg["version"] = version
            tx.write_yaml("project.yaml", cfg)
            return {"version": version, "previous": old}
        return self.mutate("version.set", request_id, expected_revision, fn)

    def set_reasoner_timeout(self, seconds: int, *, request_id: str, expected_revision: int | None = None) -> dict:
        """Seconds each reasoner or profile check may take on this project (a large ontology needs more)."""
        if not 10 <= int(seconds) <= 7200:
            raise ObaiError("schema_validation", "the reasoner time limit must be between 10 and 7200 seconds")

        def fn(tx):
            cfg = tx.read_yaml("project.yaml")
            old = cfg.get("reasoner_timeout_s")
            cfg["reasoner_timeout_s"] = int(seconds)
            tx.write_yaml("project.yaml", cfg)
            return {"reasoner_timeout_s": int(seconds), "previous": old}
        return self.mutate("reasoner.timeout", request_id, expected_revision, fn)

    def releases(self) -> list[str]:
        d = self.store.path("releases")
        vers = [p.name for p in d.iterdir() if p.is_dir() and (p / "manifest.json").exists()] if d.is_dir() else []
        return sorted(vers, key=_version_key)

    def parent_release(self, version: str) -> str | None:
        older = [v for v in self.releases() if _version_key(v) < _version_key(version)]
        return older[-1] if older else None

    def _check_descent(self, parent: str | None) -> None:
        """The event history must extend the one recorded by the previous release (no truncation/rewrite)."""
        if parent is None:
            return
        m = json.loads(self.store.read_bytes(f"releases/{parent}/manifest.json"))
        chain = m.get("event_chain") or {"head": "genesis", "length": 0}
        hs = self._event_hashes()
        n = chain["length"]
        if n and (len(hs) < n or hs[n - 1] != chain["head"]):
            raise ObaiError("conflict", f"the event history no longer contains the history released in {parent} "
                                        "(events removed or rewritten); release blocked", chain)

    def prepare_release(self) -> dict:
        with self.store.frozen() as start:  # compared again, under the same lock, when the bundle is moved into place
            lock = self.lock()
        cfg = self.config()
        version = cfg["version"]
        parent = self.parent_release(version)
        before = self.safeguards_state()
        self._check_descent(parent)
        meta = self.publication_metadata()
        if not meta or not meta.get("licence"):
            raise ObaiError("policy_denied", "choose the ontology's licence and creators before releasing "
                                             "(obai publish metadata FILE, or Publish → Metadata)", {"metadata": "missing"})
        build = self.build()
        report = self.check()
        if not report["ok"]:
            raise ObaiError("conflict", "quality checks failed; release blocked", report)
        design = self.approved_design()
        orsd = self.accepted_orsd()
        from .quality import shapes_bytes
        files: dict[str, bytes] = {
            "ontology/core.ttl": self.store.read_bytes(ONTOLOGY_OUT),  # compared with the build's digest below
            # made again as the gate does, not read: another build could have replaced the file meanwhile
            "ontology/shapes.ttl": shapes_bytes(self, sorted(cfg["base_iri"] + r["id"] for r in self.ids()))}
        formats = self.serializations(files["ontology/core.ttl"])
        files.update({f"ontology/{k}": v for k, v in formats.items()})
        docs = self.widoco_docs(files["ontology/core.ttl"], formats, version, parent)
        if docs["status"] != "pass":
            raise ObaiError("missing_dependency", f"bilingual documentation {docs['status']}: {docs['detail']}; "
                                                  "release blocked", {"check": "QA-DOCS-01"})
        problems = self.docs_problems(docs["files"])
        if problems:
            raise ObaiError("conflict", "documentation would load remote resources or lacks a language", problems)
        files.update(docs["files"])
        pinned = {x["file"]: x["sha256"] for e in lock for x in (e, *e.get("companions", []))}
        for name in pinned:
            files[name] = self.store.read_bytes(name)
        if lock:
            files["catalog-v001.xml"] = self.catalog_xml()
        expected = {}
        accepted_cqs = self.accepted_cqs()
        for content in accepted_cqs:
            cq, cid = content["cq"], content["id"]
            b = self._bindings(cq)
            files[f"queries/{cid}.rq"] = self.materialize(content["query"], b).encode("utf-8")
            scen = []
            for sc in cq["scenarios"]:
                entry = {"scenario": sc["id"], "role": sc.get("role", "positive"),
                         "expect_status": sc.get("expect_status", "passed"), "expect": sc["expect"],
                         "question": cq["question"]}
                if sc.get("simulate_missing_sources"):
                    entry["fixture"] = None
                    entry["note"] = "absent-data case: no fixture; the answer is unknown, not zero"
                else:
                    entry["fixture"] = f"fixtures/{cid}/{sc['fixture']}"
                    files[entry["fixture"]] = self.materialize(content["fixtures"][sc["fixture"]], b).encode("utf-8")
                scen.append(entry)
            expected[cid] = {"oracle": cq["oracle"], "scenarios": scen}
            files[f"expected/{cid}.json"] = pretty_json(expected[cid])
        compat = None
        if parent:
            from .compat import compare
            from .quality import reasoner_timeout
            compat = compare(self.store.folder(f"releases/{parent}"), files["ontology/core.ttl"].decode("utf-8"),
                             cfg["base_iri"], imports=self.locked_import_texts(),
                             shapes=files["ontology/shapes.ttl"].decode("utf-8"), timeout=reasoner_timeout(cfg))
            if compat["inferred"] != "ok":  # fail closed, as the gate does: a missed breaking change must not ship,
                # and the bundle must not depend on how fast this Mac is
                raise ObaiError("conflict", f"the inferred comparison with {parent} is "
                                            f"{compat['inferred'].replace('_', ' ')}; release blocked. To allow more "
                                            "time: obai reasoner-timeout set SECONDS", compat)
            files["compatibility.json"] = pretty_json(compat)
            note = self.store.path(f"docs/migrations/{version}.md")
            if compat["classification"] == "breaking":
                if not note.exists():
                    raise ObaiError("conflict", f"breaking changes since {parent}: write a consumer migration note in "
                                                f"docs/migrations/{version}.md before releasing", compat)
                files["MIGRATION.md"] = note.read_bytes()
        # Last of the checks, so one signature at the end covers the rights, the rules and the migration note.
        if self.require_safeguards(PARTS, "a release") != before:
            raise ObaiError("conflict", "source rights, quality rules or migration notes changed during the release; "
                                        "run it again")
        # Only the decisions a release rests on are public: requirements, design, approvals and deprecations.
        # Rejections, workbook applications, run budgets and publication targets stay in the private event log.
        events = [e for e in self.events() if e["type"] in RELEASE_EVENT_TYPES]
        authorities = sorted({e["reviewer"]["authority"] for e in events})
        key = self.owner_key()
        signed = [{"event": e["id"], "statement": self._event_statement(e).decode("utf-8"), "signature": e["signature"]}
                  for e in events if e["reviewer"]["authority"] == AUTHORITY_SIGNED]
        keys, history = self.owner_keys(), {}
        if len(keys) > 1:  # only after a handover: what a consumer needs to check each signature against its key
            handovers = {e["id"]: e for e in self.valid_events() if e["type"] == "owner.handover"}
            history = {"owner_keys": [{k: x[k] for k in ("public_key", "fingerprint", "origin", "event")} for x in keys],
                       "handovers": [{"event": x["event"],
                                      "statement": self._event_statement(handovers[x["event"]]).decode("utf-8"),
                                      "signature": handovers[x["event"]]["signature"],
                                      "new_key_signature": handovers[x["event"]]["new_key_signature"]}
                                     for x in keys[1:]]}
        files["approvals/approvals.json"] = pretty_json({
            **history,
            "owner_key": {k: key[k] for k in ("public_key", "fingerprint", "origin")} if key else None,
            "signed_approvals": signed,
            "unsigned_approvals": [{"event": e["id"], "authority": e["reviewer"]["authority"]}
                                   for e in events if e["reviewer"]["authority"] != AUTHORITY_SIGNED]})
        fixture_notice = ("Approvals in this bundle were made by the scripted fixture owner (test-fixture behavior), "
                          "not by a human decision.") if AUTHORITY_FIXTURE in authorities else None
        files["README.en.md"] = self._readme("en", version, build, fixture_notice).encode("utf-8")
        files["README.fr.md"] = self._readme("fr", version, build, fixture_notice).encode("utf-8")
        manifest = {
            "release": version, "project": cfg["name"], "project_schema": cfg["schema_version"],
            "ontology_iri": cfg["base_iri"] + "ontology/core", "version_iri": f"{cfg['base_iri']}{version}/core",
            "orsd": {"revision": orsd["revision"], "digest": digest(orsd)},
            "cqs": [{"id": c["id"], "revision": c["revision"], "digest": c["digest"]} for c in accepted_cqs],
            "event_chain": self.chain_head(),
            "compatibility": {"parent": parent, "classification": compat["classification"] if compat else "initial",
                              "changes": len(compat["changes"]) if compat else 0},
            "design": {"id": design["design"], "revision": design["revision"], "digest": design["digest"]},
            "graph_digest": build["graph_digest"], "parent_release": parent,
            "dependency_lock": {"imports": [{k: e[k] for k in ("id", "version", "role", "ontology_iri", "version_iri",
                                                                "file", "sha256", "license")} for e in self.lock()]},
            "approvals": {"events": [e["id"] for e in events], "authorities": authorities,
                          "owner_key_fingerprint": key["fingerprint"] if key else None, "signed": len(signed),
                          "approved_terms": build["approved_terms"], "notice": fixture_notice},
            "excluded": {"pending_proposals": build["pending_excluded"],
                         "restricted_sources": sorted(r["source_id"] for r in self.sources() if S.is_restricted(r))},
            "data_origin": cfg.get("data_origin", "not declared"),
            "licence": meta["licence"], "creators": meta["creators"], "title": meta["title"],
            "release_date": self.release_date(),
            "formats": {"text/turtle": "ontology/core.ttl", "application/rdf+xml": "ontology/core.owl",
                        "application/ld+json": "ontology/core.jsonld", "application/n-triples": "ontology/core.nt"},
            "docs": {"generator": f"WIDOCO {docs['version']}", "languages": ["en", "fr"],
                     "index": {"en": "docs/index-en.html", "fr": "docs/index-fr.html"}},
            "quality": {"ok": report["ok"], "cqs": {c["cq"]: [s["scenario"] + ":" + s["status"] for s in c["scenarios"]]
                                                    for c in report["cqs"]},
                        "checks": {c["id"]: c["status"] for c in report["gate"]["checks"]},
                        "robot": report["gate"]["robot"]},
            "tools": {"obai": __version__, "python": platform.python_version(), "rdflib": rdflib.__version__,
                      "pyoxigraph": _pyox_version(), "widoco": docs["version"]},
            "status": "prepared-local (not published)",
        }
        file_list = [{"path": k, "sha256": sha256_bytes(v)} for k, v in sorted(files.items())]
        manifest["files"] = file_list
        files["manifest.json"] = pretty_json(manifest)
        sums = "".join(f"{sha256_bytes(v)}  {k}\n" for k, v in sorted(files.items()))
        files["SHA256SUMS"] = sums.encode("utf-8")
        self._leak_scan(files)
        # a folder of its own: another release of the same version, in another program, must not empty or fill it
        staging = self.store.path(f"release-staging/{version}-{uuid.uuid4().hex[:8]}")
        self._remove_old_staging(staging.parent)
        dest = self.store.path(f"releases/{version}")
        try:
            for rel, data in files.items():
                _atomic_write(staging / rel, data)
            # Other programs can change the project while this reads it. A bundle never changes, so one that mixes
            # two states, holds a file that was not the one checked, or is incomplete, must not be made.
            with self.store.frozen() as now:
                if now != start or sha256_bytes(files["ontology/core.ttl"]) != build["graph_digest"] \
                        or any(sha256_bytes(files[name]) != sha for name, sha in pinned.items()):
                    raise ObaiError("conflict", "the project changed during the release, so none was made; run it again "
                                                "when nothing else uses the project")
                staged = {p.relative_to(staging).as_posix(): sha256_file(p) for p in staging.rglob("*") if p.is_file()}
                if staged != {rel: sha256_bytes(data) for rel, data in files.items()}:
                    raise ObaiError("conflict", "the files of the release are not complete, so none was made; run it again")
                if dest.exists():
                    if _tree_digest(dest) == _tree_digest(staging):
                        return {"release": version, "path": str(dest), "status": "unchanged",
                                "graph_digest": build["graph_digest"]}
                    raise ObaiError("conflict", f"release {version} already exists with different content; bundles are "
                                                "immutable. Set the next version first (obai version set, or "
                                                "Publish → Next release version)", {"version": "released"})
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staging, dest)
        finally:
            shutil.rmtree(staging, ignore_errors=True)  # already gone after a release
        return {"release": version, "path": str(dest), "status": "prepared", "graph_digest": build["graph_digest"],
                "files": len(files)}

    @staticmethod
    def _remove_old_staging(root: Path) -> None:
        """What a killed release left. Only folders that a release makes, and not those of the last day: another
        program can still use them."""
        for p in root.iterdir() if root.is_dir() else ():
            if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-[0-9a-f]{8}", p.name) or p.is_symlink() or not p.is_dir():
                continue
            try:
                old = time.time() - p.stat().st_mtime > 86400
            except FileNotFoundError:  # another release has just moved or removed it
                continue
            if old:
                shutil.rmtree(p, ignore_errors=True)

    def _readme(self, lang: str, version: str, build: dict, notice: str | None) -> str:
        cfg = self.config()
        if lang == "fr":
            lines = [f"# {cfg['name']} — version {version}", "",
                     f"Origine des données : {cfg.get('data_origin_fr', cfg.get('data_origin', 'non déclarée'))}", "",
                     f"- Termes approuvés : {build['approved_terms']}",
                     f"- Empreinte du graphe : `{build['graph_digest']}`",
                     "- Vérifier : `obai release verify <dossier>`"]
            if notice:
                lines += ["", "**Approbations scriptées (comportement de jeu d'essai), pas une décision humaine.**"]
        else:
            lines = [f"# {cfg['name']} — release {version}", "", f"Data origin: {cfg.get('data_origin', 'not declared')}", "",
                     f"- Approved terms: {build['approved_terms']}", f"- Graph digest: `{build['graph_digest']}`",
                     "- Verify: `obai release verify <folder>`"]
            if notice:
                lines += ["", f"**{notice}**"]
        return "\n".join(lines) + "\n"

    def _leak_scan(self, files: dict[str, bytes]) -> None:
        forbidden: set[str] = {"/Users/", str(Path.home()), str(self.store.root)}
        for r in S.read_registry(self.store):
            forbidden.add(r["origin"])
            if S.is_restricted(r) and r.get("sha256"):
                try:
                    blocks = self._blocks(r["source_id"], int(r["revision"]))
                except ObaiError as e:  # fail closed: text accepted from it earlier could be in the bundle
                    raise ObaiError("leak_detected", f"cannot scan for restricted {r['source_id']}: its text is not "
                                                     f"retained and the original is unavailable ({e.message}); "
                                                     "restore or re-register it before releasing") from None
                for b in blocks:
                    if b["kind"] != "paragraph":
                        continue
                    forbidden.add(b["text"])
                    # long codes and identifiers: an ordinary long word ("cybersecurity") is not one (BACKLOG 60)
                    forbidden.update(t for t in re.findall(r"[A-Za-z0-9-]{12,}", b["text"])
                                     if t.isupper() or re.search(r"[0-9-]", t))
                    forbidden.update(s.strip() for s in re.split(r"[.;:]\s", b["text"]) if len(s.strip()) >= 24)
        hits = []
        for name, data in files.items():
            text = scan_text(data)
            hits += [{"file": name, "match": f[:40]} for f in forbidden if f and f in text]
        if hits:
            raise ObaiError("leak_detected", "restricted content or local paths found in the release staging", hits)

    # ======================================================================
    # status / coverage
    # ======================================================================
    def status(self) -> dict:
        from .index import ensure_index
        return ensure_index(self)


def _version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else x for x in re.split(r"[.-]", v))


def _pyox_version() -> str:
    import pyoxigraph
    return getattr(pyoxigraph, "__version__", "unknown")


def _tree_digest(root: Path) -> str:
    return digest(sorted([str(p.relative_to(root)), sha256_file(p)] for p in Path(root).rglob("*") if p.is_file()))


def run_oracle(ontology_ttl: str, fixture_ttl: str, query: str, oracle: dict, expect) -> dict:
    """Evaluate a CQ in pyoxigraph and compare with the exact expected answer.

    oracle.kind: rows (unordered set, or ordered when oracle.ordered), ask (boolean) or count
    (one numeric value, |actual - expected| <= expect.tolerance, default 0). For backward
    compatibility `expect` may be a bare row list.

    The query runs in the helper that cannot use the network (offline.py). When it gives no answer there (it uses
    SERVICE, the helper cannot run, or it stops), the result has `not_run`. Such a result must never count as the
    expected one, not even when the expected status is "error".
    """
    from . import offline

    def not_run(why: str) -> dict:
        return {"status": "error", "rows": None, "detail": why, "not_run": True}
    if offline.uses_service(query):
        return not_run(offline.SERVICE_REFUSED)
    if isinstance(expect, list):
        expect = {"rows": expect}
    try:
        return offline.call("oracle", ontology=ontology_ttl, fixture=fixture_ttl, query=query, oracle=oracle,
                            expect=expect)
    except offline.TaskFailed as e:
        return not_run(f"not run: {e}")
    except ObaiError as e:
        return not_run(f"not run: {e.message}")
