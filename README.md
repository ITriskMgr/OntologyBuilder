# OntologyBuilder AI

Local macOS tool that turns registered sources into an owner-approved OWL ontology, with competency questions executed as exact-answer SPARQL tests and a release bundle a consumer can verify. Electron shell + Python engine; the engine is also usable headless (`obai`).

**Status: increment F (0.1.x): benchmark harness with a frozen CRGO 0.11.2 benchmark (two runs done), performance measurements, security review, axe-core accessibility pass (0 violations); not yet ready for a public release (see docs/handoff/increment-F-checkpoint.md). Increment E: releases with licence metadata, RDF/XML, JSON-LD and N-Triples, offline EN/FR documentation (WIDOCO), clean reproducible publication repositories, owner-signed publication to local destinations with receipts, consumer verification and persistent-identifier rules; GitHub, Zenodo and w3id prepared only. On top of D: review workflow (named reviewer notes, signed reject/deprecate, split/merge, XLSX review workbooks with per-row outcomes, keyboard review, graph/tree/diffs), conflict recovery and backup, and a signed macOS app (Apple silicon, macOS 26+) with bundled Java, ROBOT and MiniLM, tested on a fresh VM; on top of C: mixed-format corpus with OCR, rights at dispatch, six selectable model providers (Claude, OpenAI, Gemini, oMLX, Ollama, LM Studio), budgeted resumable runs with signed authorization for paid runs, lexical + semantic review hints; on top of B (owner-signed decisions, quality gate, releases, extension mode).** Two live benchmark runs on CRGO are done: Claude Haiku 5.5 (2026-11-27) and a local model on oMLX (Qwen3.6 35B, finished 2026-11-29). Their results are not published yet. Pre-release: 0.1.94, notarized by Apple, can be downloaded as a GitHub pre-release ([v0.1.94](https://github.com/ITriskMgr/OntologyBuilder/releases/tag/v0.1.94), a disk image or a zip, for a Mac with Apple silicon and macOS 26 or later), for pilot use. Licence: Apache-2.0 (see `LICENSE` and `NOTICE`).

## Quick start (macOS, Python 3.12, Node)
```bash
scripts/setup.sh                 # venv + pinned deps; npm ci for the shell (network needed once)
scripts/demo.sh                  # part 7 dependency demo, offline, scripted fixture owner
scripts/demo.sh --interactive    # same, but you decide: typed digest, then Touch ID or your password
scripts/demo-releases.sh         # second and third releases with compatibility reports
scripts/demo-extension.sh        # an additive module beside an unchanged, pinned baseline
scripts/check.sh                 # all checks: tests, sandboxed offline demo, verify, Electron smoke
cd app && npm start              # desktop shell: open the example, create/enrol your owner key, approve, build/check/release
.venv/bin/obai owner self-test   # one Touch ID/password prompt: checks real Secure Enclave signing on this Mac
```

Owner decisions (design and term approvals) are signatures by your Secure Enclave owner key; each one asks for Touch ID or your password. Agents can use the MCP server (`obai --project DIR mcp`) to read, propose, validate and preview, never to approve.

The demo data is **synthetic** (original EN/FR text in `examples/dependency-demo/`) and extraction uses a **recorded provider** (hand-authored responses, not a language model). Both are labelled in every project, run record and release manifest.

## Documents
- `docs/user-guide.md` — how to use the desktop app (0.1.94; it says where older versions differ): create and update an ontology, release it, publish it locally, and solve problems.
- `AGENTS.md` — rules for anyone (human or agent) changing the code.
- `docs/spec/` — product specification (rev 0.2) with the owner's 0.1 baseline.
- `docs/handoff/increment-A.md`, `increment-B-checkpoint-1.md`, `increment-B-checkpoint-2.md`, `increment-C-checkpoint.md`, `increment-D-checkpoint.md`, `increment-E-checkpoint.md`, `increment-F-checkpoint.md` (release readiness), `docs/security/` — what each round delivered, evidence (real, simulated, pending), limits and the next round.
- `CHANGELOG.md`, `BACKLOG.md`.
