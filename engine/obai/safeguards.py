"""Safeguards the owner signs: source rights, hand-written quality rules and migration notes (mixed into
ApplicationService; BACKLOG 18, 19, 31).

These are plain project files, so any process of the same user can edit them, and can accept its own edit. They
decide what may leave the Mac and what may be released. One owner signature (`safeguards.accept`) covers the
current state of all three:

    rights  for every acquired source revision: SHA-256 of its content, title, rights, confidential flag and
            permissions. New content, or a new source, never inherits rights that were signed for something else.
    shapes  shapes/*.ttl, by SHA-256
    notes   docs/migrations/*.md, by SHA-256

Required, and refused otherwise with the command to run:
    a cloud run            rights as signed (checked before the owner is asked to authorize the run, and again
                           before anything is sent)
    a release              all three as signed, after the migration-note check, so one signature at the end is enough
    preparing a publication  rights as signed

Nothing is trusted without a signature: a project that has never signed must sign once. A part that is empty and
was never signed needs none. Local runs are not affected. Whether a signature is needed never changes what a plan
contains. The signed state is kept in the event, so later changes can be listed; it never goes into a release.
"""
from __future__ import annotations

from . import sources as S
from .util import ObaiError, digest, sha256_bytes

PARTS = ("rights", "shapes", "notes")
NAMES = {"rights": "source rights", "shapes": "quality rules (shapes/)", "notes": "migration notes"}
RIGHT_FIELDS = ("title", "sha256", "rights", "confidential", "perm_retain", "perm_quote", "perm_transmit",
                "perm_redistribute")
HOW = "sign them once: `obai safeguards sign`, or Quality → Safeguards in the app"


class SafeguardsMixin:
    def safeguards_state(self) -> dict:
        rights = {f"{r['source_id']}@{r['revision']}": {k: r.get(k) or "" for k in RIGHT_FIELDS}
                  for r in S.read_registry(self.store) if r.get("sha256")}  # a lead has no content yet
        return {"rights": rights,
                "shapes": {p: sha256_bytes(self.store.read_bytes(p)) for p in self.store.list("shapes", ".ttl")},
                "notes": {p: sha256_bytes(self.store.read_bytes(p))
                          for p in self.store.list("docs/migrations", ".md")}}

    @staticmethod
    def _safeguards_digests(state: dict) -> dict:
        return {p: digest(state[p]) for p in PARTS}

    def signed_safeguards(self) -> dict | None:
        """The latest valid signature's event."""
        return next((e for e in reversed(self.valid_events()) if e["type"] == "safeguards.accept"), None)

    def safeguards_status(self) -> dict:
        """Current state, and what differs from the latest signature (None when never signed)."""
        state = self.safeguards_state()
        event = self.signed_safeguards()
        parts = {}
        for p in PARTS:
            signed = event["content"][p] if event else {}
            now = state[p]
            changes = [{"item": k, "change": "added" if k not in signed else "removed" if k not in now else "changed",
                        "fields": sorted(f for f in now[k] if now[k][f] != signed[k].get(f))
                        if p == "rights" and k in now and k in signed else []}
                       for k in sorted(set(signed) | set(now)) if signed.get(k) != now.get(k)]
            parts[p] = {"ok": not changes, "changes": changes, "items": len(now)}
        return {"digest": digest(self._safeguards_digests(state)), "event": event["id"] if event else None,
                "ok": all(v["ok"] for v in parts.values()), "parts": parts, "state": state}

    def require_safeguards(self, parts: tuple[str, ...], what: str) -> dict:
        """Refuse unless these parts are exactly as signed; returns the state that was checked."""
        st = self.safeguards_status()
        bad = [p for p in parts if not st["parts"][p]["ok"]]
        if bad:
            names = " and ".join(NAMES[p] for p in bad)
            why = f"have changed since your signature in {st['event']}" if st["event"] else "have never been signed"
            raise ObaiError("policy_denied", f"{what} needs your signature first: {names} {why}; {HOW}",
                            {"safeguards": {p: st["parts"][p]["changes"][:50] for p in bad}})
        return st["state"]

    def safeguards_body(self, shown: str) -> dict:
        """The event body for exactly the state that was shown (its digest)."""
        state = self.safeguards_state()
        digests = self._safeguards_digests(state)
        if digest(digests) != shown:
            raise ObaiError("conflict", "the source rights, quality rules or migration notes changed since they were "
                                        "shown; review them again")
        return {"safeguards": digests, "content": state}

    def accept_safeguards(self, shown: str, authority=None, *, signature: str | None = None, prev: str | None = None,
                          rationale: str = "", request_id: str, expected_revision: int | None = None) -> dict:
        """Owner decision: the rights, quality rules and migration notes are right as they are now."""
        self._guard(authority, signature)
        return self._record("safeguards.accept", self.safeguards_body(shown), authority=authority, signature=signature,
                            prev=prev, rationale=rationale or "Source rights, quality rules and migration notes accepted",
                            request_id=request_id, expected_revision=expected_revision)
