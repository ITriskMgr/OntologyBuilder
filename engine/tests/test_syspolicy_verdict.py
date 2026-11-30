"""0.1.65 (BACKLOG 79): only one known warning of Apple's pre-upload check is accepted. Nothing is uploaded here."""
import importlib.util
import json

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


def test_the_notarize_script_uses_the_verdict_before_anything_is_sent():
    script = (REPO / "scripts/notarize.sh").read_text()
    check, upload = script.index("scripts/syspolicy_verdict.py"), script.index("notarytool submit")
    assert check < script.index('if [[ "$PROFILE" == "--check" ]]') < upload
    assert script.count('OUT="$(syspolicy_check notary-submission "$APP" --json') == 1
