"""Decide from `syspolicy_check notary-submission APP --json` whether the app may be uploaded (BACKLOG 79 and 95).

    syspolicy_check notary-submission APP --json > out.json
    python3 scripts/syspolicy_verdict.py EXIT_CODE APP IDENTITY < out.json

syspolicy_check exits with 70 even when it only gives a warning. One warning is expected on every build that is not
notarized yet: the frozen engine's program is in Resources. Apple accepted 0.1.60 with its programs in the same
places, and its log for the rejected 0.1.59 does not list this.

When the engine is the same program as in a notarized app, Apple already knows it, and the tool leaves that warning
out (0.1.82 has the engine of 0.1.81; the same is true of 0.1.59 and 0.1.60). With nothing else to report, it then
gives only a generic refusal of the main program. Apple does not document it; the likely reading is that the app is
not notarized yet, so it passes only under all the conditions of `only_not_notarized`.

Only those two exact answers pass, never together. Anything else stops the upload: another problem, warning or
file, a condition that is not met or cannot be checked, or an answer that cannot be read. Apple's notary
service still decides. Uses only the standard library and macOS's own tools. It uploads nothing; only for the second
answer, macOS asks Apple whether the engine is notarized, as Gatekeeper does.
"""
import json
import subprocess
import sys

KNOWN = ("Warning", "Incorrect Bundle Structure", "Resources directory contains Mach-o binaries.")
KNOWN_FILE = "/OntologyBuilder.app/Contents/Resources/obai-engine/obai-engine"
GENERIC = ("Fatal", "Codesign Error",
           "Gatekeeper rejected this file. If there isn't a more descriptive error elsewhere in this output, please "
           "file a Feedback through Feedback Assistant.app so we can continue to improve syspolicy_check. Please "
           "include the app bundle you are checking and a sysdiagnose taken immediately after running "
           "syspolicy_check.")
GENERIC_FILE = "/OntologyBuilder.app/Contents/MacOS/OntologyBuilder"


def _run(*command: str) -> tuple[int, str]:
    r = subprocess.run(command, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def only_not_notarized(app: str, identity: str, run=_run) -> list[str]:
    """Why the generic refusal cannot be explained only by an app that is not notarized yet; empty when it can."""
    app = app.rstrip("/")
    why = []
    try:
        if not identity.startswith("Developer ID Application: "):
            why.append("the app's signing identity is not known")
        code, _ = run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
        if code != 0:
            why.append("the app's signature is not valid")
        code, _ = run("/usr/bin/codesign", "--verify", "--strict", "-R=notarized", "--check-notarization",
                      app + KNOWN_FILE.removeprefix("/OntologyBuilder.app"))
        if code != 0:
            why.append("the engine program is not already notarized, or Apple could not be asked")
        code, text = run("/usr/sbin/spctl", "--assess", "--type", "execute", "-vv", app)
        want = [f"{app}: rejected", "source=Unnotarized Developer ID", f"origin={identity}"]
        if code != 3 or text.strip().splitlines() != want:
            why.append("Gatekeeper's answer is not exactly \"Unnotarized Developer ID\" with this signing identity: "
                       f"exit code {code}, {' / '.join(text.strip().splitlines())[:300]}")
    except (OSError, subprocess.SubprocessError) as e:
        why.append(f"a check could not be run ({type(e).__name__})")
    return why


def verdict(code: int, text: str, conditions=lambda: ["its conditions were not checked"]) -> tuple[bool, list[str]]:
    """(may be uploaded, one line per finding). `conditions` is asked only for the generic refusal alone."""
    try:
        findings = json.loads(text)["output"]
        rows = [tuple(str(f[k]) for k in ("SyspolicyCheckErrorLevel", "SyspolicyCheckShortError",
                                          "SyspolicyCheckLongError", "SyspolicyCheckErrorFile")) for f in findings]
    except (ValueError, KeyError, TypeError):
        return False, [f"the answer cannot be read (exit code {code})"]
    if code not in (0, 70) or (code == 70 and not rows):
        return False, [f"unexpected exit code {code} with {len(rows)} finding(s)"]
    if code == 70 and len(rows) == 1 and rows[0][:3] == GENERIC and rows[0][3].endswith(GENERIC_FILE):
        why = conditions()
        if not why:
            return True, ["expected answer: only a generic refusal. The app's signature is valid, its engine program is "
                          "already notarized, and Gatekeeper says \"Unnotarized Developer ID\" (BACKLOG 95)"]
        return False, [f"PROBLEM: {': '.join(rows[0])}", *(f"PROBLEM: not accepted: {w}" for w in why)]
    ok = True
    lines = []
    for level, short, long, file in rows:
        known = (level, short, long) == KNOWN and file.endswith(KNOWN_FILE)
        ok = ok and known
        lines.append(f"{'expected warning' if known else 'PROBLEM'}: {level}: {short}: {long} {file}")
    return ok, lines


if __name__ == "__main__":
    allowed, report = verdict(int(sys.argv[1]), sys.stdin.read(), lambda: only_not_notarized(sys.argv[2], sys.argv[3]))
    for line in report:
        print("   " + line)
    raise SystemExit(0 if allowed else 1)
