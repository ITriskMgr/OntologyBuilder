"""Editing API: drafts over HTTP, design fork/diff, trace matrix, releases list (real tests)."""
from fastapi.testclient import TestClient

from obai.api import EngineState, create_app

TOKEN = "e" * 48


def client(tmp_path):
    c = TestClient(create_app(EngineState(tmp_path, None, TOKEN)))
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    c.post("/api/example/open")
    return c


def test_orsd_and_cq_drafts_over_http(tmp_path):
    c = client(tmp_path)
    o = c.get("/api/orsd").json()
    draft = {**o["latest"], "excluded_questions": [{"en": "Runtime telemetry.", "fr": "Télémétrie d'exécution."}]}
    r = c.post("/api/orsd", json={"orsd": draft, "request_id": "o2"}).json()
    assert r["status"] == "draft" and r["orsd_revision"] == 2
    assert c.post("/api/orsd", json={"orsd": draft, "request_id": "o3"}).json()["status"] == "unchanged"
    assert [x["status"] for x in c.get("/api/orsd").json()["revisions"]] == ["draft", "draft"]
    assert c.get("/api/orsd/2").json()["orsd"]["excluded_questions"][0]["fr"] == "Télémétrie d'exécution."
    cq = c.get("/api/cqs/CQ-001/1").json()
    body = {"cq": {**cq["cq"], "owner": "editor"}, "query": cq["query"], "fixtures": cq["fixtures"], "request_id": "c2"}
    assert c.post("/api/cqs", json=body).json()["revision"] == 2
    assert c.get("/api/cqs").json()[0]["latest_revision"] == 2


def test_design_fork_and_diff(tmp_path):
    c = client(tmp_path)
    patch = {"decisions": [{"id": "DEC-001", "text": {"en": "changed", "fr": "modifié"}},
                           {"id": "DEC-002", "text": {"en": "new", "fr": "nouveau"}}],
             "sections": {"reuse_and_alignment": None}}
    r = c.post("/api/design/fork", json={"design": "ODS-001", "from_revision": 1, "patch": patch,
                                         "request_id": "f1"}).json()
    assert r["revision"] == 2
    rev2 = c.get("/api/design/ODS-001/2").json()
    assert rev2["design"]["parent"] == "ODS-001@1" and rev2["status"] == "in_review"
    d = c.get("/api/design/ODS-001/diff", params={"a": 1, "b": 2}).json()
    assert d["decisions"] == {"added": ["DEC-002"], "removed": [], "changed": ["DEC-001"]}
    assert d["sections"]["removed"] == ["reuse_and_alignment"] and d["identical"] is False


def test_trace_matrix_reports_missing_links_and_status(tmp_path):
    c = client(tmp_path)
    t = c.get("/api/trace").json()
    row = t["rows"][0]
    assert row["requirement"] == "R-001" and row["use_cases"] == ["UC-001"] and row["decisions"] == ["DEC-001"]
    assert row["tests"] == {"CQ-001": "not run"} and row["accepted"] == {"CQ-001": False}
    assert any(f["item"] == "R-001 → CQ-001" and f["action"] == "run obai check" for f in t["findings"])
