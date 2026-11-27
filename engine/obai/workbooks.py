"""Review workbooks (XLSX) — export, import with per-row outcomes, owner application (GOV-01).

Export records which exact proposal revisions went out (reviews/exports/WB-n.yaml) and writes an XLSX with a
Review sheet and an About sheet. Evidence follows the audience: an "internal" pack may quote sources whose
rights allow quoting; an "external" pack quotes only sources that may be quoted *and* redistributed, never
confidential ones, and otherwise gives a logical pointer (source ID and locator).

Import never changes a proposal. It stages the rows with one outcome each:
  valid      ready for the owner to apply
  stale      the proposal changed since the export (conflict; re-export or review again)
  duplicate  the same decision was already applied (no-op)
  invalid    unknown row, tampered identity columns, unknown action, missing reviewer or empty edit
  no-action  nothing asked
Importing the same file twice is a no-op that returns the first import.

Applying is an owner decision (signed `workbook.apply`) over the exact rows chosen: comments, grades,
change requests and approve recommendations become named reviewer notes; edits become new proposal
revisions; rejections become owner rejections. Approval itself still goes through a signed group approval.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from . import sources as S
from .review import GRADES, check_reviewer
from .util import ObaiError, check_id, sha256_bytes

EXPORTS_DIR = "reviews/exports"
IMPORTS_DIR = "reviews/imports"
ACTIONS = ("", "approve", "reject", "request changes", "comment", "edit")
ID_COLS = ["row", "proposal", "revision", "hash", "row_key"]
SHOW_COLS = ["kind", "name", "status", "label_en", "label_fr", "definition_en", "definition_fr", "evidence"]
INPUT_COLS = ["action", "new_label_en", "new_label_fr", "new_definition_en", "new_definition_fr", "grade",
              "comment", "reviewer"]
MAX_ROWS = 20000


def _row_key(project_id: str, wb: str, row: int, pid: str, rev: int, h: str) -> str:
    return sha256_bytes(f"{project_id}|{wb}|{row}|{pid}|{rev}|{h}".encode())[:20]


def _next(store, d: str, prefix: str) -> str:
    nums = [int(m.group(1)) for p in store.list(d, ".yaml") if (m := re.search(r"-(\d+)\.yaml$", p))]
    return f"{prefix}-{(max(nums) + 1 if nums else 1):04d}"


class WorkbooksMixin:
    # ------------------------------------------------------------------ export
    def _evidence_text(self, rev: dict, audience: str, rows_by_id: dict) -> str:
        parts = []
        for ev in rev["evidence"]:
            a = ev["anchor"]
            r = rows_by_id.get(a["source"], {})
            quotable = r.get("perm_quote") == "yes" and not S.is_confidential(r)
            if audience == "external":
                quotable = quotable and r.get("perm_redistribute") == "yes"
            # a non-quotable source keeps only numeric locator parts (heading paths and sheet names are text)
            locs = {k: v for k, v in sorted(a.get("locator", {}).items()) if quotable or isinstance(v, int)}
            loc = ", ".join(f"{k} {v}" for k, v in locs.items())
            text = ""
            if quotable:
                try:
                    blk = next((b for b in self._blocks(a["source"], int(a["revision"])) if b["text_sha256"] == a["text_sha256"]),
                               None)
                    text = f" “{blk['text'][:300]}”" if blk else ""
                except ObaiError:
                    text = ""
            parts.append(f"{ev['relation']}: {a['source']}@{a['revision']} ({loc}){text}")
        return "\n".join(parts)[:32000]

    def export_workbook(self, out_path: str, *, group: str | None = None, statuses: tuple = ("proposed",
                        "changed-after-approval"), audience: str = "internal", request_id: str,
                        expected_revision: int | None = None) -> dict:
        import openpyxl
        from openpyxl.worksheet.datavalidation import DataValidation
        if audience not in ("internal", "external"):
            raise ObaiError("schema_validation", "audience is internal or external")
        out = Path(out_path).expanduser().resolve()
        if out.suffix.lower() != ".xlsx":
            raise ObaiError("schema_validation", "the workbook file must end in .xlsx")
        if self.store.root in out.parents and "private" not in out.relative_to(self.store.root).parts:
            raise ObaiError("policy_denied", "write review workbooks outside the project (or under private/)")
        props = {p["id"]: p for p in self._load_proposals()}
        rows_by_id = {r["source_id"]: r for r in self.sources()}
        states = [s for s in self.proposal_states() if s["status"] in statuses and (group is None or s["group"] == group)]
        if not states:
            raise ObaiError("invalid_request", "no proposals match; nothing to export")
        if len(states) > MAX_ROWS:
            raise ObaiError("invalid_request", f"more than {MAX_ROWS} rows; export one group at a time")
        cfg = self.config()
        wb_id = _next(self.store, EXPORTS_DIR, "WB")
        rows = []
        for i, s in enumerate(sorted(states, key=lambda x: x["proposal"]), start=1):
            rev = props[s["proposal"]]["revisions"][-1]
            pl = rev["payload"]
            rows.append({"row": i, "proposal": s["proposal"], "revision": rev["revision"], "hash": rev["hash"],
                         "row_key": _row_key(cfg["project_id"], wb_id, i, s["proposal"], rev["revision"], rev["hash"]),
                         "kind": pl["kind"], "name": pl["name"], "status": s["status"],
                         "label_en": pl["labels"].get("en", ""), "label_fr": pl["labels"].get("fr", ""),
                         "definition_en": pl["definitions"].get("en", ""),
                         "definition_fr": pl["definitions"].get("fr", ""),
                         "evidence": self._evidence_text(rev, audience, rows_by_id)})
        book = openpyxl.Workbook()
        ws = book.active
        ws.title = "Review"
        header = ID_COLS + SHOW_COLS + INPUT_COLS
        ws.append(header)
        for r in rows:
            ws.append([r[c] for c in ID_COLS + SHOW_COLS] + [""] * len(INPUT_COLS))
        for col in ("A", "C", "D", "E"):
            ws.column_dimensions[col].hidden = True
        last = len(rows) + 1
        a_col = openpyxl.utils.get_column_letter(header.index("action") + 1)
        g_col = openpyxl.utils.get_column_letter(header.index("grade") + 1)
        dv = DataValidation(type="list", formula1='"approve,reject,request changes,comment,edit"', allow_blank=True)
        dv2 = DataValidation(type="list", formula1='"' + ",".join(GRADES) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        ws.add_data_validation(dv2)
        dv.add(f"{a_col}2:{a_col}{last}")
        dv2.add(f"{g_col}2:{g_col}{last}")
        ws.freeze_panes = "F2"
        about = book.create_sheet("About")
        for k, v in (("workbook", wb_id), ("project_id", cfg["project_id"]), ("project", cfg["name"]),
                     ("snapshot_revision", cfg["revision"]), ("audience", audience),
                     ("instructions", "Fill action, the new_* columns for edit, grade, comment and your name in "
                                      "reviewer. Do not change the hidden columns. Approval stays the owner's."),
                     ("note", "Synthetic or private material may appear; share only with the stated audience.")):
            about.append([k, v])
        bio = io.BytesIO()
        book.save(bio)
        data = bio.getvalue()
        record = {"id": wb_id, "audience": audience, "group": group, "snapshot_revision": cfg["revision"],
                  "rows": [{k: r[k] for k in ("row", "proposal", "revision", "hash", "row_key")} for r in rows],
                  "file_sha256": sha256_bytes(data), "time": self.clock.now()}

        def fn(tx):
            tx.write_yaml(f"{EXPORTS_DIR}/{wb_id}.yaml", record)
            return {"workbook": wb_id, "rows": len(rows), "audience": audience, "sha256": record["file_sha256"]}
        res = self.mutate("workbook.export", request_id, expected_revision, fn)
        if not out.exists() or sha256_bytes(out.read_bytes()) != res["sha256"]:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        return {**res, "path": str(out)}

    # ------------------------------------------------------------------ import
    def imports(self) -> list[dict]:
        return [self.store.read_yaml(p) for p in self.store.list(IMPORTS_DIR, ".yaml")]

    def _applied_decisions(self) -> set[tuple]:
        out = set()
        for e in self.valid_events():
            if e["type"] == "workbook.apply":
                for r in e["rows"]:
                    out.add((r["proposal"], r["revision"], r["action"], r.get("content", "")))
        return out

    def import_workbook(self, path: str, *, request_id: str, expected_revision: int | None = None) -> dict:
        import openpyxl
        p = Path(path).expanduser()
        if not p.is_file():
            raise ObaiError("not_found", f"no file {p}")
        data = p.read_bytes()
        if len(data) > 25 * 1024 * 1024:
            raise ObaiError("policy_denied", "workbook larger than 25 MB")
        fsha = sha256_bytes(data)
        for imp in self.imports():
            if imp["file_sha256"] == fsha:
                return {"import": imp["id"], "duplicate": True, "note": "this file was already imported; nothing changed",
                        "summary": imp["summary"]}
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            about = {str(r[0]): r[1] for r in book["About"].iter_rows(values_only=True) if r and r[0]}
            sheet = book["Review"]
        except Exception as e:  # noqa: BLE001 - any parse failure is one structured error
            raise ObaiError("schema_validation", f"not an OntologyBuilder review workbook ({type(e).__name__})") from None
        cfg = self.config()
        if about.get("project_id") != cfg["project_id"]:
            raise ObaiError("conflict", "this workbook was exported from a different project")
        wb_id = str(about.get("workbook", ""))
        if not re.fullmatch(r"WB-\d{4,6}", wb_id):
            raise ObaiError("schema_validation", "the About sheet has no valid workbook ID")
        export = self.store.read_yaml(f"{EXPORTS_DIR}/{wb_id}.yaml")
        if export is None:
            raise ObaiError("not_found", f"no export {wb_id} in this project")
        sent = {r["row"]: r for r in export["rows"]}
        it = sheet.iter_rows(values_only=True)
        header = [str(h or "") for h in next(it)]
        missing = [c for c in ID_COLS + INPUT_COLS if c not in header]
        if missing:
            raise ObaiError("schema_validation", f"the Review sheet lost columns: {missing}")
        states = {s["proposal"]: s for s in self.proposal_states()}
        applied = self._applied_decisions()
        out_rows, seen = [], set()
        for n, values in enumerate(it, start=2):
            if n > MAX_ROWS + 2:
                break
            v = {h: ("" if x is None else str(x).strip()) for h, x in zip(header, values)}
            if not any(v.get(c) for c in INPUT_COLS if c != "reviewer"):
                continue
            outcome, why = "valid", ""
            try:
                row = int(float(v["row"]))
            except ValueError:
                row = -1
            ref = sent.get(row)
            action = v["action"].lower()
            content = ""
            if ref is None or row in seen or any(str(ref[k]) != v[k] for k in ("proposal", "row_key")) \
                    or str(ref["revision"]) != str(v["revision"]).split(".")[0] or ref["hash"] != v["hash"]:
                outcome, why = "invalid", "row identity does not match the export (row missing, repeated or edited)"
            elif action not in ACTIONS:
                outcome, why = "invalid", f"unknown action {v['action']!r}"
            elif v["grade"] and v["grade"] not in GRADES:
                outcome, why = "invalid", f"unknown grade {v['grade']!r}"
            elif not action and not v["grade"] and not v["comment"]:
                outcome, why = "no-action", ""
            else:
                try:
                    check_reviewer(v["reviewer"])
                except ObaiError:
                    outcome, why = "invalid", "the reviewer column is empty"
            if outcome == "valid":
                edits = {k: v[k] for k in ("new_label_en", "new_label_fr", "new_definition_en", "new_definition_fr")
                         if v[k]}
                if action == "edit" and not edits:
                    outcome, why = "invalid", "edit without any new_* value"
                elif action in ("request changes", "comment") and not v["comment"]:
                    outcome, why = "invalid", f"{action} needs a comment"
                content = sha256_bytes(repr(sorted(edits.items()) + [("c", v["comment"]), ("g", v["grade"])]).encode())[:16]
                st = states.get(ref["proposal"])
                if outcome == "valid" and (st is None or (st["latest_revision"], st["latest_hash"]) !=
                                           (ref["revision"], ref["hash"])):
                    outcome, why = "stale", "the proposal changed after this workbook was exported"
                elif outcome == "valid" and (ref["proposal"], ref["revision"], action or "note", content) in applied:
                    outcome, why = "duplicate", "the same decision was already applied"
            seen.add(row)
            out_rows.append({"sheet_row": n, "row": row, "proposal": (ref or {}).get("proposal", v.get("proposal", "")),
                             "revision": (ref or {}).get("revision"), "hash": (ref or {}).get("hash"),
                             "action": action or "note", "content": content, "outcome": outcome, "why": why,
                             "reviewer": v.get("reviewer", "")[:80], "grade": v["grade"], "comment": v["comment"][:4000],
                             "edits": {k: v[k][:2000] for k in ("new_label_en", "new_label_fr", "new_definition_en",
                                                               "new_definition_fr") if v[k]}})
        summary = {o: sum(1 for r in out_rows if r["outcome"] == o)
                   for o in ("valid", "stale", "duplicate", "invalid", "no-action")}
        imp_id = _next(self.store, IMPORTS_DIR, "IMP")
        record = {"id": imp_id, "workbook": wb_id, "file_sha256": fsha, "file_name": p.name[:120],
                  "time": self.clock.now(), "status": "staged", "rows": out_rows, "summary": summary,
                  "project_revision": cfg["revision"]}
        record["digest"] = self.import_digest(record)

        def fn(tx):
            tx.write_yaml(f"{IMPORTS_DIR}/{imp_id}.yaml", record)
            return {"import": imp_id, "workbook": wb_id, "summary": summary, "duplicate": False}
        res = self.mutate("workbook.import", request_id, expected_revision, fn)
        keep = self.store.path(f"private/workbooks/{imp_id}.xlsx")  # audit copy, private
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_bytes(data)
        return res

    @staticmethod
    def import_digest(imp: dict) -> str:
        from .util import digest
        return digest({k: imp[k] for k in ("id", "workbook", "file_sha256", "rows")})

    def import_report(self, imp_id: str) -> dict:
        check_id(imp_id, "import id")
        imp = self.store.read_yaml(f"{IMPORTS_DIR}/{imp_id}.yaml")
        if imp is None:
            raise ObaiError("not_found", f"no import {imp_id}")
        if self.import_digest(imp) != imp.get("digest"):
            raise ObaiError("conflict", f"the record of {imp_id} changed after import (rows, comments or edits no "
                                        "longer match its digest); import the workbook again")
        applied = next((e for e in self.valid_events() if e["type"] == "workbook.apply"
                        and e["import"]["id"] == imp_id), None)
        return {**imp, "applied_by": applied["id"] if applied else None}

    # ------------------------------------------------------------------ owner application
    def apply_body(self, imp_id: str, rows: list[int] | None = None) -> dict:
        """The exact rows an owner signs: by default every valid row; stale/invalid/duplicate rows never apply."""
        rep = self.import_report(imp_id)
        if rep["applied_by"]:
            raise ObaiError("conflict", f"{imp_id} was already applied by {rep['applied_by']}")
        valid = {r["sheet_row"]: r for r in rep["rows"] if r["outcome"] == "valid"}
        chosen = sorted(valid) if rows is None else sorted(set(int(x) for x in rows))
        bad = [x for x in chosen if x not in valid]
        if bad:
            raise ObaiError("invalid_request", f"rows {bad} are not valid rows of {imp_id}")
        if not chosen:
            raise ObaiError("invalid_request", "no valid rows to apply")
        states = {s["proposal"]: s for s in self.proposal_states()}
        stale = [x for x in chosen if (states[valid[x]["proposal"]]["latest_revision"],
                                       states[valid[x]["proposal"]]["latest_hash"]) !=
                 (valid[x]["revision"], valid[x]["hash"])]
        if stale:
            raise ObaiError("conflict", f"rows {stale} became stale after the import; re-export and review again",
                            {"stale_rows": stale})
        return {"import": {"id": imp_id, "digest": rep["digest"]},
                "rows": [{"row": x, "proposal": valid[x]["proposal"], "revision": valid[x]["revision"],
                          "hash": valid[x]["hash"], "action": valid[x]["action"], "content": valid[x]["content"]}
                         for x in chosen]}

    def apply_import(self, imp_id: str, rows: list[int] | None = None, authority=None, *,
                     signature: str | None = None, prev: str | None = None, rationale: str = "",
                     request_id: str, expected_revision: int | None = None) -> dict:
        self._guard(authority, signature)
        body = self.apply_body(imp_id, rows)
        rep = self.import_report(imp_id)
        by_row = {r["sheet_row"]: r for r in rep["rows"]}
        for r in body["rows"]:
            if r["action"] == "reject":
                st = self._state_of(r["proposal"])
                if st["approved_revision"] is not None:
                    raise ObaiError("policy_denied", f"{r['proposal']} has an approved revision; deprecate instead")

        def after(tx, event):
            props = {}
            made = {"notes": 0, "revisions": [], "rejected": [], "recommended": []}
            for r in body["rows"]:
                src = by_row[r["row"]]
                pid = r["proposal"]
                prop = props.setdefault(pid, self.store.read_yaml(f"src/proposals/{pid}.yaml"))
                origin = {"workbook": imp_id, "row": r["row"], "event": event["id"]}
                reviewer = src["reviewer"]
                if src["grade"]:
                    self._note_record(tx, prop, "grade", reviewer=reviewer, value=src["grade"], origin=origin)
                    made["notes"] += 1
                if src["comment"] and r["action"] != "request changes":
                    self._note_record(tx, prop, "comment", reviewer=reviewer, text=src["comment"], origin=origin)
                    made["notes"] += 1
                if r["action"] == "request changes":
                    self._note_record(tx, prop, "request_changes", reviewer=reviewer, text=src["comment"],
                                      origin=origin)
                    made["notes"] += 1
                elif r["action"] == "approve":
                    self._note_record(tx, prop, "recommend", reviewer=reviewer, value="approve", origin=origin)
                    made["recommended"].append(pid)
                elif r["action"] == "reject":
                    made["rejected"].append(pid)
                elif r["action"] == "edit":
                    import json as _json
                    last = prop["revisions"][-1]
                    payload = _json.loads(_json.dumps(last["payload"]))
                    for k, val in src["edits"].items():
                        field, lang = ("labels" if "label" in k else "definitions"), k.rsplit("_", 1)[-1]
                        payload.setdefault(field, {})[lang] = val
                    if self._rev_hash(payload, last["evidence"]) != last["hash"]:
                        self._add_revision(prop, payload, last["evidence"], {**origin, "edit": reviewer})
                        tx.write_yaml(f"src/proposals/{pid}.yaml", prop)
                        made["revisions"].append(f"{pid}@{prop['revisions'][-1]['revision']}")
            # the import record stays as staged (it is bound by digest); "applied" is derived from the event
            return {"applied": len(body["rows"]), **made}
        return self._record("workbook.apply", body, authority=authority, signature=signature, prev=prev,
                            rationale=rationale or f"apply {imp_id}", request_id=request_id,
                            expected_revision=expected_revision, after=after)
