"""Decide from `syspolicy_check notary-submission APP --json` whether the app may be uploaded (BACKLOG 79).

    syspolicy_check notary-submission APP --json > out.json; python3 scripts/syspolicy_verdict.py $? < out.json

syspolicy_check exits with 70 even when it only gives a warning. One warning is expected on every build that is not
notarized yet: the frozen engine's program is in Resources. Apple accepted 0.1.60 with its programs in the same
places, and its log for the rejected 0.1.59 does not list this. Only that exact warning passes. Anything else stops
the upload: a fatal problem, another warning, another file, or an answer that cannot be read. Uses only the standard
library, and sends nothing.
"""
import json
import sys

KNOWN = ("Warning", "Incorrect Bundle Structure", "Resources directory contains Mach-o binaries.")
KNOWN_FILE = "/OntologyBuilder.app/Contents/Resources/obai-engine/obai-engine"


def verdict(code: int, text: str) -> tuple[bool, list[str]]:
    """(may be uploaded, one line per finding)"""
    try:
        findings = json.loads(text)["output"]
        rows = [tuple(str(f[k]) for k in ("SyspolicyCheckErrorLevel", "SyspolicyCheckShortError",
                                          "SyspolicyCheckLongError", "SyspolicyCheckErrorFile")) for f in findings]
    except (ValueError, KeyError, TypeError):
        return False, [f"the answer cannot be read (exit code {code})"]
    if code not in (0, 70) or (code == 70 and not rows):
        return False, [f"unexpected exit code {code} with {len(rows)} finding(s)"]
    ok = True
    lines = []
    for level, short, long, file in rows:
        known = (level, short, long) == KNOWN and file.endswith(KNOWN_FILE)
        ok = ok and known
        lines.append(f"{'expected warning' if known else 'PROBLEM'}: {level}: {short}: {long} {file}")
    return ok, lines


if __name__ == "__main__":
    allowed, report = verdict(int(sys.argv[1]), sys.stdin.read())
    for line in report:
        print("   " + line)
    raise SystemExit(0 if allowed else 1)
