"""0.1.69: warnings when a project is used in two places, and for backups and restores. They only warn: nothing is
blocked, and what a command prints on stdout does not change."""
import json
import os
import subprocess
import sys
import threading

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient

from obai import cli
from obai.api import EngineState, create_app
from obai.mcp_server import McpServer
from obai.service import ApplicationService
from obai.sessions import KINDS, SLOTS, Session
from obai.store import ProjectStore
from obai.util import ObaiError


@pytest.fixture
def root(tmp_path):
    ApplicationService.init_project(tmp_path / "p", "Shared", "https://example.org/shared/")
    return tmp_path / "p"


def _cli(root, *args):
    return subprocess.run([sys.executable, "-m", "obai.cli", "--project", str(root), *args], capture_output=True,
                          text=True, timeout=120)


def test_each_session_sees_the_others_until_they_end_and_never_itself(root):
    store = ProjectStore(root)
    app = Session(store, "app")
    assert app.others() == [] and app.warning() is None
    terminal, agent = Session(store, "terminal"), Session(store, "agent")
    assert app.others() == ["agent", "terminal"] and terminal.others() == ["agent", "app"]
    second_app = Session(store, "app")
    assert "app" in app.others() and "app" in second_app.others()
    second_app.close()
    agent.close()
    assert app.others() == ["terminal"] and "the terminal" in app.warning() and "an agent" not in app.warning()
    del terminal  # not closed explicitly
    assert app.others() == [] and app.warning() is None
    assert list((root / ".obai").glob("session-agent-*"))  # the files stay: only the lock counts


def test_more_sessions_than_places_are_not_announced_but_still_see_the_others(root):
    store = ProjectStore(root)
    held = [Session(store, "terminal") for _ in range(SLOTS + 2)]
    assert held[-1]._fd is None and held[-1].others() == ["terminal"]
    for s in held:
        s.close()
    assert Session(store, "app").others() == []


def test_many_programs_looking_at_once_do_not_see_each_other_as_users(root):
    store = ProjectStore(root)
    for kind in KINDS:
        Session(store, kind).close()  # the files exist
    seen, sessions = [], [Session(store, "app")]

    def look():
        for _ in range(200):
            seen.extend(sessions[0].others())
    threads = [threading.Thread(target=look) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert seen == []


def test_a_killed_program_leaves_nothing_behind(root):
    p = subprocess.Popen([sys.executable, "-c", "import sys, time\nfrom pathlib import Path\n"
                          "from obai.sessions import Session\nfrom obai.store import ProjectStore\n"
                          "s = Session(ProjectStore(Path(sys.argv[1])), 'agent')\nprint('ready', flush=True)\n"
                          "time.sleep(120)", str(root)], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        app = Session(ProjectStore(root), "app")
        assert app.others() == ["agent"]
    finally:
        p.kill()
        p.wait(30)
        p.stdout.close()
    assert app.others() == []


@pytest.mark.parametrize("link", [".obai", ".obai/session-app-0"])
def test_a_link_is_refused_and_nothing_outside_is_made(root, tmp_path, link):
    store = ProjectStore(root)
    (tmp_path / "outside").mkdir()
    (root / ".obai").mkdir(exist_ok=True)
    if link == ".obai":
        (root / ".obai").rename(tmp_path / "old")
        (root / link).symlink_to(tmp_path / "outside")
    else:
        (root / link).symlink_to(tmp_path / "outside/made")
    with pytest.raises(ObaiError) as e:
        Session(store, "app")
    assert e.value.code == "policy_denied" and not list((tmp_path / "outside").iterdir())


def test_a_session_does_not_block_writes_or_enter_a_backup(root, tmp_path):
    import zipfile
    store = ProjectStore(root)
    held = [Session(store, kind) for kind in KINDS]
    store.mutate("t", "w1", 0, lambda tx: tx.write("src/a.txt", "A"))
    svc = ApplicationService(root)
    svc.backup(str(tmp_path / "b.zip"))
    assert not [n for n in zipfile.ZipFile(tmp_path / "b.zip").namelist() if "session-" in n]
    assert store.revision() == 1 and len(held) == 3


def test_a_folder_that_cannot_be_written_to_is_used_without_an_announcement(root):
    store = ProjectStore(root)
    (root / ".obai").mkdir(exist_ok=True)
    os.chmod(root / ".obai", 0o500)
    try:
        s = Session(store, "app")
        assert s._fd is None and s.others() == []
    finally:
        os.chmod(root / ".obai", 0o700)


def test_a_terminal_command_warns_on_stderr_only_while_the_app_is_open(root):
    quiet = _cli(root, "--json", "status")
    assert quiet.returncode == 0 and "WARNING" not in quiet.stderr  # control
    app = Session(ProjectStore(root), "app")
    r = _cli(root, "--json", "status")
    assert r.returncode == 0 and "WARNING: this project is also in use by the app." in r.stderr
    assert json.loads(r.stdout)["project"] == "Shared" and "WARNING" not in r.stdout
    assert app.others() == []  # the command has ended
    app.close()
    assert "WARNING" not in _cli(root, "--json", "status").stderr


def test_a_command_run_inside_this_program_ends_its_session_also_after_an_error(root, capsys):
    app = Session(ProjectStore(root), "app")
    assert cli.main(["--project", str(root), "--json", "status"]) == 0
    assert cli.main(["--project", str(root), "--json", "run", "show", "RUN-9999"]) == 2
    assert "WARNING" in capsys.readouterr().err and app.others() == []


def test_backup_and_restore_warn_on_stderr(root, tmp_path):
    out = tmp_path / "b.zip"
    r = _cli(root, "--json", "backup", "create", str(out))
    assert r.returncode == 0 and "do not share this backup" in r.stderr and json.loads(r.stdout)["files"] > 0
    r = _cli(root, "--json", "backup", "restore", str(out), str(tmp_path / "back"))
    assert r.returncode == 0 and "restore only your own backups" in r.stderr and json.loads(r.stdout)["restored"]


def test_an_agent_is_warned_in_each_reply_while_the_app_is_open(tmp_path):
    root = build_demo(tmp_path / "p").store.root
    srv = McpServer(str(root))

    def call(name="project_status"):
        return srv.handle({"id": 1, "method": "tools/call", "params": {"name": name, "arguments": {}}})["result"]
    assert "WARNING" in srv.handle({"id": 0, "method": "initialize"})["result"]["instructions"]
    assert len(call()["content"]) == 1  # control
    app = Session(ProjectStore(root), "app")
    assert app.others() == ["agent"]
    content = call()["content"]
    assert json.loads(content[0]["text"])["project"] and content[1]["text"].startswith("WARNING")
    failed = srv.handle({"id": 2, "method": "tools/call", "params": {"name": "get_proposal",
                                                                     "arguments": {"proposal": "P-9999"}}})["result"]
    assert failed["isError"] and failed["content"][1]["text"].startswith("WARNING")
    app.close()
    assert len(call()["content"]) == 1


def test_the_app_reports_its_own_work_and_others_but_never_itself(root, tmp_path):
    ApplicationService.init_project(tmp_path / "q", "Other", "https://example.org/other/")
    state = EngineState(tmp_path / "ws", root, "t" * 48)
    c = TestClient(create_app(state))
    c.headers["authorization"] = "Bearer " + "t" * 48

    def health():
        return {k: v for k, v in c.get("/api/health").json().items() if k in ("working", "also_used_by")}
    assert health() == {"working": False, "also_used_by": []}
    terminal = Session(ProjectStore(root), "terminal")
    assert terminal.others() == ["app"] and health()["also_used_by"] == ["terminal"]
    go = threading.Event()
    state.start(lambda: (ApplicationService(root).status(), go.wait(30)))  # a job that uses the project
    try:
        assert health() == {"working": True, "also_used_by": ["terminal"]}
    finally:
        go.set()
    state.threads[-1].join(30)
    assert health()["working"] is False
    assert c.post("/api/project/open", json={"path": str(tmp_path / "q")}).status_code == 200
    assert terminal.others() == [] and health()["also_used_by"] == []  # the first project is released
    other = Session(ProjectStore(tmp_path / "q"), "agent")
    assert other.others() == ["app"] and health()["also_used_by"] == ["agent"]
    assert c.post("/api/project/open", json={"path": str(tmp_path / "q")}).json()["same"] is True
    assert other.others() == ["app"]  # opening it again keeps one session
    assert c.post("/api/project/open", json={"path": str(tmp_path / "nothing")}).status_code == 404
    assert other.others() == ["app"] and terminal.others() == []  # a refused change keeps the open project's session


def test_opening_a_store_alone_announces_nothing(root):
    ProjectStore(root)
    assert not list((root / ".obai").glob("session-*")) if (root / ".obai").exists() else True
