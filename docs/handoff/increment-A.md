# Increment A handoff — offline walking skeleton

**Version 0.1.2 · 2026-11-26 · local commits only (nothing pushed, no tag, no paid model run)**

## 1. Starting point
- `github.com/ITriskMgr/OntologyBuilder` was empty (public). No AGENTS.md, code or tests existed, so nothing was reused. A new repository was created at `~/ClaudeCodeProjects/OntologyBuilder` with `origin` set and no push.
- Toolchain on the reference Mac (MacBook Pro M5 Max, 128 GB, Touch ID): Python 3.12 (venv), Node 26, Electron 45.5.0, TypeScript 7.0.2, rdflib 7.6.0, pyoxigraph 0.5.13, FastAPI 0.165.0.
- First acceptance command: `scripts/check.sh`.

## 2. Commands
```bash
scripts/setup.sh                 # clean checkout → venv, pinned Python deps, npm ci (network once)
scripts/demo.sh                  # reproduce the part 7 demo offline (scripted fixture owner)
scripts/demo.sh --interactive    # same journey, you approve in the terminal (typed digest)
scripts/check.sh                 # every check below
cd app && npm start              # desktop shell (Touch ID approvals)
```
Demo output: `workspace/demo-project/` (bundle in `releases/0.1.0/`). Check output: `workspace/check/` (`demo.log`, `verify.json`, `smoke.json`).

## 3. Actual results (2026-11-26)
- `scripts/check.sh` in the working repo: **ALL CHECKS PASSED** in 6.5 s. 32 pytest tests passed, the sandboxed offline demo passed, bundle verification was ok, the example sources were unchanged and the Electron smoke test was ok.
- **Clean checkout**: the repo is cloned into a fresh scratch folder and `scripts/check.sh` alone is run there. It runs `setup.sh` itself when `.venv` is missing. Result: **ALL CHECKS PASSED**; see §3a for the 0.1.2 rerun.
- The release bundles built in the two checkouts are **byte-identical** (graph digest `dd6022e8…a60e`). So is the bundle from an earlier unsandboxed demo run.
- CQ-001 in the released bundle:

| Scenario | Expected | Actual | Rows |
|---|---|---|---|
| positive | passed | passed | `fixture:skillS_release2` |
| positive-plus-mention | passed | passed | `fixture:skillS_release2` (mention of release 1 ignored) |
| mention-only | passed | passed | none — no declared dependency |
| reversed (counterexample) | failed | failed | none — oracle fails, not an error |
| absent-manifest | blocked_missing_data | blocked_missing_data | unknown, not zero |

### 3a. Rerun at 0.1.2 (after the review fixes)
- Working repo: `scripts/check.sh` → **ALL CHECKS PASSED** (34 tests).
- Second fresh clone at commit 0.1.2: `scripts/check.sh` alone (it ran `setup.sh` itself) → **ALL CHECKS PASSED** (34 tests, sandboxed demo, verify, sources untouched, Electron smoke). `git status` in the clone afterwards: clean.

## 4. Evidence: real, simulated, pending
| Claim | Evidence | Kind |
|---|---|---|
| Mention-only yields no declared dependency; mention does not change the positive answer | `test_mention_only_yields_no_declared_dependency` | real |
| Reversed dependency fails the oracle (status failed, not error) | `test_reversed_dependency_fails_the_oracle_not_errors` | real |
| A wrong but valid query fails; a stub that returns too much fails; a syntax error is `error` | `test_wrong_but_valid_query_fails` | real |
| Missing manifest gives unknown coverage, not zero: the registered manifest file is deleted, all scenarios become `blocked_missing_data`, the release is blocked, and status shows coverage as unknown | `test_manifest_file_really_missing_makes_coverage_unknown` | real |
| The same, declared as an absent-data scenario in CQ-001 | `test_missing_manifest_is_unknown_not_zero` | simulated (declared scenario) |
| Unapproved change stays out of the release (the French label edit to P-0003 is excluded and listed in the manifest) | `test_unapproved_change_stays_out_of_the_release`, demo step 8 | real |
| Stale group view is rejected | `test_stale_group_view_is_rejected`, `test_api.py` (409) | real |
| Same input rebuilds identical canonical Turtle and bundle (two processes, different `PYTHONHASHSEED`, two checkout paths) | `test_same_input_rebuilds_identical_turtle_and_bundle`, clean-checkout diff | real |
| N-Triples, JSON-LD and RDF/XML round-trip to isomorphic graphs | `test_other_serializations_round_trip_isomorphic` | real |
| Deleting `.obai/` preserves status and CQ results | `test_deleting_the_index_preserves_results` | real |
| An agent cannot approve through `obai design approve` / `obai review approve`, whatever name, flag or env var it passes, when it has no terminal. The refusal is `policy_denied` only, and the group case runs on a project whose design is already approved. | `test_agent_cannot_approve_through_the_cli`; also run by hand from Claude Code's own shell (no tty): exit 2, `policy_denied`, no hang | real |
| HTTP owner routes refuse callers without the secret of the engine they talk to; an engine started without `--session-from-stdin` has no owner capability | `test_agent_engine_cannot_approve_and_state_is_unchanged`, `test_wrong_owner_proof_denied_right_proof_approves` | real |
| **Loophole:** an agent that starts its own `obai serve --session-from-stdin` chooses the secret and CAN approve. The record says `desktop-shell-session-touchid-unverified`. | `test_known_limitation_self_started_engine_can_approve`; reproduced by hand on a scratch project | real (known limitation, BACKLOG 9) |
| Owner authority cannot be constructed or forged in-process | `test_owner_authority_cannot_be_forged_in_process` | real |
| Scripted fixture owner refused on non-fixture projects; build refuses its events if the fixture flag is removed; manifest and READMEs say "not a human decision" | three `fixture` tests | real |
| Interactive terminal approval with typed digest (wrong digest refused) | `test_interactive_terminal_owner_with_typed_digest` (pseudo-terminal plays the human) | **simulated** |
| Offline demo without credentials or network | `scripts/check.sh` step 2: `sandbox-exec (deny network*)` + `env -i`; sandbox verified to block curl and sockets | real (OS sandbox) |
| No socket connections in-process | `test_offline_in_process_no_socket_connects` | simulated (monkeypatch) |
| Example sources untouched (hash and mtime) | `test_sources_are_untouched_and_anchors_verify`, `check.sh` step 4 | real |
| Bundle has no canary, `/Users/`, source paths or restricted passages; leak scan blocks a planted canary; tampering is detected | `test_bundle_verifies_and_has_no_leaks`, `test_leak_scan_blocks_restricted_text` | real |
| Interrupted write rolls forward after the commit mark; an uncommitted journal is discarded | `test_interrupted_write_rolls_forward_after_commit_mark` (process killed with `os._exit`) | real (store journal only) |
| Electron: context isolation, sandbox, no Node in the renderer, owner path refused through the generic bridge, example opens, 4 review items, `canPromptTouchID()` true | `npm run smoke` | real |
| Touch ID prompt, approval click, cancel path, EN/FR toggle in a real window | owner steps in §7 | **pending** |

## 5. Requirement clauses demonstrated (not complete requirements)
- **REQ-01**: a bilingual ORSD saves and reopens with its IDs, and a missing consumer is reported as finding `ORSD-F-CONSUMER`. Guided editing comes later.
- **CQ-01**: an exact unordered row oracle with passed, failed, blocked_missing_data, draft_stub and error statuses. A wrong query fails. ASK, counts and ordering are not built.
- **SRC-01/02**: Markdown only. Sources are registered in place, with section, block and character locators. Re-ingesting is idempotent and anchors verify. Other formats, URLs and revision-impact lists are not built.
- **DES-01**: a design revision can be submitted and approved by digest, and exported as Markdown. Forking and comparing revisions are not built.
- **EXT-01**: an identical rerun reuses candidates, and a mention is recorded as unresolved. Embeddings, budgets and homonym review are not built.
- **MOD-01**: classes and object properties with domain and range. Restrictions, SKOS and mappings are not built.
- **GOV-01**: approvals bind the project, design and member revision hashes, the reviewer, the time and the authority. A stale view is rejected and a duplicate request is a no-op. Workbooks are not built.
- **BLD-01**: the build is deterministic, offline and allocates no IDs. Byte-identical Turtle; other formats are isomorphic. Import locks are not built.
- **QA-01**: CQ, governance, leak and round-trip checks. Reasoner, SHACL and profile checks are not built.
- **PUB-01** (local part only): the local bundle is built from an allowlist, with a manifest, checksums, the excluded items and consumer verification. Nothing remote.
- **OPS-01**: journal recovery of a store write only. Jobs, cancellation, backup and restore are not built.
- **INT-01**: the CLI and the HTTP API (and so Electron) share one ApplicationService, and an agent cannot impersonate the owner. MCP is deferred to B.

## 6. Material assumptions
1. Proposals and approval events are canonical. Term TSV tables (D5) are not generated yet (BACKLOG 4).
2. IDs are minted at approval in member order (`OB_0000001`…`OB_0000004`), so `declaresDependency` is `OB_0000003`, matching part 7.
3. The CQ query and fixtures bind terms through a reviewed binding table in the CQ (`bindings: name → proposal`). They are materialized with approved IRIs only, and a binding to an unapproved term makes the CQ a `draft_stub`.
4. Fixture projects use a fixed clock (2026-11-26T12:00:00Z) so the scripted demo is reproducible. Real projects use UTC wall time. Determinism is defined over saved inputs, as in the spec.
5. Owner authority: the Electron path records `desktop-shell-session-touchid-unverified`, because the engine cannot observe Touch ID and does not choose its own secret. The terminal path records `cli-tty-typed-digest`. The typed digest is a confirmation gesture, not a secret.
6. The shell uses plain TypeScript without React (the spec's §3 names React). React can come with the full UI in increment D.
7. The example opened from the desktop app is a normal (non-fixture) project, so you approve it yourself with Touch ID. `scripts/demo.sh` uses a fixture project and the scripted owner.

## 7. Known limitations and owner steps

> **Superseded in part (0.1.3):** owner approvals are now owner-key signatures (Touch ID or password). The self-started-engine loophole below is closed, and the Touch ID steps below are replaced by `docs/handoff/increment-B-checkpoint-1.md` §5.

- **Self-started engine can approve (BACKLOG 9) — the most important gap.** `obai serve --session-from-stdin` is a public flag, and whoever starts the engine supplies the owner secret. A same-user agent can therefore start its own engine and approve over HTTP; this was reproduced on a scratch project. The Electron shell's Touch ID gate protects only the engine the shell itself started. The recorded authority now says Touch ID was not verified. Closing this needs an owner decision at the start of B, for example a Keychain item with user-presence access control usable only by the signed shell, or approvals signed by a Secure Enclave key after Touch ID.
- **Same-user agents** (BACKLOG 3): a process running as you can fake a terminal with `script` or a pty (the simulated test above does exactly that), spawn its own engine with its own secret, or edit project files directly. The controls stop impersonation by name, flag or env var, and stop accidental approval; they are not a sandbox against a hostile same-user process.
- **Electron first run** downloads the Electron binary once, so it needs the network.
- **Touch ID manual check (pending, owner only)**:
  1. Run `cd ~/ClaudeCodeProjects/OntologyBuilder/app && npm start`.
  2. Click **Open example**. The data-origin banner shows. No fixture badge appears, because this is a real-owner project.
  3. Click **Approve design (Touch ID)**. Cancel once and confirm that `touch_id_denied` appears and nothing changes. Approve again and confirm that the design becomes approved.
  4. Click **Approve group (Touch ID)**. The table empties.
  5. Click **Build, check, release**. All four steps run, and the CQ table matches §3. The approvals notice is empty, because these were real approvals.
  6. Switch EN/FR and check keyboard focus on every button.
- **Interactive terminal check (pending, owner only)**: run `scripts/demo.sh --interactive` and type each 8-character digest when asked.

## 8. Proposed increment B scope (formal model and requirements)
1. Owner decision and fix for BACKLOG 9: bind owner approval to something the agent cannot produce (Keychain user presence or a Secure Enclave signature checked by the engine).
2. Packaging spike: an unsigned `.app` that bundles the Python engine (BACKLOG 1).
3. MCP server `obai-mcp` with read, propose, validate and preview only, plus a test that it cannot approve (BACKLOG 2).
4. ORSD and design editing through the API and screen: a trace matrix (requirement → decision → CQ → test), and design fork and diff.
5. Import lock (`imports/lock.yaml`) with checksum verification that stops the release build on a mismatch, plus a tiny original starter vocabulary.
6. Quality gate: ROBOT/HermiT/ELK through the JRE, pyshacl with generated and hand-written shapes, and OWL 2 DL profile checks. One injected defect per check, with the expected check ID and severity.
7. More CQ oracle kinds (ASK, count, ordered) and the compatibility report between releases. The FR-label-change and predicate-change journeys from part 7 (second and third releases).
8. Baseline and extension mode: read-only inspection of an existing fixture ontology. An approved additive module loads beside the unchanged baseline and passes the baseline's original query.
9. Decide whether term TSV tables are authored or projected (BACKLOG 4).
