"""BACKLOG 106, 70, 108 and 109: a warning before something that can block releases, fail, or mix up two imports.
For 106, 70 and 108 the owner can continue anyway (`anyway`); a file with a BOM is refused with what to do."""
import json
from pathlib import Path

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient

from obai.api import EngineState, create_app
from obai.testing import fixture_owner
from obai.util import ObaiError

TOKEN = "t" * 48
URL = "https://example.com/glossary"
O = "@prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"


@pytest.fixture
def svc(tmp_path):
    return build_demo(tmp_path / "p")


@pytest.fixture
def api(svc, tmp_path):
    c = TestClient(create_app(EngineState(tmp_path, svc.store.root, TOKEN)))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c


def _deprecate(svc, note):
    ids = [r["id"] for r in svc.ids()]
    return svc.deprecate_term(ids[0], note, ids[1], fixture_owner(svc), request_id="d")["event"]


def _warned(r, warning):
    body = r.json()
    assert r.status_code == 409 and body["error"] == "conflict" and body["details"]["warning"] == warning, body
    return body


# ---------------------------------------------------------------- 106: an address in a signed deprecation note
def test_a_source_whose_address_is_in_a_signed_note_is_registered_only_anyway(svc, api):
    event = _deprecate(svc, f"See {URL} instead.")
    before = (svc.store.revision(), len(svc.sources()))
    body = _warned(api.post("/api/sources/url", json={"url": URL, "lead": True, "rights": "reusable", "request_id": "u"}),
                   "deprecation_note")
    assert body["details"]["events"] == [event] and URL in body["message"] and "every later release" in body["message"]
    assert (svc.store.revision(), len(svc.sources())) == before
    r = api.post("/api/sources/url", json={"url": URL, "lead": True, "rights": "reusable", "request_id": "u2", "anyway": True})
    assert r.status_code == 200 and r.json()["status"] == "lead"
    with pytest.raises(ObaiError) as e:  # what the warning said: no release can be made now
        svc.prepare_release()
    assert e.value.code == "leak_detected"


def test_a_file_or_a_folder_with_such_an_address_is_warned_about_too(svc, api, tmp_path):
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "glossary.md").write_text("# Glossary\n\nA passage.\n")
    _deprecate(svc, f"See {folder / 'glossary.md'} for the old wording.")
    _warned(api.post("/api/sources/file", json={"path": str(folder / "glossary.md"), "rights": "reusable",
                                                 "request_id": "f"}), "deprecation_note")
    _warned(api.post("/api/sources/root", json={"path": str(folder), "rights": "reusable", "request_id": "r"}),
            "deprecation_note")
    assert len(svc.sources()) == 2
    r = api.post("/api/sources/root", json={"path": str(folder), "rights": "reusable", "request_id": "r2", "anyway": True})
    assert r.status_code == 200 and r.json()["summary"] == {"registered": 1}


def test_no_warning_without_such_a_note(svc, api):
    _deprecate(svc, "See the other term.")  # control: a note without this address
    r = api.post("/api/sources/url", json={"url": URL, "lead": True, "rights": "reusable", "request_id": "u"})
    assert r.status_code == 200 and r.json()["status"] == "lead"
    assert svc.prepare_release()["status"] == "prepared"


def test_an_address_already_registered_is_not_warned_about_again(svc, api):
    """Its release was already refused; adding the same address again changes nothing."""
    api.post("/api/sources/url", json={"url": URL, "lead": True, "rights": "reusable", "request_id": "u"})
    svc2 = svc  # the note is signed afterwards; 0.1.91 refuses this note before the signature
    with pytest.raises(ObaiError):
        _deprecate(svc2, f"See {URL}.")
    r = api.post("/api/sources/url", json={"url": URL, "lead": True, "rights": "reusable", "request_id": "u2"})
    assert r.status_code == 200


# ---------------------------------------------------------------- 70: a backup to Downloads
@pytest.mark.parametrize("where", ["Downloads", "Downloads/sub"])
def test_a_backup_to_downloads_is_made_only_anyway(svc, api, tmp_path, monkeypatch, where):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    target = tmp_path / "home" / where / "b.zip"
    target.parent.mkdir(parents=True)
    body = _warned(api.post("/api/backup", json={"path": str(target), "request_id": "b"}), "downloads")
    assert "Downloads" in body["message"] and "another folder" in body["message"] and not target.exists()
    r = api.post("/api/backup", json={"path": str(target), "request_id": "b2", "anyway": True})
    assert r.status_code == 200 and target.exists()


def test_a_backup_elsewhere_is_not_warned_about(svc, api, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for where in ("Desktop", "Downloads-old", "Documents/Downloads"):
        target = tmp_path / "home" / where / "b.zip"
        target.parent.mkdir(parents=True)
        assert api.post("/api/backup", json={"path": str(target), "request_id": where}).status_code == 200


def test_the_terminal_says_the_same(svc, tmp_path, monkeypatch, capsys):
    from obai import cli
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    target = tmp_path / "home/Downloads/b.zip"
    target.parent.mkdir(parents=True)
    assert cli.main(["--project", str(svc.store.root), "--json", "backup", "create", str(target)]) != 0
    assert not target.exists() and "--anyway" in capsys.readouterr().err
    assert cli.main(["--project", str(svc.store.root), "--json", "backup", "create", str(target), "--anyway"]) == 0
    assert target.exists()


# ---------------------------------------------------------------- 108: blank nodes with the same name in two imports
def _vocabulary(tmp_path, name, label):
    p = tmp_path / f"{name}.ttl"
    ns = f"https://{name}.example/{name}/"
    p.write_text(O + f"<{ns}onto> a owl:Ontology . <{ns}A> rdfs:subClassOf {label} . {label} a owl:Restriction .")
    return str(p)


def _add(api, path, name, **more):
    return api.post("/api/imports", json={"path": path, "id": name, "version": "1", "license": "CC0-1.0",
                                          "request_id": "-".join([name, *map(str, more.values())]), **more})


def test_an_import_with_a_blank_node_name_of_another_import_is_made_only_anyway(svc, api, tmp_path):
    assert _add(api, _vocabulary(tmp_path, "one", "_:r"), "one").status_code == 200
    body = _warned(_add(api, _vocabulary(tmp_path, "two", "_:r"), "two"), "blank_nodes")
    assert body["details"]["names"] == ["r"] and body["details"]["imports"] == ["one"]
    assert [e["id"] for e in svc.lock()] == ["obuv", "one"]
    assert _add(api, _vocabulary(tmp_path, "two", "_:r"), "two", anyway=True).status_code == 200
    listed = api.get("/api/imports").json()["warnings"]  # and the Sources screen keeps saying it
    assert len(listed) == 1 and "one" in listed[0] and "two" in listed[0] and "_:r" in listed[0]


def test_other_blank_node_names_are_not_warned_about(svc, api, tmp_path):
    assert _add(api, _vocabulary(tmp_path, "one", "_:r"), "one").status_code == 200
    assert _add(api, _vocabulary(tmp_path, "two", "_:s"), "two").status_code == 200
    assert _add(api, _vocabulary(tmp_path, "three", "[]"), "three").status_code == 200
    assert api.get("/api/imports").json()["warnings"] == []
    # the same import again, with the same file: nothing new
    assert _add(api, _vocabulary(tmp_path, "one", "_:r"), "one", replace=True).json()["status"] == "unchanged"


# ---------------------------------------------------------------- 109: a file with a BOM
def test_a_file_with_a_bom_says_what_to_do(svc, api, tmp_path):
    p = tmp_path / "bom.ttl"
    p.write_bytes(b"\xef\xbb\xbf" + (O + "<https://b.example/b/onto> a owl:Ontology .").encode())
    r = _add(api, str(p), "bom")
    assert r.status_code == 422 and "byte order mark" in r.json()["message"] and "without" in r.json()["message"]
    p.write_bytes(p.read_bytes()[3:])  # saved again without it
    assert _add(api, str(p), "bom", n=2).status_code == 200
