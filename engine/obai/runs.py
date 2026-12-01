"""Extraction runs (mixed into ApplicationService): plan, rights at dispatch, budget, cache, resume,
cancel, merge, and provider comparison.

    plan_run    which passages go to which provider; withheld passages and why; data classes; cost estimate
    start_run   executes the plan passage by passage; every response is cached in private storage
                (private/run-cache/RUN-n/) so a run can be cancelled and resumed; nothing is merged
                until all planned passages are done; then one transaction merges candidates into proposals
    compare     the same stage and snapshot through two providers, without merging; failure rate,
                grounded candidates, agreement, latency and cost (actual or estimated, labelled)

Rights: a passage is sent only if its source's perm_transmit allows the provider (local or cloud) and
the source is not confidential for a cloud provider, and the project is not local_only for cloud.
Restricted text is never written to the outbound log (metadata and hashes only). There is no
fallback to another provider. Budgets are reserved before each call; an unknown cloud price refuses
the run. Repeatability of new model output is not claimed; builds stay reproducible because they
read reviewed proposals, not model output.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import yaml

from . import sources as S
from .provider import load_prompt
from .util import ObaiError, digest, pretty_json, sha256_bytes, utf8

REPO = Path(__file__).resolve().parents[2]
CLAIMS = "runs/claims"  # tracked: one file per paid-run authorization, written before anything is sent
MAX_TRANSIENT_IN_A_ROW = 5  # this many unanswered calls in a row (offline, asleep) stops the run; resume it later


def price_for(model: str, override: dict | None = None) -> dict | None:
    if override and override.get("input") is not None and override.get("output") is not None:
        return {"input": float(override["input"]), "output": float(override["output"]),
                "source": "owner-supplied for this run"}
    p = REPO / "tools" / "prices.yaml"
    table = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {"models": {}}
    e = (table.get("models") or {}).get(model)
    return dict(e) if e else None


def _cost(tokens_in: int, tokens_out: int, price: dict | None) -> float:
    if not price:
        return 0.0
    return tokens_in * price["input"] / 1e6 + tokens_out * price["output"] / 1e6


def _save_state(path: Path, state: dict) -> None:
    """Never in place: a full disk would leave it empty, the spending would be lost, and no paid run could start."""
    tmp = path.with_name("state.json.tmp")
    tmp.write_text(json.dumps(state, sort_keys=True))
    tmp.replace(path)


def _answer(path: Path) -> dict | None:
    """A saved answer, or None if there is none, or only part of one (older versions could leave an empty file)."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None  # any other error stops the run: the answer can be there, and paid
    return d if isinstance(d, dict) and "response" in d and isinstance(d.get("usage"), dict) else None


class RunsMixin:
    # ------------------------------------------------------------------ planning
    def _passages(self, source_ids: list[str] | None = None) -> list[dict]:
        out = []
        avail = self.available_sources()
        for r in self.sources():
            if source_ids and r["source_id"] not in source_ids:
                continue
            if r["source_id"] not in avail:
                continue
            rev = int(r["revision"])
            for b in self._blocks(r["source_id"], rev):
                if b["kind"] == "heading" or not b.get("text", "").strip():
                    continue
                anchor = S.anchor_for(r["source_id"], rev, r["sha256"], b)
                out.append({"row": r, "block": b, "anchor": anchor,
                            "key": sha256_bytes(f"{r['source_id']}@{rev}#{b['block']}:{b['text_sha256']}".encode())[:24]})
        return out

    def plan_run(self, provider, *, prompt_version: str = "term-extraction@1", budget_usd: float | None = None,
                 price_override: dict | None = None, source_ids: list[str] | None = None) -> dict:
        prompt_text, prompt_hash = self.prompt(prompt_version)
        cfg = self.config()
        local = bool(provider.capabilities.get("local"))
        if cfg.get("local_only") and not local:
            raise ObaiError("policy_denied", "this project is local-only; cloud providers are not offered")
        planned, withheld = [], []
        for p in self._passages(source_ids):
            ok = S.may_transmit(p["row"], provider.id if hasattr(provider, "id") else "recorded", local)
            item = {"key": p["key"], "source": p["row"]["source_id"], "block": p["block"]["block"],
                    "chars": len(p["block"]["text"]), "rights": p["row"]["rights"],
                    "confidential": p["row"]["confidential"], "transmit": p["row"]["perm_transmit"]}
            if ok:
                planned.append(item)
            else:
                why = "confidential: local processors only" if p["row"]["confidential"] == "yes" and not local else \
                    f"rights allow transmit '{p['row']['perm_transmit']}' only"
                withheld.append({**item, "reason": why})
        desc = provider.describe()
        price = None
        est = {"amount_usd": 0.0, "basis": "local or recorded provider: no charge"}
        if not local and not desc.get("recorded"):
            price = price_for(desc.get("model", ""), price_override)
            if price is None:
                raise ObaiError("missing_dependency", f"no price for {desc.get('model')}; add it to tools/prices.yaml "
                                                      "or pass --price-in/--price-out before a cloud run")
            sys_chars = len(prompt_text) + 2500
            tin = sum(math.ceil((sys_chars + i["chars"] + 300) / 3.0) for i in planned)
            tout_max = len(planned) * 4096
            est = {"amount_usd": round(_cost(tin, tout_max, price), 4),
                   "basis": f"upper bound: ~{tin} input tokens, at most {tout_max} output tokens, "
                            f"price {price['input']}/{price['output']} US$ per Mtok ({price['source']})"}
            if budget_usd is None:
                raise ObaiError("invalid_request", "a cloud run needs a budget (--budget-usd)")
        classes = sorted({f"{i['rights']}{'/confidential' if i['confidential'] == 'yes' else ''}" for i in planned})
        return {"provider": desc, "prompt": {"version": prompt_version, "sha256": prompt_hash},
                "passages": {"planned": len(planned), "withheld": len(withheld)}, "planned": planned,
                "withheld": withheld, "data_classes_sent": classes, "budget_usd": budget_usd,
                "estimate": est, "price": price, "corpus_digest": self.corpus_digest(),
                "plan_digest": digest({"p": [i["key"] for i in planned], "prov": desc, "prompt": prompt_hash})}

    # ------------------------------------------------------------------ running
    def _run_dir(self, rid: str) -> str:
        return f"private/run-cache/{rid}"

    def require_run(self, rid: str | None) -> None:
        """A resume names a run that was started on this project (RUN-0001…), not a placeholder."""
        if not rid or not (self.store.path(self._run_dir(rid)) / "state.json").exists():
            raise ObaiError("not_found", f"no run {rid} to resume in this project; start a new run instead")

    def _new_run_id(self) -> str:
        nums = []
        for d in (self.store.path("runs"), self.store.path("private/run-cache")):
            if d.is_dir():
                nums += [int(p.stem.split("-")[1]) for p in d.iterdir() if p.stem.startswith("RUN-")
                         and p.stem.split("-")[1].isdigit()]
        nums += [int(c["run"].split("-")[1]) for c in self._claims().values()]  # never reuse a claimed run's ID
        return f"RUN-{(max(nums) + 1 if nums else 1):04d}"

    def start_run(self, provider, *, prompt_version: str = "term-extraction@1", budget_usd: float | None = None,
                  price_override: dict | None = None, source_ids: list[str] | None = None, run_id: str | None = None,
                  merge: bool = True, request_id: str, expected_revision: int | None = None,
                  progress=None, authorization: str | None = None, resume: bool = False) -> dict:
        if resume:
            self.require_run(run_id)
        if hasattr(provider, "check_key"):  # a missing or malformed key stops before anything is planned or sent
            provider.check_key()
        if not provider.capabilities.get("local") and not provider.describe().get("recorded"):
            self.require_safeguards(("rights",), "a cloud run")  # refused before planning
        plan = self.plan_run(provider, prompt_version=prompt_version, budget_usd=budget_usd,
                             price_override=price_override, source_ids=source_ids)
        if plan["price"] is not None:  # a paid (cloud) run is an owner decision bound to this exact plan
            self.require_safeguards(("rights",), "a cloud run")  # still as signed once the plan has read them
            auth = self.run_authorization(authorization) if authorization else None
            want = self._run_plan_body({"plan_digest": plan["plan_digest"], "provider": plan["provider"]["provider"],
                                        "model": plan["provider"]["model"], "budget_usd": plan["budget_usd"]})
            if auth != want:
                raise ObaiError("policy_denied", "a paid cloud run needs the owner's signed authorization of this exact "
                                                 "plan and budget (obai extract asks for it; Touch ID or password)",
                                {"plan": want})
            used_by = self._authorization_used_by(authorization)
            if used_by and used_by != run_id:
                raise ObaiError("policy_denied", f"authorization {authorization} was already used by {used_by}; each "
                                                 "authorization covers one run (resume that run, or authorize a new one)")
            if used_by and not (self.store.path(self._run_dir(used_by)) / "state.json").exists():
                raise ObaiError("policy_denied", f"{used_by} used authorization {authorization}, but its private state is "
                                                 "missing, so its spending is unknown; authorize a new run")
        prompt_text, _ = self.prompt(prompt_version)
        rid = run_id or self._new_run_id()
        if plan["price"] is not None and expected_revision is not None and \
                int(expected_revision) != self.store.revision():
            raise ObaiError("stale_revision", f"expected project revision {expected_revision}, found "
                                              f"{self.store.revision()}; nothing was sent")
        cache = self.store.folder(self._run_dir(rid))
        state_p = cache / "state.json"
        state = json.loads(state_p.read_text()) if state_p.exists() else {
            "run": rid, "plan_digest": plan["plan_digest"], "status": "running", "spent_usd": 0.0, "failures": [],
            "authorization": authorization}
        if plan["price"] is not None and state.get("authorization") != authorization:
            # resume under a fresh owner signature of the same plan (the app signs again on every start): rebind.
            # The cap applies to the run's total spend, which carries over in spent_usd.
            state["authorizations"] = sorted({*state.get("authorizations", []), *([state["authorization"]]
                                              if state.get("authorization") else [])})
            state["authorization"] = authorization
        if state["plan_digest"] != plan["plan_digest"]:
            raise ObaiError("conflict", f"{rid} was planned differently (sources, provider or prompt changed); "
                                        "start a new run")
        if state["status"] == "merged":
            return {"run": rid, "status": "merged", "note": "already merged; nothing to do"}
        cache.mkdir(parents=True, exist_ok=True)
        if plan["price"] is not None and self._claim(authorization, rid, plan["plan_digest"]) \
                and expected_revision is not None:
            expected_revision = int(expected_revision) + 1  # the claim is our own write
        _save_state(state_p, state)
        state["status"] = "running"
        state.pop("stop_detail", None)
        if state["failures"]:  # a resume retries the failed passages: the log restarts with this attempt
            state["failures_before_resume"] = state.get("failures_before_resume", 0) + len(state["failures"])
            state["failures"] = []
            for f in cache.glob("*.failed"):
                f.unlink()
        price = plan["price"]
        passages = {p["key"]: p for p in self._passages(source_ids)}
        outbound = cache / "outbound.jsonl"
        cancel_flag = self.store.path(f".obai/cancel/{rid}")
        done = 0
        in_a_row = 0  # transient failures in a row (offline, asleep, rate limited, server errors)
        for item in plan["planned"]:
            out_p = cache / f"{item['key']}.json"
            if _answer(out_p) is not None:
                done += 1
                continue
            if cancel_flag.exists():
                state["status"] = "cancelled"
                cancel_flag.unlink()
                break
            p = passages[item["key"]]
            if price is not None:  # reserve before dispatch
                reserve = _cost(math.ceil((len(prompt_text) + 2500 + item["chars"] + 300) / 3.0), 4096, price)
                if state["spent_usd"] + reserve > float(budget_usd):
                    state["status"] = "budget_stopped"
                    state["stop_detail"] = (f"stopped before {item['source']}#{item['block']}: spent "
                                            f"{state['spent_usd']:.4f} + reserved {reserve:.4f} > budget {budget_usd}")
                    break
            passage = {**p["block"], "anchor": p["anchor"]}
            meta = {"key": item["key"], "source": item["source"], "block": item["block"],
                    "endpoint": plan["provider"].get("endpoint", "recorded"), "chars": item["chars"],
                    "text_sha256": p["block"]["text_sha256"]}
            try:
                if hasattr(provider, "complete_with_usage"):
                    resp, usage = provider.complete_with_usage(prompt_version, prompt_text, passage)
                else:
                    resp, usage = provider.complete(prompt_version, prompt_text, passage), {
                        "input_tokens": 0, "output_tokens": 0, "calls": 1, "latency_ms": 0}
                cost = _cost(usage.get("input_tokens", 0), usage.get("output_tokens", 0), price)
                try:
                    answer = utf8(json.dumps({"response": resp, "usage": usage, "cost_usd": round(cost, 6)},
                                             ensure_ascii=False, sort_keys=True))
                except ObaiError as e:  # a failed passage; its cost is counted once, below
                    raise ObaiError(e.code, "the answer contains half of a character, so it cannot be saved", usage) \
                        from None
                state["spent_usd"] = round(state["spent_usd"] + cost, 6)
                if price is not None:  # the cost first: if then only the answer cannot be written, the cost is kept
                    _save_state(state_p, state)
                tmp = out_p.with_suffix(".tmp")  # never half an answer: a resume would take it as done
                tmp.write_bytes(answer)
                tmp.replace(out_p)
                meta.update(status="ok", usage=usage, cost_usd=round(cost, 6))
                done += 1
                in_a_row = 0
            except ObaiError as e:
                usage = e.details if isinstance(e.details, dict) else {}
                cost = _cost(usage.get("input_tokens", 0), usage.get("output_tokens", 0), price)
                state["spent_usd"] = round(state["spent_usd"] + cost, 6)
                state["failures"].append({"key": item["key"], "source": item["source"], "block": item["block"],
                                          "error": e.code, "message": e.message[:300]})
                meta.update(status="failed", error=e.code, usage=usage, cost_usd=round(cost, 6))
                (cache / f"{item['key']}.failed").write_text(e.message[:500], encoding="utf-8")
                in_a_row = in_a_row + 1 if usage.get("transient") else 0
                if usage.get("fatal"):  # bad key, bad request, unknown model: stop instead of failing every passage
                    state["status"] = "aborted"
                    state["stop_detail"] = f"aborted on a configuration error: {e.message[:200]}"
                elif in_a_row >= MAX_TRANSIENT_IN_A_ROW:  # offline or asleep: stop, and resume later
                    state["status"] = "interrupted"
                    state["stop_detail"] = (f"stopped after {in_a_row} failed calls in a row ({e.message[:160]}); "
                                            f"fix the cause, then resume {rid}")
            with open(outbound, "a", encoding="utf-8") as fh:  # metadata only: never passage text
                fh.write(json.dumps(meta, sort_keys=True, ensure_ascii=False) + "\n")
            _save_state(state_p, state)
            if state["status"] != "running":
                break
            if progress:
                progress(done, len(plan["planned"]))
        failed_keys = {f["key"] for f in state["failures"]}
        complete = all(_answer(cache / f"{i['key']}.json") is not None or i["key"] in failed_keys
                       for i in plan["planned"])
        if state["status"] == "running" and complete:
            state["status"] = "completed"
        _save_state(state_p, state)
        summary = self._run_summary(rid, plan, state)
        # private summary of every run (an unmerged run has no runs/RUN-n.yaml): provider, usage, passages
        (cache / "summary.json").write_text(json.dumps({k: v for k, v in summary.items() if k != "withheld"},
                                                       sort_keys=True, ensure_ascii=False), encoding="utf-8")
        if state["status"] != "completed" or not merge:
            return summary
        res = self._merge_run(rid, plan, state, request_id=request_id, expected_revision=expected_revision)
        state["status"] = "merged"
        _save_state(state_p, state)
        if hasattr(provider, "id") and provider.id in __import__("obai.providers", fromlist=["SPECS"]).SPECS:
            from .providers import record_used
            record_used(provider.id)
        return {**summary, **res, "status": "merged"}

    def _claims(self) -> dict[str, dict]:
        out = {}
        for rel in self.store.list(CLAIMS, ".yaml"):
            c = self.store.read_yaml(rel)
            if not isinstance(c, dict) or not re.fullmatch(r"RUN-\d+", str(c.get("run"))) \
                    or Path(rel).stem != c.get("authorization"):
                raise ObaiError("policy_denied", f"{rel} is damaged: the use of a paid-run authorization cannot be "
                                                 "checked; restore the file")
            out[c["authorization"]] = c
        return out

    def _claim(self, event_id: str, rid: str, plan_digest: str) -> bool:
        """Record in the project, before anything is sent, that this run uses the authorization (BACKLOG 34).
        Like every write, it is refused while files edited outside OntologyBuilder are waiting for review."""
        if event_id in self._claims():
            if self.store.external_changes():
                raise ObaiError("conflict", "project files changed outside OntologyBuilder; review them (obai reconcile) "
                                            "before a paid run")
            return False

        def fn(tx):
            tx.write_yaml(f"{CLAIMS}/{event_id}.yaml", {"authorization": event_id, "run": rid,
                                                        "plan_digest": plan_digest})
            return {"authorization": event_id, "run": rid}
        self.mutate("run.claim", f"claim-{event_id}-{rid}-{self.store.revision()}", None, fn)
        return True

    def _authorization_used_by(self, event_id: str) -> str | None:
        claim = self._claims().get(event_id)
        if claim:
            return claim["run"]
        # runs started before 0.1.55 have no claim: only their private state names the authorization
        cache = self.store.path("private/run-cache")
        for d in sorted(cache.iterdir()) if cache.is_dir() else []:
            st = self.store.path(f"private/run-cache/{d.name}/state.json")
            if st.exists():
                s = json.loads(st.read_text())
                if s.get("authorization") == event_id or event_id in s.get("authorizations", []):
                    return d.name
        return None

    def cancel_run(self, rid: str) -> dict:
        p = self.store.path(f".obai/cancel/{rid}")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("cancel")
        return {"run": rid, "cancel": "requested"}

    def _run_summary(self, rid: str, plan: dict, state: dict) -> dict:
        cache = self.store.folder(self._run_dir(rid))
        usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0, "latency_ms": 0}
        done = 0
        for i in plan["planned"]:
            answer = _answer(cache / f"{i['key']}.json")
            if answer is not None:
                done += 1
                u = answer["usage"]
                for k in usage:
                    usage[k] += u.get(k, 0) or 0
        return {"run": rid, "status": state["status"], "provider": plan["provider"],
                "passages": {"planned": len(plan["planned"]), "done": done, "failed": len(state["failures"]),
                             "withheld": len(plan["withheld"])},
                "withheld": [{k: w[k] for k in ("source", "block", "reason")} for w in plan["withheld"]],
                "failures": state["failures"], "usage": usage,
                "cost": {"actual_usd": state["spent_usd"] if plan["price"] else 0.0,
                         "basis": "measured from provider usage" if plan["price"] else plan["estimate"]["basis"],
                         "price": plan["price"], "budget_usd": plan["budget_usd"]},
                "stop_detail": state.get("stop_detail")}

    def _merge_run(self, rid: str, plan: dict, state: dict, *, request_id: str, expected_revision) -> dict:
        cache = self.store.folder(self._run_dir(rid))
        passages = {p["key"]: p for p in self._passages()}
        responses = []
        for i in plan["planned"]:
            answer = _answer(cache / f"{i['key']}.json")
            if answer is None and i["key"] not in {f["key"] for f in state["failures"]}:
                raise ObaiError("conflict", f"an answer of {rid} is missing, so nothing was merged; resume the run")
            if answer is not None and i["key"] in passages:
                responses.append((passages[i["key"]], answer["response"]))
        from .runs_merge import merge_candidates
        summary = self._run_summary(rid, plan, state)

        def fn(tx):
            res = merge_candidates(self, tx, responses, rid)
            tx.result_summary = {"run": rid, "created": res["created"], "revised": res["revised"],
                                 "reused": res["reused"], "unresolved": len(res["unresolved"]),
                                 "findings": res["findings"], "passages": summary["passages"],
                                 "withheld": summary["withheld"], "cost": summary["cost"], "status": "merged",
                                 "plan": {"provider": plan["provider"]}}
            run = {"id": rid, "stage": "term-extraction", "prompt": plan["prompt"], "provider": plan["provider"],
                   "data_classes_sent": plan["data_classes_sent"], "corpus_digest": plan["corpus_digest"],
                   "passages": summary["passages"], "withheld": summary["withheld"],
                   # failure messages can echo model output: they stay in the private run state
                   "failures": [{k: v for k, v in f.items() if k != "message"} for f in state["failures"]],
                   "usage": summary["usage"], "cost": summary["cost"],
                   "origin": "recorded (hand-authored, not model output)" if plan["provider"].get("recorded")
                   else ("live local model" if plan["provider"].get("local") else "live cloud model")
                   + (" via a non-official endpoint (stub/test)" if plan["provider"].get("custom_endpoint") else ""),
                   "outputs": res}
            tx.write_yaml(f"runs/{rid}.yaml", run)
            return {"merged": res, "summary": tx.result_summary}
        return self.mutate("extract.run", request_id, expected_revision, fn)

    # ------------------------------------------------------------------ comparison
    def compare_providers(self, providers: list, *, prompt_version: str = "term-extraction@1",
                          budget_usd: float | None = None, request_id: str) -> dict:
        """Same snapshot, same stage, no merge; reviewer precision stays pending human review."""
        results = []
        names_by = {}
        for i, prov in enumerate(providers):
            res = self.start_run(prov, prompt_version=prompt_version, budget_usd=budget_usd, merge=False,
                                 request_id=f"{request_id}-{i}")
            cache = self.store.folder(self._run_dir(res["run"]))
            cands, grounded = [], 0
            passages = {p["key"]: p for p in self._passages()}
            for f in sorted(cache.glob("*.json")):
                if f.name in ("state.json", "summary.json"):
                    continue
                d = json.loads(f.read_text())
                text = passages.get(f.stem, {}).get("block", {}).get("text", "").lower()
                for c in d["response"]["candidates"]:
                    cands.append(c["name"])
                    words = [w for w in __import__("re").findall(r"[a-zà-ÿ]{3,}", c["labels"].get("en", "").lower())]
                    if words and sum(w in text for w in words) / len(words) >= 0.5:
                        grounded += 1
            names = {__import__("re").sub(r"[^a-z]", "", n.lower()) for n in cands}
            names_by[res["run"]] = names
            planned = res["passages"]["planned"] or 1
            results.append({"run": res["run"], "provider": res["provider"], "status": res["status"],
                            "failure_rate": round(res["passages"]["failed"] / planned, 3),
                            "candidates": len(cands), "grounded_candidates": grounded,
                            "latency_ms_total": res["usage"]["latency_ms"], "usage": res["usage"], "cost": res["cost"]})
        runs = list(names_by)
        agreement = None
        if len(runs) == 2:
            a, b = names_by[runs[0]], names_by[runs[1]]
            agreement = round(len(a & b) / len(a | b), 3) if a | b else None
        report = {"snapshot": self.corpus_digest(), "prompt": prompt_version, "results": results,
                  "agreement_jaccard": agreement, "reviewer_precision": "pending human review (spot-check)"}
        p = self.store.path(f"reports/compare-{'-'.join(runs)}.json")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(pretty_json(report))
        return report

    # ------------------------------------------------------------------ prompt registry
    def prompt(self, version: str) -> tuple[str, str]:
        """Project prompt-registry/<family>@<n>.md overrides; otherwise the built-in version."""
        p = self.store.path(f"prompt-registry/{version}.md")
        if p.exists():
            text = p.read_text(encoding="utf-8")
            return text, sha256_bytes(text.encode("utf-8"))
        return load_prompt(version)

    def prompts(self) -> list[dict]:
        from .provider import PROMPT_DIR
        out = [{"version": p.stem, "origin": "built-in", "sha256": sha256_bytes(p.read_bytes())}
               for p in sorted(PROMPT_DIR.glob("*.md"))]
        d = self.store.folder("prompt-registry")
        if d.is_dir():
            out += [{"version": p.stem, "origin": "project", "sha256": sha256_bytes(p.read_bytes())}
                    for p in sorted(d.glob("*.md"))]
        return out

    def add_prompt(self, family: str, text: str, *, request_id: str) -> dict:
        from .util import check_id
        check_id(family, "prompt family")
        existing = [p["version"] for p in self.prompts() if p["version"].startswith(family + "@")]
        n = max([int(v.split("@")[1]) for v in existing if v.split("@")[1].isdigit()] or [0]) + 1
        version = f"{family}@{n}"

        def fn(tx):
            tx.write(f"prompt-registry/{version}.md", text)
            return {"version": version, "sha256": sha256_bytes(text.encode("utf-8"))}
        return self.mutate("prompt.add", request_id, None, fn)
