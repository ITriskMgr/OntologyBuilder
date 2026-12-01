"""Decide whether the fresh-Mac test passed (BACKLOG 96). scripts/vm-install-test.sh runs it last.

    python3 scripts/vm_verdict.py REPORT_FOLDER ZIP STARTED [--gatekeeper] [--control]

The steps are not enough: from 0.1.24 to 0.1.83, the step `app-launch` passed as soon as any part of smoke.json was
ok, so it hid failed screen checks. Every step must be there and ok, and so must each file's own result, at its top
level. A file is refused if it is missing, incomplete, from before STARTED (seconds since 1970: a failed copy leaves
the previous run's file), or from another version than ZIP's. Uses only the standard library.
"""
import json
import re
import sys
from pathlib import Path

STEPS = ("machine", "no-system-java", "no-developer-tools", "no-homebrew", "install", "signature", "app-launch",
         "owner-key-helper-loads", "doctor", "journey", "publication", "docs-open", "reasoner-checks",
         "backup-restore", "no-orphan-engine", "done")
PLAIN = ("gatekeeper-not-tested",)
GATEKEEPER = ("gatekeeper-on", "quarantined", "gatekeeper")
FILES = {"smoke.json": "engine_version", "doctor.json": "obai", "check.json": "", "publish-verify.json": ""}


def failures(value, path: str = "") -> list:
    """The parts that say ok: false, with what they list as failed. A part without a list is left out when a smaller
    part explains it."""
    found = []
    if isinstance(value, dict):
        for key, part in value.items():
            found += failures(part, f"{path}.{key}" if path else str(key))
        listed = value.get("failed") if isinstance(value.get("failed"), list) else []
        if path and value.get("ok") is False and (listed or not found):
            found.append(": ".join([path, *([", ".join(map(str, listed))] if listed else [])]))
    elif isinstance(value, list):
        for n, part in enumerate(value):
            found += failures(part, f"{path}[{n}]")
    return found


def _read(path: Path, started: int):
    """(content, problem): one of them is None."""
    try:
        if path.stat().st_mtime < started:
            return None, "is from an earlier run"
        return path.read_text(encoding="utf-8"), None
    except FileNotFoundError:
        return None, "is missing"
    except (OSError, UnicodeDecodeError):
        return None, "cannot be read"


def check_steps(text: str, gatekeeper: bool, control: bool) -> list:
    problems, seen = [], set()
    for line in text.splitlines():
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
            step, ok = row["step"], row["ok"]
        except (ValueError, KeyError, TypeError):
            problems.append("report.jsonl: a step cannot be read")
            continue
        seen.add(step)
        if ok is not True:
            problems.append(f"step {step} failed")
    need = STEPS + (GATEKEEPER if gatekeeper else PLAIN) + (("control-refused",) if control else ())
    missing = [s for s in need if s not in seen]
    return problems + ([f"missing steps: {', '.join(missing)}"] if missing else [])


def verdict(folder, zip_name: str, started: int, gatekeeper: bool = False, control: bool = False) -> list:
    """Every problem found. The test passed only if there is none."""
    named = re.fullmatch(r"OntologyBuilder-(\d+\.\d+\.\d+)-arm64\.zip", Path(zip_name).name)
    if not named:
        return [f"the version cannot be read from the name of {zip_name}"]
    text, problem = _read(Path(folder) / "report.jsonl", started)
    problems = [f"report.jsonl {problem}"] if text is None else check_steps(text, gatekeeper, control)
    for name, version_key in FILES.items():
        text, problem = _read(Path(folder) / name, started)
        if text is None:
            problems.append(f"{name} {problem}")
            continue
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            problems.append(f"{name} is not complete")
            continue
        if data.get("ok") is not True:
            problems += [f"{name}: its own result is not ok", *(f"{name}: {f}" for f in failures(data))]
        if version_key and data.get(version_key) != named.group(1):
            problems.append(f"{name} is for version {data.get(version_key)}, not {named.group(1)}")
    return problems


def main(args: list) -> int:
    folder, zip_name, started, *options = args
    unknown = set(options) - {"--gatekeeper", "--control"}
    if unknown:
        raise SystemExit(f"unknown option: {', '.join(sorted(unknown))}")
    gatekeeper = "--gatekeeper" in options
    problems = verdict(folder, zip_name, int(started), gatekeeper, "--control" in options)
    for line in problems:
        print("   PROBLEM: " + line)
    print("FRESH-MAC TEST", "(Gatekeeper on)" if gatekeeper else "(Gatekeeper not tested)",
          "FAILED" if problems else "PASSED")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
