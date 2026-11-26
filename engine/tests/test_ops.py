"""Increment D: conflict recovery for external edits, backup and restore (OPS-01)."""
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
