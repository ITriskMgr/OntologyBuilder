"""Increment D read views: inbox paging and filters, graph, tree, diffs."""
from conftest import build_demo
from obai.testing import fixture_owner


def _svc(tmp_path):
    svc = build_demo(tmp_path / "p")
    for i in range(12):
        svc.propose_term({"kind": "class", "name": f"Extra{i:02d}", "labels": {"en": f"extra {i}", "fr": f"extra fr {i}"},
                          "definitions": {"en": "x", "fr": "x"}}, request_id=f"x{i}")
    return svc


def test_inbox_pages_filters_and_follows_writes(tmp_path):
    svc = _svc(tmp_path)
    page = svc.inbox(status="proposed", limit=5)
    assert page["total"] == 12 and len(page["items"]) == 5 and page["items"][0]["name"] == "Extra00"
    assert svc.inbox(status="proposed", offset=10, limit=5)["items"][-1]["name"] == "Extra11"
    assert svc.inbox(q="extra fr 7")["total"] == 1
    assert svc.inbox(status="approved")["total"] == page["counts"]["approved"]
    pid = page["items"][0]["id"]
    svc.add_note(pid, "request_changes", reviewer="Rev", text="rename", request_id="n")
    hit = svc.inbox(changes_requested=True)
    assert hit["total"] == 1 and hit["items"][0]["id"] == pid  # index followed the write
    svc.store.path(".obai/index.sqlite").unlink()
    assert svc.inbox(changes_requested=True)["total"] == 1  # rebuilt from files


def test_graph_tree_and_diffs(tmp_path):
    svc = _svc(tmp_path)
    g = svc.graph(scope="approved")
    assert g["nodes"] and all(n["status"] in ("approved", "imported") for n in g["nodes"])
    assert any(e["type"] in ("domain", "range", "subClassOf") for e in g["edges"])
    pv = svc.graph(scope="preview")
    assert len(pv["nodes"]) > len(g["nodes"])
    t = svc.tree()
    assert t["classes"] and t["properties"]
    approved = next(s["proposal"] for s in svc.proposal_states() if s["status"] == "approved"
                    and s["kind"] == "class")
    svc.revise_proposal(approved, {"labels": {"fr": "nouvelle étiquette"}}, request_id="rv")
    d = svc.revision_diff(approved)
    assert d["from"] == 1 and d["to"] == 2 and d["changes"][0]["field"] == "labels.fr"
    pend = svc.pending_diff()["pending"]
    assert {p["change"] for p in pend} == {"new", "changed"}


def test_release_diff_after_a_deprecation(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.prepare_release()
    ids = [r["id"] for r in svc.ids()]
    svc.deprecate_term(ids[0], "Replaced.", ids[1], fixture_owner(svc), request_id="d")
    svc.build()
    rep = svc.release_diff()
    assert rep["release"] == "0.1.0"
    assert any(c["change"] == "modified" and c["class"] == "editorial" for c in rep["changes"])


def test_index_updates_rows_in_place_after_notes_and_edits(tmp_path, monkeypatch):
    from obai import index
    svc = _svc(tmp_path)
    svc.inbox()
    calls = []
    real = index.rebuild
    monkeypatch.setattr(index, "rebuild", lambda *a, **k: calls.append(1) or real(*a, **k))
    pid = svc.inbox(status="proposed", limit=1)["items"][0]["id"]
    svc.add_note(pid, "request_changes", reviewer="Rev", text="x", request_id="n1")
    svc.revise_proposal(pid, {"labels": {"en": "renamed extra"}}, request_id="e1")
    page = svc.inbox(q="renamed extra")
    assert page["total"] == 1 and not calls  # no full rebuild for an edit and a note
    from obai.testing import fixture_owner
    st = svc._state_of(pid)
    svc.reject_proposals([{"proposal": pid, "revision": st["latest_revision"], "hash": st["latest_hash"]}], "no",
                         fixture_owner(svc), request_id="r")
    assert svc.inbox(status="rejected")["total"] == 1 and calls  # an owner decision rebuilds
