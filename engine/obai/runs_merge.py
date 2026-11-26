"""Merge provider candidates into proposals (one transaction per run).

Identity is by candidate name; homonyms are never merged silently: a candidate that only looks
similar to an existing proposal or imported term is recorded as a review hint (obai.matching),
not merged. An unknown domain/range name is dropped and reported as a finding.
"""
from __future__ import annotations

from . import sources as S
from .util import sha256_bytes


def _next_pid(proposals: dict) -> str:
    nums = [int(p.split("-")[1]) for p in proposals if p.startswith("P-")]
    return f"P-{(max(nums) + 1 if nums else 1):04d}"


def _copies(text: str, passage_text: str, run: int = 8) -> bool:
    """True when text repeats a run of `run` consecutive words of the passage (verbatim copying)."""
    words = " ".join(text.split()).lower().split(" ")
    hay = " " + " ".join(passage_text.split()).lower() + " "
    if len(words) < run:  # a short text copies when it appears whole in the passage
        return len(" ".join(words)) >= 12 and " " + " ".join(words) + " " in hay
    return any(" " + " ".join(words[i:i + run]) + " " in hay for i in range(0, max(0, len(words) - run + 1)))


def merge_candidates(svc, tx, responses: list, rid: str) -> dict:
    proposals = {p["id"]: p for p in svc._load_proposals()}
    by_name = {p["revisions"][-1]["payload"]["name"]: p for p in proposals.values()}
    created, reused, revised, unresolved, findings = [], [], [], [], []
    for passage, resp in responses:
        row, anchor = passage["row"], passage["anchor"]
        # Model free text may echo the passage. For sources that may not be quoted (or are confidential),
        # it stays in the private run cache; tracked files get a hash and a pointer.
        quotable = row.get("perm_quote") == "yes" and not S.is_confidential(row)

        def keep(text: str) -> str:
            if quotable:
                return text
            return f"[withheld: from non-quotable {row['source_id']}; sha256 {sha256_bytes(text.encode())[:16]}; " \
                   f"see private/run-cache/{rid}]"
        for u in resp.get("unresolved", []):
            unresolved.append({"anchor": anchor, "text": keep(u["text"]), "reason": keep(u["reason"])})
        for c in resp.get("candidates", []):
            c = {**c, "rationale": keep(c.get("rationale", ""))}
            if not quotable:  # a definition must paraphrase a non-quotable source, never copy it
                for lang, text in list(c.get("definitions", {}).items()):
                    if _copies(text, passage["block"].get("text", "")):
                        c["definitions"] = {**c["definitions"], lang: keep(text)}
                        findings.append({"candidate": c["name"], "field": f"definitions.{lang}",
                                         "action": "withheld: it copies a non-quotable passage verbatim"})
            ev = {"anchor": anchor, "relation": c["relation"], "kind": "documented",
                  "quote_policy": "quote-internal" if row.get("perm_quote") == "yes" else "private-pointer"}
            payload = {k: c[k] for k in ("kind", "name", "labels", "definitions")}
            if c.get("parent"):
                payload["parent"] = c["parent"]
            payload["translation"] = c.get("translation", {})
            for ref in ("domain", "range"):
                if c.get(ref):
                    target = by_name.get(c[ref])
                    if target is None:
                        findings.append({"candidate": c["name"], "field": ref, "unknown": c[ref] if quotable else keep(c[ref]),
                                         "action": "dropped; propose the missing term or set it on review"})
                    else:
                        payload[ref] = target["id"]
            existing = by_name.get(c["name"])
            origin = {"run": rid, "confidence": c["confidence"], "rationale": c["rationale"]}
            if existing is None:
                pid = _next_pid(proposals)
                prop = {"id": pid, "group": "terms/core", "revisions": []}
                svc._add_revision(prop, payload, [ev], origin)
                proposals[pid] = by_name[c["name"]] = prop
                created.append(pid)
                continue
            last = existing["revisions"][-1]
            evs = last["evidence"] if ev in last["evidence"] else last["evidence"] + [ev]
            merged = {**last["payload"], **payload}
            if svc._rev_hash(merged, evs) == last["hash"]:
                reused.append(existing["id"])
            elif existing["id"] in created or existing["id"] in revised:
                last["payload"], last["evidence"] = merged, evs
                last["hash"] = svc._rev_hash(merged, evs)
            else:
                svc._add_revision(existing, merged, evs, origin)
                revised.append(existing["id"])
    hints = {}
    try:
        from .matching import similar_terms
        for pid in created:
            hints[pid] = similar_terms(svc, proposals[pid], proposals)
    except Exception as e:  # noqa: BLE001 - review hints must never block a merge
        findings.append({"matching": f"similarity hints unavailable: {type(e).__name__}"})
    for pid in sorted(set(created + revised)):
        rev = proposals[pid]["revisions"][-1]
        if hints.get(pid):
            rev["origin"]["similar"] = hints[pid]
        rev["hash"] = svc._rev_hash(rev["payload"], rev["evidence"])
        tx.write_yaml(f"src/proposals/{pid}.yaml", proposals[pid])
    return {"created": created, "revised": revised, "reused": sorted(set(reused)), "unresolved": unresolved,
            "findings": findings}
