# Backlog

Findings and deferred work. Numbered; never renumber.

| # | Item | Source | Status |
|---|---|---|---|
| 1 | Packaging spike: unsigned .app bundling the Python engine. Done in 0.1.5 (`scripts/package-spike.sh`); signing, notarisation, Gatekeeper on a downloaded copy, a bundled JRE and a clean-Mac install stay in increment D. | Grilling Q6 | spike done; rest in D |
| 2 | MCP server with read/propose/validate/preview only, on the same ApplicationService. | Grilling Q5 | done in 0.1.4 (`obai mcp`) |
| 3 | Same-user processes could fake a terminal or start their own engine to approve. Since 0.1.3 neither grants anything: approvals need an owner-key signature (Touch ID or password). Remaining same-user risks: trust-on-first-use enrollment (11) and direct file edits, which build detects by re-verifying signatures. | Increment A | mitigated in 0.1.3; see 11 |
| 4 | Term tables (`classes.tsv`, `labels.tsv`) from D5 are not generated yet; proposals + approval events are canonical and the build reads them. Decide in B whether the TSV tables become an authored source or a projection. | Increment A | open |
| 5 | Only Markdown sources are normalized; SRC-01 formats (PDF, DOCX, HTML, CSV/XLSX, URLs) arrive in C. | Increment A | open |
| 6 | Reasoner, SHACL, profile checks and the OOPS-style pitfall scan are not run; increment A's quality gate is the CQ oracle plus governance/leak checks. | Increment A | open (B) |
| 7 | The CLI request ID defaults to a random value, so `meta/requests/` differs between runs (content and bundles do not). | Increment A | open |
| 8 | The tool licence must be chosen before anything is pushed to the public GitHub repo. `docs/spec/` (committed) names the owner and private projects: decide whether it is published. | Spec §9 | owner decision |
| 9 | **Fixed in 0.1.3** (owner-key signatures). Was: `obai serve --session-from-stdin` let whoever started the engine choose the owner secret, so a same-user agent can approve through its own engine (recorded as `desktop-shell-session-touchid-unverified`). First decision of increment B: e.g. a Keychain item with user-presence access control that only the signed shell can use, or approvals signed by a Secure Enclave key after Touch ID. | Increment A review | open — first in B |
| 10 | `OBAI_READY` was printed before uvicorn listened (fixed in 0.1.2); the shell smoke test did not catch it. | Increment A review | fixed |
| 11 | Owner-key enrollment is trust-on-first-use: the engine cannot prove an enrolled public key is a Secure Enclave key with a presence requirement, so a same-user agent could enrol its own key on a project that has none yet. The fingerprint is shown in status, the app and every release; `obai owner show` compares it with this Mac's key. | Increment B | open |
| 12 | Owner-key rotation and recovery (new Mac, lost key) are not supported; a second enrollment is refused. | Increment B | open |
| 13 | Real Secure Enclave signing: verified by the owner with `obai owner self-test` on 2026-11-26 (`ok: true`). Still owner-only checks: enrolment and approvals with the real key in the app and in `demo.sh --interactive` (automated tests use the software stand-in through the same helper protocol). | Increment B | partly verified |
| 14 | A shell that crashed left its engine running (PPID 1). Fixed in 0.1.5: the engine exits on stdin EOF; the spike script checks for orphans. | Packaging spike | fixed |
| 15 | The packaged app cannot be run under `sandbox-exec` (Chromium's own sandbox refuses to nest), so packaged offline isolation was proven for the bundled engine only, plus a check that the app spawns that engine. | Packaging spike | note |
| 16 | Event-log integrity. **Fixed in 0.1.8**: hash chain over event files, `prev` in every signed statement, contiguous IDs; replay, reordering and insertion are detected (`tests/test_chain.py`). Truncation remains as BACKLOG 17. | Checkpoint 1 review | fixed |
| 17 | Truncation: deleting the newest events leaves a valid chain. The next release detects it (it must descend from the chain head recorded by the previous release); before the first release nothing records the head. Asserted by `tests/test_known_limits.py`. | Increment B round 2 | open |
| 18 | An agent can write the migration-note file that unblocks a breaking release (assumption: the note is documentation, not an owner decision). | Increment B round 2 | assumption |
| 19 | Hand-written SHACL shapes (`shapes/*.ttl`) are plain files: an agent could weaken or delete one and a release would pass. Bind them to an owner decision (e.g. part of the accepted design or a signed shapes revision). | Increment B round 2 | open |
| 20 | The frozen engine in the packaged app has no robot.jar or JRE, so its reasoner and profile checks report not_run until increment D bundles them. | Increment B round 2 | open (D) |
| 21 | Compatibility analysis covers asserted changes and consumer queries only; inferred changes (reasoner diff) and tighter shapes are not analysed yet. | Increment B round 2 | open |
| 22 | Path traversal through IDs in request bodies (files written outside the project). Fixed in 0.1.15: store confines every path to the project root; path-bearing IDs validated. | Checkpoint 2 review | fixed |
| 23 | Baseline companion files (expected answers) were not bound by the design approval. Fixed in 0.1.15 (companion digest in the lock snapshot). | Checkpoint 2 review | fixed |
| 24 | A newly accepted ORSD could be released with a design approved on the previous ORSD. Fixed in 0.1.15 (QA-REQ-01). | Checkpoint 2 review | fixed |
| 25 | Screens: no per-source list route; CQ save/accept, design fork/diff and JSON validation from the screens are not exercised by any automated run. | Checkpoint 2 | open |
| 26 | In the owner click-through, two ORSD "Save draft" clicks were recorded as `unchanged` (the content sent matched revision 1). The form save path passes an automated check (FR edit, then revision 2). Need the owner's exact steps to reproduce. | Owner click-through 2026-11-26 | open |
| 27 | Same-user agents can still read Keychain items created with `security` (no per-app ACL) and could call providers directly with the owner's key; the paid-run authorization stops this only through OntologyBuilder's own interfaces. | Increment C | open |
| 28 | Encrypted-PDF handling is implemented (pypdfium2 password error → `encrypted`) but no fixture exercises it. | Increment C | open |
| 29 | The packaged app does not carry the MiniLM model (matching falls back to lexical) and has grown to 570 MB (frozen engine 295 MB with OpenCV); trim and bundle models in increment D. | Increment C | open (D) |
| 30 | Screens not exercised beyond smoke: native file dialogs, URL registration, possible-move confirmation, provider configure/probe/default, cloud authorization, budget stop, cancel/resume from the UI. | Increment C | pending owner |
| 31 | Rights and confidential flags live in plain-text `sources/registry.tsv`: an agent with file access could widen them before a run. "Never sent to cloud" holds against OntologyBuilder's interfaces, not against a same-user process editing that file. Bind rights changes to an owner decision. | Increment C final review | open |
| 32 | The verbatim-copy guard on definitions is a heuristic (8 consecutive words, whitespace and case folded); a model can paraphrase closely or copy shorter runs. Labels are not checked. | Increment C final review | open |
| 33 | `scripts/live-run.sh` and `obai extract` on a live provider were not dry-run end to end in 0.1.20 (the build agent's sandbox refused the stub-driven runs); the engine paths are covered by stub tests. First owner run is the first end-to-end run. | Increment C final review | pending owner |
