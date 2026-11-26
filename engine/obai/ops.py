"""Operations (OPS-01, conflict recovery): reconcile external edits, backup and restore.

External edits: the store remembers the hash of every authoritative file it writes. A file added, removed or
changed by anything else (an editor, git, a second program) stops the next write with a conflict listing the
files. `reconcile_preview` validates them (YAML parses, event chain, proposal shape); `reconcile` accepts them
as a new project revision (recorded with the file list) — it never makes an invalid signed event valid.
To discard instead, restore the files (for example with git) and the conflict clears by itself.

Backup: a zip of the project with a manifest of SHA-256 hashes; private evidence only on request and only
for sources whose rights allow retention. Restore verifies every hash, refuses unsafe paths and oversized
archives, and writes into an empty folder.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from . import __version__
from .util import ObaiError, load_yaml, sha256_bytes

SKIP_TOP = {".obai", "release-staging"}
SKIP_PREFIX = ("meta/txn/",)
MAX_FILES = 200_000
MAX_BYTES = 4 * 1024 ** 3


class OpsMixin:
    # ------------------------------------------------------------------ external edits
    def reconcile_preview(self) -> dict:
        changes = self.store.external_changes()
        out = []
        for c in changes:
            item = dict(c)
            if c["change"] != "removed" and c["file"].endswith((".yaml", ".json")):
                try:
                    load_yaml(self.store.root / c["file"])
                    item["parses"] = True
                except Exception as e:  # noqa: BLE001
                    item["parses"] = False
                    item["error"] = type(e).__name__
            if c["file"].startswith("src/proposals/") and c["change"] != "removed" and item.get("parses", True):
                p = load_yaml(self.store.root / c["file"]) or {}
                ok = isinstance(p.get("revisions"), list) and p.get("revisions") and all(
                    self._rev_hash(r["payload"], r["evidence"]) == r["hash"] for r in p["revisions"])
                item["proposal_hashes_ok"] = bool(ok)
            out.append(item)
        problems = self.event_problems() if changes else []
        return {"external_changes": out, "event_problems": problems,
                "can_accept": all(i.get("parses", True) and i.get("proposal_hashes_ok", True) for i in out),
                "note": "accepting records these files as a new revision; signed events that no longer verify "
                        "stay invalid (see event_problems)"}

    def reconcile(self, *, request_id: str, expected_revision: int | None = None) -> dict:
        prev = self.reconcile_preview()
        if not prev["external_changes"]:
            return {"reconciled": 0, "note": "no external changes"}
        if not prev["can_accept"]:
            raise ObaiError("schema_validation", "some changed files are unreadable or have broken revision hashes; "
                                                 "fix or restore them first", prev)

        def fn(tx):
            return {"reconciled": len(prev["external_changes"]), "files": prev["external_changes"],
                    "event_problems": prev["event_problems"]}
        res = self.mutate("store.reconcile", request_id, expected_revision, fn)
        self.store.baseline()
        from .index import rebuild
        rebuild(self)
        return res

    # ------------------------------------------------------------------ backup / restore
    def _retained_sources(self) -> set[str]:
        return {r["source_id"] for r in self.sources() if r.get("perm_retain") == "yes"}

    def backup(self, out_path: str, *, include_private: bool = False) -> dict:
        out = Path(out_path).expanduser().resolve()
        if out.suffix.lower() != ".zip":
            raise ObaiError("schema_validation", "the backup file must end in .zip")
        root = self.store.root
        if root == out or root in out.parents:
            raise ObaiError("policy_denied", "write the backup outside the project folder")
        if self.store.external_changes():
            raise ObaiError("conflict", "files changed outside OntologyBuilder; reconcile before backing up")
        keep = self._retained_sources()
        files, skipped = [], []
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if rel.split("/")[0] in SKIP_TOP or rel.startswith(SKIP_PREFIX):
                continue
            if rel.startswith("private/"):
                sid = rel.split("/")[-1].split("@")[0]
                allowed = include_private and (not rel.startswith("private/normalized/") or sid in keep)
                if not allowed:
                    skipped.append(rel)
                    continue
            files.append(rel)
        manifest = {"format": "obai-backup@1", "app_version": __version__, "project_id": self.config()["project_id"],
                    "project_revision": self.store.revision(), "time": self.clock.now(),
                    "include_private": include_private, "files": {}}
        bio = io.BytesIO()
        with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in files:
                data = (root / rel).read_bytes()
                manifest["files"][rel] = sha256_bytes(data)
                info = zipfile.ZipInfo("project/" + rel, date_time=(2000, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, data)
            z.writestr(zipfile.ZipInfo("manifest.json", date_time=(2000, 1, 1, 0, 0, 0)),
                       json.dumps(manifest, indent=2, sort_keys=True))
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_bytes(bio.getvalue())
        tmp.replace(out)
        return {"backup": str(out), "files": len(files), "private_skipped": len(skipped),
                "sha256": sha256_bytes(out.read_bytes()), "project_revision": manifest["project_revision"]}

    @staticmethod
    def restore(zip_path: str, dest: str) -> dict:
        src = Path(zip_path).expanduser()
        target = Path(dest).expanduser().resolve()
        if target.exists() and any(target.iterdir()):
            raise ObaiError("conflict", f"{target} is not empty; restore into a new folder")
        with zipfile.ZipFile(src) as z:
            infos = z.infolist()
            if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
                raise ObaiError("policy_denied", "backup archive is too large to restore safely")
            try:
                manifest = json.loads(z.read("manifest.json"))
            except KeyError:
                raise ObaiError("schema_validation", "not an OntologyBuilder backup (no manifest)") from None
            if manifest.get("format") != "obai-backup@1":
                raise ObaiError("schema_validation", "unknown backup format")
            names = {i.filename for i in infos if not i.is_dir()} - {"manifest.json"}
            want = {"project/" + r for r in manifest["files"]}
            if names != want:
                raise ObaiError("schema_validation", "archive contents do not match its manifest",
                                {"extra": sorted(names - want)[:20], "missing": sorted(want - names)[:20]})
            staged = {}
            for rel, h in manifest["files"].items():
                parts = Path(rel).parts
                if Path(rel).is_absolute() or ".." in parts or not parts or "\x00" in rel:
                    raise ObaiError("policy_denied", f"unsafe path in backup: {rel!r}")
                data = z.read("project/" + rel)
                if sha256_bytes(data) != h:
                    raise ObaiError("schema_validation", f"{rel} does not match its recorded hash")
                staged[rel] = data
        target.mkdir(parents=True, exist_ok=True)
        for rel, data in staged.items():
            p = (target / rel).resolve()
            if target not in p.parents:
                raise ObaiError("policy_denied", f"unsafe path in backup: {rel!r}")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        from .service import ApplicationService
        svc = ApplicationService(target)
        svc.store.baseline()
        return {"restored": str(target), "files": len(staged), "project_revision": svc.store.revision(),
                "event_problems": svc.event_problems()}
