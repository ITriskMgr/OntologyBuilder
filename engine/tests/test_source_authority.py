"""A source's authority can be seen and corrected (BACKLOG 92). How it is recorded first (71): test_corpus.py."""
import json
from pathlib import Path

import pytest
from conftest import build_demo
from fastapi.testclient import TestClient

from obai import cli
from obai import sources as S
from obai.api import EngineState, create_app
from obai.util import ObaiError

TOKEN = "t" * 48


@pytest.fixture
def svc(tmp_path):
    return build_demo(tmp_path / "p")


@pytest.fixture
def client(svc, tmp_path):
    return TestClient(create_app(EngineState(tmp_path / "ws", svc.store.root, TOKEN)),
                      headers={"Authorization": f"Bearer {TOKEN}"})


def _rows(svc):
    return {(r["source_id"], r["revision"]): dict(r) for r in S.read_registry(svc.store)}


def _state(svc):
    return svc.store.revision(), svc.store.read_bytes(S.REGISTRY)


def _shown(client):
    return {r["source_id"]: r["authority"] for r in client.get("/api/sources").json()["sources"]}


def _correct(client, sid, authority, rid="fix", **more):
    return client.post(f"/api/sources/{sid}/authority", json={"authority": authority, "request_id": rid, **more})


def _cli(svc, capsys, *args):
    capsys.readouterr()
    code = cli.main(["--project", str(svc.store.root), "--json", "source", *args])
    return code, capsys.readouterr()


def test_the_authority_is_shown_to_the_app_and_in_the_terminal(svc, client, capsys):
    assert _shown(client) == {"SRC-001": "primary", "SRC-002": "internal"}
    code, out = _cli(svc, capsys, "list")
    assert code == 0 and [r["authority"] for r in json.loads(out.out)] == ["primary", "internal"]


@pytest.mark.parametrize("authority", ["secondary", "tertiary", "internal"])
def test_only_the_authority_and_the_note_of_that_source_change(svc, client, authority):
    before, revision = _rows(svc), svc.store.revision()
    r = _correct(client, "SRC-001", authority, expected_revision=revision)
    assert r.status_code == 200, r.text
    assert r.json() == {"source": "SRC-001", "revision": 1, "authority": authority, "status": "corrected", "previous": "primary"}
    assert _shown(client) == {"SRC-001": authority, "SRC-002": "internal"}
    note = f"authority corrected from primary to {authority}"
    want = {**before, ("SRC-001", "1"): {**before[("SRC-001", "1")], "authority": authority, "note": note}}
    assert _rows(svc) == want and svc.store.revision() == revision + 1
    assert svc.store.external_changes() == []


def test_each_correction_stays_in_the_note(svc, client):
    _correct(client, "SRC-001", "tertiary", "a")
    _correct(client, "SRC-001", "primary", "b")
    assert _rows(svc)[("SRC-001", "1")]["note"] == ("authority corrected from primary to tertiary; "
                                                    "authority corrected from tertiary to primary")


def test_the_same_value_changes_nothing_in_the_registry(svc, client):
    registry = svc.store.read_bytes(S.REGISTRY)
    r = _correct(client, "SRC-002", "internal")
    assert r.status_code == 200 and r.json()["status"] == "unchanged"
    assert svc.store.read_bytes(S.REGISTRY) == registry


def test_the_same_request_is_done_once(svc, client):
    first = _correct(client, "SRC-001", "tertiary").json()
    after = _state(svc)
    assert _correct(client, "SRC-001", "tertiary").json() == first and _state(svc) == after


@pytest.mark.parametrize("authority", [None, "", "Primary", "primary ", "peer", "a\tb", 3, True, [], ["primary"], {"a": 1}])
def test_another_value_is_refused(svc, client, authority):
    before = _state(svc)
    r = _correct(client, "SRC-001", authority)
    assert r.status_code == 422 and r.json()["error"] == "schema_validation", r.text
    assert "primary, secondary, tertiary, internal" in r.json()["message"] and _state(svc) == before


@pytest.mark.parametrize("sid", ["SRC-999", "SRC-1", "P-0001", "src-001"])
def test_an_unknown_source_is_refused(svc, client, sid):
    before = _state(svc)
    r = _correct(client, sid, "primary")
    assert r.status_code == 404 and r.json()["error"] == "not_found" and _state(svc) == before


def test_a_change_made_since_it_was_shown_is_refused(svc, client):
    seen = svc.store.revision()
    svc.set_source_authority("SRC-001", "tertiary", request_id="someone-else")
    before = _state(svc)
    r = _correct(client, "SRC-001", "secondary", expected_revision=seen)
    assert r.json()["error"] == "stale_revision" and _state(svc) == before


def test_only_the_current_revision_is_corrected(svc, client, tmp_path):
    f = tmp_path / "mine.md"
    add = lambda rid: svc.register_source(str(f), title="Mine", rights="reusable", confidential=False,  # noqa: E731
                                          authority="secondary", request_id=rid)
    f.write_text("First text.\n")
    sid = add("a")["source"]
    f.write_text("Second text.\n")
    assert add("b")["status"] == "revised"  # control: there are two revisions
    assert _correct(client, sid, "primary").json()["revision"] == 2
    rows = _rows(svc)
    assert rows[(sid, "1")]["authority"] == "secondary" and rows[(sid, "1")]["note"] == ""
    assert rows[(sid, "2")]["authority"] == "primary" == _shown(client)[sid]


def test_a_url_recorded_before_0_1_77_can_be_corrected_and_stays_so(svc, client):
    """A lead needs no network. Adding it again, which keeps the recorded value, keeps the corrected one too."""
    body = {"url": "https://example.invalid/x", "lead": True, "rights": "reusable"}
    sid = client.post("/api/sources/url", json={**body, "authority": "secondary", "request_id": "old"}).json()["source"]
    assert _correct(client, sid, "primary").json()["status"] == "corrected"
    again = client.post("/api/sources/url", json={**body, "authority": "tertiary", "request_id": "again"}).json()
    assert again["source"] == sid and _shown(client)[sid] == "primary"


def test_a_moved_source_is_still_reported_as_moved(svc, client, tmp_path):
    old, new = tmp_path / "old.md", tmp_path / "new.md"
    old.write_text("Some text.\n")
    add = lambda p, rid, **more: svc.register_source(str(p), title="Mine", rights="reusable", confidential=False,  # noqa: E731
                                                     authority="primary", request_id=rid, **more)
    sid = add(old, "a")["source"]
    old.rename(new)
    assert add(new, "b", confirm_move=sid)["status"] == "moved"
    assert _correct(client, sid, "tertiary").json()["status"] == "corrected"
    assert [m["source"] for m in svc.source_report()["moved"]] == [sid]


def test_a_value_recorded_by_the_terminal_can_be_anything_and_is_kept_in_the_note(svc, client, tmp_path):
    f = tmp_path / "mine.md"
    f.write_text("Some text.\n")
    sid = svc.register_source(str(f), title="Mine", rights="reusable", confidential=False, authority="peer; reviewed",
                              request_id="a")["source"]
    assert _shown(client)[sid] == "peer; reviewed"
    assert _correct(client, sid, "primary").json()["previous"] == "peer; reviewed"
    assert "from peer; reviewed to primary" in next(r["note"] for r in svc.sources() if r["source_id"] == sid)


def test_what_the_owner_signed_still_holds(svc, client, tmp_path):
    """The authority is not part of any signature, so a correction needs no new one."""
    signed, view, corpus = svc.safeguards_status(), svc.group_view("terms/core"), svc.corpus_digest()
    states = svc.proposal_states()
    assert signed["ok"] and signed["event"]
    assert _correct(client, "SRC-002", "primary").json()["status"] == "corrected"
    now = svc.safeguards_status()
    assert now["ok"] and now["event"] == signed["event"] and now["digest"] == signed["digest"]
    assert svc.group_view("terms/core") == view and svc.corpus_digest() == corpus and svc.proposal_states() == states
    svc.build()
    assert svc.check()["ok"]
    f = tmp_path / "new.md"  # control: a new source does need a new signature
    f.write_text("Some text.\n")
    svc.register_source(str(f), title="New", rights="reusable", confidential=False, authority="primary", request_id="new")
    assert not svc.safeguards_status()["ok"]


def test_the_terminal_corrects_it_only_with_an_explicit_value(svc, capsys):
    before = _state(svc)
    for args in (["authority", "SRC-002"], ["authority", "--authority", "primary"], ["authority"]):
        code, out = _cli(svc, capsys, *args)
        assert code == 2 and "obai source authority SRC-001 --authority primary" in out.err and _state(svc) == before
    code, out = _cli(svc, capsys, "authority", "SRC-002", "--authority", "peer")
    assert code == 2 and "schema_validation" in out.err and _state(svc) == before
    code, out = _cli(svc, capsys, "authority", "SRC-002", "--authority", "secondary")
    assert code == 0 and json.loads(out.out)["previous"] == "internal"
    assert {r["source_id"]: r["authority"] for r in svc.sources()} == {"SRC-001": "primary", "SRC-002": "secondary"}


@pytest.mark.parametrize("given,recorded", [([], "primary"), (["--authority", "tertiary"], "tertiary")])
@pytest.mark.parametrize("kind", ["add", "root", "url"])
def test_the_terminal_still_adds_sources_as_primary_by_default(svc, capsys, tmp_path, kind, given, recorded):
    folder = tmp_path / "new"
    folder.mkdir()
    (folder / "mine.md").write_text("Some text.\n")
    target = {"add": [str(folder / "mine.md")], "root": [str(folder)], "url": ["https://example.invalid/x", "--lead"]}[kind]
    code, out = _cli(svc, capsys, kind, *target, *given)
    assert code == 0, out.err
    assert next(r["authority"] for r in svc.sources() if r["source_id"] == "SRC-003") == recorded


def test_agents_can_see_it_but_have_no_tool_to_change_it(svc):
    from obai import mcp_server
    names = set(mcp_server._tools(svc))
    assert "list_sources" in names and not [n for n in names if "authority" in n]
    assert "set_source_authority" not in Path(mcp_server.__file__).read_text(encoding="utf-8")


def test_the_method_refuses_without_the_route_too(svc):
    with pytest.raises(ObaiError) as e:
        svc.set_source_authority("SRC-001", "peer", request_id="x")
    assert e.value.code == "schema_validation"
