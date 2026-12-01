"""BACKLOG 104 and 105: a release holds one state of the project, and it is complete. Each case puts the event at one
exact moment, with a stand-in: this shows the result, not how often it happens."""
import json
import os
import threading
from pathlib import Path

import pytest
from conftest import DEMO, build_demo
from fastapi.testclient import TestClient

from obai import service
from obai.api import EngineState, create_app
from obai.release import verify_bundle
from obai.service import ApplicationService
from obai.testing import fixture_owner
from obai.util import ObaiError, sha256_bytes

TOKEN = "t" * 48


@pytest.fixture
def svc(tmp_path):
    return build_demo(tmp_path / "p")


def _during(monkeypatch, act, when="widoco_docs"):
    """Runs `act` once, after the check and before the bundle is put together."""
    real, done = getattr(ApplicationService, when), []

    def meanwhile(self, *a, **k):
        out = real(self, *a, **k)
        if not done:
            done.append(1)
            act()
        return out
    monkeypatch.setattr(ApplicationService, when, meanwhile)
    return done


def _none_made(svc, done):
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert done and e.value.code == "conflict" and "changed during the release" in e.value.message, e.value
    assert not svc.store.path("releases/0.1.0").exists()
    assert not [p for p in svc.store.path("release-staging").iterdir() if p.name != "publication"]  # nothing is left


@pytest.mark.parametrize("rel", ["query", "publication/metadata.yaml", "project.yaml", "reviews/new-note.yaml"])
def test_an_outside_edit_during_the_release_makes_none(svc, monkeypatch, rel):
    """No revision changes. Before, a changed question left the bundle, and its manifest still said that it passed."""
    if rel == "query":
        rel = next(r for r, _ in svc.store.files("requirements") if r.endswith(".rq"))
    path = svc.store.path(rel)
    before = path.read_bytes() if path.exists() else None
    done = _during(monkeypatch, lambda: path.write_bytes((before or b"") + b"\n# edited\n"))
    _none_made(svc, done)
    path.write_bytes(before) if before is not None else path.unlink()
    r = svc.prepare_release()  # control: put back, so the next one is made
    assert r["status"] == "prepared" and verify_bundle(r["path"])["ok"]


def test_the_shapes_of_a_release_are_those_that_were_checked(svc, monkeypatch):
    """`ontology/shapes.ttl` is build output: another build, or anything else, can replace it meanwhile."""
    done = _during(monkeypatch, lambda: None)
    real = ApplicationService.check

    def check(self, inject=""):
        out = real(self, inject)
        self.store.path("ontology/shapes.ttl").write_text("# the shapes of an older build\n")
        return out
    monkeypatch.setattr(ApplicationService, "check", check)
    bundle = Path(svc.prepare_release()["path"])
    from obai.quality import shapes_bytes
    want = shapes_bytes(svc, sorted(svc.config()["base_iri"] + r["id"] for r in svc.ids()))
    assert done and (bundle / "ontology/shapes.ttl").read_bytes() == want


def test_the_shapes_of_a_normal_release_are_those_of_the_build(svc):
    bundle = Path(svc.prepare_release()["path"])
    assert (bundle / "ontology/shapes.ttl").read_bytes() == svc.store.read_bytes("ontology/shapes.ttl")


def test_a_release_does_not_start_in_the_middle_of_a_write(svc, monkeypatch):
    """Files are replaced one by one: `project.yaml`, with the new revision, before the event that belongs to it."""
    real, waiting, go = os.replace, threading.Event(), threading.Event()
    svc.set_version("0.2.0", request_id="v")

    def slow(src, dst, *a, **k):
        if threading.current_thread().name == "writer" and "/reviews/events/" in str(dst):
            waiting.set()
            go.wait(20)
        return real(src, dst, *a, **k)
    monkeypatch.setattr(os, "replace", slow)
    ids = [r["id"] for r in svc.ids()]
    writer = threading.Thread(name="writer", target=lambda: ApplicationService(svc.store.root).deprecate_term(
        ids[0], "Old.", ids[1], fixture_owner(svc), request_id="d"))
    writer.start()
    assert waiting.wait(20)
    out = {}
    releaser = threading.Thread(target=lambda: out.update(svc.prepare_release()))
    releaser.start()
    releaser.join(1.5)
    assert releaser.is_alive() and not svc.store.path("releases/0.2.0").exists()  # it waits for the write
    go.set()
    writer.join(20)
    releaser.join(120)
    bundle = Path(out["path"])
    m = json.loads((bundle / "manifest.json").read_text())
    deprecation = m["approvals"]["events"][-1]
    assert deprecation in (bundle / "ontology/core.ttl").read_text() and verify_bundle(bundle)["ok"]


def test_the_project_cannot_change_between_the_last_comparison_and_the_move(svc, monkeypatch):
    real, seen = os.replace, {}

    def move(src, dst, *a, **k):
        if str(dst).endswith("releases/0.1.0"):
            with svc.store._lock(wait=False) as free:
                seen["free"] = free
        return real(src, dst, *a, **k)
    monkeypatch.setattr(service.os, "replace", move)
    assert svc.prepare_release()["status"] == "prepared" and seen == {"free": False}


def test_two_releases_at_once_never_make_an_incomplete_one(svc, monkeypatch):
    """They shared one staging folder: the second one emptied it while the first one was filling it."""
    real, results, started = service._atomic_write, [], []

    def write(path, data):
        real(path, data)
        if "release-staging" in str(path) and not started:
            started.append(1)
            results.append(ApplicationService(svc.store.root).prepare_release())  # the whole second one
    monkeypatch.setattr(service, "_atomic_write", write)
    results.append(svc.prepare_release())
    assert started and [r["status"] for r in results] == ["prepared", "unchanged"]
    assert verify_bundle(results[0]["path"])["ok"]


def test_an_incomplete_staging_folder_is_never_released(svc, monkeypatch):
    real, done = service._atomic_write, []

    def write(path, data):
        real(path, data)
        if "release-staging" in str(path) and str(path).endswith("ontology/core.ttl"):
            path.unlink()
            done.append(1)
    with monkeypatch.context() as m:
        m.setattr(service, "_atomic_write", write)
        with pytest.raises(ObaiError) as e:
            svc.prepare_release()
    assert done and e.value.code == "conflict" and not svc.store.path("releases/0.1.0").exists()
    assert svc.prepare_release()["status"] == "prepared"  # control


def test_a_second_build_is_refused_while_one_works(svc, tmp_path, monkeypatch):
    state = EngineState(tmp_path, svc.store.root, TOKEN)
    c = TestClient(create_app(state))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    go, real = threading.Event(), ApplicationService.build
    monkeypatch.setattr(ApplicationService, "build", lambda self: go.wait(20) and real(self))
    first = c.post("/api/jobs/pipeline").json()["job"]
    r = c.post("/api/jobs/pipeline")
    assert r.status_code == 409 and "already running" in r.json()["message"] and len(state.jobs) == 1
    go.set()
    for th in state.threads:
        th.join(120)
    assert c.get(f"/api/jobs/{first}").json()["state"] == "done"
    assert c.post("/api/jobs/pipeline").status_code == 200  # control: after the first one
    for th in state.threads:
        th.join(120)


# ---------------------------------------------------------------- import files
def _baseline(svc, tmp_path, **more):
    src = tmp_path / "base"
    for sub, name, text in (("queries", "BQ-001.rq", "SELECT ?s WHERE { ?s ?p ?o }"), ("fixtures", "BQ-001.ttl", ""),
                            ("expected", "BQ-001.json", "{}")):
        (src / sub).mkdir(parents=True, exist_ok=True)
        (src / sub / name).write_text(text)
    ttl = tmp_path / "base.ttl"
    ttl.write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> . <https://b.example/b/onto> a owl:Ontology .")
    return {"path": str(ttl), "version": "2020", "license": "CC0-1.0", "role": "baseline", "companions_dir": str(src), **more}


def test_two_imports_never_share_a_file(svc, tmp_path):
    """Both names can contain hyphens: bfo-core 2020 and bfo core-2020 were both saved as bfo-core-2020.ttl."""
    svc.add_import(**_baseline(svc, tmp_path), import_id="bfo-core", request_id="a")
    other = tmp_path / "other.ttl"
    other.write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> . <https://c.example/c/onto> a owl:Ontology .")
    before = (svc.store.revision(), svc.lock())
    for n, options in enumerate(({"replace": False, "keep_role": True}, {})):
        with pytest.raises(ObaiError) as e:
            svc.add_import(str(other), import_id="bfo", version="core-2020", license="CC0-1.0", request_id=f"b{n}", **options)
        assert e.value.code == "conflict" and "bfo-core 2020" in e.value.message
    assert (svc.store.revision(), svc.lock()) == before and svc.unreadable_imports() == []
    assert svc.add_import(str(other), import_id="bfo", version="2020", license="CC0-1.0", request_id="ok")["status"] == "added"


@pytest.mark.parametrize("damage", ["changed", "removed"])
def test_the_same_baseline_again_puts_back_its_own_files(svc, tmp_path, damage):
    given = _baseline(svc, tmp_path, import_id="base")
    svc.add_import(**given, request_id="a")
    path = svc.store.path("imports/base-2020/expected/BQ-001.json")
    path.write_text("{ }") if damage == "changed" else path.unlink()
    svc.reconcile(request_id="r")
    assert any("companion" in p for p in svc.import_problems())
    assert svc.add_import(**given, request_id="b")["status"] == "repaired"
    assert path.read_text() == "{}" and not any("companion" in p for p in svc.import_problems())
    assert svc.add_import(**given, request_id="c")["status"] == "unchanged"


# ---------------------------------------------------------------- the answers of a run
class _Stub:
    """No model: made-up answers. The first one contains half of an emoji."""
    def __init__(self, bad):
        self.bad, self.calls = bad, 0

    def info(self):
        return _recorded().info()

    def __getattr__(self, name):
        if name in ("bad", "calls"):
            raise AttributeError(name)
        return getattr(_recorded(), name)

    def complete(self, *a, **k):
        self.calls += 1
        out = _recorded().complete(*a, **k)
        if self.bad and self.calls == 1:
            out = {**out, "note": "cut \ud83d"} if isinstance(out, dict) else str(out) + "\ud83d"
        return out


def _recorded():
    from obai.provider import RecordedProvider
    return RecordedProvider(DEMO / "recordings/term-extraction@1.json")


def test_an_answer_that_cannot_be_saved_is_a_failed_passage_and_the_run_can_be_resumed(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    stub = _Stub(True)
    r = svc.start_run(stub, request_id="run", merge=False)
    rid = r.get("run") or r.get("id")
    cache = svc.store.path(f"private/run-cache/{rid}")
    state = json.loads((cache / "state.json").read_text())
    assert len(state["failures"]) == 1 and "half of a character" in state["failures"][0]["message"], state
    assert all(json.loads(p.read_text()) for p in cache.glob("*.json"))  # nothing empty or cut
    good = _Stub(False)
    svc.start_run(good, run_id=rid, resume=True, request_id="again", merge=False)
    assert good.calls == 1  # only the failed passage
    assert json.loads((cache / "state.json").read_text())["failures"] == []


def test_an_empty_answer_left_by_an_older_version_is_asked_again(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    first = _Stub(False)
    r = svc.start_run(first, request_id="run", merge=False)
    rid = r.get("run") or r.get("id")
    cache = svc.store.path(f"private/run-cache/{rid}")
    answers = [p for p in sorted(cache.glob("*.json")) if p.name not in ("state.json", "summary.json")]
    assert len(answers) == first.calls >= 1
    answers[0].write_text("")
    state = json.loads((cache / "state.json").read_text())
    (cache / "state.json").write_text(json.dumps({**state, "status": "running"}))
    again = _Stub(False)
    svc.start_run(again, run_id=rid, resume=True, request_id="again", merge=False)
    assert again.calls == 1 and json.loads(answers[0].read_text())["response"]


def test_the_cost_of_an_answer_that_cannot_be_saved_is_counted_once(tmp_path, monkeypatch):
    from obai import runs
    costs = []
    monkeypatch.setattr(runs, "_cost", lambda i, o, price: costs.append((i, o)) or (0.25 if (i, o) == (10, 20) else 0.0))
    svc = build_demo(tmp_path / "p", approve=False)

    class Paid(_Stub):
        def complete_with_usage(self, *a, **k):
            return self.complete(*a, **k), {"input_tokens": 10, "output_tokens": 20, "calls": 1, "latency_ms": 1}
    stub = Paid(True)
    r = svc.start_run(stub, request_id="run", merge=False)
    cache = svc.store.path(f"private/run-cache/{r.get('run') or r.get('id')}")
    assert json.loads((cache / "state.json").read_text())["spent_usd"] == 0.25 * stub.calls
    assert sha256_bytes(b"") and costs


# ---------------------------------------------------------------- found by a third review, in 0.1.92
def _paid(svc, monkeypatch, stub, **k):
    from obai import runs
    monkeypatch.setattr(runs, "_cost", lambda i, o, price: 0.25 if (i, o) == (10, 20) else 0.0)
    return svc.start_run(stub, merge=False, **k)


def test_a_full_disk_never_empties_the_state_of_a_run(tmp_path, monkeypatch):
    """`write_text` empties a file before it writes: the spending was lost, and no other paid run could start."""
    import errno
    real, seen = Path.write_text, []

    def full(self, data, *a, **k):
        if self.name.startswith("state.") and len(seen) < 99:
            seen.append(1)
            if len(seen) > 3:
                real(self, "")  # what a full disk leaves
                raise OSError(errno.ENOSPC, "No space left on device", str(self))
        return real(self, data, *a, **k)
    svc = build_demo(tmp_path / "p", approve=False)
    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", full)
        with pytest.raises(OSError):
            svc.start_run(_Stub(False), request_id="run", merge=False)
    state = next(svc.store.path("private/run-cache").glob("RUN-*/state.json"))
    saved = json.loads(state.read_text())
    assert saved["status"] == "running" and "spent_usd" in saved
    r = svc.start_run(_Stub(False), run_id=state.parent.name, resume=True, request_id="again", merge=False)
    assert r["status"] == "completed"


@pytest.mark.parametrize("kind", [PermissionError, OSError])
def test_an_answer_that_cannot_be_read_stops_the_run(tmp_path, kind):
    """It was taken as missing: sent and paid again, or left out of the merge for good."""
    from obai import runs
    svc = build_demo(tmp_path / "p", approve=False)
    first = _Stub(False)
    rid = svc.start_run(first, request_id="run", merge=False)["run"]
    cache = svc.store.path(f"private/run-cache/{rid}")
    answer = next(p for p in sorted(cache.glob("*.json")) if p.name not in ("state.json", "summary.json"))
    real = Path.read_text

    def unreadable(self, *a, **k):
        if self == answer:
            raise kind(5, "Input/output error", str(self))
        return real(self, *a, **k)
    before, mp = answer.read_bytes(), pytest.MonkeyPatch()
    mp.setattr(Path, "read_text", unreadable)
    try:
        with pytest.raises(OSError):
            runs._answer(answer)
        again = _Stub(False)
        with pytest.raises(OSError):
            svc.start_run(again, run_id=rid, resume=True, request_id="again")
        assert again.calls == 0
    finally:
        mp.undo()
    assert answer.read_bytes() == before and json.loads((cache / "state.json").read_text())["status"] != "merged"
    assert svc.start_run(_Stub(False), run_id=rid, resume=True, request_id="later")["status"] == "merged"


def test_a_run_is_never_merged_without_one_of_its_answers(tmp_path, monkeypatch):
    svc = build_demo(tmp_path / "p", approve=False)
    real = ApplicationService._merge_run

    def lost(self, rid, plan, state, **k):
        cache = self.store.path(f"private/run-cache/{rid}")
        next(cache / f"{i['key']}.json" for i in plan["planned"]).unlink()
        return real(self, rid, plan, state, **k)
    with monkeypatch.context() as m:
        m.setattr(ApplicationService, "_merge_run", lost)
        with pytest.raises(ObaiError) as e:
            svc.start_run(_Stub(False), request_id="run")
    assert e.value.code == "conflict" and "resume" in e.value.message
    state = next(svc.store.path("private/run-cache").glob("RUN-*/state.json"))
    assert json.loads(state.read_text())["status"] == "completed"
    again = _Stub(False)
    assert svc.start_run(again, run_id=state.parent.name, resume=True, request_id="again")["status"] == "merged"
    assert again.calls == 1


def test_a_build_that_cannot_start_does_not_block_the_next_one(svc, tmp_path, monkeypatch):
    state = EngineState(tmp_path, svc.store.root, TOKEN)
    c = TestClient(create_app(state), raise_server_exceptions=False)
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    with monkeypatch.context() as m:
        def fails(run):
            raise RuntimeError("can't start new thread")
        m.setattr(state, "start", fails)
        assert c.post("/api/jobs/pipeline").status_code == 500
    assert c.post("/api/jobs/pipeline").status_code == 200
    for th in state.threads:
        th.join(120)

