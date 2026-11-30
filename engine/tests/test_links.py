"""0.1.67 (BACKLOG 75): a link in a project never brings another file's content into a backup, a release, a
publication or a model call. A project can come from someone else. Every trap is built in a temporary folder, and
its secret is a made-up text in that folder."""
import os
import shutil
import zipfile

import pytest
from conftest import build_demo

from obai.service import ApplicationService
from obai.util import ObaiError

CANARY = "CANARY-LINK-75 made-up secret"


@pytest.fixture
def trap(tmp_path):
    svc = build_demo(tmp_path / "p")
    (tmp_path / "outside").mkdir()
    for name in ("secret.txt", "secret.ttl", "secret.md"):
        (tmp_path / "outside" / name).write_text(f"# {CANARY}\n")
    return svc, tmp_path / "p", tmp_path / "outside"


def _leaks(path):
    if not path.exists():
        return []
    with zipfile.ZipFile(path) as z:
        return [n for n in z.namelist() if CANARY.encode() in z.read(n)]


def _link(root, rel, to):
    at = root / rel
    at.parent.mkdir(parents=True, exist_ok=True)
    at.symlink_to(to)


def _refused(fn, rel):
    """fn must refuse, and name the link; what it returned is in the failure message."""
    try:
        got = fn()
    except ObaiError as e:
        assert e.code == "policy_denied" and rel in e.message and "is a link" in e.message, e
        return
    pytest.fail(f"not refused ({'the secret was read' if CANARY in str(got) else 'the secret was not read'})")


@pytest.mark.parametrize("rel,to", [
    ("src/stolen.yaml", "secret.txt"), ("stolen.txt", "secret.txt"), ("releases/9.9.9/stolen.txt", "secret.txt"),
    ("shapes/stolen.ttl", "secret.ttl"), ("notes/deep/stolen.txt", "secret.txt"), ("folder", ""),
    ("src/folder", ""), ("shapes", ""), ("dangling.txt", "nothing-here"), ("src/dangling.yaml", "nothing-here")])
@pytest.mark.parametrize("private", [False, True])
def test_a_backup_never_contains_a_linked_file(trap, tmp_path, rel, to, private):
    svc, root, outside = trap
    _link(root, rel, outside / to)
    out = tmp_path / "b.zip"
    _refused_backup(svc, out, rel, private)


def _refused_backup(svc, out, rel, private):
    """As a project received from someone else: there is no .obai folder, so its files are trusted as they are."""
    shutil.rmtree(svc.store.root / ".obai")
    svc = ApplicationService(svc.store.root)
    err = None
    try:
        svc.backup(str(out), include_private=private)
    except ObaiError as e:
        err = e
    assert _leaks(out) == []
    assert err is not None and err.code == "policy_denied" and rel in err.message and "is a link" in err.message, err
    assert not out.exists()


def test_a_link_inside_the_project_cannot_bring_private_text_into_a_plain_backup(trap, tmp_path):
    svc, root, _ = trap
    private = root / "private/kept/note.txt"
    private.parent.mkdir(parents=True)
    private.write_text(CANARY)
    _link(root, "public-notes.txt", "private/kept/note.txt")
    _refused_backup(svc, tmp_path / "b.zip", "public-notes.txt", False)


def test_a_link_under_private_is_refused_when_private_files_are_included(trap, tmp_path):
    svc, root, outside = trap
    _link(root, "private/snapshots/stolen.txt", outside / "secret.txt")
    _refused_backup(svc, tmp_path / "b.zip", "private/snapshots/stolen.txt", True)


def test_a_normal_backup_still_works_and_other_special_files_are_left_out(trap, tmp_path):
    svc, root, outside = trap
    (root / "notes").mkdir()
    (root / "notes/mine.txt").write_text("mine")
    os.mkfifo(root / "notes/pipe")  # reading it would wait for ever
    r = svc.backup(str(tmp_path / "b.zip"))
    names = zipfile.ZipFile(tmp_path / "b.zip").namelist()
    assert "project/notes/mine.txt" in names and "project/notes/pipe" not in names and r["files"] == len(names) - 1
    assert ApplicationService.restore(str(tmp_path / "b.zip"), str(tmp_path / "back"))["event_problems"] == []


@pytest.mark.parametrize("rel,to", [("src/stolen.yaml", "secret.txt"), ("docs/migrations", ""), ("src/d.yaml", "none")])
def test_a_link_among_the_authoritative_files_stops_writes_and_cannot_be_accepted(trap, rel, to):
    svc, root, outside = trap
    _link(root, rel, outside / to)
    rev = svc.store.revision()
    _refused(svc.reconcile_preview, rel)
    _refused(lambda: svc.reconcile(request_id="accept"), rel)
    _refused(lambda: svc.store.baseline(), rel)
    _refused(lambda: svc.save_orsd({"decision": {}, "use_cases": [], "requirements": [], "languages": ["en"]},
                                   request_id="w"), rel)
    assert svc.store.revision() == rev and CANARY not in (root / ".obai/tree.json").read_text()


@pytest.mark.parametrize("rel", ["fixtures/stolen.ttl", "query.rq", "fixtures"])
def test_competency_questions_do_not_read_a_linked_file(trap, rel):
    svc, root, outside = trap
    base = "requirements/cq/CQ-001/r1"
    if rel == "query.rq":
        (root / base / rel).unlink()
    elif rel == "fixtures":
        (root / base / rel).rename(root / "moved")
    _link(root, f"{base}/{rel}", outside if rel == "fixtures" else outside / "secret.ttl")
    _refused(lambda: svc._cq_content("CQ-001", 1), f"{base}/{rel}")


def test_quality_rules_do_not_read_a_linked_file(trap):
    svc, root, outside = trap
    svc.build()
    _link(root, "shapes/stolen.ttl", outside / "secret.ttl")
    _refused(svc.safeguards_state, "shapes/stolen.ttl")
    _refused(svc.check, "shapes/stolen.ttl")


def test_a_prompt_sent_to_a_model_is_never_a_linked_file(trap):
    svc, root, outside = trap
    _link(root, "prompt-registry/term-extraction@9.md", outside / "secret.md")
    _refused(lambda: svc.prompt("term-extraction@9"), "prompt-registry/term-extraction@9.md")
    _refused(svc.prompts, "prompt-registry/term-extraction@9.md")


def test_a_publication_does_not_read_a_linked_release_file(trap):
    svc, root, outside = trap
    svc.build()
    assert svc.prepare_release()["release"] == "0.1.0"
    svc._public_files("0.1.0")  # control: a real release is read
    _link(root, "releases/0.1.0/docs/stolen.html", outside / "secret.txt")
    _refused(lambda: svc._public_files("0.1.0"), "releases/0.1.0/docs/stolen.html")
    _refused(lambda: svc._release_digest("0.1.0"), "releases/0.1.0/docs/stolen.html")


@pytest.mark.parametrize("rel,to", [("shapes/in.ttl", "../project.yaml"), ("releases/x.txt", "/etc/hosts")])
def test_a_path_through_a_link_is_refused_even_inside_the_project(trap, rel, to):
    svc, root, _ = trap
    _link(root, rel, to)
    _refused(lambda: svc.store.read_bytes(rel), rel)
