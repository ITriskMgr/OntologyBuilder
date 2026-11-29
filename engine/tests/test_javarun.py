"""0.1.58 (BACKLOG 61): ROBOT and WIDOCO run only with the network denied. Connections here go to this Mac only."""
import http.server
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from conftest import REPO, build_demo

from obai import javarun, quality
from obai.util import ObaiError

OPEN = "(version 1)(allow default)"  # a caller's sandbox that allows the network and cannot hold another one
PROBE = ("import socket,sys\ns=socket.create_connection((sys.argv[1],int(sys.argv[2])),3)\nprint('CONNECTED')\n")


@pytest.fixture
def listener():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], hits
    srv.shutdown()


def _inside(profile, code):
    return subprocess.run([javarun.SANDBOX_EXEC, "-p", profile, sys.executable, "-c",
                           f"import sys; sys.path.insert(0, {str(REPO / 'engine')!r})\n" + code],
                          capture_output=True, text=True, timeout=60)


def test_a_command_cannot_connect_even_to_this_mac(tmp_path, listener):
    port, _ = listener
    cmd = [sys.executable, "-c", PROBE, "127.0.0.1", str(port)]
    assert "CONNECTED" in subprocess.run(cmd, capture_output=True, text=True).stdout  # control: it can, normally
    r, how = javarun.run_offline(cmd, tmp_path, 30)
    assert r.returncode != 0 and "Operation not permitted" in r.stderr and how == "network denied"


def test_inside_a_sandbox_that_allows_the_network_nothing_runs(tmp_path):
    marker = tmp_path / "ran"
    code = (f"from obai import javarun\nfrom obai.util import ObaiError\nfrom pathlib import Path\n"
            f"try:\n  javarun.run_offline(['/usr/bin/touch', {str(marker)!r}], Path({str(tmp_path)!r}), 20)\n"
            f"except ObaiError as e: print(e.code)\nprint(javarun.offline_problem())")
    r = _inside(OPEN, code)
    assert r.stdout.splitlines()[0] == "policy_denied" and "allows the network" in r.stdout, r.stderr
    assert not marker.exists()


@pytest.mark.parametrize("profile", [javarun.NO_NETWORK, "(version 1)(allow default)(deny network-outbound)"])
def test_inside_a_sandbox_that_denies_the_network_it_still_runs(profile):
    r = _inside(profile, "from obai import javarun\nprint(javarun.network_denied(), javarun.offline_problem())")
    assert r.stdout.strip() == "True None", (r.stdout, r.stderr)


def test_this_process_is_not_taken_for_offline():
    assert javarun.offline_problem() is None  # it can be denied
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(REPO / 'engine')!r})\n"
                        "from obai import javarun\nprint(javarun.network_denied())"], capture_output=True, text=True)
    if r.stdout.strip() == "True":
        pytest.skip("the tests themselves run with the network denied")
    assert r.stdout.strip() == "False"


@pytest.mark.parametrize("out,err,code", [("", "x sandbox_apply y", 71), ("", javarun.NESTED[1], 1),
                                          ("text", javarun.NESTED[1], 71), ("", javarun.NESTED[1] + "\nmore", 71)])
def test_text_from_an_ontology_never_removes_the_sandbox(tmp_path, monkeypatch, out, err, code):
    calls = []
    real = subprocess.run

    def run(args, **kw):
        calls.append(args)
        return real([sys.executable, "-c", f"import sys; sys.stdout.write({out!r}); sys.stderr.write({err!r}); "
                                           f"sys.exit({code})"], **kw)
    monkeypatch.setattr(javarun.subprocess, "run", run)
    monkeypatch.setattr(javarun, "network_denied", lambda: True)
    javarun.run_offline(["tool"], tmp_path, 20)
    assert len(calls) == 1 and calls[0][0] == javarun.SANDBOX_EXEC


def test_without_sandbox_exec_nothing_runs_and_the_gate_says_why(tmp_path, monkeypatch):
    svc = build_demo(tmp_path / "p")
    svc.build()
    monkeypatch.setattr(javarun, "SANDBOX_EXEC", "/nonexistent/sandbox-exec")
    with pytest.raises(ObaiError) as e:
        javarun.run_offline(["/usr/bin/true"], tmp_path, 5)
    assert e.value.code == "missing_dependency"
    rep = svc.check()
    by = {c["id"]: c for c in rep["gate"]["checks"]}
    for cid in ("QA-REASON-01", "QA-REASON-02", "QA-ELK-01", "QA-PROFILE-01"):
        assert by[cid]["status"] == "not_run" and "network cannot be denied" in by[cid]["detail"]
    assert rep["ok"] is False
    docs = svc.widoco_docs(svc.store.read_bytes("ontology/core.ttl"), {}, "0.1.0", None)
    assert docs["status"] == "not_run" and "network cannot be denied" in docs["detail"]
    with pytest.raises(ObaiError):
        svc.prepare_release()


def test_java_gets_a_fixed_environment_and_refuses_deserialization(tmp_path, monkeypatch):
    monkeypatch.setenv("JAVA_TOOL_OPTIONS", "-Dfrom.caller=yes")
    monkeypatch.setenv("JDK_JAVA_OPTIONS", "-Dfrom.caller=yes")
    r, _ = javarun.run_java(quality.toolchain()["java"], ["-XshowSettings:properties", "-version"], tmp_path, 60)
    text = r.stdout + r.stderr
    assert r.returncode == 0 and "from.caller" not in text and "Picked up" not in text
    assert "jdk.serialFilter = !*" in text and "file.encoding = UTF-8" in text
    assert f"java.io.tmpdir = {tmp_path.resolve()}" in text


def test_widoco_never_reaches_an_address_the_ontology_names(tmp_path, listener):
    """WIDOCO asks for an import's address. The control, without the sandbox, reaches this Mac's test server."""
    port, hits = listener
    svc = build_demo(tmp_path / "p")
    svc.build()
    ttl = svc.store.read_bytes("ontology/core.ttl").replace(b"https://example.org/obuv/0.1.0/ontology",
                                                            f"http://127.0.0.1:{port}/chosen-by-ontology".encode())
    assert b"chosen-by-ontology" in ttl
    docs = svc.widoco_docs(ttl, svc.serializations(ttl), "0.1.0", None)
    assert docs["status"] == "pass" and "network denied" in docs["detail"] and hits == []
    from obai.docs import widoco_jar
    (tmp_path / "core.ttl").write_bytes(ttl)
    subprocess.run([quality.toolchain()["java"], "-Djava.awt.headless=true", "-jar", str(widoco_jar()[0]), "-ontFile",
                    "core.ttl", "-outFolder", "out", "-getOntologyMetadata", "-lang", "en", "-rewriteAll"],
                   cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}, capture_output=True, timeout=120)
    assert any("chosen-by-ontology" in h for h in hits)
    assert Path(tmp_path / "out").exists()
