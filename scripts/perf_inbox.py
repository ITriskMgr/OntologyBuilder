"""Inbox performance on the reference Mac (spec §8: p95 < 500 ms for paged inbox filtering after indexing,
30 runs, 50,000 proposals). Usage: .venv/bin/python scripts/perf_inbox.py [N] [RUNS]

Generates a synthetic fixture project under workspace/perf/ (proposal files written directly, then trusted
as the store baseline), builds the index once (reported separately), then times each query type RUNS times
through ApplicationService.inbox, which includes the index freshness check on every call.
"""
from __future__ import annotations

import json
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from obai import __version__  # noqa: E402
from obai.service import ApplicationService  # noqa: E402
from obai.util import digest, dump_yaml  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 50_000
RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 30
OUT = ROOT / "workspace" / "perf"
WORDS = ["agent", "skill", "release", "manifest", "dependency", "channel", "owner", "bundle", "revision", "policy",
         "risk", "control", "asset", "threat", "process", "record"]


def sysinfo() -> dict:
    def sh(*a):
        try:
            return subprocess.run(a, capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:  # noqa: BLE001
            return ""
    return {"model": sh("sysctl", "-n", "hw.model"), "memory_bytes": sh("sysctl", "-n", "hw.memsize"),
            "cpu": sh("sysctl", "-n", "machdep.cpu.brand_string"), "macos": platform.mac_ver()[0],
            "python": platform.python_version(), "sqlite": __import__("sqlite3").sqlite_version,
            "obai": __version__, "disk": "internal SSD (APFS)"}


def make_project() -> ApplicationService:
    if OUT.exists():
        shutil.rmtree(OUT)
    proj = OUT / "project"
    ApplicationService.init_project(proj, "Inbox performance (synthetic)", "https://example.org/perf/",
                                    fixture=True, data_origin="synthetic generated proposals for performance tests")
    svc = ApplicationService(proj)
    d = proj / "src" / "proposals"
    d.mkdir(parents=True, exist_ok=True)
    for i in range(1, N + 1):
        w1, w2 = WORDS[i % len(WORDS)], WORDS[(i // len(WORDS)) % len(WORDS)]
        name = f"{w1.capitalize()}{w2.capitalize()}{i:05d}"
        payload = {"kind": "class" if i % 5 else "object_property", "name": name if i % 5 else name[0].lower() + name[1:],
                   "labels": {"en": f"{w1} {w2} {i}", "fr": f"{w2} de {w1} {i}"},
                   "definitions": {"en": f"Synthetic {w1} {w2} {i}.", "fr": f"{w2} {w1} synthétique {i}."},
                   "translation": {}}
        rev = {"revision": 1, "payload": payload, "evidence": [], "origin": {"manual": "perf generator"},
               "hash": digest({"payload": payload, "evidence": []})}
        rev["hash"] = svc._rev_hash(payload, [])
        prop = {"id": f"P-{i:05d}", "group": f"terms/g{i % 20:02d}", "revisions": [rev]}
        (d / f"P-{i:05d}.yaml").write_bytes(dump_yaml(prop))
    svc.store.baseline()
    return svc


def timed(fn) -> float:
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000


def main() -> int:
    t0 = time.perf_counter()
    svc = make_project()
    gen_s = time.perf_counter() - t0
    index_ms = timed(lambda: svc.inbox(limit=50))
    queries = {
        "first page": dict(limit=50),
        "status filter": dict(status="proposed", limit=50),
        "group filter, page 40": dict(group="terms/g07", offset=2000, limit=50),
        "text search": dict(q="dependency de risk", limit=50),
        "sort by name, deep page": dict(sort="name", offset=40000, limit=50),
        "kind + search": dict(kind="object_property", q="channel", limit=50),
    }
    results, all_ms = {}, []
    for label, kw in queries.items():
        ms = [timed(lambda kw=kw: svc.inbox(**kw)) for _ in range(RUNS)]
        all_ms += ms
        q = statistics.quantiles(ms, n=20)
        results[label] = {"p50_ms": round(statistics.median(ms), 1), "p95_ms": round(q[18], 1),
                          "max_ms": round(max(ms), 1), "total_rows": svc.inbox(**kw)["total"]}
    # after a write: add a reviewer note, then fetch the next page (incremental index update + query)
    def note_then_page(i):
        svc.add_note(f"P-{(i * 97) % N + 1:05d}", "comment", reviewer="perf", text=f"note {i}", request_id=f"perf-n{i}")
        t = time.perf_counter()
        svc.inbox(status="proposed", offset=i * 50, limit=50)
        return (time.perf_counter() - t) * 1000
    ms = [note_then_page(i) for i in range(RUNS)]
    all_ms += ms
    q = statistics.quantiles(ms, n=20)
    results["page after a note (incremental update)"] = {"p50_ms": round(statistics.median(ms), 1),
                                                          "p95_ms": round(q[18], 1), "max_ms": round(max(ms), 1)}
    ms = [timed(lambda i=i: svc._state_of(f"P-{(i * 131) % N + 1:05d}")) for i in range(RUNS)]
    all_ms += ms
    q = statistics.quantiles(ms, n=20)
    results["open one proposal's state"] = {"p50_ms": round(statistics.median(ms), 1), "p95_ms": round(q[18], 1),
                                            "max_ms": round(max(ms), 1)}
    p95 = statistics.quantiles(all_ms, n=20)[18]
    report = {"target": "p95 < 500 ms, paged inbox filtering after indexing, 30 runs per query (writes excluded from the timing)",
              "proposals": N, "runs_per_query": RUNS, "machine": sysinfo(), "generate_s": round(gen_s, 1),
              "first_index_build_ms": round(index_ms, 0), "queries": results, "overall_p95_ms": round(p95, 1),
              "met": p95 < 500}
    (OUT / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
