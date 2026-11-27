"""HTTP API for the increment D review workflow, with a stand-in key (same protocol as the Secure Enclave)."""
from softkey import SoftKey
from test_api import accept_requirements, client, decide, design_params, enroll


def _ready(tmp_path):
    c = client(tmp_path)
    c.post("/api/example/open")
    key = SoftKey()
    enroll(c, key)
    accept_requirements(c, key)
    assert decide(c, key, "design", "d1", **design_params(c)).status_code == 200
    return c, key


def test_inbox_notes_reject_and_deprecate_over_http(tmp_path):
    c, key = _ready(tmp_path)
    page = c.get("/api/inbox", params={"status": "proposed", "limit": 2}).json()
    assert page["total"] >= 2 and len(page["items"]) == 2
    pid = page["items"][0]["id"]
    d = c.get(f"/api/proposals/{pid}").json()
    assert d["id"] == pid and d["revisions"][-1]["evidence"] is not None and d["state"]["status"] == "proposed"
    assert c.get("/api/proposals/..%2Fx").status_code in (400, 403, 404)
    r = c.post(f"/api/proposals/{pid}/notes", json={"type": "comment", "text": "why?", "reviewer": "Rev",
                                                    "request_id": "n1"})
    assert r.status_code == 200 and c.get(f"/api/proposals/{pid}/notes").json()["notes"][0]["text"] == "why?"
    states = {s["proposal"]: s for s in c.get("/api/proposals").json()}
    member = {"proposal": pid, "revision": states[pid]["latest_revision"], "hash": states[pid]["latest_hash"]}
    # no signature: refused
    assert decide(c, None, "reject", "r0", members=[member], reason="no").status_code in (400, 403)
    assert decide(c, key, "reject", "r1", members=[member], reason="out of scope").status_code == 200
    assert {s["proposal"]: s for s in c.get("/api/proposals").json()}[pid]["status"] == "rejected"
    g = c.get("/api/graph", params={"scope": "preview"}).json()
    assert pid not in {n["id"] for n in g["nodes"]}
    assert c.get("/api/tree").status_code == 200 and c.get("/api/diff/pending").status_code == 200
    assert c.get("/api/reconcile").json()["external_changes"] == []


def test_workbook_export_import_apply_over_http(tmp_path):
    import openpyxl
    c, key = _ready(tmp_path)
    out = tmp_path / "out" / "r.xlsx"
    ex = c.post("/api/workbooks/export", json={"path": str(out), "request_id": "e1"}).json()
    assert ex["rows"] >= 1
    book = openpyxl.load_workbook(out)
    ws = book["Review"]
    h = [x.value for x in ws[1]]
    ws.cell(2, h.index("action") + 1).value = "comment"
    ws.cell(2, h.index("comment") + 1).value = "looks right"
    ws.cell(2, h.index("reviewer") + 1).value = "Outside reviewer"
    book.save(out)
    imp = c.post("/api/workbooks/import", json={"path": str(out), "request_id": "i1"}).json()
    assert imp["summary"]["valid"] == 1
    assert c.get("/api/workbooks/imports").json()["imports"][0]["id"] == imp["import"]
    r = decide(c, key, "apply", "a1", **{"import": imp["import"]})
    assert r.status_code == 200 and r.json()["notes"] == 1
    assert c.get(f"/api/workbooks/imports/{imp['import']}").json()["applied_by"]
