"""Increment D: conflict recovery for external edits, backup and restore (OPS-01)."""
import shutil
import zipfile

import pytest

from conftest import build_demo
from obai.service import ApplicationService
from obai.util import ObaiError


def test_an_external_edit_stops_writes_until_reconciled(tmp_path):
    svc = build_demo(tmp_path / "p")
    f = svc.store.path(svc.store.list("src/proposals", ".yaml")[0])
    f.write_text(f.read_text().replace("agent revision", "agent revision (edited in an editor)", 1))
    with pytest.raises(ObaiError) as e:
        svc.propose_term({"kind": "class", "name": "Later", "labels": {"en": "later"}, "definitions": {"en": "x"}},
                         request_id="w1")
    assert e.value.code == "conflict" and e.value.details["external_changes"][0]["change"] == "modified"
    prev = svc.reconcile_preview()
    assert prev["external_changes"] and prev["can_accept"] is False  # the revision hash no longer matches
    with pytest.raises(ObaiError):
        svc.reconcile(request_id="rc0")


def test_a_valid_external_addition_is_accepted_and_recorded(tmp_path):
    svc = build_demo(tmp_path / "p")
    (svc.store.path("requirements") / "notes.yaml").write_text("note: written by another program\n")
    assert svc.reconcile_preview()["can_accept"]
    res = svc.reconcile(request_id="rc1")
    assert res["reconciled"] == 1 and res["files"][0]["file"] == "requirements/notes.yaml"
    svc.propose_term({"kind": "class", "name": "Later", "labels": {"en": "later"}, "definitions": {"en": "x"}},
                     request_id="w2")


def test_touching_a_file_without_changing_it_is_not_a_conflict(tmp_path):
    svc = build_demo(tmp_path / "p")
    f = svc.store.path("project.yaml")
    f.write_bytes(f.read_bytes())
    assert svc.store.external_changes() == []


def test_a_second_writer_gets_a_stale_revision(tmp_path):
    a = build_demo(tmp_path / "p")
    b = ApplicationService(a.store.root)
    rev = a.store.revision()
    b.propose_term({"kind": "class", "name": "FromB", "labels": {"en": "b"}, "definitions": {"en": "b"}},
                   request_id="b1", expected_revision=rev)
    with pytest.raises(ObaiError) as e:
        a.propose_term({"kind": "class", "name": "FromA", "labels": {"en": "a"}, "definitions": {"en": "a"}},
                       request_id="a1", expected_revision=rev)
    assert e.value.code == "stale_revision"


def test_backup_and_restore_rebuild_the_same_graph(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.build()
    ttl = svc.store.read_bytes("ontology/core.ttl")
    plain = svc.backup(str(tmp_path / "b.zip"))
    full = svc.backup(str(tmp_path / "full.zip"), include_private=True)
    assert plain["private_skipped"] > 0 and full["files"] > plain["files"]
    names = zipfile.ZipFile(tmp_path / "full.zip").namelist()
    # confidential, identifiers-only source text is retained (perm_retain yes) and so may be backed up privately;
    # nothing private goes into the plain backup
    assert not any(n.startswith("project/private/") for n in zipfile.ZipFile(tmp_path / "b.zip").namelist())
    assert any(n.startswith("project/private/") for n in names)
    r = ApplicationService.restore(str(tmp_path / "full.zip"), str(tmp_path / "restored"))
    assert r["event_problems"] == []
    svc2 = ApplicationService(tmp_path / "restored")
    svc2.build()
    assert svc2.store.read_bytes("ontology/core.ttl") == ttl
    with pytest.raises(ObaiError):
        ApplicationService.restore(str(tmp_path / "full.zip"), str(tmp_path / "restored"))  # not empty


def test_restore_refuses_tampered_and_unsafe_archives(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.backup(str(tmp_path / "b.zip"))
    zin = zipfile.ZipFile(tmp_path / "b.zip")
    with zipfile.ZipFile(tmp_path / "t.zip", "w") as z:
        for i in zin.infolist():
            data = zin.read(i)
            if i.filename.endswith("project.yaml"):
                data = data.replace(b"Demo owner", b"Someone else")
            z.writestr(i, data)
    with pytest.raises(ObaiError) as e:
        ApplicationService.restore(str(tmp_path / "t.zip"), str(tmp_path / "x"))
    assert "hash" in e.value.message
    with zipfile.ZipFile(tmp_path / "u.zip", "w") as z:
        z.writestr("manifest.json", '{"format": "obai-backup@1", "files": {"../evil": "00"}}')
        z.writestr("project/../evil", b"x")
    with pytest.raises(ObaiError):
        ApplicationService.restore(str(tmp_path / "u.zip"), str(tmp_path / "y"))
    assert not (tmp_path / "evil").exists()


# 0.1.44 (BACKLOG 37): the preview shows what changed
def test_the_preview_shows_what_changed_and_the_record_does_not(tmp_path):
    svc = build_demo(tmp_path / "p")
    notes = svc.store.path("requirements/notes.yaml")
    notes.write_text("note: one\nkeep: same\n")
    added = svc.reconcile_preview()["external_changes"][0]
    assert added["change"] == "added" and "+note: one" in added["diff"]
    svc.reconcile(request_id="rc1")
    notes.write_text("note: SECRET-TWO\nkeep: same\n")
    item = svc.reconcile_preview()["external_changes"][0]
    assert item["change"] == "modified" and item["diff_note"] == ""
    assert "-note: one" in item["diff"] and "+note: SECRET-TWO" in item["diff"] and " keep: same" in item["diff"]
    res = svc.reconcile(request_id="rc2")
    assert "diff" not in res["files"][0]
    assert "SECRET-TWO" not in svc.store.path("meta/requests/rc2.json").read_text()
    notes.unlink()
    gone = svc.reconcile_preview()["external_changes"][0]
    assert gone["change"] == "removed" and "-note: SECRET-TWO" in gone["diff"]


def test_long_large_and_binary_edits_are_shown_safely(tmp_path):
    from obai import ops
    svc = build_demo(tmp_path / "p")
    f = svc.store.path("requirements/notes.txt")
    f.write_text("".join(f"line {i}\n" for i in range(ops.DIFF_LINES + 50)))
    item = svc.reconcile_preview()["external_changes"][0]
    assert item["diff_note"] == "cut" and len(item["diff"].splitlines()) == ops.DIFF_LINES
    f.write_bytes(b"\xff\xfe\x00")
    assert svc.reconcile_preview()["external_changes"][0]["diff_note"] == "not-text"
    f.write_bytes(b"x" * (ops.DIFF_BYTES + 1))
    assert svc.reconcile_preview()["external_changes"][0]["diff_note"] == "too-large"


@pytest.mark.parametrize("damage", ["deleted", "corrupt"])
def test_without_the_kept_content_changes_are_still_detected(tmp_path, damage):
    svc = build_demo(tmp_path / "p")
    last = svc.store.path(".obai/last.sqlite")
    last.unlink() if damage == "deleted" else last.write_bytes(b"not a database" * 100)
    svc.store.path("project.yaml").write_text(svc.store.path("project.yaml").read_text() + "extra: 1\n")
    item = svc.reconcile_preview()["external_changes"][0]
    assert item["file"] == "project.yaml" and item["diff"] is None and item["diff_note"] == "not-kept"
    svc.reconcile(request_id="rc")  # accepts, and keeps the content again
    svc.store.path("project.yaml").write_text(svc.store.path("project.yaml").read_text() + "more: 2\n")
    assert "+more: 2" in svc.reconcile_preview()["external_changes"][0]["diff"]


def test_a_project_from_an_earlier_version_keeps_contents_from_its_first_check(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.store.path(".obai/last.sqlite").unlink()
    assert svc.store.external_changes() == []
    assert svc.store.last_content("project.yaml") == svc.store.read_bytes("project.yaml")


# 0.1.44 (BACKLOG 38): edits are detected after .obai/ is deleted
def _without_obai(svc):
    shutil.rmtree(svc.store.root / ".obai")
    return ApplicationService(svc.store.root)


def test_edits_made_while_obai_was_missing_are_detected(tmp_path):
    svc = _without_obai(build_demo(tmp_path / "p"))
    assert svc.store.external_changes() == []  # nothing edited: no false alarm
    reg = svc.store.path("sources/registry.tsv")
    cq = sorted(svc.store.path("requirements/cq").rglob("query.rq"))[0]
    shutil.rmtree(svc.store.root / ".obai")
    reg.write_text(reg.read_text().replace("identifiers-only", "reusable", 1))  # rights widened
    cq.unlink()
    svc = ApplicationService(svc.store.root)
    with pytest.raises(ObaiError) as e:
        svc.propose_term({"kind": "class", "name": "Later", "labels": {"en": "later"}, "definitions": {"en": "x"}},
                         request_id="w1")
    assert e.value.code == "conflict"
    want = {("sources/registry.tsv", "modified"), (str(cq.relative_to(svc.store.root)), "removed")}
    assert {(c["file"], c["change"]) for c in e.value.details["external_changes"]} == want
    assert {p["problem"] for p in svc.reconcile_preview()["event_problems"]} == {"accepted CQ revision changed"}
    again = ApplicationService(svc.store.root)  # still reported on the next open, without a misleading diff
    items = again.reconcile_preview()["external_changes"]
    assert {(c["file"], c["change"]) for c in items} == want and {c["diff_note"] for c in items} == {"not-kept"}


def test_accepted_edits_and_removals_stay_accepted_after_obai_is_deleted(tmp_path):
    svc = build_demo(tmp_path / "p")
    notes, other = svc.store.path("requirements/notes.yaml"), svc.store.path("requirements/other.yaml")
    notes.write_text("a: 1\n")
    other.write_text("b: 1\n")
    svc.reconcile(request_id="rc1")
    notes.write_text("a: 2\n")
    other.unlink()
    svc.reconcile(request_id="rc2")
    svc = _without_obai(svc)
    assert svc.store.external_changes() == []
    shutil.rmtree(svc.store.root / ".obai")
    other.write_text("b: 1\n")  # a removed file comes back
    assert ApplicationService(svc.store.root).store.external_changes() == [
        {"file": "requirements/other.yaml", "change": "added"}]


def test_records_without_hashes_are_trusted(tmp_path):
    """A project whose records all predate 0.1.44 opens as before; new writes are covered."""
    import json
    svc = build_demo(tmp_path / "p")
    for p in svc.store.path("meta/requests").glob("*.json"):
        rec = json.loads(p.read_text())
        rec.pop("files")
        p.write_text(json.dumps(rec))
    svc = _without_obai(svc)
    f = svc.store.path("sources/registry.tsv")
    f.write_text(f.read_text() + "\n")
    assert svc.store.external_changes() == []
