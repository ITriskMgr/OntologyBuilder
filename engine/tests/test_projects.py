"""0.1.64 (BACKLOG 73): creating and opening projects for the desktop app."""
import json
import os
import threading
import time

import pytest
import yaml
from conftest import DEMO, build_demo, read
from fastapi.testclient import TestClient
from softkey import SoftKey
from test_api import accept_requirements, client, decide, design_params, enroll, group_params

from obai.api import EngineState, create_app
from obai.service import ApplicationService
from obai.util import ObaiError

IRI = "https://example.org/mine/"


def _create(c, path, **over):
    return c.post("/api/project/create", json={"path": str(path), "name": "My project", "base_iri": IRI, **over})


def _open(c, path):
    return c.post("/api/project/open", json={"path": str(path)})


def _current(c):
    return c.get("/api/health").json()["project"]


def test_a_new_project_is_created_opened_and_never_a_fixture(tmp_path):
    c = client(tmp_path / "ws")
    r = _create(c, tmp_path / "new" / "mine", owner="", data_origin="", fixture=True)  # fixture is not a parameter
    assert r.status_code == 200 and r.json() == {
        "path": str((tmp_path / "new/mine").resolve()), "name": "My project", "same": False}
    cfg = yaml.safe_load((tmp_path / "new/mine/project.yaml").read_text())
    assert cfg["fixture"] is False and cfg["base_iri"] == IRI and cfg["owner"] == {"name": "Project owner"}
    assert cfg["data_origin"] == "not declared" and _current(c) == r.json()["path"]
    assert c.get("/api/status").json()["project"] == "My project"
    from obai.testing import fixture_owner
    with pytest.raises(ObaiError):  # the scripted owner cannot decide here
        fixture_owner(ApplicationService(tmp_path / "new/mine"))


def test_an_empty_folder_is_used_and_anything_else_is_left_alone(tmp_path):
    c = client(tmp_path / "ws")
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / ".DS_Store").write_bytes(b"finder")
    assert _create(c, empty).status_code == 200
    used = tmp_path / "used"
    used.mkdir()
    (used / ".gitignore").write_text("mine\n")
    afile = tmp_path / "a-file"
    afile.write_text("mine")
    for path, code in ((used, "conflict"), (empty, "conflict"), (afile, "conflict"), (empty / "sub", "policy_denied")):
        r = _create(c, path)
        assert r.json()["error"] == code, (path, r.json())
    assert (used / ".gitignore").read_text() == "mine\n" and os.listdir(used) == [".gitignore"]
    assert afile.read_text() == "mine" and not (empty / "sub").exists()
    assert _current(c) == str(empty.resolve())  # the first project is still open


@pytest.mark.parametrize("over", [
    {"name": ""}, {"name": "  "}, {"name": "two\nlines"}, {"name": "x" * 121}, {"name": 5}, {"base_iri": ""},
    {"base_iri": "example.org/x/"}, {"base_iri": "https://example.org/x"}, {"base_iri": "ftp://example.org/"},
    {"base_iri": 'https://example.org/"> <x>/'}, {"base_iri": "https://example.org/a b/"}, {"base_iri": "https://"},
    {"base_iri": "https://example.org/x/\n"}, {"owner": "a\tb"}, {"data_origin": "x" * 301}])
def test_bad_values_create_nothing(tmp_path, over):
    c = client(tmp_path / "ws")
    r = _create(c, tmp_path / "p", **over)
    if over.get("base_iri", "").endswith("\n"):  # spaces around a value are removed, not refused
        assert r.status_code == 200
    else:
        assert r.status_code == 422 and not (tmp_path / "p").exists() and _current(c) is None


@pytest.mark.parametrize("path", ["", "relative/folder", None, 5, "/tmp/a\x00b"])
def test_only_a_full_path_is_accepted(tmp_path, path):
    c = client(tmp_path / "ws")
    for route in ("create", "open"):
        r = c.post(f"/api/project/{route}", json={"path": path, "name": "x", "base_iri": IRI})
        assert r.status_code == 422 and r.json()["error"] == "invalid_request"


def _bad_projects(tmp_path):
    def folder(name, text):
        d = tmp_path / name
        d.mkdir()
        if text is not None:
            (d / "project.yaml").write_bytes(text if isinstance(text, bytes) else text.encode())
        return d
    good = "project_id: abc\nname: X\nbase_iri: https://example.org/x/\nrevision: 0\n"
    yield folder("no-file", None), "not_found"
    yield tmp_path / "missing", "not_found"
    for i, text in enumerate(["", "[]", "just text", "name: [", b"\xff\xfe\x00", "name: another tool\n",
                              good, good + "schema_version: three\n"]):
        yield folder(f"bad-{i}", text), "schema_validation"
    yield folder("too-old", good + "schema_version: 2\n"), "unsupported_construct"
    yield folder("too-new", good + "schema_version: 99\n"), "unsupported_construct"
    damaged = folder("damaged", good + "schema_version: 3\n")
    (damaged / "sources").mkdir()
    (damaged / "sources/registry.tsv").write_bytes(b"\xff\xff\x00")
    yield damaged, "schema_validation"


def test_a_folder_that_cannot_be_opened_keeps_the_open_project(tmp_path):
    c = client(tmp_path / "ws")
    assert _create(c, tmp_path / "mine").status_code == 200
    for path, code in _bad_projects(tmp_path):
        before = sorted(os.listdir(path)) if path.exists() else None
        r = _open(c, path)
        assert r.json().get("error") == code, (path.name, r.status_code, r.text)
        assert _current(c) == str((tmp_path / "mine").resolve()), path.name
        if code != "unsupported_construct" and path.name != "damaged":  # not ours: nothing is written in it
            assert (sorted(os.listdir(path)) if path.exists() else None) == before, path.name


def test_a_refused_folder_gives_a_clear_message(tmp_path):
    c = client(tmp_path / "ws")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        for r in (_create(c, locked / "p"), _create(c, locked)):
            assert r.status_code == 403 and "refused access" in r.json()["message"] and "home folder" in r.json()["message"]
    finally:
        locked.chmod(0o700)
    assert os.listdir(locked) == [] and _current(c) is None


def test_switching_shows_the_other_project_only(tmp_path):
    c = client(tmp_path / "ws")
    _create(c, tmp_path / "a", name="A")
    orsd = read("inputs/orsd.yaml")
    assert c.post("/api/orsd", json={"orsd": orsd, "request_id": "same-id"}).status_code == 200
    _create(c, tmp_path / "b", name="B")
    assert c.get("/api/orsd").json()["latest"] is None
    assert c.post("/api/orsd", json={"orsd": {**orsd, "decision": {"en": "B", "fr": "B"}},
                                     "request_id": "same-id"}).json()["status"] == "draft"
    assert _open(c, tmp_path / "a").json()["name"] == "A"
    assert c.get("/api/orsd").json()["latest"]["decision"] == orsd["decision"]
    assert c.post("/api/example/open").json()["name"] == "Agent skill dependency example"


def test_the_open_project_is_recognised_but_not_another_one_in_its_folder(tmp_path):
    c = client(tmp_path / "ws")
    assert _create(c, tmp_path / "a", name="A").json()["same"] is False
    assert _open(c, tmp_path / "a").json()["same"] is True
    assert _open(c, tmp_path / "missing").status_code == 404 and _open(c, tmp_path / "a").json()["same"] is True
    _create(c, tmp_path / "b", name="B")
    assert _open(c, tmp_path / "a").json()["same"] is False
    (tmp_path / "a").rename(tmp_path / "a-old")
    ApplicationService.init_project(tmp_path / "a", "A", IRI)  # another project, same folder and name
    assert _open(c, tmp_path / "a").json()["same"] is False


def test_a_signature_made_for_one_project_does_not_count_in_another(tmp_path):
    """The owner could switch while Touch ID is waiting: the statement names its project."""
    c, key = client(tmp_path / "ws"), SoftKey()
    for name in ("a", "b"):
        _create(c, tmp_path / name, name=name)
        assert enroll(c, key, f"enroll-{name}").status_code == 200
        c.post("/api/orsd", json={"orsd": read("inputs/orsd.yaml"), "request_id": f"o-{name}"})
    _open(c, tmp_path / "a")
    o = c.get("/api/orsd").json()["revisions"][-1]
    params = {"kind": "orsd", "revision": o["revision"], "digest": o["digest"]}
    st = c.post("/api/owner/statement", json=params).json()
    signed = {**params, "signature": key.sign(st["statement"].encode()), "prev": st["prev"], "request_id": "late"}
    _open(c, tmp_path / "b")
    assert c.get("/api/orsd").json()["revisions"][-1]["digest"] == o["digest"]  # same content, same revision
    assert c.post("/api/owner/decide", json=signed).status_code >= 400
    assert c.get("/api/orsd").json()["accepted"] is None
    _open(c, tmp_path / "a")  # control: it counts in its own project
    assert c.post("/api/owner/decide", json=signed).status_code == 200


def test_the_project_cannot_be_changed_while_a_job_runs_but_a_crashed_job_does_not_block(tmp_path, monkeypatch):
    state = EngineState(tmp_path / "ws", None, "t")
    c = TestClient(create_app(state), headers={"Authorization": "Bearer t"})
    build_demo(tmp_path / "a")
    _open(c, tmp_path / "a")
    ApplicationService.init_project(tmp_path / "b", "B", IRI)
    started, finish = threading.Event(), threading.Event()

    def slow_build(self):
        started.set()
        finish.wait(20)
        raise RuntimeError("crashed")  # not an ObaiError: the job's own state stays "running"
    monkeypatch.setattr(ApplicationService, "build", slow_build)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    job = c.post("/api/jobs/pipeline").json()["job"]
    assert started.wait(10)
    for r in (_open(c, tmp_path / "b"), _create(c, tmp_path / "c"), c.post("/api/example/open")):
        assert r.status_code == 409 and "still running" in r.json()["message"]
    assert _current(c) == str((tmp_path / "a").resolve()) and not (tmp_path / "c").exists()
    finish.set()
    for _ in range(100):
        if _open(c, tmp_path / "b").status_code == 200:
            break
        time.sleep(0.05)
    assert c.get(f"/api/jobs/{job}").json()["state"] == "running" and _current(c) == str((tmp_path / "b").resolve())


def test_the_routes_need_the_session_token(tmp_path):
    c = client(tmp_path / "ws")
    for route in ("create", "open"):
        assert c.post(f"/api/project/{route}", json={"path": str(tmp_path / "x")},
                      headers={"Authorization": "Bearer wrong"}).status_code == 401


def _add_terms_by_hand(c, recording) -> list[str]:
    """The demo's four terms, through the route of the app's form (BACKLOG 78). Each is supported by a passage that
    the app lists. Nothing comes from a model: the recording is only used here as the typed text."""
    found = {}

    def walk(x):
        for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
            walk(v)
        if isinstance(x, dict) and {"name", "kind", "definitions"} <= set(x):
            found.setdefault(x["name"], x)
    walk(recording)
    passages = c.get("/api/sources/SRC-001/passages").json()["items"]
    made = {}
    for name in ("AgentRevision", "SkillRelease", "declaresDependency", "mentionsResource"):
        t = found[name]
        payload = {k: t[k] for k in ("kind", "name", "labels", "definitions")}
        payload.update({ref: made[t[ref]] for ref in ("domain", "range") if t.get(ref)})
        r = c.post("/api/terms", json={"payload": payload, "request_id": f"hand-{name}",
                                       "evidence": [{"source": "SRC-001", "block": passages[0]["block"],
                                                     "relation": "supports"}]})
        assert r.status_code == 200 and r.json()["status"] == "proposed", r.text
        made[name] = r.json()["proposal"]
    return list(made.values())


@pytest.mark.parametrize("terms", ["recorded", "recorded, with an external parent", "by hand"])
def test_a_new_project_reaches_a_signed_release_with_only_the_apps_routes(tmp_path, monkeypatch, terms):
    """Every step uses a route that the app calls (no terminal), including the first ORSD, question and design. The
    terms come from RECORDED model answers, or are added by hand with no model and no run at all. The key is a
    software test key. The app cannot import a vocabulary yet (BACKLOG 77), so a term placed under an external one
    is refused before the approval is signed, until that link is removed."""
    external_parent = terms == "recorded, with an external parent"
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k != "parent"}
        return [strip(v) for v in x] if isinstance(x, list) else x
    recording = json.loads((DEMO / "recordings/term-extraction@1.json").read_text())
    (tmp_path / "rec/recordings").mkdir(parents=True)
    (tmp_path / "rec/recordings/term-extraction@1.json").write_text(
        json.dumps(recording if external_parent else strip(recording)))
    monkeypatch.setattr("obai.example.DEMO", tmp_path / "rec")
    c, key = client(tmp_path / "ws"), SoftKey()
    assert _create(c, tmp_path / "mine").status_code == 200
    assert enroll(c, key).status_code == 200
    ok = lambda r: (r.status_code == 200, r.text)  # noqa: E731
    cq = {k: v for k, v in read("inputs/CQ-001.yaml").items() if k != "revision"}
    fixtures = {p.name: p.read_text() for p in (DEMO / "fixtures").glob("*.ttl")}
    for route, body in (
            ("orsd", {"orsd": {k: v for k, v in read("inputs/orsd.yaml").items() if k != "revision"}}),
            ("cqs", {"cq": cq, "query": (DEMO / "inputs/CQ-001.rq").read_text(), "fixtures": fixtures}),
            ("sources/file", {"path": str(DEMO / "sources/agent-a-manifest.md"), "rights": "reusable"}),
            ("sources/file", {"path": str(DEMO / "sources/background-note.md"), "rights": "identifiers-only",
                              "confidential": True}),
            ("design", {"design": read("inputs/design.yaml")}),
            ("publication/metadata", {"metadata": read("inputs/publication.yaml")})):
        done, text = ok(c.post(f"/api/{route}", json={**body, "request_id": f"new-{route.replace('/', '-')}"
                                                                            f"-{body.get('rights', '')}"}))
        assert done, (route, text)

    def wait(job):
        for _ in range(1200):
            j = c.get(f"/api/jobs/{job}").json()
            if j["state"] != "running":
                return j
            time.sleep(0.1)
        raise AssertionError("the job did not finish")
    if terms == "by hand":
        assert _add_terms_by_hand(c, recording) == ["P-0001", "P-0002", "P-0003", "P-0004"]  # as the question expects
        assert c.get("/api/runs").json() == []
    else:
        run = wait(c.post("/api/runs", json={"provider": "recorded", "request_id": "run"}).json()["job"])
        assert run["state"] == "done", run
    accept_requirements(c, key)
    assert decide(c, key, "design", "ad", **design_params(c)).status_code == 200
    if external_parent:  # refused before anything is signed, and listed; the app can remove the link (BACKLOG 87)
        r = c.post("/api/owner/statement", json={"kind": "group", **group_params(c)})
        assert r.status_code != 200 and r.json()["error"] == "missing_dependency"
        assert "not declared in any locked import" in r.json()["message"]
        problems = c.get("/api/review/terms/core").json()["problems"]
        assert problems and {(p["code"], p["field"]) for p in problems} == {("undeclared", "parent")}
        for p in problems:
            done, text = ok(c.post(f"/api/proposals/{p['proposal']}/revise",
                                   json={"changes": {"parent": None}, "request_id": f"remove-{p['proposal']}"}))
            assert done, text
    done, text = ok(decide(c, key, "group", "ag", **group_params(c)))
    assert done, text
    assert decide(c, key, "safeguards", "as", digest=c.get("/api/safeguards").json()["digest"]).status_code == 200
    job = wait(c.post("/api/jobs/pipeline").json()["job"])
    assert job["state"] == "done", job["error"]
    verify = job["steps"][3]["result"]
    assert verify["ok"] and verify["signatures"]["valid"] == verify["signatures"]["checked"] == 4
    assert c.get("/api/owner/key").json()["event_problems"] == []
