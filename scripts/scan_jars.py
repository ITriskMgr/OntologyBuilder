"""List the Java libraries bundled in the pinned ROBOT and WIDOCO jars, and look them up in OSV (BACKLOG 48).

Usage: .venv/bin/python scripts/scan_jars.py          list only, offline
       .venv/bin/python scripts/scan_jars.py --osv    also ask https://api.osv.dev (network)

Libraries come from META-INF/maven/*/*/pom.properties, so one shaded without that file is missed. With --osv only
public library names and versions are sent. A match means the library version is affected, not that the flaw can
be reached: OntologyBuilder gives both tools local files only.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OSV = "https://api.osv.dev/v1"


def pinned(tool: str) -> Path:
    lock = dict(ln.split("=", 1) for ln in (ROOT / "tools" / f"{tool}.lock").read_text().splitlines()
                if "=" in ln and not ln.startswith("#"))
    return ROOT / ".tools" / tool / lock["version"].strip() / f"{tool}.jar"


def libraries(jar: Path) -> list[tuple[str, str]]:
    """(group:artifact, version) for every Maven library recorded in the jar."""
    found = set()
    with zipfile.ZipFile(jar) as z:
        for name in z.namelist():
            if name.startswith("META-INF/maven/") and name.endswith("/pom.properties"):
                props = dict(ln.split("=", 1) for ln in z.read(name).decode("utf-8", "replace").splitlines()
                             if "=" in ln and not ln.startswith("#"))
                if {"groupId", "artifactId", "version"} <= props.keys():
                    found.add((f"{props['groupId'].strip()}:{props['artifactId'].strip()}", props["version"].strip()))
    return sorted(found)


def lookup(libs: list[tuple[str, str]]) -> list[dict]:
    import httpx
    with httpx.Client(timeout=60, headers={"User-Agent": "jar-scan"}) as c:
        r = c.post(f"{OSV}/querybatch", json={"queries": [
            {"package": {"ecosystem": "Maven", "name": n}, "version": v} for n, v in libs]})
        r.raise_for_status()
        results = r.json()["results"]
        if len(results) != len(libs) or any(x.get("next_page_token") for x in results):
            raise SystemExit("OSV gave an incomplete answer; nothing is reported")
        details: dict[str, dict] = {}
        out = []
        for (name, version), res in zip(libs, results):
            for v in res.get("vulns", []):
                if v["id"] not in details:
                    d = c.get(f"{OSV}/vulns/{v['id']}")
                    d.raise_for_status()
                    details[v["id"]] = d.json()
                d = details[v["id"]]
                out.append({"library": name, "version": version, "id": v["id"],
                            "aliases": [a for a in d.get("aliases", []) if a.startswith("CVE-")],
                            "severity": (d.get("database_specific") or {}).get("severity", "unknown"),
                            "summary": d.get("summary", "")})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--osv", action="store_true", help="look the libraries up in OSV (network)")
    args = ap.parse_args()
    report = {}
    for tool in ("robot", "widoco"):
        jar = pinned(tool)
        if not jar.exists():
            print(f"{jar} is missing: run scripts/setup.sh", file=sys.stderr)
            return 2
        libs = libraries(jar)
        report[tool] = {"jar": f"{jar.parent.name}/{jar.name}", "libraries": len(libs)}
        if args.osv:
            report[tool]["matches"] = lookup(libs)
        else:
            report[tool]["list"] = [f"{n}@{v}" for n, v in libs]
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
