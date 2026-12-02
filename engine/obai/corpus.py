"""Corpus registration (mixed into ApplicationService): files, folder roots, URL leads and snapshots.

Outcomes are reported separately (SRC-01): registered, unchanged, revised, duplicate, possible-move,
moved (owner-confirmed), lead, inaccessible, and normalization states needs-ocr, ocr, encrypted,
unreadable, too-large, unsupported. Originals are never modified. Passage text is kept in private
storage only when the source's rights allow retention; otherwise only hashes and locators are
kept and the text is re-read from the registered original when needed.
"""
from __future__ import annotations

import hashlib
import ipaddress
import socket
import urllib.parse
import urllib.robotparser
from pathlib import Path

from . import normalize as N
from . import sources as S
from .util import ObaiError, pretty_json, scan_text, sha256_bytes, sha256_file, utf8, warning

USER_AGENT = "OntologyBuilderAI/0.1 (+local research tool)"
URL_MAX_BYTES = 20 * 1024 * 1024
CONTENT_TYPES = {"text/html": "html", "application/xhtml+xml": "html", "text/plain": "txt", "text/markdown": "md",
                 "text/csv": "csv", "application/pdf": "pdf",
                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}
EXT = {"html": ".html", "txt": ".txt", "md": ".md", "csv": ".csv", "pdf": ".pdf", "docx": ".docx", "xlsx": ".xlsx"}


def _public_ip(addr: str) -> bool:
    """A public internet address. An IPv4 address written as IPv6 (::ffff:127.0.0.1) is judged as IPv4."""
    ip = ipaddress.ip_address(addr.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _resolve_public(host: str, port: int) -> list[str]:
    """Every address the name resolves to; refused unless all of them are public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise ObaiError("unavailable_provider", f"cannot resolve {host}: {e}") from None
    addrs = list(dict.fromkeys(i[4][0] for i in infos))
    if not addrs or not all(_public_ip(a) for a in addrs):
        raise ObaiError("policy_denied", f"{host} resolves to a non-public address; refused")
    return addrs


def _url_client():
    """An HTTP client that connects only to the addresses it has just checked: each connection resolves the name
    once, refuses a non-public answer and connects to that address itself, so a second DNS answer is never used
    (BACKLOG 50). TLS still checks the certificate against the host name. Environment proxies are not used: a
    proxy would resolve the name again, out of reach of this check."""
    import httpcore
    import httpx

    class CheckedBackend(httpcore.SyncBackend):
        def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
            last = None
            for addr in _resolve_public(host, port):
                try:
                    return super().connect_tcp(addr, port, timeout, local_address, socket_options)
                except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                    last = e
            raise last

        def connect_unix_socket(self, *args, **kwargs):
            raise ObaiError("policy_denied", "URL sources are fetched over TCP only")

    class CheckedTransport(httpx.HTTPTransport):
        def __init__(self):
            super().__init__()
            self._pool = httpcore.ConnectionPool(ssl_context=httpx.create_ssl_context(),
                                                 network_backend=CheckedBackend())
    return httpx.Client(transport=CheckedTransport(), trust_env=False)


def _next_sid(rows: list[dict]) -> str:
    nums = [int(r["source_id"].split("-")[1]) for r in rows if r["source_id"].startswith("SRC-")]
    return f"SRC-{(max(nums) + 1 if nums else 1):03d}"


class CorpusMixin:
    # ------------------------------------------------------------------ files
    def _warn_about_notes(self, origins: list[str]) -> None:
        """BACKLOG 106: every release refuses the address of every registered source, and a signed deprecation note
        never changes. A new source with an address that such a note contains would block every later release."""
        known = {r["origin"] for r in S.read_registry(self.store)}
        new = [o for o in origins if o and o not in known]
        notes = [e for e in self._deprecations().values() if any(o in scan_text(utf8(e["note"])) for o in new)]
        if notes:
            found = [o for o in new if any(o in scan_text(utf8(e["note"])) for e in notes)]
            raise warning("deprecation_note", f"the signed deprecation note of {', '.join(sorted(e['term']['id'] for e in notes))} "
                                              f"contains {found[0]}. Every release refuses the address of a registered "
                                              "source, and that note can never be changed, so every later release would "
                                              "be refused. Register it only if you will not release this ontology again",
                          events=sorted(e["id"] for e in notes), origins=found)

    def register_source(self, path: str, *, title: str, rights: str, confidential: bool, authority: str,
                        permissions: dict | None = None, confirm_move: str | None = None, anyway: bool = False,
                        request_id: str, expected_revision: int | None = None) -> dict:
        perms = S.permissions(rights, confidential, permissions)
        p = Path(path).resolve()
        if not p.is_file():
            raise ObaiError("not_found", f"source file not found: {path}")
        if not anyway and not confirm_move:
            self._warn_about_notes([str(p)])
        fmt = N.detect_format(p.name)
        if fmt is None:
            return {"source": None, "status": "unsupported", "path": p.name,
                    "detail": f"no normalizer for {p.suffix or 'this file type'}"}
        data = p.read_bytes()  # read-only; registered in place and never modified
        sha = sha256_bytes(data)

        def fn(tx):
            rows = S.read_registry(self.store)
            latest = {}
            for r in rows:
                latest[r["source_id"]] = r
            same_path = [r for r in latest.values() if r["origin"] == str(p)]
            if same_path and same_path[0]["sha256"] == sha:
                r = same_path[0]
                return {"source": r["source_id"], "revision": int(r["revision"]), "status": "unchanged"}
            same_sha = [r for r in latest.values() if r["sha256"] == sha and r["type"] == "file"]
            if confirm_move:
                cur = latest.get(confirm_move)
                if cur is None or cur["sha256"] != sha:
                    raise ObaiError("conflict", f"{confirm_move} does not hold these bytes; not a move")
                for r in rows:
                    if r["source_id"] == confirm_move and r["revision"] == cur["revision"]:
                        r["note"] = f"moved (owner-confirmed) from {Path(r['origin']).name}"
                        r["origin"] = str(p)
                tx.write(S.REGISTRY, S.registry_bytes(rows))
                return {"source": confirm_move, "revision": int(cur["revision"]), "status": "moved"}
            if not same_path:
                missing = [r for r in same_sha if not Path(r["origin"]).exists()]
                if missing:
                    return {"source": missing[0]["source_id"], "status": "possible-move",
                            "detail": "the same bytes were registered at a path that no longer exists; "
                                      "confirm the move to keep the source ID",
                            "previous_name": Path(missing[0]["origin"]).name}
            if same_path:
                sid, rev = same_path[0]["source_id"], int(same_path[0]["revision"]) + 1
            else:
                sid, rev = _next_sid(rows), 1
            norm = N.normalize(data, fmt, ocr=True)
            blocks = norm["blocks"]
            langs = {b["language"] for b in blocks if b["kind"] != "heading" and b.get("language")}
            row = {"source_id": sid, "revision": rev, "title": title, "type": "file", "format": fmt,
                   "origin": str(p), "sha256": sha, "language": "+".join(sorted(langs)) or "und", "rights": rights,
                   "confidential": "yes" if confidential else "no", "authority": authority,
                   "normalizer": N.VERSION, "status": norm["status"],
                   "duplicate_of": same_sha[0]["source_id"] if same_sha and not same_path else "", **perms}
            rows.append(row)
            tx.write(S.REGISTRY, S.registry_bytes(rows))
            self._store_blocks(tx, sid, rev, sha, norm, perms)
            out = {"source": sid, "revision": rev, "format": fmt, "blocks": len(blocks),
                   "status": "duplicate" if row["duplicate_of"] else ("revised" if rev > 1 else "registered"),
                   "normalization": norm["status"]}
            if row["duplicate_of"]:
                out["duplicate_of"] = row["duplicate_of"]
            if norm.get("detail"):
                out["detail"] = norm["detail"]
            if norm.get("ocr"):
                out["ocr"] = norm["ocr"]
            if rev > 1:
                out["affected_proposals"] = self.proposals_citing(sid, before_revision=rev)
            return out
        return self.mutate("source.register", request_id, expected_revision, fn)

    def _store_blocks(self, tx, sid: str, rev: int, sha: str, norm: dict, perms: dict) -> None:
        blocks = norm["blocks"]
        if perms["perm_retain"] != "yes":  # keep hashes and locators only
            blocks = [{k: v for k, v in b.items() if k != "text"} for b in blocks]
        tx.write(f"private/normalized/{sid}@{rev}.json",
                 pretty_json({"source": sid, "revision": rev, "sha256": sha, "normalizer": N.VERSION,
                              "status": norm["status"], "retained": perms["perm_retain"] == "yes",
                              "ocr": norm.get("ocr"), "blocks": blocks}))

    def register_root(self, folder: str, *, rights: str, confidential: bool, authority: str,
                      recursive: bool = True, anyway: bool = False, request_id: str) -> dict:
        """Register every supported file under a folder, in place; report every outcome."""
        root = Path(folder).resolve()
        if not root.is_dir():
            raise ObaiError("not_found", f"no folder {folder}")
        files = sorted(p for p in (root.rglob("*") if recursive else root.iterdir())
                       if p.is_file() and not p.name.startswith("."))
        if not anyway:  # before the first file, so that nothing is registered
            self._warn_about_notes([str(p) for p in files])
        out = []
        for p in files:
            rel = str(p.relative_to(root))
            rid = f"{request_id}.{hashlib.sha256(rel.encode()).hexdigest()[:12]}"
            res = self.register_source(str(p), title=p.stem, rights=rights, confidential=confidential,
                                       authority=authority, anyway=True, request_id=rid)
            out.append({"file": rel, **res})
        summary: dict = {}
        for o in out:
            key = o.get("normalization") if o["status"] in ("registered", "revised") and o.get("normalization") != "ok" \
                else o["status"]
            summary[key] = summary.get(key, 0) + 1
        return {"root": root.name, "files": out, "summary": summary}

    def proposals_citing(self, sid: str, before_revision: int) -> list[str]:
        out = []
        for p in self._load_proposals():
            for ev in p["revisions"][-1]["evidence"]:
                if ev["anchor"]["source"] == sid and ev["anchor"]["revision"] < before_revision:
                    out.append(p["id"])
                    break
        return sorted(out)

    def stale_evidence(self) -> list[dict]:
        """Proposals whose evidence cites a superseded source revision (queued for reassessment)."""
        latest = {r["source_id"]: int(r["revision"]) for r in self.sources()}
        out = []
        for p in self._load_proposals():
            for ev in p["revisions"][-1]["evidence"]:
                a = ev["anchor"]
                if a["source"] in latest and a["revision"] < latest[a["source"]]:
                    out.append({"proposal": p["id"], "source": a["source"], "cited_revision": a["revision"],
                                "latest_revision": latest[a["source"]]})
        return out

    # ------------------------------------------------------------------ URLs
    def _check_host(self, url: str) -> None:
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ObaiError("policy_denied", f"only http(s) URLs may be fetched: {url}")
        if self.config().get("allow_local_urls"):
            return
        _resolve_public(u.hostname, u.port or (443 if u.scheme == "https" else 80))

    def _check_peer(self, resp) -> None:
        """Second line of defence: the address actually connected to (the client already connects to checked ones)."""
        if self.config().get("allow_local_urls"):
            return
        stream = resp.extensions.get("network_stream")
        addr = stream.get_extra_info("server_addr") if stream is not None else None
        if not addr:
            raise ObaiError("policy_denied", "could not confirm the address connected to; refused")
        if not _public_ip(addr[0]):
            raise ObaiError("policy_denied", f"connected to a non-public address ({addr[0]}); refused")

    def _fetch(self, url: str) -> tuple[bytes, str, str]:
        """GET with redirect revalidation, robots.txt, size cap and content-type allowlist."""
        import httpx
        # allow_local_urls (tests and local servers) skips the address checks
        with httpx.Client(trust_env=False) if self.config().get("allow_local_urls") else _url_client() as client:
            try:
                return self._fetch_with(client, url)
            except httpx.HTTPError as e:  # refused, timed out, bad certificate: the source is inaccessible
                raise ObaiError("unavailable_provider", f"cannot fetch {url}: {type(e).__name__}: "
                                                        f"{str(e)[:200]}") from None

    def _fetch_with(self, client, url: str) -> tuple[bytes, str, str]:
        import httpx
        current = url
        for _hop in range(6):
            self._check_host(current)
            u = urllib.parse.urlsplit(current)
            robots = urllib.robotparser.RobotFileParser()
            try:
                with client.stream("GET", f"{u.scheme}://{u.netloc}/robots.txt", headers={"User-Agent": USER_AGENT},
                                   timeout=10, follow_redirects=False) as r:
                    self._check_peer(r)
                    body = r.read()[:512 * 1024].decode("utf-8", "replace") if r.status_code == 200 else ""
                robots.parse(body.splitlines())
            except httpx.HTTPError:
                robots.parse([])
            if not robots.can_fetch(USER_AGENT, current):
                raise ObaiError("policy_denied", f"robots.txt disallows {current}")
            with client.stream("GET", current, headers={"User-Agent": USER_AGENT}, timeout=20,
                               follow_redirects=False) as resp:
                self._check_peer(resp)
                if resp.status_code in (301, 302, 303, 307, 308):
                    current = urllib.parse.urljoin(current, resp.headers.get("location", ""))
                    continue
                if resp.status_code != 200:
                    raise ObaiError("not_found", f"HTTP {resp.status_code} for {current}")
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                fmt = CONTENT_TYPES.get(ctype)
                if fmt is None:
                    raise ObaiError("unsupported_construct", f"content type {ctype or 'missing'} is not accepted")
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf += chunk
                    if len(buf) > URL_MAX_BYTES:
                        raise ObaiError("unsupported_construct", "the response exceeds the size cap")
                return bytes(buf), fmt, current
        raise ObaiError("conflict", "too many redirects")

    def register_url(self, url: str, *, title: str, rights: str, confidential: bool = False,
                     authority: str = "secondary", acquire: bool = True, discovered_from: str = "",
                     anyway: bool = False, request_id: str, expected_revision: int | None = None) -> dict:
        """A lead has no evidential status until it is acquired (fetched, hashed and normalized)."""
        perms = S.permissions(rights, confidential)
        if not anyway:  # before anything is fetched
            self._warn_about_notes([url])
        fetched, err = None, None
        if acquire:
            try:
                fetched = self._fetch(url)
            except ObaiError as e:
                err = e

        def fn(tx):
            rows = S.read_registry(self.store)
            latest = {}
            for r in rows:
                latest[r["source_id"]] = r
            prev = next((r for r in latest.values() if r["origin"] == url), None)
            base = {"title": title, "type": "url", "origin": url, "rights": rights,
                    "confidential": "yes" if confidential else "no", "authority": authority, "normalizer": N.VERSION,
                    "note": f"discovered from {discovered_from}" if discovered_from else "", **perms}
            if fetched is None:
                status = "inaccessible" if err else "lead"
                if prev is not None:
                    return {"source": prev["source_id"], "status": status, "detail": str(err) if err else "",
                            "kept": f"revision {prev['revision']} ({prev['status']}) is unchanged"}
                sid = _next_sid(rows)
                rows.append({**base, "source_id": sid, "revision": 1, "format": "", "sha256": "", "language": "",
                             "status": status, "retrieved": ""})
                tx.write(S.REGISTRY, S.registry_bytes(rows))
                return {"source": sid, "status": status, "detail": err.message if err else "not acquired yet"}
            data, fmt, final = fetched
            sha = sha256_bytes(data)
            if prev is not None and prev["sha256"] == sha:
                return {"source": prev["source_id"], "revision": int(prev["revision"]), "status": "unchanged"}
            sid = prev["source_id"] if prev else _next_sid(rows)
            rev = int(prev["revision"]) + 1 if prev and prev["sha256"] else (int(prev["revision"]) if prev else 1)
            if prev and not prev["sha256"]:
                rows = [r for r in rows if not (r["source_id"] == sid and not r["sha256"])]  # lead → acquired
            norm = N.normalize(data, fmt, ocr=True)
            langs = {b["language"] for b in norm["blocks"] if b["kind"] != "heading" and b.get("language")}
            rows.append({**base, "source_id": sid, "revision": rev, "format": fmt, "sha256": sha,
                         "language": "+".join(sorted(langs)) or "und", "status": norm["status"],
                         "retrieved": self.clock.now(),
                         "note": (base["note"] + "; " if base["note"] else "") + (f"final URL {final}" if final != url
                                                                                 else "")})
            tx.write(S.REGISTRY, S.registry_bytes(rows))
            if perms["perm_retain"] == "yes":
                tx.write(f"private/snapshots/{sid}@{rev}{EXT[fmt]}", data)
            self._store_blocks(tx, sid, rev, sha, norm, perms)
            return {"source": sid, "revision": rev, "status": "acquired" if rev == 1 else "revised", "format": fmt,
                    "blocks": len(norm["blocks"]), "snapshot": perms["perm_retain"] == "yes"}
        return self.mutate("source.url", request_id, expected_revision, fn)

    def set_source_authority(self, sid: str, authority: str, *, request_id: str,
                             expected_revision: int | None = None) -> dict:
        """Correct the authority recorded for a source's current revision (BACKLOG 92). The source's note keeps the
        old value. Its content, its rights and what the owner signed do not change."""
        if not isinstance(authority, str) or authority not in S.AUTHORITIES:
            raise ObaiError("schema_validation", f"the authority must be one of: {', '.join(S.AUTHORITIES)}")

        def fn(tx):
            rows = S.read_registry(self.store)
            row = next((r for r in reversed(rows) if r["source_id"] == sid), None)  # the current one, as in sources()
            if row is None:
                raise ObaiError("not_found", f"no source {sid}")
            old = row.get("authority") or ""
            out = {"source": sid, "revision": int(row["revision"]), "authority": authority}
            if old == authority:
                return {**out, "status": "unchanged"}
            change = f"authority corrected from {old or 'none'} to {authority}"
            row["authority"] = authority
            row["note"] = f"{row['note']}; {change}" if row.get("note") else change  # a "moved" note must stay first
            tx.write(S.REGISTRY, S.registry_bytes(rows))
            return {**out, "status": "corrected", "previous": old}
        return self.mutate("source.authority", request_id, expected_revision, fn)

    # ------------------------------------------------------------------ passages and availability
    def _origin_bytes(self, row: dict) -> bytes | None:
        if row["type"] == "url":
            snap = self.store.path(f"private/snapshots/{row['source_id']}@{row['revision']}{EXT.get(row['format'], '')}")
            return snap.read_bytes() if row["format"] and snap.exists() else None
        p = Path(row["origin"])
        return p.read_bytes() if p.is_file() else None

    def _blocks(self, sid: str, rev: int) -> list[dict]:
        data = self.store.read_yaml(f"private/normalized/{sid}@{rev}.json")
        if data is None:
            raise ObaiError("missing_dependency", f"normalized passages for {sid}@{rev} are missing")
        if data.get("retained", True):
            return data["blocks"]
        row = next((r for r in S.read_registry(self.store) if r["source_id"] == sid and int(r["revision"]) == rev), None)
        raw = self._origin_bytes(row) if row else None
        if raw is None or sha256_bytes(raw) != data["sha256"]:
            raise ObaiError("missing_dependency", f"{sid}@{rev} is not retained and its original is unavailable")
        return N.normalize(raw, row["format"] or "md", ocr=True)["blocks"]

    def available_sources(self) -> set[str]:
        """Sources whose content is present and unchanged (coverage is unknown otherwise)."""
        ok = set()
        for r in self.sources():
            if not r["sha256"]:
                continue
            raw = self._origin_bytes(r)
            if raw is not None and sha256_bytes(raw) == r["sha256"]:
                ok.add(r["source_id"])
        return ok

    def verify_anchor(self, anchor: dict) -> bool:
        row = next((r for r in S.read_registry(self.store)
                    if r["source_id"] == anchor["source"] and int(r["revision"]) == anchor["revision"]), None)
        if not row:
            return False
        if row["type"] == "file":
            return Path(row["origin"]).exists() and S.verify_anchor(Path(row["origin"]), anchor, row["format"] or "md")
        raw = self._origin_bytes(row)
        if raw is None:
            return False
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=EXT.get(row["format"], "")) as f:
            f.write(raw)
            f.flush()
            return S.verify_anchor(Path(f.name), anchor, row["format"])

    def source_report(self) -> dict:
        """SRC-01: matched, ambiguous, inaccessible, revised and non-normalizable items, separately."""
        rows = S.read_registry(self.store)
        latest = {r["source_id"]: r for r in rows}
        avail = self.available_sources()
        groups: dict[str, list] = {"available": [], "changed_or_missing": [], "leads": [], "inaccessible": [],
                                   "revised": [], "duplicates": [], "moved": [], "needs_attention": []}
        for sid, r in sorted(latest.items()):
            item = {"source": sid, "revision": int(r["revision"]), "title": r["title"], "format": r["format"],
                    "type": r["type"], "status": r["status"], "rights": r["rights"], "confidential": r["confidential"]}
            if r["status"] == "lead":
                groups["leads"].append(item)
            elif r["status"] == "inaccessible":
                groups["inaccessible"].append(item)
            elif sid in avail:
                groups["available"].append(item)
            else:
                groups["changed_or_missing"].append(item)
            if int(r["revision"]) > 1:
                groups["revised"].append(item)
            if r.get("duplicate_of"):
                groups["duplicates"].append({**item, "duplicate_of": r["duplicate_of"]})
            if (r.get("note") or "").startswith("moved"):
                groups["moved"].append({**item, "note": r["note"]})
            if r["status"] in ("needs-ocr", "encrypted", "unreadable", "too-large"):
                groups["needs_attention"].append(item)
        return {**groups, "stale_evidence": self.stale_evidence()}
