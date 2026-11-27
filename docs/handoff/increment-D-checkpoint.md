# Increment D — checkpoint (review and desktop)

**Version 0.1.26 · 2026-11-26 · local commits only (nothing pushed, no tag, nothing uploaded to Apple)**

Decisions taken on 2026-11-26:
- **Scope:** all of D in one checkpoint.
- **Reviewers:** named but unsigned (comment, grade, request changes, recommend, split, merge). Only your signature approves, rejects, deprecates or applies a workbook.
- **Workbooks:** XLSX.
- **Signing:** Developer ID S277PB6538 with hardened runtime. Notarization is your step, with your own notarytool profile.
- **Fresh Mac:** a tart VM on Cirrus Labs' macOS 26 vanilla image, with approvals by the fixture owner (a VM has no Secure Enclave).
- **Bundling:** everything is bundled (Java, ROBOT, MiniLM).
- **Performance:** this Mac is the reference machine.
- **Minimum system:** macOS 26, Apple silicon.

## 0. Read first
- **The D exit test is met, with one gap.**
  - The fresh Mac completes the normal journey; the evidence is in §4.
  - Stale, duplicate and partially invalid workbook imports keep their audit history.
  - The gap: the VM image ships with Gatekeeper disabled, so the quarantine and notarization path is untested. After `scripts/notarize.sh PROFILE`, rerun `scripts/vm-install-test.sh` with Gatekeeper on.
- **The C exit test is still not met.** Both live model runs remain yours (`scripts/live-run.sh local MODEL`, `scripts/live-run.sh cloud`).
- **Bundled Java needs updating before distribution (BACKLOG 35).** It is jlink'd from the Zulu 17.0.1 on this Mac, released in October 2021. Updating needs a JDK download decision.
- **A bug fixed this round:** since the B spike, a packaged app could only run on the Mac that built it. The frozen engine's symlinks pointed back into `build/`. The VM test would have caught it; the build now refuses absolute symlinks.

## 1. What changed
| Item | Version | Result |
|---|---|---|
| Review actions, workbooks, conflict recovery, backup | 0.1.22 | **Signed decisions:** owner rejection (an unchanged suggestion stays rejected) and deprecation (`owl:deprecated`, note, version, `dcterms:isReplacedBy`; the IRI is kept). **Reviewer actions:** named, unsigned notes; split and merge with explicit identity records. **New statuses:** rejected, superseded, deprecated. **`src/approvals.tsv`:** generated from the event log. **XLSX workbooks:** internal or external audience; import stages each row as valid, stale, duplicate, invalid or no-action; you sign the apply step. **External edits:** detected by hash; they block writes until reconciled. **Backup and restore:** a manifest of hashes; private evidence only on request. |
| Views, inbox, interfaces | 0.1.23 | **Views:** inbox from the index (filters, sort, paging), graph, tree, revision diff, pending diff and release diff. **CLI:** `curate`, `workbook`, `reconcile`, `backup`, `view`. **API:** routes for all of the above, plus the decision kinds reject, deprecate and apply. **MCP:** read tools only. **Inbox speed:** 50,000 proposals at p95 139 ms. |
| Screens, runtime, packaging scripts | 0.1.24 | **Screens (Sonnet subagent):** inbox with a detail pane (EN/FR side by side; evidence links that open the Sources screen), notes, split and merge, diffs, Reject and Deprecate. **Keyboard review:** j/k, Enter, x, c, e, r, ?. **Also:** SVG graph, tree, workbooks panel, conflict banner, backup and restore. **Engine:** `GET /api/proposals/{pid}` and `obai doctor`. **Scripts:** `package-app.sh`, `notarize.sh`, `vm-install-test.sh`. |
| Review round | 0.1.26 | **Crash recovery:** records the files it rolls forward, so the next write isn't refused as an external edit. **Workbook imports:** the record is bound by a recomputed digest, so edits after import are refused; a re-saved decision becomes a per-row duplicate. **Workbook locators:** numeric only for non-quotable sources. **Index:** incremental updates; opening one proposal no longer computes every proposal's state. **Helper:** built for macOS 26 (it was built for macOS 28 and would not have loaded on macOS 26 or 27). **Notarization:** local pre-flight; the dmg is rebuilt from the stapled app. |
| Signed release, fresh-Mac test | 0.1.25 | **Signing:** every Mach-O file signed with your Developer ID (hardened runtime, timestamp); strict deep verification passes. **Symlink fix:** see §0. **Fresh-Mac test:** passed. |

## 2. Commands
```bash
.venv/bin/obai --project DIR curate inbox --status proposed --limit 20
.venv/bin/obai --project DIR curate note P-0004 --type comment --text "Too broad?" --reviewer "Your name"
.venv/bin/obai --project DIR curate reject P-0004 --text "out of scope"          # typed digest, then Touch ID
.venv/bin/obai --project DIR curate deprecate OB_0000001 OB_0000002 --text "use the newer term"
.venv/bin/obai --project DIR workbook export ~/Desktop/review.xlsx --audience external
.venv/bin/obai --project DIR workbook import ~/Desktop/review.xlsx               # staged, changes nothing
.venv/bin/obai --project DIR workbook apply IMP-0001                             # owner decision
.venv/bin/obai --project DIR reconcile            # after files were edited outside the app; --accept records them
.venv/bin/obai --project DIR backup create ~/backup.zip [--include-private]
.venv/bin/obai backup restore ~/backup.zip ~/restored-project
.venv/bin/obai doctor
scripts/package-app.sh                 # signed release build (about 8 minutes)
scripts/notarize.sh PROFILE            # yours: uploads to Apple, then staples
scripts/vm-install-test.sh             # fresh macOS 26 VM (about 3 minutes)
.venv/bin/python scripts/perf_inbox.py # 50,000-proposal inbox benchmark
```

## 3. Results
- `scripts/check.sh` passes in the repo and **in a fresh clone** (setup from scratch):
  - 146 engine tests;
  - the sandboxed offline demos, consumer verification of the bundles, and the untouched-sources check;
  - the plain smoke, which covers inbox, notes, keyboard, graph, tree, workbook outcomes, backup and restore, evidence navigation, edit and diff, split and merge, the stale-revision reload and reconcile;
  - the approvals smoke, with the stand-in signer: the 4/4 release signatures, plus one workbook apply, one reject and one deprecate.
- `scripts/package-app.sh` passes at 0.1.26:
  - notarization pre-flight: 188 Mach-O files, 0 problems, no native code inside archives;
  - the release smoke and `doctor` both run from inside the signed app;
  - sizes: app 800 MB, zip 432 MB, dmg 461 MB.
- `scripts/vm-install-test.sh` on the 0.1.26 zip: **FRESH-MAC TEST PASSED**, including loading the owner-key helper. Report in `workspace/vm-test/report.jsonl`.
- Inbox benchmark (`workspace/perf/report.json`):
  - 50,000 proposals; 6 query types plus "page after a note" and "open one proposal", 30 runs each;
  - p95 187 ms overall, against a 500 ms target; 190 ms for a page right after a note; 3.7 ms to open one proposal;
  - the first index build takes 6.7 s, and an owner decision still triggers a full rebuild of that size.

## 4. Evidence: real, simulated, pending
| Claim | Evidence | Kind |
|---|---|---|
| A stale workbook row is a conflict, a re-imported file is a no-op, mixed rows get one outcome each, and nothing changes before your signed apply; every record names the workbook row | `test_workbook_round_trip_with_stale_duplicate_and_invalid_rows`, `test_workbook_tampered_identity_and_foreign_project` | real |
| An external pack never quotes restricted or confidential sources | `test_external_pack_never_quotes_restricted_sources` | real |
| Reject and deprecate need your signature; an unchanged suggestion stays rejected; a deprecated term keeps its IRI and is flagged in the Turtle | `tests/test_review.py`, `tests/test_api_review.py` | real (fixture owner and stand-in key) |
| Split and merge record identity and refuse approved terms | `test_split_and_merge_record_identity_and_refuse_approved_terms` | real |
| An external edit blocks writes until reconciled; a broken revision hash cannot be accepted; a second writer gets `stale_revision` | `tests/test_ops.py` | real |
| A restored project rebuilds byte-identical Turtle; tampered or unsafe archives are refused | `tests/test_ops.py`, and in the VM | real |
| Inbox p95 under 500 ms with 50,000 proposals on the reference Mac, including right after a write | `scripts/perf_inbox.py` | real (synthetic data) |
| An import record edited after import is refused; a re-saved applied decision is a duplicate | `tests/test_review.py` | real |
| The next write after crash recovery is accepted | `test_interrupted_write_rolls_forward_after_commit_mark` | real |
| Signed app with bundled Java, ROBOT and MiniLM; every check runs on the bundled Java | `package-app.sh`, `doctor` in the app and in the VM | real |
| A fresh Mac (macOS 26.6.2, no Java, developer tools or Homebrew) installs and completes the journey | `scripts/vm-install-test.sh` | real; approvals by the **fixture owner** |
| Gatekeeper and quarantine on a downloaded, notarized app | needs `scripts/notarize.sh`, then a VM rerun with Gatekeeper on | **pending (owner)** |
| Real Touch ID prompts for reject, deprecate and apply; native dialogs; layout in a real window | your click-through | **pending (owner)** |
| The dialogs and buttons in BACKLOG 36, which tests reach only through the main-process functions | smokes | partly covered |

## 5. Assumptions and limits
1. Workbook "approve" is a recommendation; approval stays a signed group decision (BACKLOG 40).
2. Reconcile has no content diff (BACKLOG 37). Detection trusts the current files when `.obai/` is missing (BACKLOG 38).
3. The shipped engine contains the fixture owner, for fixture projects only (BACKLOG 39).
4. Entitlements are allow-jit, allow-unsigned-executable-memory and disable-library-validation, needed by V8, the JVM and the frozen Python. Narrowing them per binary is possible later.
5. The owner-key helper is re-signed with your Developer ID. Your enrolled Secure Enclave key should still work, because the key blob is bound to the device, not the signature. Confirm by running `obai owner self-test` with the signed app's helper (owner step 3).
6. **Left on this Mac by this round:**
   - tart 2.42.0 in `~/.local/tart-2.42.0`. Homebrew could not install it because the Command Line Tools are older than macOS 27; updating them needs your password.
   - The `openai/tools` Homebrew tap and a trusted `softnet` formula, both unused. Undo with `brew untap openai/tools`.
   - The base VM `obai-fresh-26` and its image cache, about 28 GB, kept for the notarized rerun. Remove with `~/.local/tart-2.42.0/tart.app/Contents/MacOS/tart delete obai-fresh-26`, and the cache with `tart prune`.
   - `build/vm-key`, a throwaway SSH key for that VM.
7. An owner decision rebuilds the whole index (about 7 s at 50,000 proposals). Edits, notes and imports update it in place.

## 6. Owner steps
1. **Notarize:** create a notarytool profile once (`xcrun notarytool store-credentials PROFILE --apple-id YOU --team-id S277PB6538`), then run `scripts/notarize.sh PROFILE`. This uploads the zip and dmg to Apple.
2. **Rerun the VM test with Gatekeeper on:** I can add a Gatekeeper-on, quarantined-download step to the VM test once the app is notarized.
3. **Click through the review screens** in `npm start` or the signed app:
   - a real reject, deprecate and workbook apply with Touch ID;
   - the graph, the tree and keyboard review;
   - one signed decision from the signed app, to confirm the re-signed helper works with your key.
4. **Decide on the Java update** for the bundled runtime (BACKLOG 35).
5. **Still owed from C:** the two live runs.

## 7. Next round (proposal): increment E
Distribution:
- WIDOCO EN/FR documentation and the public allowlist;
- multi-format releases;
- GitHub, w3id and Zenodo preparation and verification, with separately authorized destinations;
- the licence decision, needed before anything is pushed.
