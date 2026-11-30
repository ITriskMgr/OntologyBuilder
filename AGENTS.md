# AGENTS.md — working rules for OntologyBuilder AI

Read this before changing anything. `CLAUDE.md` points here.

## What this is
OntologyBuilder AI: a local macOS app (Electron shell + Python engine) that turns registered sources into an owner-approved OWL ontology with executable competency questions and a verifiable release bundle. The specification is `docs/spec/OntologyBuilder_AI_Claude_Code_Specification.md` (rev 0.2; D1–D14 baseline). Increments A (offline walking skeleton), B (signed decisions, quality gate, releases), C (corpus formats, OCR, rights at dispatch, six model providers, runs, matching) D (review workflow, workbooks, conflict recovery, backup, signed app with bundled runtime) E (publication metadata, formats, WIDOCO docs, clean publication repositories, local destinations) and F (benchmark harness, accessibility, security review) are built; see `docs/handoff/`.

## Layout
- `engine/obai/` — all business rules. `service.py` (ApplicationService) is the single entry point used by `cli.py` (`obai`), `api.py` (local HTTP for the shell), `mcp_server.py` (agents) and the tests. It mixes in `governance.py` (event hash chain, signed decisions, ORSD/CQ revisions), `imports.py` (import lock, baselines), `editing.py` (design fork/diff, trace matrix); `quality.py` is the gate (ROBOT, pyshacl, offline pitfall scan); `compat.py` the compatibility report (asserted and, for releases, inferred changes). `ontology/tables/*.tsv` is build output and is never read back. Corpus and AI: `normalize.py` (format normalizers, OCR), `sources.py` (rights permissions, anchors), `corpus.py` (registration, URLs), `providers.py` (adapters, settings, Keychain secrets), `runs.py` / `runs_merge.py` (plan, dispatch, cache, merge), `matching.py` (lexical + MiniLM review hints). Review: `review.py` (notes, split/merge, signed reject/deprecate, approvals.tsv), `workbooks.py` (XLSX export/import/apply), `ops.py` (reconcile, backup/restore), `views.py` (inbox, graph, tree, diffs), `runtime.py` (bundled Java/ROBOT/MiniLM, `obai doctor`), `javarun.py` (the only way to run Java tools: network denied or not run, deserialization refused, fixed environment). Publication: `docs.py` (metadata, deterministic formats, WIDOCO), `publish.py` (public tree, exposure scan, `publication.authorize`, destinations, consumer verify), `gitlite.py` (Git objects without a git executable), `redirects.py` (.htaccess harness). Benchmark: `benchmark.py` (reference extraction, frozen manifest, alignment, report). Benchmark workspaces and real project material (CRGO, FCGO, the owner's book) stay outside this repository; agents never start benchmark runs or change a frozen benchmark without recording a tuning note. The owner decided on 2026-11-29 to change nothing in what runs send: prompts, schema, retry text, the two attempts and the 4,096-token limit stay as they are (BACKLOG 57).
- `tools/owner-key/` — Secure Enclave owner-key helper (Swift); `tools/java.lock`, `tools/robot.lock`, `tools/models.lock` — pinned JDK, ROBOT and MiniLM with SHA-256 (downloads live in git-ignored `.tools/`); `tools/prices.yaml` — model prices used for budget reservation.
- `examples/corpus-demo/` — generated mixed-format synthetic corpus (`scripts/make_corpus.py`), including a scanned French PDF.
- `app/` — Electron + plain TypeScript shell. No business rules here; it calls the engine API.
- `examples/dependency-demo/` — synthetic EN/FR fixture, recorded provider, CQ-001 fixtures, original upper vocabulary (`imports/`). `examples/extension-demo/` — synthetic baseline ontology with its own query, for extension mode. Never put real project material (CRGO, FCGO, CAO, AAO, Obsidian, AgentFlow+) in fixtures.
- `scripts/` — `setup.sh`, `demo.sh`, `check.sh`, `make_recording.py`, `scan_jars.py` (Java libraries in the pinned jars; `--osv` uses the network).
- `workspace/` — generated demo/check projects (git-ignored).

## Rules
1. **Approvals are the owner's.** Owner decisions are accepted only as signatures by the project's enrolled owner key (Secure Enclave, Touch ID or password per signature; `tools/owner-key`, `engine/obai/ownerkey.py`). The engine verifies every signature itself and build re-verifies all events. Never add a flag, environment variable, header, name check, start-up option or API route that accepts an owner decision without a valid signature. `obai.testing` (scripted fixture owner) works only on `fixture: true` projects and is test-fixture behavior.
1b. **Requirements are owner decisions too.** ORSD and CQ revisions are drafts until the owner accepts them with a signature; checks and releases use accepted revisions only. Never let a draft (or an agent's edit) change a test oracle that a release relies on.
1a. **The owner key changes only by handover:** the key in force and the new key sign the same statement (`owner.handover`). Never add recovery for a lost key or any other way to change the key. Every signature is checked against the key in force at its event.
1c. **Rights, quality rules and migration notes are owner decisions too** (`safeguards.py`). One `safeguards.accept` signature covers all three as they are. Cloud runs, releases and preparing a publication refuse until they match. Never add an unsigned baseline, an exemption (fixture projects included) or a way around it. A new event type goes in `governance.EVENT_SCHEMA` with a new schema number, and existing statements must stay byte-identical.
2. **Deterministic build.** `obai build` never calls a model, fetches a dependency or allocates IDs. Same inputs → byte-identical `ontology/core.ttl` and release bundle.
3. **Every write** goes through `ProjectStore.mutate` with a request ID and expected revision. Nothing authoritative lives in `.obai/` (index and lock only).
4. **Sources are registered in place and never modified.** Restricted sources (identifiers-only, private, confidential) never reach a public projection; the release leak scan must stay.
5. **No remote actions** (push, tag, publish, paid model runs) without the owner's explicit decision each time. A paid cloud run needs a signed `run.authorize` event bound to the plan digest, provider, model and cap, and each authorization covers one run; never add a path around it. Live model runs (local or cloud) are started by the owner, not by agents; automated tests use stub servers.
5d. **Publication is an owner decision per destination.** Never add a remote destination (GitHub, Zenodo, w3id or any network target) that submits without a valid `publication.authorize` event and the owner's separate decision to enable it.
5c. **Edits outside OntologyBuilder are detected.** The store hashes every authoritative file it writes; tests or tools that edit project files directly must call `svc.reconcile(...)` (or `store.baseline()` in fixtures) before the next write. Each request record also holds the hashes of the files it wrote or accepted, so edits are detected even if `.obai/` is deleted; always write authoritative files through a transaction. `.obai/last.sqlite` only serves the display of differences. Reviewer actions are named and unsigned; never let them approve, reject, deprecate or apply.
5e. **The open project changes only through `EngineState.switch` and main's `switchProject`.** Paths come from native dialogs or main's own recent list, never from the renderer. The new project must open correctly first, a working job blocks the change, and main reloads the page, so no draft or cached state reaches another project. A project made in the app is never a fixture. `ProjectStore._check_layout` must stay ahead of every recovery and write: a project can come from someone else.
5f. **Links in a project are never followed.** Read a project folder only with `ProjectStore.files`, `list` or `folder`, and a file only through `ProjectStore.path`, `read_bytes` or `read_yaml`, never with a bare `glob`, `rglob`, `iterdir` or `os.walk`. Links are refused, not skipped, wherever they lead (`tests/test_links.py`).
5b. **Rights follow derived content.** Text from sources that may not be transmitted never leaves for that provider; model free text from non-quotable sources stays under `private/`; tracked files get withheld markers. Text still marked `[withheld: …]` cannot be approved. Both leak scans must refuse when a restricted source cannot be read. The GitHub repo is public, under Apache-2.0.
6. **Versioning**: `VERSION` is the single source. Bump the last digit on every change; the middle digit only with the owner's OK. Record each change in `CHANGELOG.md`. File findings in `BACKLOG.md`.
7. **Commits**: local, unsigned (`git -c commit.gpgsign=false commit`), one per logical step, with `git -C <repo>` and absolute paths.
8. Python 3.12 venv at `.venv` (`scripts/setup.sh`); pinned deps in `engine/requirements.lock`; npm deps pinned in `app/package-lock.json`.

## Commands
```bash
.venv/bin/obai --project DIR mcp   # MCP server for agents (read, propose, validate, preview)
scripts/setup.sh                 # once, from a clean checkout (network for pip/npm)
scripts/demo.sh                  # offline demo, scripted fixture owner
scripts/demo.sh --interactive    # you decide in the terminal (typed digest, then Touch ID or password)
scripts/demo-releases.sh         # part 7 releases 0.2.0 (editorial) and 0.3.0 (breaking, needs a migration note)
scripts/demo-extension.sh        # extension mode beside a pinned synthetic baseline
.venv/bin/obai --project DIR owner handover-request|handover-approve FILE   # planned move to a new Mac
.venv/bin/obai --project DIR safeguards show|sign         # the owner's one signature: rights, shapes/, migration notes
.venv/bin/obai --project DIR reasoner-timeout set 180   # large ontologies; default 120 s
scripts/jdk.sh jre .tools/jre    # Java runtime from the pinned JDK (about 192 MB once); the engine prefers it
scripts/check.sh                 # all checks (tests, sandboxed offline demo, verify, smoke)
scripts/package-spike.sh         # unsigned .app with the frozen engine + packaged smoke (spike, not a release)
scripts/package-app.sh           # signed release build (Developer ID, bundled Java/ROBOT/MiniLM), zip + dmg
scripts/notarize.sh --check      # checks before notarization; sends nothing (agents may run this)
scripts/notarize.sh PROFILE      # owner only: uploads to Apple and staples
scripts/vm-install-test.sh       # fresh macOS 26 VM (tart) install + journey test; add --gatekeeper for a notarized build (opens the VM in a window; the owner sets Gatekeeper there)
```
