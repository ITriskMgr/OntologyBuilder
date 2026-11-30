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
from fastapi.testclient import TestClient

from obai import sources as S
from obai.api import EngineState, create_app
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
    hits: list = []

    def do_GET(self):
        _Handler.hits.append(self.path)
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


def _add(tmp_path, svc, route, body):
    """Registers a source as the app does; returns the answer and each recorded source's authority."""
    c = TestClient(create_app(EngineState(tmp_path / "ws", svc.store.root, "t")), headers={"Authorization": "Bearer t"})
    r = c.post(f"/api/sources/{route}", json={"rights": "reusable", "confidential": False, **body})
    assert r.status_code == 200, r.text
    return r.json(), [row["authority"] for row in S.read_registry(svc.store)]


@pytest.mark.parametrize("authority", ["primary", "secondary", "tertiary"])
@pytest.mark.parametrize("kind", ["lead", "page", "file", "root"])
def test_the_chosen_authority_is_recorded(tmp_path, corpus, server, kind, authority):
    """BACKLOG 71: the URL route always recorded "secondary"."""
    svc = project(tmp_path, allow_local_urls=True)
    route, body = {"lead": ("url", {"url": server + "/page.html", "lead": True}),
                   "page": ("url", {"url": server + "/page.html", "lead": False}),
                   "file": ("file", {"path": str(sorted(corpus.rglob("*.md"))[0])}),
                   "root": ("root", {"path": str(corpus)})}[kind]
    r, recorded = _add(tmp_path, svc, route, {**body, "authority": authority, "request_id": "a"})
    assert kind == "root" or r["status"] == {"lead": "lead", "page": "acquired", "file": "registered"}[kind]
    assert recorded and set(recorded) == {authority}


def test_without_a_choice_a_url_is_still_secondary(tmp_path, server):
    svc = project(tmp_path, allow_local_urls=True)
    assert _add(tmp_path, svc, "url", {"url": server + "/page.html", "lead": True, "request_id": "a"})[1] == ["secondary"]


def test_a_lead_takes_the_authority_chosen_when_it_is_fetched(tmp_path, server):
    svc = project(tmp_path, allow_local_urls=True)
    url = {"url": server + "/page.html"}
    assert _add(tmp_path, svc, "url", {**url, "lead": True, "authority": "tertiary", "request_id": "a"})[1] == ["tertiary"]
    r, recorded = _add(tmp_path, svc, "url", {**url, "authority": "primary", "request_id": "b"})
    assert r["status"] == "acquired" and recorded == ["primary"]


@pytest.mark.parametrize("lead,status", [(True, "lead"), (False, "unchanged")])
def test_adding_a_url_again_does_not_change_a_recorded_authority(tmp_path, server, lead, status):
    """So this does not correct a source recorded before 0.1.77: that is `set_source_authority` (BACKLOG 92)."""
    svc = project(tmp_path, allow_local_urls=True)
    body = {"url": server + "/page.html", "lead": lead}
    _add(tmp_path, svc, "url", {**body, "authority": "secondary", "request_id": "a"})
    r, recorded = _add(tmp_path, svc, "url", {**body, "authority": "primary", "request_id": "b"})
    assert r["status"] == status and recorded == ["secondary"]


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


def _dns(monkeypatch, *answers):
    """Replace DNS for test names only: one list of addresses per lookup, the last one repeating."""
    import socket
    real, left = socket.getaddrinfo, [list(a) for a in answers]

    def fake(host, port, *args, **kw):
        if not str(host).endswith(".example"):
            return real(host, port, *args, **kw)
        addrs = left.pop(0) if len(left) > 1 else left[0]
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addrs]
    monkeypatch.setattr(socket, "getaddrinfo", fake)


def test_a_rebinding_name_never_sends_a_request_to_a_private_address(tmp_path, server, monkeypatch):
    """BACKLOG 50: the name check sees a public address, then the name answers 127.0.0.1 (the test server)."""
    svc = project(tmp_path)  # allow_local_urls not set
    _Handler.hits.clear()
    _dns(monkeypatch, ["93.184.215.14"], ["127.0.0.1"])
    r = svc.register_url(f"http://rebind.example:{server.rsplit(':', 1)[1]}/page.html", title="x", rights="reusable",
                         request_id="x")
    assert r["status"] == "inaccessible" and "non-public" in r["detail"]
    assert _Handler.hits == []


def test_the_connection_uses_the_checked_address_and_tries_the_next_one(monkeypatch):
    import httpcore

    from obai import corpus
    dialled = []

    def connect(self, host, port, *args, **kw):
        dialled.append((host, port))
        raise httpcore.ConnectError("refused")
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect)
    _dns(monkeypatch, ["93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"])
    import httpx
    with corpus._url_client() as client, pytest.raises(httpx.ConnectError):
        client.get("https://pinned.example/page")
    assert dialled == [("93.184.215.14", 443), ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", 443)]  # never the name


def test_environment_proxies_are_not_used(monkeypatch):
    import httpcore

    from obai import corpus
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    dialled = []

    def connect(self, host, port, *args, **kw):
        dialled.append(host)
        raise httpcore.ConnectError("refused")
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect)
    _dns(monkeypatch, ["93.184.215.14"])
    import httpx
    with corpus._url_client() as client, pytest.raises(httpx.ConnectError):
        client.get("http://pinned.example/page")
    assert dialled == ["93.184.215.14"]


@pytest.mark.parametrize("addrs", [["127.0.0.1"], ["10.1.2.3"], ["169.254.169.254"], ["100.64.0.1"], ["224.0.0.1"],
                                   ["::1"], ["fe80::1%en0"], ["::ffff:127.0.0.1"], ["0.0.0.0"],
                                   ["93.184.215.14", "127.0.0.1"]])
def test_non_public_or_mixed_answers_are_refused(monkeypatch, addrs):
    from obai import corpus
    _dns(monkeypatch, addrs)
    with pytest.raises(ObaiError) as e:
        corpus._resolve_public("name.example", 443)
    assert e.value.code == "policy_denied"


def test_the_connected_address_is_checked_too(tmp_path):
    """Second line of defence, kept from the 2026-11-27 review."""
    class Stream:
        def get_extra_info(self, _name):
            return ("127.0.0.1", 80)

    class Resp:
        extensions = {"network_stream": Stream()}
    svc = project(tmp_path)
    with pytest.raises(ObaiError) as e:
        svc._check_peer(Resp())
    assert "non-public address (127.0.0.1)" in e.value.message


def test_an_unreachable_url_is_recorded_as_inaccessible(tmp_path):
    import socket
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    svc = project(tmp_path, allow_local_urls=True)
    r = svc.register_url(f"http://127.0.0.1:{port}/x.html", title="x", rights="reusable", request_id="x")
    assert r["status"] == "inaccessible" and "ConnectError" in r["detail"]


def _locked_pdf(password: str) -> bytes:
    """A one-page PDF that needs `password` to open (PDF 1.4 standard security handler, 40-bit RC4, revision 2)."""
    import hashlib
    pad = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")

    def rc4(key: bytes, data: bytes) -> bytes:
        s, j, out = list(range(256)), 0, bytearray()
        for i in range(256):
            j = (j + s[i] + key[i % len(key)]) % 256
            s[i], s[j] = s[j], s[i]
        i = j = 0
        for byte in data:
            i = (i + 1) % 256
            j = (j + s[i]) % 256
            s[i], s[j] = s[j], s[i]
            out.append(byte ^ s[(s[i] + s[j]) % 256])
        return bytes(out)
    pw, perms, doc_id = (password.encode() + pad)[:32], -4, bytes(range(16))
    o = rc4(hashlib.md5(pw).digest()[:5], pw)
    key = hashlib.md5(pw + o + perms.to_bytes(4, "little", signed=True) + doc_id).digest()[:5]
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
            b"<< /Filter /Standard /V 1 /R 2 /O <%s> /U <%s> /P %d >>" % (
                o.hex().encode(), rc4(key, pad).hex().encode(), perms)]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % off for off in offsets)
    ident = doc_id.hex().encode()
    return bytes(out + b"trailer\n<< /Size 5 /Root 1 0 R /Encrypt 4 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
                 % (ident, ident, xref))


def test_a_password_protected_pdf_is_reported_as_encrypted(tmp_path):
    """BACKLOG 28."""
    import pypdfium2 as pdfium
    data = _locked_pdf("secret")
    assert len(pdfium.PdfDocument(data, password="secret")) == 1  # a valid PDF: the password opens it
    f = tmp_path / "locked.pdf"
    f.write_bytes(data)
    svc = project(tmp_path)
    r = svc.register_source(str(f), title="Locked", rights="reusable", confidential=False, authority="primary",
                            request_id="x")
    assert r["normalization"] == "encrypted" and r["blocks"] == 0 and "password" in r["detail"].lower()
    assert svc._blocks(r["source"], 1) == []
    assert [s["status"] for s in svc.source_report()["needs_attention"]] == ["encrypted"]
    assert f.read_bytes() == data
