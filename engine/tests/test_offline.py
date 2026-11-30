"""0.1.72 (BACKLOG 86): queries, SHACL rules and RDF formats never contact a server or read another file. The only
server is a stub on this Mac, and all the data is made up. Some tests switch the text checks off, so that only
macOS's sandbox is left; there is no such switch in the program."""
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import rdflib
from conftest import build_demo

from obai import javarun, offline, quality
from obai.compat import compare
from obai.publish import PublishMixin
from obai.release import verify_bundle
from obai.service import run_oracle
from obai.util import ObaiError

DATA = '<http://x/a> a <http://x/C> ; <http://x/b> "MADE-UP-DATA" .'
ROWS = {"kind": "rows", "columns": ["x"]}


@pytest.fixture
def stub():
    got = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            n = int(self.headers.get("content-length") or 0)
            got.append(urllib.parse.unquote_plus(self.path + " " + self.rfile.read(n).decode("utf-8", "replace")))
            kind, body = ("application/ld+json", b'{"@context":{"n":"http://x/n"}}') if "ctx" in self.path else (
                "application/sparql-results+json", b'{"head":{"vars":["x"]},"results":{"bindings":[]}}')
            self.send_response(200)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = _answer

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    urllib.request.urlopen(url + "control").read()
    assert len(got) == 1  # control: a request to this stub is seen
    got.clear()
    yield url, got
    server.shutdown()
    server.server_close()


@pytest.fixture
def no_text_checks(monkeypatch):
    monkeypatch.setattr(offline, "uses_service", lambda q: False)
    monkeypatch.setattr(offline, "has_context", lambda d: False)


QUERIES = {
    "plain": "SELECT ?x WHERE { ?s <http://x/b> ?x . SERVICE <URL> { ?p ?q ?r } }",
    "lower case": "select ?x where { ?s <http://x/b> ?x . service <URL> { ?p ?q ?r } }",
    "silent": "SELECT ?x WHERE { ?s <http://x/b> ?x . SERVICE SILENT <URL> { ?p ?q ?r } }",
    "optional": "SELECT ?x WHERE { ?s <http://x/b> ?x . OPTIONAL { SERVICE <URL> { ?p ?q ?r } } }",
    "subquery": "SELECT ?x WHERE { ?s <http://x/b> ?x { SELECT * WHERE { SERVICE <URL> { ?p ?q ?r } } } }",
    "lateral": 'SELECT ?x WHERE { ?s <http://x/b> ?x . BIND(IRI(CONCAT("URL", ENCODE_FOR_URI(?x))) AS ?u) '
               "LATERAL { SERVICE ?u { ?p ?q ?r } } }",
    "comment before": "SELECT ?x WHERE { ?s <http://x/b> ?x . # a comment\nSERVICE# another\n<URL> { ?p ?q ?r } }",
    "no spaces": "SELECT ?x WHERE{?s <http://x/b> ?x.SERVICE<URL>{?p ?q ?r}}"}


@pytest.mark.parametrize("name", QUERIES)
def test_a_query_that_uses_service_is_refused_and_contacts_nothing(stub, name):
    url, got = stub
    res = run_oracle(DATA, "", QUERIES[name].replace("URL", url), ROWS, [["MADE-UP-DATA"]])
    assert res["status"] == "error" and res["not_run"] is True and "SERVICE is not allowed" in res["detail"]
    assert got == []


@pytest.mark.parametrize("name", QUERIES)
def test_without_the_text_check_the_sandbox_alone_stops_the_request(stub, no_text_checks, name):
    url, got = stub
    res = run_oracle(DATA, "", QUERIES[name].replace("URL", url), ROWS, [["MADE-UP-DATA"]])
    assert got == [] and "not_run" not in res  # it ran
    assert res["status"] == "error" or name == "silent", res  # SILENT hides the failure, but still contacts nothing


@pytest.mark.parametrize("query", [
    "SELECT ?service WHERE { ?service <http://x/b> ?x }", "SELECT ?x WHERE { $SERVICE <http://x/b> ?x }",
    'SELECT ?x WHERE { ?s ?p ?x FILTER(?x != "SERVICE") }', "SELECT ?x WHERE { ?s ?p ?x FILTER(?x != 'a SERVICE') }",
    'SELECT ?x WHERE { ?s ?p ?x FILTER(?x != """a "quoted" SERVICE""") }',
    "SELECT ?x WHERE { ?s ?p ?x } # SERVICE <http://example.org/>", "SELECT ?x WHERE { ?s <http://x/SERVICE> ?x }",
    "PREFIX ex: <http://x/> SELECT ?x WHERE { ?s ex:SERVICE ?x }", "PREFIX service: <http://x/> SELECT ?x WHERE { ?s service:b ?x }",
    "PREFIX ex: <http://x/> SELECT ?x WHERE { ?s ex:my-service ?x }",
    'SELECT ?x WHERE { ?s ?p ?x FILTER(?x != "x"@service) }', "SELECT ?services WHERE { ?services ?p ?x }"])
def test_ordinary_uses_of_the_word_are_accepted(query):
    assert not offline.uses_service(query)
    q = query.replace("SELECT ?service ", "SELECT ?x ").replace("SELECT ?services", "SELECT ?x")
    res = run_oracle(DATA, "", q, ROWS, [])
    assert "not_run" not in res and res["status"] in ("passed", "failed"), res  # it ran


@pytest.mark.parametrize("query", [
    "SELECT * { SERV\\u0049CE <http://x/> {} }", "SELECT * { \\U00000053ERVICE <http://x/> {} }",
    'SELECT * { FILTER("a\\"b" = "c") SERVICE <http://x/> {} }', "SELECT * { FILTER(1 < 2) SERVICE <http://x/> {} }",
    "SELECT * { ?s ?p <http://x/#y> . SERVICE ?u {} }", "ASK{SERVICE<http://x/>{}}", "SELECT * {?a ?b 5 .SERVICE ?u {}}"])
def test_hidden_or_unusual_uses_of_service_are_found(query):
    assert offline.uses_service(query)


SHACL = "@prefix sh: <http://www.w3.org/ns/shacl#> . @prefix x: <http://x/> .\n"
SHAPES = {
    "constraint": SHACL + 'x:S a sh:NodeShape ; sh:targetClass x:C ; sh:sparql [ sh:select """SELECT $this ?value '
                          'WHERE { $this x:b ?value . SERVICE <URL> { ?value ?q ?r } }""" ] .',
    "target": SHACL + 'x:S a sh:NodeShape ; sh:target [ a sh:SPARQLTarget ; sh:select """SELECT ?this WHERE { ?this '
                      '<http://x/b> ?v . SERVICE <URL> { ?v ?q ?r } }""" ] ; sh:property [ sh:path x:b ; sh:minCount 1 ] .',
    "rule": SHACL + 'x:S a sh:NodeShape ; sh:targetClass x:C ; sh:rule [ a sh:SPARQLRule ; sh:construct """CONSTRUCT '
                    '{ $this <http://x/n> ?r } WHERE { $this a <http://x/C> . SERVICE <URL> { ?s ?q ?r } }""" ] .'}


def _graph():
    return rdflib.Graph().parse(data=DATA, format="turtle")


@pytest.mark.parametrize("name", SHAPES)
def test_shapes_that_use_service_fail_and_contact_nothing(stub, name):
    url, got = stub
    with pytest.raises(offline.TaskFailed, match="not applied: SERVICE is not allowed"):
        quality._shacl(_graph(), SHAPES[name].replace("URL", url))
    assert got == []


@pytest.mark.parametrize("name", SHAPES)
def test_without_the_text_check_shapes_still_contact_nothing_and_never_pass(stub, no_text_checks, name):
    url, got = stub
    with pytest.raises(offline.TaskFailed) as e:
        quality._shacl(_graph(), SHAPES[name].replace("URL", url))
    assert got == []
    # for the right reason: the request itself failed, or pySHACL refuses SERVICE in a constraint
    assert ("SERVICE" in str(e.value)) if name == "constraint" else ("URLError" in str(e.value)), str(e.value)


def test_ordinary_shapes_still_work_with_sparql_targets_and_rules():
    plain = SHACL + 'x:S a sh:NodeShape ; sh:targetClass x:C ; sh:sparql [ sh:message "found {?value}" ; sh:select ' \
                    '"""SELECT $this ?value WHERE { $this <http://x/b> ?value }""" ] .'
    assert quality._shacl(_graph(), plain) == ["http://x/a S: found MADE-UP-DATA"]
    target = SHACL + 'x:S a sh:NodeShape ; sh:target [ a sh:SPARQLTarget ; sh:select """SELECT ?this WHERE { ?this ' \
                     '<http://x/b> ?v }""" ] ; sh:property [ sh:path x:missing ; sh:minCount 1 ; sh:message "none" ] .'
    out = quality._shacl(_graph(), target)
    assert len(out) == 1 and "none" in out[0]  # the target was applied
    assert quality._shacl(_graph(), SHACL + "x:S a sh:NodeShape ; sh:targetClass x:C .") == []
    with pytest.raises(offline.TaskFailed, match="cannot be read"):
        quality._shacl(_graph(), "not turtle")


# ---- releases and publications

@pytest.fixture(scope="module")
def made(tmp_path_factory):
    svc = build_demo(tmp_path_factory.mktemp("made") / "p")
    svc.build()
    return Path(svc.prepare_release()["path"])


def _with_query(made, tmp_path, query, expect_status="error"):
    root = tmp_path / "0.1.0"
    shutil.copytree(made, root)
    for exp in (root / "expected").glob("*.json"):
        d = json.loads(exp.read_text())
        for s in d["scenarios"]:
            if s.get("fixture"):
                s["expect_status"] = expect_status
        exp.write_text(json.dumps(d))
        (root / "queries" / f"{exp.stem}.rq").write_text(query)
    return root


@pytest.mark.parametrize("check", [verify_bundle, PublishMixin.verify_publication])
def test_a_release_that_expects_an_error_does_not_pass_with_a_refused_query(made, tmp_path, stub, check):
    url, got = stub
    rep = check(_with_query(made, tmp_path, QUERIES["plain"].replace("URL", url)))
    assert got == [] and rep["ok"] is False and any("SERVICE is not allowed" in p for p in rep["problems"])
    assert all(s["ok"] is False for s in rep["scenarios"] if s["status"] == "error")
    assert any(s["status"] == "error" for s in rep["scenarios"])


def test_a_comparison_with_a_refused_query_is_never_unchanged(made, tmp_path, stub):
    url, got = stub
    ttl = (made / "ontology/core.ttl").read_text()
    assert compare(made, ttl, "https://example.org/ob/")["classification"] == "none"  # control
    rep = compare(_with_query(made, tmp_path, QUERIES["silent"].replace("URL", url)), ttl, "https://example.org/ob/")
    assert got == [] and rep["classification"] == "breaking" and not any(q["unchanged"] for q in rep["consumer_queries"])
    assert any("not compared" in c["change"] and "SERVICE" in c["change"] for c in rep["changes"])


def test_the_quality_check_fails_on_a_refused_query_even_when_an_error_is_expected(tmp_path, stub, monkeypatch):
    url, got = stub
    svc = build_demo(tmp_path / "p")
    svc.build()
    assert svc.check()["ok"] is True  # control
    real = svc.accepted_cqs

    def crafted():
        out = real()
        for c in out:
            c["query"] = QUERIES["plain"].replace("URL", url)
            for s in c["cq"]["scenarios"]:
                s["expect_status"] = "error"
        return out
    monkeypatch.setattr(svc, "accepted_cqs", crafted)
    rep = svc.check()
    ran = [s for c in rep["cqs"] for s in c["scenarios"] if s["status"] == "error"]
    assert got == [] and rep["ok"] is False and ran and all(s["not_run"] and not s["check_ok"] for s in ran)


CONTEXTS = {"address": "URLctx", "file": "FILE", "in a list": [{"n": "http://x/n"}, "URLctx"],
            "@import": {"@import": "URLctx"}, "inline": {"n": "http://x/n"}}


def _jsonld(context, url, file):
    text = json.dumps([{"@id": "http://x/a", "http://x/part": [{"@context": context, "@id": "http://x/b", "n": "v"}]}])
    return text.replace("URL", url).replace("FILE", file.as_uri())


@pytest.mark.parametrize("name", CONTEXTS)
def test_json_ld_with_a_context_is_never_read(made, tmp_path, stub, name):
    url, got = stub
    (tmp_path / "ctx.jsonld").write_text('{"@context":{"n":"http://x/MADE-UP-CONTEXT"}}')
    root = tmp_path / "0.1.0"
    shutil.copytree(made, root)
    (root / "ontology/core.jsonld").write_text(_jsonld(CONTEXTS[name], url, tmp_path / "ctx.jsonld"))
    rep = PublishMixin.verify_publication(root)
    assert got == [] and rep["ok"] is False and any("core.jsonld has an @context" in p for p in rep["problems"])


def test_real_json_ld_has_no_context_and_is_the_same_graph(made):
    doc = json.loads((made / "ontology/core.jsonld").read_text())
    assert not offline.has_context(doc)
    rep = PublishMixin.verify_publication(made)
    assert not any("core.jsonld" in p for p in rep["problems"]), rep["problems"]


@pytest.mark.parametrize("name", ["address", "file", "in a list", "@import"])
def test_without_the_context_check_the_sandbox_alone_stops_the_read(tmp_path, stub, name):
    url, got = stub
    secret = tmp_path / "ctx.jsonld"
    secret.write_text('{"@context":{"n":"http://x/MADE-UP-CONTEXT"}}')
    text = _jsonld(CONTEXTS[name], url, secret)
    # what rdflib would make of the context: "same" would mean that it was read
    ttl = '<http://x/a> <http://x/part> <http://x/b> . <http://x/b> <http://x/MADE-UP-CONTEXT> "v" .'
    assert offline.call("same_graph", ttl=ttl, other=text, format="json-ld") != "same" and got == []
    if name == "file":  # control: without the sandbox, rdflib does read it
        assert "MADE-UP-CONTEXT" in rdflib.Graph().parse(data=text, format="json-ld").serialize(format="nt")
    if name == "address":
        rdflib.Graph().parse(data=text, format="json-ld")
        assert got  # control


# ---- the helper itself

def test_the_helper_refuses_to_work_when_the_network_is_not_denied():
    if javarun.network_denied():
        pytest.skip("these tests already run without a network")
    r = subprocess.run(offline._command(), input=json.dumps({"task": "oracle", "args": {}}), capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 3 and r.stdout == "" and "not denied" in r.stderr


def _in_sandbox(tmp_path, code, sandbox):
    return javarun.run_offline([sys.executable, "-I", "-B", "-c", code], tmp_path, 60, sandbox=sandbox)[0]


def test_the_sandbox_denies_the_users_files_and_every_write(tmp_path):
    if javarun.network_denied():
        pytest.skip("already in a sandbox: only the network is guaranteed there")
    secret = (tmp_path / "secret.txt").resolve()
    secret.write_text("MADE-UP-FILE")
    read = f"print(open({str(secret)!r}).read())"
    assert "MADE-UP-FILE" in _in_sandbox(tmp_path, read, None).stdout  # control: the other sandbox only denies the network
    r = _in_sandbox(tmp_path, read, offline._sandbox())
    assert "MADE-UP-FILE" not in r.stdout and "PermissionError" in r.stderr
    home = _in_sandbox(tmp_path, f"import os; print(os.listdir({str(Path.home())!r}))", offline._sandbox())
    assert "PermissionError" in home.stderr
    w = _in_sandbox(tmp_path, f"open({str(tmp_path / 'made.txt')!r}, 'w')", offline._sandbox())
    assert "PermissionError" in w.stderr and not (tmp_path / "made.txt").exists()
    ok = _in_sandbox(tmp_path, "import obai.offline, pyoxigraph, rdflib, pyshacl; print('loaded')", offline._sandbox())
    assert ok.stdout.strip() == "loaded", ok.stderr


@pytest.mark.parametrize("which", ["helper", "ROBOT and WIDOCO"])
def test_the_name_lookup_service_cannot_be_reached_in_either_sandbox(tmp_path, which):
    """A name built from data would be a way out by itself. This connects to macOS's lookup service and asks nothing.
    ("localhost" would not test this: it is found in a file.) Looking up a real public name was also tried by hand."""
    if javarun.network_denied():
        pytest.skip("already in a sandbox")
    code = ("import socket\ns = socket.socket(socket.AF_UNIX)\ntry:\n  s.connect('/var/run/mDNSResponder')\n"
            "  print('connected')\nexcept OSError as e:\n  print(type(e).__name__)")
    control = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True, timeout=60)
    assert control.stdout.strip() == "connected"
    assert _in_sandbox(tmp_path, code, offline._sandbox() if which == "helper" else None).stdout.strip() == "PermissionError"


def test_without_the_text_check_a_server_given_by_name_is_not_contacted_either(stub, no_text_checks):
    url, got = stub
    named = url.replace("127.0.0.1", "localhost")
    urllib.request.urlopen(named + "control").read()
    assert len(got) == 1  # control: the name leads to the stub
    got.clear()
    res = run_oracle(DATA, "", QUERIES["plain"].replace("URL", named), ROWS, [["MADE-UP-DATA"]])
    assert got == [] and res["status"] == "error" and "not_run" not in res and "not permitted" in res["detail"], res


def test_a_helper_that_cannot_start_never_gives_a_pass(monkeypatch, made):
    monkeypatch.setattr(offline, "_command", lambda: ["/usr/bin/false"])
    res = run_oracle(DATA, "", "ASK {}", {"kind": "ask"}, {"boolean": True})
    assert res["status"] == "error" and res["not_run"] and "did not start" in res["detail"]
    with pytest.raises(ObaiError) as e:
        quality._shacl(_graph(), SHACL)
    assert e.value.code == "missing_dependency" and "did not start" in offline.problem()
    rep = verify_bundle(made)
    assert rep["ok"] is False and any("did not start" in p for p in rep["problems"])


@pytest.mark.parametrize("script", [f"echo {offline.READY}", f"echo {offline.READY}; echo 'not json'",
                                    f"echo {offline.READY}; kill -9 $$", f"echo {offline.READY}; sleep 30"])
def test_a_task_without_an_answer_is_never_a_pass(monkeypatch, script):
    monkeypatch.setattr(offline, "_command", lambda: ["/bin/sh", "-c", script])
    monkeypatch.setattr(offline, "TIMEOUT", 3)
    res = run_oracle(DATA, "", "ASK {}", {"kind": "ask"}, {"boolean": True})
    assert res["status"] == "error" and res["not_run"] and "stopped" in res["detail"]
    with pytest.raises(offline.TaskFailed, match="stopped"):
        quality._shacl(_graph(), SHACL)


@pytest.mark.parametrize("error,status", [(offline.TaskFailed("MADE-UP REASON"), "fail"),
                                          (ObaiError("missing_dependency", "MADE-UP REASON"), "not_run")])
def test_the_gate_blocks_when_shapes_are_not_applied(tmp_path, monkeypatch, error, status):
    """The gate looks for words in the violations, so a reason put among them would have been missed: a pass."""
    svc = build_demo(tmp_path / "p")
    (svc.store.root / "shapes").mkdir(exist_ok=True)
    (svc.store.root / "shapes/mine.ttl").write_text(SHACL + "x:S a sh:NodeShape ; sh:targetClass x:None .")
    svc.reconcile(request_id="shape")
    svc.build()
    before = {c["id"]: c["status"] for c in svc.check()["gate"]["checks"]}
    ids = ("QA-SHACL-01", "QA-SHACL-02", "QA-SHACL-03")
    assert [before[i] for i in ids] == ["pass"] * 3  # control

    def fails(*a):
        raise error
    monkeypatch.setattr(quality, "_shacl", fails)
    rep = svc.check()
    by = {c["id"]: c for c in rep["gate"]["checks"]}
    assert [by[i]["status"] for i in ids] == [status] * 3 and all("MADE-UP REASON" in by[i]["detail"] for i in ids)
    assert rep["ok"] is False and set(ids) <= set(rep["gate"]["blocking"])


@pytest.mark.parametrize("name", SHAPES)
def test_the_gate_blocks_on_shapes_that_use_service(tmp_path, stub, name):
    url, got = stub
    svc = build_demo(tmp_path / "p")
    (svc.store.root / "shapes").mkdir(exist_ok=True)
    (svc.store.root / "shapes/mine.ttl").write_text(SHAPES[name].replace("URL", url))
    svc.reconcile(request_id="shape")
    svc.build()
    rep = svc.check()
    by = {c["id"]: c for c in rep["gate"]["checks"]}
    assert got == [] and by["QA-SHACL-03"]["status"] == "fail" and "SERVICE" in by["QA-SHACL-03"]["detail"]
    assert rep["ok"] is False


def test_a_task_that_fails_says_why():
    with pytest.raises(offline.TaskFailed, match="KeyError"):
        offline.call("no such task")


@pytest.mark.parametrize("profile,works", [(javarun.NO_NETWORK, True), ("(version 1)(allow default)", False)])
def test_inside_another_sandbox_it_works_only_without_a_network(tmp_path, profile, works):
    if javarun.network_denied():
        pytest.skip("already in a sandbox")
    code = ("from obai.service import run_oracle\nfrom obai.util import ObaiError\ntry:\n"
            "  r = run_oracle('<http://x/a> <http://x/b> <http://x/c> .', '', 'ASK { ?s ?p ?o }', {'kind': 'ask'}, "
            "{'boolean': True})\n  print(r['status'], r.get('not_run'), 'cannot be denied' in r['detail'])\n"
            "except ObaiError as e:\n  print('raised', e.code)")
    r = subprocess.run([javarun.SANDBOX_EXEC, "-p", profile, sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=120, env={**os.environ, "PYTHONPATH": str(Path(offline.__file__).parents[1])})
    assert r.stdout.strip() == ("passed None False" if works else "error True True"), r.stdout + r.stderr


def test_doctor_reports_the_helper():
    assert offline.problem() is None


def test_text_in_any_language_reaches_the_helper_unchanged():
    text = "déjà vu — 漢字 — \U0001f600 — \"quoted\" \\ back"
    ttl = f"<http://x/a> <http://x/b> {json.dumps(text, ensure_ascii=False)} ."
    assert run_oracle(ttl, "", "SELECT ?x { ?s ?p ?x }", ROWS, [[text]])["status"] == "passed"


def test_only_the_helper_runs_queries_shacl_and_formats_that_can_fetch():
    """A new use elsewhere would skip the sandbox. Turtle, N-Triples and RDF/XML (written, not read) fetch nothing."""
    import re
    risky = re.compile(r"ox\.Store|pyoxigraph\.Store|from pyshacl|import pyshacl|json-ld\"\s*\)|\.query\("
                       r"|format=fmt|format=\"xml\"")
    found = {p.name for p in Path(offline.__file__).parent.glob("*.py") for line in p.read_text().splitlines()
             if risky.search(line) and "offline.call(" not in line}
    assert found == {"offline.py"}
