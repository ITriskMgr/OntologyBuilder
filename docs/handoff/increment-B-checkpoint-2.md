# Increment B — checkpoint 2 (rest of B)

**Version 0.1.16 · 2026-11-26 · local commits only (nothing pushed, no tag, no paid model run)**

Decisions taken on 2026-11-26:
- ROBOT 1.9.11 runs on the installed Java 17, and its download was approved.
- All of B, including the screens.
- The event hash chain comes first.
- A tiny original vocabulary is used for the import lock.
- Accepting an ORSD or CQ revision is a signed owner decision.

## 0. Read first
- **Spec exit criterion B: met.** An approved additive module loads beside an unchanged, pinned baseline. It reuses a baseline IRI, and the baseline's own query keeps its answer (QA-BASELINE-01). Positive and targeted negative fixtures give the expected diagnostics: one injected defect per check, and exactly that check fires. These run in pytest and in `check.sh`. Network access is denied only for the demo scripts (`sandbox-exec`); the injected-defect tests run in plain pytest. The extension module and the demo releases were approved by the **scripted fixture owner**, not by you.
- **Still not exercised with your real key:** enrolment, ORSD/CQ acceptance, design and group approval in the app and in `demo.sh --interactive`. These paths run end to end only with the software stand-in signer. A real Secure Enclave signature itself is verified (your self-test, 0.1.7).
- **Open limits:**
  - BACKLOG 11: enrolment is trust-on-first-use.
  - BACKLOG 17: event truncation before the first release is not detected. After a release it is detected only while that release folder is intact.
  - BACKLOG 19: hand-written shapes are not owner-bound.
  - BACKLOG 21: the compatibility analysis covers asserted changes only.
  - BACKLOG 20: the packaged app has no ROBOT or JRE, so its reasoner checks report `not_run`.

## 0a. Owner click-through with the real key (2026-11-26) — done
In `workspace/app/dependency-example`, through the desktop app:
- **Five signed events, chain intact, no problems:** enrol, accept ORSD r1, accept CQ-001 r1, approve ODS-001@1, approve terms/core. All are signed by the owner's Secure Enclave key `d0af:d390:babc:41e8:76ca:2d32` (origin "secure-enclave (reported by helper)", matching this Mac).
- **Terms:** all 4 approved as OB_0000001–OB_0000004, the IDs fixed by the signature.
- **Release 0.1.0:**
  - `obai release verify` is ok, with **4 of 4 signatures valid** and no scripted-owner notice.
  - All gate checks pass, with real ROBOT. SHACL-03 and BASELINE-01 are not applicable.
  - The CQ-001 scenarios behave as designed.
  - The manifest records chain length 5.
  - No local paths or restricted text in the bundle.
- **Not confirmed from disk:**
  - The Touch ID cancel. A cancelled attempt sends no request, so nothing is recorded.
  - The design fork and diff. Only revision 1 exists.
- **Open:** the owner's two ORSD draft saves were recorded as `unchanged` (requests 10 and 11): the app sent content identical to revision 1. The editor's save path through the form now has an automated check (FR edit, then Save draft, stored as revision 2). It passes, so the cause is not yet known (BACKLOG 26).

## 0b. Review findings fixed in 0.1.15 (before this report)
- **Path traversal (serious):** a CQ or design ID such as `../../../x` in a request body wrote files outside the project folder. That could happen through the CLI, the API, MCP, and the new screens, which forward those bodies. Now every store read and write must resolve inside the project root. IDs that become path segments must match `[A-Za-z0-9][A-Za-z0-9_-]{0,39}`, and fixture names and import versions are checked. `tests/test_hardening.py`.
- **Baseline oracle not owner-bound:** editing a baseline's expected answer together with its lock checksum went unnoticed. The design's lock snapshot now includes a digest of the companion files, so the approval binds them, and the build stops.
- **ORSD drift:** accepting a new ORSD after the design was approved let a release pair ORSD r2 with a design built on r1. QA-REQ-01 now fails until a design built on the accepted ORSD is approved.
- Design revisions sort numerically (`@10` after `@2`). Pipeline poll windows widened to 60 s.

## 1. What changed
| Item | Version | Result |
|---|---|---|
| Event hash chain, signed minted IDs, signed ORSD/CQ acceptance | 0.1.8 | Replay, reordering and insertion are detected. IDs come from signed events. Drafts never reach checks or releases. Each release records the chain head, and the next one must descend from it. |
| Quality gate | 0.1.9 | ROBOT (HermiT consistency and unsatisfiable classes, ELK, OWL 2 DL profile), pyshacl (governance, language and hand-written shapes), requirements acceptance, CQ oracle, import lock. Missing tools give `not_run` and a timeout gives `inconclusive`; both block a release. The gate found a real defect in our own output: `skos:definition` was undeclared. |
| Import lock | 0.1.10 | Pinned copies with checksums, bound by the approved design. A mismatch stops the build and names the dependency. Terms can sit under imported classes, and bundles ship the imports with a catalog. |
| Oracle kinds, compatibility, releases 2–3 | 0.1.11 | ASK, count with tolerance, and ordered rows. `compatibility.json` per release. Part 7: 0.2.0 is editorial (French label, same IRI, translation decision recorded); 0.3.0 is breaking (range broadened) and blocked until a migration note exists. |
| Extension mode | 0.1.12 | Pinned baseline with its own queries; read-only inventory; QA-BASELINE-01; `propose_term`; refusals for undeclared reuse and baseline-namespace minting. |
| Editing API | 0.1.13 | ORSD/CQ drafts, design fork and diff, trace matrix, quality report, releases list (HTTP and CLI). |
| Editing screens | 0.1.14 | Eight screens: Overview, Requirements (ORSD and CQ editors, EN and FR side by side), Sources (import lock, baseline inventory), Design (revisions, fork, diff), Build/Review, Quality (gate, CQ results, trace matrix), Publish (releases, compatibility) and Settings. Owner decisions go only through signing IPC; the generic bridge refuses every owner route. Built by a Sonnet 5.5 subagent. |

## 2. Commands
```bash
scripts/check.sh            # tests, sandboxed demos (0.1.0, 0.2.0, 0.3.0, extension), verify all bundles, sources untouched, Electron smokes
scripts/demo.sh             # part 7, release 0.1.0
scripts/demo-releases.sh    # releases 0.2.0 (editorial) and 0.3.0 (breaking + migration note)
scripts/demo-extension.sh   # extension beside the pinned skill-catalogue baseline
scripts/package-spike.sh    # unsigned .app with the frozen engine
.venv/bin/obai --project DIR trace | design diff ODS-001 1 2 | baseline inspect ID | version set X
```

## 3. Results
- `scripts/check.sh` in the repo passes. It runs:
  - 90 engine tests;
  - the sandboxed offline demos producing 0.1.0, 0.2.0, 0.3.0 and the extension release, all four bundles verified;
  - the example-sources-untouched check;
  - the Electron smoke: 8 screens rendered, FR render, ORSD draft round-trip, owner routes refused;
  - the approvals smoke: enrol, ORSD, CQ, design, group and pipeline, 4 of 4 signatures, all 8 screens re-rendered with real data.
- A fresh clone passes too (§3a).
- `scripts/package-spike.sh` passes its packaged smoke.
- The frozen engine runs the gate with SHACL passing and the four ROBOT checks `not_run`, so a release from the packaged app is blocked until D (BACKLOG 20).
- Every gate check passes on the demo and extension projects with real ROBOT 1.9.11 on Zulu 17.

### 3a. Fresh clone
`scripts/check.sh` alone in a new clone (commit 0.1.15) passes, with 90 tests. All four release bundles (0.1.0, 0.2.0, 0.3.0 and the extension's 0.1.0) are **byte-identical** to the ones built in the working repo. It ran `setup.sh`, which downloaded robot.jar 1.9.11 and verified its SHA-256 against `tools/robot.lock`. Then the tests, the sandboxed demos, verification of all four bundles, the untouched-sources check and both Electron smokes passed. `git status` in the clone afterwards: clean.

## 4. Evidence: real, simulated, pending
| Claim | Evidence | Kind |
|---|---|---|
| A replayed old approval, an inserted earlier enrolment, or an in-place edit of an accepted CQ breaks verification and stops the build | `tests/test_chain.py` | real |
| Swapping rows in `src/ids.tsv` doesn't change any IRI | `test_swapping_id_rows_does_not_change_iris` | real |
| Truncation after a release blocks the next release (while that release folder is intact) | `test_truncation_after_a_release_blocks_the_next_release` | real |
| IDs and paths cannot leave the project; a forged baseline answer plus lock is caught; ORSD drift blocks the release | `tests/test_hardening.py` | real |
| Truncation before the first release is not detected | `test_limit_17_…` | real (known limit) |
| A draft oracle edit leaves checks and the release unchanged | `test_draft_oracle_edit_does_not_change_checks_or_release` | real |
| A decision prepared against an old chain head gives a conflict | `test_stale_prev_is_a_conflict_not_a_silent_success` | real |
| One injected defect per check fires exactly that check (unsatisfiable, inconsistent, DL profile, governance, language, hand-written shape, wrong accepted oracle, unaccepted CQ) | `tests/test_quality.py` with real ROBOT 1.9.11 and real pyshacl | real |
| A missing or tampered robot.jar gives `not_run`; a timeout gives `inconclusive`; both block | `tests/test_quality.py` | real |
| ROBOT reasons and checks the profile with network denied and `env -i` | sandboxed demos in `check.sh` | real |
| An import checksum mismatch names the dependency and stops the build; a lock change needs a newly approved design | `tests/test_imports.py` | real |
| Releases 0.2.0 (editorial) and 0.3.0 (breaking, blocked without a migration note) | `tests/test_releases.py`, `scripts/demo-releases.sh` in the sandbox | real |
| The extension module loads beside the unchanged baseline: IRI reused, baseline query unchanged, baseline shipped byte-identical, nothing regenerated in its namespace | `tests/test_extension.py`, `scripts/demo-extension.sh` in the sandbox | real |
| An extension that changes a baseline answer fails only QA-BASELINE-01 | `test_extension_that_changes_a_baseline_answer_fails_only_the_baseline_check` | real |
| ORSD, CQ, design and group decisions through the CLI | `test_interactive_terminal_owner_signs_with_the_owner_key`, `test_interactive_demo_end_to_end` (pty plus software stand-in) | **simulated** (signer) |
| The shell's own decision chain: enrol, ORSD, CQ, design, group, pipeline, 4 of 4 signatures | approvals smoke in `check.sh` (stand-in signer) | **simulated** (signer) |
| Screens render and draft round-trips work | Electron smoke: `screens_rendered` lists 8, `draft_roundtrip.ok`, `fr_rendered`, `disallowed_path_refused` (owner decide, statement, enroll and traversal variants) | real (headless smoke) |
| Editor interactions beyond the ORSD draft: CQ save and accept from the screen, design fork and diff from the screen, JSON validation errors, adding and removing rows | engine routes covered by `tests/test_editing.py`; the screen code itself is not exercised | **pending** |
| Real-key decisions in the real window: enrol, ORSD, CQ, design, group, pipeline, 4 of 4 signatures | owner click-through, checked on disk (§0a) | **real (owner-run)** |
| ORSD draft from the form: typing in an FR field, then Save draft, gives a stored revision | Electron smoke `draft_roundtrip.via = form` | real (headless) |
| Touch ID cancel, design fork and diff in the window, keyboard order | owner | **pending** |

### Known gaps in the screens
- The Sources screen shows only the registered-source count and the import lock. There is no per-source list route yet.
- Lock-entry and release-change fields were rendered from the API shapes. The approvals smoke re-renders them with real data, but nobody has looked at them in a window.

## 5. Assumptions
1. An agent can write the migration note that unblocks a breaking release (BACKLOG 18). The note is treated as documentation, not an owner decision.
2. Hand-written shapes are plain files and not yet bound to an owner decision (BACKLOG 19).
3. The compatibility analysis covers asserted changes and the parent release's own consumer queries. Inferred changes and tighter shapes are not analysed (BACKLOG 21).
4. The import lock is a normal write; its effect is bound when the owner approves a design that snapshots it.
5. Imports and baselines are copied into the project once. The originals are read once and never modified (tested).

## 6. Owner checks (pending)
1. Run `cd app && npm start`, then:
   1. Open the example.
   2. Create and enrol your key (Touch ID or password).
   3. Accept the ORSD revision (Requirements).
   4. Accept CQ-001.
   5. Approve the design.
   6. Approve the group.
   7. Run the pipeline. The verify result should show 4 of 4 signatures valid.
2. Edit the ORSD in the side-by-side EN/FR editor and save a draft. The draft must appear as `draft`, and checks must keep using the accepted revision.
3. Fork the design, then look at the diff and the trace matrix (Quality).
4. Switch the UI language: the screen strings change, while content fields stay EN | FR.
5. Optionally run `scripts/demo.sh --interactive` (5 prompts: enrol, ORSD, CQ, design, group).

## 7. Proposed next round (increment C: corpus and AI)
1. All v1 source formats (PDF, DOCX, HTML, CSV/XLSX, URLs) with anchors, and the rights gate end to end.
2. Local and cloud provider adapters with a capability probe, local-only enforcement, budgets, and a prompt registry.
3. Resumable extraction runs and a provider comparison on a permitted snapshot.
4. The live runs (one permitted local, one permitted cloud) need your explicit decision. They are paid or networked.
5. Carry-overs: BACKLOG 17 (anchor the chain head outside the project, e.g. a signed checkpoint), 19 (owner-bound shapes), 12 (key rotation).
