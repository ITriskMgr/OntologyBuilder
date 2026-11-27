"""Mixed-format corpus (SRC-01/02): anchors in every format, OCR, duplicates, moves, revisions,
URL leads and snapshots, retention rules (real tests; URLs served by a local test server)."""
import http.server
import shutil
import threading
from pathlib import Path

import openpyxl
import pytest
import yaml
from conftest import REPO

from obai.service import ApplicationService
from obai.util import ObaiError

CORPUS = REPO / "examples" / "corpus-demo"


def project(tmp_path, **cfg):
    ApplicationService.init_project(tmp_path / "p", "Corpus test", "https://example.org/ct/", fixture=True)
    if cfg:
        p = tmp_path / "p" / "project.yaml"
        d = yaml.safe_load(p.read_text())
        d.update(cfg)
        p.write_text(yaml.safe_dump(d))
    return ApplicationService(tmp_path / "p")


@pytest.fixture
def corpus(tmp_path):
    dst = tmp_path / "corpus"
    shutil.copytree(CORPUS, dst)
    return dst


def test_root_registration_reports_every_outcome_and_anchors_verify(tmp_path, corpus):
    before = {p.name: p.read_bytes() for p in CORPUS.iterdir()}
    svc = project(tmp_path)
    res = svc.register_root(str(corpus), rights="reusable", confidential=False, authority="primary", request_id="root")
    by = {f["file"]: f for f in res["files"]}
    assert by["11-diagram.svg"]["status"] == "unsupported"
    assert by["10-broken.pdf"]["normalization"] == "unreadable"
    assert by["09-copy-of-overview.md"]["status"] == "duplicate" and by["09-copy-of-overview.md"]["duplicate_of"]
    assert by["02-scanned-note.pdf"]["normalization"] == "ocr" and by["02-scanned-note.pdf"]["ocr"]["pages"][0][
        "confidence"] > 0.9
    for name in ("01-agent-b-manifest.pdf", "03-skill-catalogue.xlsx", "04-release-notes.docx", "05-integration.html",
                 "06-inventory.csv", "07-readme.txt", "08-overview.md"):
        assert by[name]["status"] == "registered" and by[name]["normalization"] == "ok", name
    # every passage of every registered source verifies against its original
    for r in svc.sources():
        for b in svc._blocks(r["source_id"], int(r["revision"])):
            from obai.sources import anchor_for
            assert svc.verify_anchor(anchor_for(r["source_id"], int(r["revision"]), r["sha256"], b)), (r["title"], b)
    texts = {r["title"]: " ".join(b["text"] for b in svc._blocks(r["source_id"], 1)) for r in svc.sources()}
    assert "compétence T" in texts["02-scanned-note"]                    # OCR, accents preserved
    assert "not content" not in texts["05-integration"]                  # script dropped
    assert "Skill: T; Release: 4" in texts["03-skill-catalogue"]         # sheet rows
    assert {p.name: p.read_bytes() for p in CORPUS.iterdir()} == before  # originals untouched
    rep = svc.source_report()
    assert [d["duplicate_of"] for d in rep["duplicates"]] and rep["needs_attention"][0]["status"] == "unreadable"
    again = svc.register_root(str(corpus), rights="reusable", confidential=False, authority="primary",
                              request_id="root2")
    assert again["summary"] == {"unchanged": 10, "unsupported": 1}  # idempotent re-ingestion


def test_revised_spreadsheet_is_a_new_revision_and_lists_affected_proposals(tmp_path, corpus):
    svc = project(tmp_path)
    x = corpus / "03-skill-catalogue.xlsx"
    r1 = svc.register_source(str(x), title="catalogue", rights="reusable", confidential=False, authority="primary",
                             request_id="x1")
    svc.propose_term({"kind": "class", "name": "SkillRelease", "labels": {"en": "skill release"},
                      "definitions": {"en": "A release."}}, evidence=[{"source": r1["source"], "block": 1}],
                     request_id="p1")
    wb = openpyxl.load_workbook(x)
    wb.active["C2"] = "withdrawn"
    wb.save(x)
    r2 = svc.register_source(str(x), title="catalogue", rights="reusable", confidential=False, authority="primary",
                             request_id="x2")
    assert r2["status"] == "revised" and r2["revision"] == 2 and r2["affected_proposals"] == ["P-0001"]
    assert svc.stale_evidence()[0]["proposal"] == "P-0001"
    assert any(i["source"] == r1["source"] for i in svc.source_report()["revised"])


def test_moved_file_keeps_its_id_only_when_confirmed(tmp_path, corpus):
    svc = project(tmp_path)
    a = svc.register_source(str(corpus / "07-readme.txt"), title="readme", rights="reusable", confidential=False,
                            authority="primary", request_id="a")
    moved = corpus / "renamed-readme.txt"
    (corpus / "07-readme.txt").rename(moved)
    r = svc.register_source(str(moved), title="readme", rights="reusable", confidential=False, authority="primary",
                            request_id="b")
    assert r["status"] == "possible-move" and r["source"] == a["source"]
    assert a["source"] not in svc.available_sources()
    r = svc.register_source(str(moved), title="readme", rights="reusable", confidential=False, authority="primary",
                            confirm_move=a["source"], request_id="c")
    assert r["status"] == "moved" and a["source"] in svc.available_sources()
    assert svc.source_report()["moved"][0]["source"] == a["source"]


def test_not_retained_source_keeps_no_text_but_still_resolves(tmp_path, corpus):
    svc = project(tmp_path)
    r = svc.register_source(str(corpus / "07-readme.txt"), title="readme", rights="unknown", confidential=False,
                            authority="primary", request_id="u")
    stored = yaml.safe_load(svc.store.path(f"private/normalized/{r['source']}@1.json").read_text())
    assert stored["retained"] is False and all("text" not in b for b in stored["blocks"])
    assert svc._blocks(r["source"], 1)[0]["text"].startswith("Synthetic fixture text")  # re-read from the original
    (corpus / "07-readme.txt").unlink()
    with pytest.raises(ObaiError):
        svc._blocks(r["source"], 1)


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {}

    def do_GET(self):
        route = self.routes.get(self.path)
        if route is None:
            self.send_response(404)
            self.end_headers()
            return
        status, headers, body = route
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    _Handler.routes = {
        "/robots.txt": (200, {"Content-Type": "text/plain"}, b"User-agent: *\nDisallow: /private\n"),
        "/page.html": (200, {"Content-Type": "text/html; charset=utf-8"},
                       "<h1>Note</h1><p>Agent D declares skill S release 2.</p><p>L'agent D déclare la compétence."
                       "</p>".encode()),
        "/old": (301, {"Location": "/page.html"}, b""),
        "/private/x.html": (200, {"Content-Type": "text/html"}, b"<p>secret</p>"),
        "/bin": (200, {"Content-Type": "application/octet-stream"}, b"\x00\x01"),
    }
    yield base
    srv.shutdown()


def test_urls_leads_snapshots_robots_and_broken_links(tmp_path, server):
    svc = project(tmp_path, allow_local_urls=True)
    lead = svc.register_url(server + "/page.html", title="lead", rights="reusable", acquire=False,
                            discovered_from="search: agent dependencies", request_id="l")
    assert lead["status"] == "lead" and lead["source"] not in svc.available_sources()
    acq = svc.register_url(server + "/old", title="page", rights="reusable", request_id="a")  # redirect followed
    assert acq["status"] == "acquired" and acq["snapshot"] is True
    assert "Agent D declares" in svc._blocks(acq["source"], 1)[1]["text"]
    assert acq["source"] in svc.available_sources()
    broken = svc.register_url(server + "/missing.html", title="broken", rights="reusable", request_id="b")
    assert broken["status"] == "inaccessible" and "404" in broken["detail"]
    robots = svc.register_url(server + "/private/x.html", title="private", rights="reusable", request_id="r")
    assert robots["status"] == "inaccessible" and "robots" in robots["detail"]
    binary = svc.register_url(server + "/bin", title="bin", rights="reusable", request_id="c")
    assert binary["status"] == "inaccessible" and "content type" in binary["detail"]
    rep = svc.source_report()
    assert len(rep["leads"]) == 1 and len(rep["inaccessible"]) == 3


def test_private_addresses_are_refused_by_default(tmp_path, server):
    svc = project(tmp_path)  # allow_local_urls not set
    r = svc.register_url(server + "/page.html", title="x", rights="reusable", request_id="x")
    assert r["status"] == "inaccessible" and "non-public" in r["detail"]


def test_url_without_retention_keeps_no_snapshot(tmp_path, server):
    svc = project(tmp_path, allow_local_urls=True)
    r = svc.register_url(server + "/page.html", title="x", rights="unknown", request_id="x")
    assert r["snapshot"] is False and not list(svc.store.path("private").rglob("snapshots/*"))
    with pytest.raises(ObaiError):
        svc._blocks(r["source"], 1)  # not retained and not re-fetchable offline


def test_dns_rebinding_is_caught_at_the_connection(tmp_path, server, monkeypatch):
    """The name check passes (as a rebinding DNS answer would), but the connection lands on 127.0.0.1."""
    svc = project(tmp_path)  # allow_local_urls not set
    monkeypatch.setattr(type(svc), "_check_host", lambda self, url: None)
    r = svc.register_url(server + "/page.html", title="x", rights="reusable", request_id="x")
    assert r["status"] == "inaccessible" and "non-public address (127.0.0.1)" in r["detail"]
