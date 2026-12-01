"""BACKLOG 80: the last checks of scripts/notarize.sh. Apple's tools are stand-ins here, and nothing is ever sent:
`xcrun notarytool` fails the test if it is called."""
import os
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
VERSION = "9.9.9"
CODESIGN = """#!/bin/bash
[[ "$1" == "-dv" ]] && echo "Authority=Developer ID Application: Test (TEAM)" >&2
exit "${CODESIGN_EXIT:-0}"
"""
# each call to `stapler validate` takes the next exit code of the plan; the last one is kept
XCRUN = """#!/bin/bash
echo "$*" >> "$CALLS"
[[ "$1 $2" == "stapler validate" ]] || { echo "unexpected: $*" >&2; exit 99; }
n="$(grep -c "stapler validate" "$CALLS")"
read -r -a plan <<<"$PLAN"
code="${plan[$((n - 1))]:-${plan[-1]}}"
exit "$code"
"""
XCRUN = XCRUN.replace("${plan[-1]}", "${plan[${#plan[@]}-1]}")  # macOS has bash 3.2
OTHER = """#!/bin/bash
echo "$(basename "$0") $*" >> "$CALLS"
[[ "$FAILS" == "$(basename "$0")" ]] && exit 3
exit 0
"""


@pytest.fixture
def run(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "scripts/notarize.sh", tmp_path / "scripts/notarize.sh")
    (tmp_path / "VERSION").write_text(VERSION + "\n")
    release = tmp_path / "build/release"
    (release / "OntologyBuilder.app/Contents").mkdir(parents=True)
    with open(release / "OntologyBuilder.app/Contents/Info.plist", "wb") as f:
        plistlib.dump({"CFBundleShortVersionString": VERSION}, f)
    for kind in ("zip", "dmg"):
        (release / f"OntologyBuilder-{VERSION}-arm64.{kind}").write_bytes(b"x")
    tools = tmp_path / "tools"
    tools.mkdir()
    for name, text in {"codesign": CODESIGN, "xcrun": XCRUN, "spctl": OTHER, "syspolicy_check": OTHER,
                       "security": OTHER}.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    calls = tmp_path / "calls"

    def go(arg, plan="0", **env):
        calls.write_text("")
        r = subprocess.run(["/bin/bash", str(tmp_path / "scripts/notarize.sh"), arg], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60,
                           env={**os.environ, "PATH": f"{tools}:/usr/bin:/bin", "CALLS": str(calls), "PLAN": plan,
                                "STAPLE_WAIT": "0", "FAILS": "", **env})
        made = calls.read_text().splitlines()
        assert not [c for c in made if "notarytool" in c or "stapler staple" in c]  # never sent, never attached
        return r, made
    go.root = tmp_path
    return go


def validations(made):
    return [c for c in made if c.startswith("stapler validate")]


def test_a_good_release_passes_at_once(run):
    r, made = run("--verify")
    assert r.returncode == 0 and "NOTARIZATION VERIFIED" in r.stdout, r.stderr
    assert len(validations(made)) == 2 and [c.split()[0] for c in made[2:]] == ["syspolicy_check", "spctl", "spctl"]
    assert "security" not in " ".join(made)  # the identity in the Keychain is only needed to sign


def test_error_68_is_tried_again_for_the_app_and_for_the_disk_image(run):
    r, made = run("--verify", "68 68 0 68 0")
    assert r.returncode == 0 and "NOTARIZATION VERIFIED" in r.stdout
    tried = validations(made)
    assert [c.endswith(".dmg") for c in tried] == [False, False, False, True, True]
    assert r.stdout.count("did not answer (attempt") == 3


def test_error_68_every_time_is_never_a_pass(run):
    r, made = run("--verify", "68")
    assert r.returncode == 1 and len(validations(made)) == 5 == len(made)  # no later check hides it
    assert "is NOT checked" in r.stderr and "Nothing has to be uploaded again" in r.stderr
    assert "VERIFIED" not in r.stdout


@pytest.mark.parametrize("code", ["65", "66", "1", "69", "168"])
def test_any_other_answer_stops_at_once(run, code):
    r, made = run("--verify", code)
    assert r.returncode == 1 and len(made) == 1
    assert f"is not valid (stapler error {code})" in r.stderr and "VERIFIED" not in r.stdout


def test_a_bad_ticket_after_error_68_is_still_refused(run):
    r, made = run("--verify", "68 65 0")
    assert r.returncode == 1 and len(made) == 2 and "stapler error 65" in r.stderr


@pytest.mark.parametrize("tool", ["syspolicy_check", "spctl"])
def test_the_other_checks_are_still_required(run, tool):
    r, _ = run("--verify", FAILS=tool)
    assert r.returncode == 1 and "STOPPED" in r.stderr and "VERIFIED" not in r.stdout


def test_a_bad_signature_another_version_or_an_unknown_option_stops_first(run):
    r, made = run("--verify", CODESIGN_EXIT="1")
    assert r.returncode == 1 and made == []
    r, made = run("--verfy")
    assert r.returncode == 1 and "unknown option" in r.stderr and made == []
    (run.root / "VERSION").write_text("9.9.10\n")
    r, made = run("--verify")
    assert r.returncode == 1 and made == []


def test_the_full_run_ends_with_the_same_checks():
    """Read from the script, because running it would upload: both paths use one function, after both uploads."""
    text = (REPO / "scripts/notarize.sh").read_text()
    assert text.count("xcrun stapler validate") == 1
    last = text[text.index('staple "$DMG"'):]
    assert last.index("verify_release") < last.index("NOTARIZED AND STAPLED") and "submit" not in last
