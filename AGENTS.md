# AGENTS.md — working rules for OntologyBuilder AI

Read this before changing anything. `CLAUDE.md` points here.

## What this is
OntologyBuilder AI: a local macOS app (Electron shell + Python engine) that turns registered sources into an owner-approved OWL ontology with executable competency questions and a verifiable release bundle. The specification is `docs/spec/OntologyBuilder_AI_Claude_Code_Specification.md` (rev 0.2; D1–D14 baseline). Increment A (offline walking skeleton) is built; see `docs/handoff/increment-A.md`.

## Layout
- `engine/obai/` — all business rules. `service.py` (ApplicationService) is the single entry point used by `cli.py` (`obai`), `api.py` (local HTTP for the shell) and the tests.
- `app/` — Electron + plain TypeScript shell. No business rules here; it calls the engine API.
- `examples/dependency-demo/` — synthetic EN/FR fixture, recorded provider, CQ-001 fixtures. Never put real project material (CRGO, FCGO, CAO, AAO, Obsidian, AgentFlow+) in fixtures.
- `scripts/` — `setup.sh`, `demo.sh`, `check.sh`, `make_recording.py`.
- `workspace/` — generated demo/check projects (git-ignored).

## Rules
1. **Approvals are the owner's.** Owner decisions are accepted only as signatures by the project's enrolled owner key (Secure Enclave, Touch ID or password per signature; `tools/owner-key`, `engine/obai/ownerkey.py`). The engine verifies every signature itself and build re-verifies all events. Never add a flag, environment variable, header, name check, start-up option or API route that accepts an owner decision without a valid signature. `obai.testing` (scripted fixture owner) works only on `fixture: true` projects and is test-fixture behavior.
2. **Deterministic build.** `obai build` never calls a model, fetches a dependency or allocates IDs. Same inputs → byte-identical `ontology/core.ttl` and release bundle.
3. **Every write** goes through `ProjectStore.mutate` with a request ID and expected revision. Nothing authoritative lives in `.obai/` (index and lock only).
4. **Sources are registered in place and never modified.** Restricted sources (identifiers-only, private, confidential) never reach a public projection; the release leak scan must stay.
5. **No remote actions** (push, tag, publish, paid model runs) without the owner's explicit decision each time. The GitHub repo is public and the tool licence is not chosen yet.
6. **Versioning**: `VERSION` is the single source. Bump the last digit on every change; the middle digit only with the owner's OK. Record each change in `CHANGELOG.md`. File findings in `BACKLOG.md`.
7. **Commits**: local, unsigned (`git -c commit.gpgsign=false commit`), one per logical step, with `git -C <repo>` and absolute paths.
8. Python 3.12 venv at `.venv` (`scripts/setup.sh`); pinned deps in `engine/requirements.lock`; npm deps pinned in `app/package-lock.json`.

## Commands
```bash
.venv/bin/obai --project DIR mcp   # MCP server for agents (read, propose, validate, preview)
scripts/setup.sh                 # once, from a clean checkout (network for pip/npm)
scripts/demo.sh                  # offline demo, scripted fixture owner
scripts/demo.sh --interactive    # you approve in the terminal
scripts/check.sh                 # all checks (tests, sandboxed offline demo, verify, smoke)
scripts/package-spike.sh         # unsigned .app with the frozen engine + packaged smoke (spike, not a release)
```
