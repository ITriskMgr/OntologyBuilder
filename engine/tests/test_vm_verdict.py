"""BACKLOG 96: the fresh-Mac test passes only if every step and each file's own result is ok. No VM is needed here."""
import importlib.util
import json
import os
import re
import subprocess

import pytest
from conftest import REPO

spec = importlib.util.spec_from_file_location("vm_verdict", REPO / "scripts/vm_verdict.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)

ZIP = "build/release/OntologyBuilder-1.2.3-arm64.zip"
GUEST = REPO / "scripts/vm/guest-journey.sh"


def _report(folder, gatekeeper=False, control=False, without=(), failed=()):
    need = V.STEPS + (V.GATEKEEPER if gatekeeper else V.PLAIN) + (("control-refused",) if control else ())
    rows = [json.dumps({"step": s, "ok": s not in failed, "detail": ""}) for s in need if s not in without]
    (folder / "report.jsonl").write_text("\n".join(["a line that is not a step", *rows]) + "\n")


def _smoke(**over):
    return {"engine_version": "1.2.3", "review": {"ok": True, "failed": []}, "projects": {"add_term": {"ok": True, "failed": []},
            "failed": [], "ok": True}, "ok": True, **over}


@pytest.fixture
def run(tmp_path):
    """A test that passed."""
    _report(tmp_path)
    for name, data in {"smoke.json": _smoke(), "doctor.json": {"obai": "1.2.3", "ok": True},
                       "check.json": {"gate": {"ok": True}, "ok": True}, "publish-verify.json": {"ok": True}}.items():
        (tmp_path / name).write_text(json.dumps(data, indent=2))
    return tmp_path


def test_a_test_that_passed(run):
    assert V.verdict(run, ZIP, 0) == []
    _report(run, gatekeeper=True, control=True)
    assert V.verdict(run, ZIP, 0, True, True) == []


def test_a_failed_screen_check_is_not_hidden_by_its_parts(run):
    """What happened with 0.1.76, 0.1.81 and 0.1.83: every step is ok, but the file's own result is false."""
    bad = {"add_term": {"ok": False, "failed": ["the form closes", "a name in use is refused"]}, "failed": ["add_term"], "ok": False}
    text = json.dumps(_smoke(projects=bad, ok=False), indent=2)
    (run / "smoke.json").write_text(text)
    assert '"ok": true' in text  # control: what the old check looked for
    assert V.verdict(run, ZIP, 0) == [
        "smoke.json: its own result is not ok",
        "smoke.json: projects.add_term: the form closes, a name in use is refused",
        "smoke.json: projects: add_term"]


def test_the_reason_without_a_list_of_failures(run):
    (run / "smoke.json").write_text(json.dumps(_smoke(draft={"forms": {"design": {"ok": False}, "ok": False}, "ok": False}, ok=False)))
    assert V.verdict(run, ZIP, 0) == ["smoke.json: its own result is not ok", "smoke.json: draft.forms.design"]


@pytest.mark.parametrize("name", list(V.FILES))
@pytest.mark.parametrize("ok", [False, None, "true", 1])
def test_each_file_needs_its_own_result(run, name, ok):
    data = json.loads((run / name).read_text())
    data["part"] = {"ok": True}
    data["ok"] = ok
    (run / name).write_text(json.dumps(data))
    assert V.verdict(run, ZIP, 0) == [f"{name}: its own result is not ok"]
    del data["ok"]
    (run / name).write_text(json.dumps(data))
    assert V.verdict(run, ZIP, 0) == [f"{name}: its own result is not ok"]


@pytest.mark.parametrize("name", list(V.FILES))
def test_a_file_that_is_missing_incomplete_or_not_an_object_is_refused(run, name):
    text = (run / name).read_text()
    for part in ("", text[: len(text) // 2], text.rstrip()[:-1], "[]", "true", "null"):
        (run / name).write_text(part)
        assert V.verdict(run, ZIP, 0) == [f"{name} is not complete"], part
    (run / name).write_bytes(b"\xff\xfe")
    assert V.verdict(run, ZIP, 0) == [f"{name} cannot be read"]
    (run / name).unlink()
    assert V.verdict(run, ZIP, 0) == [f"{name} is missing"]


@pytest.mark.parametrize("name", ["report.jsonl", *V.FILES])
def test_a_file_from_an_earlier_run_is_refused(run, name):
    for f in run.iterdir():
        os.utime(f, (2000, 2000))
    assert V.verdict(run, ZIP, 2000) == []  # control: as old as the start
    os.utime(run / name, (1999, 1999))
    assert V.verdict(run, ZIP, 2000) == [f"{name} is from an earlier run"]


def test_another_version_is_refused(run):
    assert V.verdict(run, "x/OntologyBuilder-1.2.4-arm64.zip", 0) == [
        "smoke.json is for version 1.2.3, not 1.2.4", "doctor.json is for version 1.2.3, not 1.2.4"]
    for name in ("other.zip", "OntologyBuilder-1.2.3-arm64.zip.part", "OntologyBuilder--arm64.zip"):
        assert "cannot be read" in V.verdict(run, name, 0)[0]


@pytest.mark.parametrize("gatekeeper, control", [(False, False), (True, False), (True, True)])
def test_every_step_must_be_there_and_ok(run, gatekeeper, control):
    need = V.STEPS + (V.GATEKEEPER if gatekeeper else V.PLAIN) + (("control-refused",) if control else ())
    for step in need:
        _report(run, gatekeeper, control, without=[step])
        assert V.verdict(run, ZIP, 0, gatekeeper, control) == [f"missing steps: {step}"]
        _report(run, gatekeeper, control, failed=[step])
        assert V.verdict(run, ZIP, 0, gatekeeper, control) == [f"step {step} failed"]


def test_the_steps_of_one_mode_do_not_pass_for_the_other(run):
    assert V.verdict(run, ZIP, 0, True, True) == ["missing steps: gatekeeper-on, quarantined, gatekeeper, control-refused"]
    _report(run, gatekeeper=True)
    assert V.verdict(run, ZIP, 0) == ["missing steps: gatekeeper-not-tested"]


def test_a_step_that_cannot_be_read_or_is_not_exactly_true_is_refused(run):
    text = (run / "report.jsonl").read_text()
    for line, problem in (('{"step": "doc', "report.jsonl: a step cannot be read"), ('{"ok": true}', "report.jsonl: a step cannot be read"),
                          ('{"step": "doctor", "ok": "true"}', "step doctor failed")):
        (run / "report.jsonl").write_text(text + line + "\n")
        assert V.verdict(run, ZIP, 0) == [problem]


def test_the_program_itself(run):
    def call(*args):
        return subprocess.run(["/usr/bin/env", "python3", str(REPO / "scripts/vm_verdict.py"), *args], capture_output=True, text=True)

    r = call(str(run), ZIP, "0")
    assert r.returncode == 0 and r.stdout == "FRESH-MAC TEST (Gatekeeper not tested) PASSED\n"
    r = call(str(run), ZIP, "0", "--gatekeeper")
    assert r.returncode == 1 and r.stdout.endswith("FRESH-MAC TEST (Gatekeeper on) FAILED\n") and "PASSED" not in r.stdout
    (run / "smoke.json").write_text(json.dumps(_smoke(ok=False)))
    r = call(str(run), ZIP, "0")
    assert r.returncode == 1 and "PROBLEM: smoke.json: its own result is not ok" in r.stdout and "PASSED" not in r.stdout
    assert call(str(run), ZIP, "0", "--gatekeper").returncode != 0
    assert call(str(run), ZIP).returncode != 0


def test_the_guest_reads_the_files_own_result(tmp_path):
    """The guest's own function, with the plutil of macOS."""
    function = re.search(r"^own_ok\(\) \{.*\}$", GUEST.read_text(), re.M).group(0)
    f = tmp_path / "smoke.json"

    def own(text):
        if text is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(text)
        r = subprocess.run(["/bin/bash", "-uc", function + '\nown_ok "$1"', "x", str(f)], capture_output=True, text=True)
        assert r.returncode == 0
        return r.stdout

    good, bad = json.dumps(_smoke(nothing=None), indent=2), json.dumps(_smoke(nothing=None, ok=False), indent=2)
    assert own(good) == "true" and own(bad) == "false" and '"ok": true' in bad
    for text in (None, "", good[: len(good) // 2], good[:-1], "[]", json.dumps({"part": {"ok": True}}), '{"ok": null}', '{"ok": "yes"}'):
        assert own(text) == "", text


def test_the_scripts_use_these_checks():
    guest = GUEST.read_text()
    assert '"ok": true' not in guest  # no search for a part that is ok
    assert guest.count('[[ "$(own_ok "$SMOKE_OUT")" == true ]]') == 1 and guest.count('[[ "$(own_ok "$W/check.json")" == true ]]') == 1
    assert '[[ -n "$(own_ok "$SMOKE_OUT")" ]] && break' in guest  # waits for a complete file
    for step in V.STEPS + V.PLAIN + V.GATEKEEPER + ("control-refused",):
        assert re.search(rf'say {re.escape(step)} |"step":"{re.escape(step)}"', guest), step
    host = (REPO / "scripts/vm-install-test.sh").read_text()
    assert host.rstrip().endswith('python3 scripts/vm_verdict.py "${CHECK[@]}"') and 'CHECK=("$OUT" "$ZIP" "$STARTED")' in host
    assert host.index('STARTED="$(date +%s)"') < host.index('"$TART" run') < host.index("tee \"$OUT/report.jsonl\"")
    assert all(name in host for name in V.FILES)
