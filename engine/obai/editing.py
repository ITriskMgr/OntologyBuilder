"""Editing support (mixed into ApplicationService): design fork and diff, trace matrix.

Drafts (ORSD, CQ, design revisions) may be written by anyone; only the owner's signed decisions
accept or approve them. Nothing here decides anything.
"""
from __future__ import annotations

import copy

from .util import ObaiError, digest

COMPUTED = ("revision", "parent", "orsd", "corpus", "profile", "imports")


def _merge(base, patch):
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for k, v in patch.items():
            if v is None:
                out.pop(k, None)
            else:
                out[k] = _merge(base.get(k), v)
        return out
    return copy.deepcopy(patch)


def _by_id(items, key="id"):
    return {str(i.get(key)): i for i in items or [] if isinstance(i, dict)}


class EditingMixin:
    # ------------------------------------------------------------------ design
    def design_content(self, design_id: str, revision: int) -> dict:
        from .util import check_id
        check_id(design_id, "design id")
        d = self.store.read_yaml(f"design/revisions/{design_id}@{int(revision)}.yaml")
        if d is None:
            raise ObaiError("not_found", f"no design {design_id}@{revision}")
        md = self.store.read_bytes(f"design/revisions/{design_id}@{int(revision)}.md").decode("utf-8")
        status = next(x["status"] for x in self.design_revisions()
                      if x["design"] == design_id and x["revision"] == int(revision))
        return {"design": d, "markdown": md, "digest": digest(d), "status": status}

    def fork_design(self, design_id: str, from_revision: int, patch: dict, *, request_id: str,
                    expected_revision: int | None = None) -> dict:
        """New draft revision = an existing revision + a patch (keys set to null are removed)."""
        base = self.design_content(design_id, from_revision)["design"]
        body = {k: v for k, v in base.items() if k not in COMPUTED}
        body = _merge(body, {k: v for k, v in (patch or {}).items() if k not in COMPUTED})
        body["id"] = design_id
        return self.submit_design(body, parent=f"{design_id}@{int(from_revision)}", request_id=request_id,
                                  expected_revision=expected_revision)

    def design_diff(self, design_id: str, a: int, b: int) -> dict:
        da = self.design_content(design_id, a)["design"]
        db = self.design_content(design_id, b)["design"]
        out: dict = {"design": design_id, "from": int(a), "to": int(b)}
        sa, sb = da.get("sections", {}), db.get("sections", {})
        out["sections"] = {"added": sorted(set(sb) - set(sa)), "removed": sorted(set(sa) - set(sb)),
                           "changed": sorted(k for k in set(sa) & set(sb) if sa[k] != sb[k])}
        fa = (sa.get("formal_design") or {}).get("signatures") or []
        fb = (sb.get("formal_design") or {}).get("signatures") or []
        na, nb = _by_id(fa, "name"), _by_id(fb, "name")
        out["signatures"] = {"added": sorted(set(nb) - set(na)), "removed": sorted(set(na) - set(nb)),
                             "changed": sorted(k for k in set(na) & set(nb) if na[k] != nb[k])}
        xa, xb = _by_id(da.get("decisions")), _by_id(db.get("decisions"))
        out["decisions"] = {"added": sorted(set(xb) - set(xa)), "removed": sorted(set(xa) - set(xb)),
                            "changed": sorted(k for k in set(xa) & set(xb) if xa[k] != xb[k])}
        ta = {(t["requirement"], t["decision"], t["cq"]) for t in da.get("trace", [])}
        tb = {(t["requirement"], t["decision"], t["cq"]) for t in db.get("trace", [])}
        out["trace"] = {"added": sorted(tb - ta), "removed": sorted(ta - tb)}
        ca = _by_id(sa.get("constraint_and_query_catalog") if isinstance(sa.get("constraint_and_query_catalog"), list)
                    else [], "cq")
        cb = _by_id(sb.get("constraint_and_query_catalog") if isinstance(sb.get("constraint_and_query_catalog"), list)
                    else [], "cq")
        out["cq_catalog"] = {"added": sorted(set(cb) - set(ca)), "removed": sorted(set(ca) - set(cb)),
                             "changed": sorted(k for k in set(ca) & set(cb) if ca[k] != cb[k])}
        ia = {(i["id"], i["version"]) for i in da.get("imports", [])}
        ib = {(i["id"], i["version"]) for i in db.get("imports", [])}
        out["imports"] = {"added": sorted(ib - ia), "removed": sorted(ia - ib)}
        out["orsd_changed"] = da.get("orsd") != db.get("orsd")
        out["identical"] = digest({k: v for k, v in da.items() if k not in ("revision", "parent")}) == \
            digest({k: v for k, v in db.items() if k not in ("revision", "parent")})
        return out

    # ------------------------------------------------------------------ trace matrix
    def trace_matrix(self) -> dict:
        """Requirement → use cases → design decisions → CQs → acceptance and latest test status."""
        orsd = self.orsd() or {}
        acc_orsd = self.accepted_orsd()
        design = self.approved_design()
        drev = design or (self.design_revisions()[-1] if self.design_revisions() else None)
        dcontent = self.store.read_yaml(f"design/revisions/{drev['design']}@{drev['revision']}.yaml") if drev else {}
        trace = dcontent.get("trace", [])
        cq_status = {c["cq"]: c for c in self.cq_status()}
        quality = self.store.read_yaml("reports/quality.json") or {}
        cq_test = {}
        for c in quality.get("cqs", []):
            cq_test[c["cq"]] = "pass" if all(s["check_ok"] for s in c["scenarios"]) else "fail"
        gate = {c["id"]: c["status"] for c in (quality.get("gate") or {}).get("checks", [])}
        rows, findings = [], []
        for r in orsd.get("requirements", []):
            rid = r["id"]
            ucs = sorted(u["id"] for u in orsd.get("use_cases", []) if rid in (u.get("requirements") or []))
            links = [t for t in trace if t["requirement"] == rid]
            decisions = sorted({t["decision"] for t in links})
            targets = sorted({t["cq"] for t in links})
            tests = {t: (cq_test.get(t) or gate.get(t) or "not run") for t in targets}
            rows.append({"requirement": rid, "priority": r.get("priority"), "text": r.get("text", {}),
                         "use_cases": ucs, "decisions": decisions, "tests": tests,
                         "accepted": {t: (cq_status[t]["accepted_revision"] is not None) for t in targets if t in cq_status}})
            if not ucs:
                findings.append({"item": rid, "consequence": "no use case needs it", "action": "link it in the ORSD"})
            if not decisions:
                findings.append({"item": rid, "consequence": "no design decision covers it",
                                 "action": "add a decision and trace link in the design"})
            if not targets:
                findings.append({"item": rid, "consequence": "nothing tests it", "action": "trace it to a CQ or check"})
            for t, st in tests.items():
                if st != "pass":
                    findings.append({"item": f"{rid} → {t}", "consequence": f"test status {st}",
                                     "action": "run obai check" if st == "not run" else "fix the cause"})
        known = {r["id"] for r in orsd.get("requirements", [])}
        for t in trace:
            if t["requirement"] not in known:
                findings.append({"item": t["decision"], "consequence": f"traces to unknown requirement {t['requirement']}",
                                 "action": "fix the trace"})
        return {"orsd_revision": orsd.get("revision"), "orsd_accepted": acc_orsd["revision"] if acc_orsd else None,
                "design": f"{drev['design']}@{drev['revision']}" if drev else None,
                "design_status": drev["status"] if drev else None, "rows": rows, "findings": findings}
