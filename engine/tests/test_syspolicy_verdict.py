"""BACKLOG 79 and 95: only two exact answers of Apple's pre-upload check are accepted, the second under strict
conditions. Nothing is uploaded here, and no real app is needed."""
import importlib.util
import json
import subprocess

import pytest
from conftest import REPO

spec = importlib.util.spec_from_file_location("syspolicy_verdict", REPO / "scripts/syspolicy_verdict.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)


def _finding(**over):
    return {"SyspolicyCheckErrorLevel": "Warning", "SyspolicyCheckShortError": "Incorrect Bundle Structure",
            "SyspolicyCheckLongError": "Resources directory contains Mach-o binaries.",
            "SyspolicyCheckErrorFile": "/x/build/release" + V.KNOWN_FILE, "SyspolicyCheckAdvice": "Move it", **over}


def _run(code, *findings):
    return V.verdict(code, json.dumps({"output": list(findings)}))


def test_the_known_warning_and_a_clean_answer_pass():
    assert _run(0) == (True, [])
    ok, lines = _run(70, _finding())
    assert ok and lines[0].startswith("expected warning")


@pytest.mark.parametrize("over", [
    {"SyspolicyCheckErrorLevel": "Fatal"}, {"SyspolicyCheckErrorLevel": "warning"},
    {"SyspolicyCheckShortError": "Codesign Error"}, {"SyspolicyCheckLongError": "Something else."},
    {"SyspolicyCheckErrorFile": "/x/OntologyBuilder.app/Contents/Resources/obai-engine/_internal/Python"},
    {"SyspolicyCheckErrorFile": ""}])
def test_anything_else_stops_the_upload_also_beside_the_known_warning(over):
    for findings in ([_finding(**over)], [_finding(), _finding(**over)], [_finding(**over), _finding()]):
        ok, lines = _run(70, *findings)
        assert not ok and any(line.startswith("PROBLEM") for line in lines)


@pytest.mark.parametrize("code,text", [
    (70, ""), (0, ""), (0, "not json"), (70, "{}"), (70, '{"output": null}'), (70, '{"output": [{}]}'),
    (70, '{"output": ["x"]}'), (70, '{"output": []}'), (65, '{"output": []}'), (1, '{"output": []}'), (0, "[]")])
def test_an_answer_that_is_not_understood_stops_the_upload(code, text):
    assert V.verdict(code, text)[0] is False


# ---- the generic refusal, when the engine is already notarized (BACKLOG 95)

APP = "build/release/OntologyBuilder.app"
ME = "Developer ID Application: Someone (ABCDE12345)"
GATEKEEPER = f"{APP}: rejected\nsource=Unnotarized Developer ID\norigin={ME}\n"


def _generic(**over):
    return {**_finding(SyspolicyCheckErrorLevel="Fatal", SyspolicyCheckShortError="Codesign Error",
                       SyspolicyCheckLongError=V.GENERIC[2], SyspolicyCheckErrorFile="/x/build/release" + V.GENERIC_FILE),
            **over}


def _with(code, conditions, *findings):
    return V.verdict(code, json.dumps({"output": list(findings)}), conditions)


def _never():
    pytest.fail("the conditions were asked")


class _Mac:
    """Stands in for codesign and spctl: the answers for a good app that is not notarized yet, and what was asked."""

    def __init__(self, **over):
        self.answers = {"signature": (0, ""), "engine": (0, ""), "gatekeeper": (3, GATEKEEPER), **over}
        self.asked = []

    def __call__(self, *command):
        what = "gatekeeper" if command[0].endswith("spctl") else "engine" if "--check-notarization" in command else "signature"
        self.asked.append((what, command))
        answer = self.answers[what]
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_the_generic_refusal_alone_passes_only_when_every_condition_is_met():
    ok, lines = _with(70, lambda: V.only_not_notarized(APP, ME, _Mac()), _generic())
    assert ok and len(lines) == 1 and lines[0].startswith("expected answer") and "BACKLOG 95" in lines[0]
    ok, lines = _with(70, lambda: ["reason one", "reason two"], _generic())
    assert not ok and lines[0].startswith("PROBLEM: Fatal: Codesign Error: Gatekeeper rejected this file.")
    assert lines[1:] == ["PROBLEM: not accepted: reason one", "PROBLEM: not accepted: reason two"]


def test_without_its_conditions_the_generic_refusal_stops_the_upload():
    ok, lines = _run(70, _generic())
    assert not ok and any("were not checked" in line for line in lines)


@pytest.mark.parametrize("over", [
    {"SyspolicyCheckErrorLevel": "Warning"}, {"SyspolicyCheckErrorLevel": "fatal"},
    {"SyspolicyCheckShortError": "Notary Error"}, {"SyspolicyCheckShortError": ""},
    {"SyspolicyCheckLongError": "Gatekeeper rejected this file."}, {"SyspolicyCheckLongError": V.GENERIC[2] + " More."},
    {"SyspolicyCheckLongError": "The signature was revoked."},
    {"SyspolicyCheckErrorFile": "/x" + V.KNOWN_FILE}, {"SyspolicyCheckErrorFile": "/x/OntologyBuilder.app"},
    {"SyspolicyCheckErrorFile": "/x/OntologyBuilder.app/Contents/Frameworks/Squirrel.framework/Versions/A/Squirrel"},
    {"SyspolicyCheckErrorFile": "/x/Other.app/Contents/MacOS/OntologyBuilder"}, {"SyspolicyCheckErrorFile": ""}])
def test_an_answer_that_is_not_exactly_the_generic_refusal_stops_the_upload(over):
    ok, lines = _with(70, _never, _generic(**over))
    assert not ok and lines[0].startswith("PROBLEM")


@pytest.mark.parametrize("other", [_finding(), _generic(), _finding(SyspolicyCheckErrorLevel="Fatal"),
                                   _finding(SyspolicyCheckLongError="Something else.")])
def test_the_generic_refusal_beside_anything_else_stops_the_upload(other):
    for findings in ([_generic(), other], [other, _generic()]):
        ok, lines = _with(70, _never, *findings)
        assert not ok and any(line.startswith("PROBLEM") and "Gatekeeper rejected" in line for line in lines)


@pytest.mark.parametrize("code", [-9, 0, 1, 3, 65, 71])
def test_the_generic_refusal_with_another_exit_code_stops_the_upload(code):
    assert _with(code, _never, _generic())[0] is False


def test_the_conditions_are_not_asked_for_the_answers_that_were_already_accepted():
    assert _with(0, _never) == (True, [])
    assert _with(70, _never, _finding())[0] is True


def test_every_condition_is_checked_on_this_app_with_macos_own_tools():
    for app in (APP, APP + "/"):
        mac = _Mac()
        assert V.only_not_notarized(app, ME, mac) == []
        assert mac.asked == [
            ("signature", ("/usr/bin/codesign", "--verify", "--deep", "--strict", APP)),
            ("engine", ("/usr/bin/codesign", "--verify", "--strict", "-R=notarized", "--check-notarization",
                        f"{APP}/Contents/Resources/obai-engine/obai-engine")),
            ("gatekeeper", ("/usr/sbin/spctl", "--assess", "--type", "execute", "-vv", APP))]


@pytest.mark.parametrize("over,reason", [
    ({"signature": (1, "")}, "signature is not valid"), ({"signature": (3, "")}, "signature is not valid"),
    ({"engine": (3, "code failed to satisfy specified code requirement(s)")}, "not already notarized"),
    ({"engine": (1, "")}, "not already notarized"), ({"engine": (-15, "")}, "not already notarized"),
    ({"gatekeeper": (0, f"{APP}: accepted\nsource=Notarized Developer ID\norigin={ME}\n")}, "Notarized Developer ID"),
    ({"gatekeeper": (0, GATEKEEPER)}, "exit code 0"), ({"gatekeeper": (1, GATEKEEPER)}, "exit code 1"),
    ({"gatekeeper": (3, "")}, "exit code 3"),
    ({"gatekeeper": (3, f"{APP}: a sealed resource is missing or invalid\n")}, "sealed resource"),
    ({"gatekeeper": (3, f"{APP}: rejected\nsource=no usable signature\n")}, "no usable signature"),
    ({"gatekeeper": (3, f"{APP}: CSSMERR_TP_CERT_REVOKED\n")}, "REVOKED"),
    ({"gatekeeper": (3, f"{APP}: rejected\nsource=Unnotarized Developer ID\n")}, "not exactly"),
    ({"gatekeeper": (3, GATEKEEPER + "override=security disabled\n")}, "override"),
    ({"gatekeeper": (3, "x" + GATEKEEPER)}, "not exactly"),
    ({"gatekeeper": (3, GATEKEEPER.replace("ABCDE12345", "ZZZZZ99999"))}, "ZZZZZ99999")])
def test_each_condition_that_is_not_met_stops_the_upload(over, reason):
    why = V.only_not_notarized(APP, ME, _Mac(**over))
    assert len(why) == 1 and reason in why[0], why
    assert _with(70, lambda: why, _generic())[0] is False


@pytest.mark.parametrize("what", ["signature", "engine", "gatekeeper"])
@pytest.mark.parametrize("error", [FileNotFoundError("missing"), PermissionError("no"), subprocess.TimeoutExpired("x", 120)])
def test_a_condition_that_cannot_be_checked_stops_the_upload(what, error):
    why = V.only_not_notarized(APP, ME, _Mac(**{what: error}))
    assert any("could not be run" in w and type(error).__name__ in w for w in why)


@pytest.mark.parametrize("identity", ["", "Apple Development: Someone (ABCDE12345)", "Developer ID Installer: Someone (ABCDE12345)"])
def test_an_unknown_signing_identity_stops_the_upload(identity):
    same = (3, f"{APP}: rejected\nsource=Unnotarized Developer ID\norigin={identity}\n")
    assert "identity is not known" in V.only_not_notarized(APP, identity, _Mac(gatekeeper=same))[0]


def test_the_program_itself_stops_without_a_real_app(tmp_path):
    """As notarize.sh runs it, with the real tools: the app does not exist, so its conditions are not met."""
    app = tmp_path / "OntologyBuilder.app"
    run = lambda *args, text: subprocess.run(["/usr/bin/env", "python3", str(REPO / "scripts/syspolicy_verdict.py"), *args],  # noqa: E731
                                             input=text, capture_output=True, text=True)
    r = run("70", str(app), ME, text=json.dumps({"output": [_generic()]}))
    assert r.returncode == 1 and "signature is not valid" in r.stdout and "not already notarized" in r.stdout
    assert run("70", text=json.dumps({"output": [_generic()]})).returncode != 0  # no app or identity given
    assert run("70", str(app), ME, text=json.dumps({"output": [_finding()]})).returncode == 0  # control: the known warning


def test_the_notarize_script_gives_this_app_and_its_identity_to_the_verdict():
    script = (REPO / "scripts/notarize.sh").read_text()
    assert script.count('scripts/syspolicy_verdict.py "$POLICY" "$APP" "$ID" <<<"$OUT"') == 1
    assert script.index('[[ -n "$ID" ]] || stop') < script.index('scripts/syspolicy_verdict.py "$POLICY"')
    assert script.index('codesign --verify --deep --strict "$APP"') < script.index('OUT="$(syspolicy_check')


def test_the_notarize_script_uses_the_verdict_before_anything_is_sent():
    script = (REPO / "scripts/notarize.sh").read_text()
    check, upload = script.index("scripts/syspolicy_verdict.py"), script.index("notarytool submit")
    assert check < script.index('if [[ "$PROFILE" == "--check" ]]') < upload
    assert script.count('OUT="$(syspolicy_check notary-submission "$APP" --json') == 1
