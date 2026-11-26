# Increment B — checkpoint 1 (owner key, packaging spike, MCP)

**Version 0.1.7 · 2026-11-26 · local commits only (nothing pushed, no tag, no paid model run)**

Scope agreed on 2026-11-26: the owner-key fix for BACKLOG 9 (Secure Enclave key, user presence = Touch ID or login password), the packaging spike, and a read/propose-only MCP server, then stop for this checkpoint. The rest of B (reasoner/SHACL via Java, ORSD and design editing, import locks, extension mode) waits for a short decision round.

> **Superseded in part by `increment-B-checkpoint-2.md` (0.1.8–0.1.15):** BACKLOG 16 (replay) is fixed by the event hash chain. Owner decisions now also include accepting the ORSD and each CQ, so a full flow has 4 signed decisions, not 2. The §5 click-through steps are replaced by checkpoint 2 §6.

## 0. Read first: what has not been proven
- **Real Secure Enclave signing: verified by the owner on 2026-11-26.** `obai owner self-test` returned `"ok": true`, with `signature_verified: true`, `tampered_message_rejected: true` and `origin: secure-enclave`. The throw-away key was deleted and the owner key was not used. Still not exercised with your real key: enrolment and approvals in the app or in `demo.sh --interactive`. Those paths are tested end to end only with the software stand-in signer, so §5 steps 2–5 remain.
- **Enrolment is trust-on-first-use (BACKLOG 11).** On a project with no enrolled key, an agent can enrol a key it controls and approve. Enrol your key as soon as a project exists, and check the fingerprint.
- **The event log is not chained (BACKLOG 16).** Replaying a copied, validly signed older approval silently rolls an approval back. Both limits are asserted by `tests/test_known_limits.py`.

## 1. What changed
| Item | Version | Result |
|---|---|---|
| Owner-key signatures (BACKLOG 9) | 0.1.3 | Owner decisions are ECDSA P-256 signatures by a Secure Enclave key (`tools/owner-key`, Swift, built by `setup.sh`). Each signature asks for Touch ID or the password. The engine rebuilds the statement (project ID, design digest, exact member revisions and hashes) and verifies it against the enrolled key. It re-verifies every event on read and at build. Bundles carry the signed statements, and `obai release verify` checks them. The HTTP owner secret is removed. |
| MCP server (BACKLOG 2) | 0.1.4 | `obai --project DIR mcp` (stdio, JSON-RPC, no new dependency) offers read, propose, validate and preview tools only. |
| Packaging spike (BACKLOG 1) | 0.1.5 | `scripts/package-spike.sh` builds an unsigned arm64 `.app`: 319 MB, of which the frozen engine is 59 MB; build time 14 s. It ends with a packaged smoke test and an orphan-process check. |

## 2. Commands
```bash
scripts/check.sh                 # tests, sandboxed offline demo, bundle verify, sources untouched, Electron smoke
scripts/package-spike.sh         # build build/app/…/OntologyBuilder.app and smoke it
.venv/bin/obai owner create-key  # once per Mac (no prompt)
.venv/bin/obai --project DIR owner enroll   # Touch ID or password
.venv/bin/obai --project DIR owner show
.venv/bin/obai --project DIR mcp            # for agents
scripts/demo.sh --interactive    # full journey with your key: typed digest, then Touch ID or password
```

## 3. Evidence: real, simulated, pending
| Claim | Evidence | Kind |
|---|---|---|
| An agent that starts its own engine cannot approve, whether it sends no signature, a garbage signature, a signature from an unenrolled key, or any header | `test_agent_with_its_own_engine_cannot_approve` | real |
| An agent cannot replace the enrolled key through the API (409) | same test | real |
| A signature is bound to exact content: a different digest is refused; a signature over 2 members does not approve 4; a correctly signed stale view gets 409 | `test_signature_is_bound_to_exact_content` | real |
| A signature from another project is refused (project ID is in the statement) | `test_signature_from_another_project_is_refused` | real |
| An unsigned approval is refused on real projects | `test_unsigned_approval_refused_on_real_projects` | real |
| A tampered signed event (a member silently dropped) stops the build | `test_tampered_signed_event_stops_the_build` | real |
| Non-interactive CLI approval is refused with `policy_denied` | `test_agent_cannot_approve_through_the_cli` | real |
| CLI owner path: create key, enrol, approve the design and the group, then release verify shows 2 of 2 signatures valid | `test_interactive_terminal_owner_signs_with_the_owner_key`: a pty types the digest, and a **software key stands in for the Secure Enclave** through the same helper protocol | **simulated** (signer) |
| `scripts/demo.sh --interactive` end to end: 3 prompts (enrol, design, group), then a release with 2 of 2 valid signatures | `test_interactive_demo_end_to_end` (pty plus the software stand-in signer) | **simulated** (signer, typing) |
| The desktop app's own approval code runs end to end: create key, enrol, approve design, approve group, pipeline, 2 of 2 signatures | `check.sh` approvals smoke (`OBAI_SMOKE_APPROVALS=1` with `tools/testing/soft-owner-key`) | **simulated** (signer); the button clicks are not exercised |
| A rebuilt helper binary still loads an existing key, so `setup.sh` rebuilds don't strand it | manual check: key created, helper recompiled with a changed string, `public` on the old key succeeds | real (signing after a rebuild not tested) |
| The Secure Enclave helper creates a key without a prompt, writes the file with mode 600, never overwrites it, and refuses to sign without a reason | `test_secure_enclave_helper_creates_keys_and_refuses_misuse` | real |
| A real Secure Enclave signature after Touch ID or password, verified by the engine; a tampered message rejected | `obai owner self-test`, run by the owner on 2026-11-26: `"ok": true` | **real (owner-run)** |
| A cancel giving `owner_cancelled`; enrolment and approvals with your real key; clicking the buttons in a real window | owner steps in §5, steps 2–5 | **pending** |
| MCP: the tool list has no owner decisions, an agent gets the coverage report and submits a proposal, requests for approve, enroll or release are refused, and preview writes no release | `tests/test_mcp.py` (4 tests, one over real stdio) | real |
| The packaged app spawns the bundled engine (process path inside `Contents/Resources`) and passes its smoke test | `package-spike.sh` smoke; process listing | real |
| The bundled engine serves the example with network denied and the repo's `.venv`, `engine/` and `examples/` unreadable | `sandbox-exec` run of `Resources/obai-engine` | real |
| The frozen engine builds the same graph digest (`dd6022e8…`) as the source engine | frozen and source `obai build` on the same project | real |
| No orphan engine after the shell crashes | crash replay under `sandbox-exec` (the app aborts) followed by a process check; `test_engine_exits_when_its_parent_pipe_closes` | real |
| The whole packaged app runs fully offline | not possible: Chromium's sandbox cannot run inside `sandbox-exec` (BACKLOG 15) | not run |

## 4. Known limitations
- **Trust-on-first-use enrolment** (BACKLOG 11): the engine cannot prove an enrolled key is a Secure Enclave key with a presence requirement. A same-user agent could enrol its own key on a project that has none yet. The fingerprint shows in status, in the app, in `obai owner show` (compared with this Mac's key) and in every release. Enrol your key as soon as you create a project.
- **No key rotation or recovery** yet (BACKLOG 12).
- **Direct file edits** by a same-user process (BACKLOG 16): only edits that break a signature are caught, and build stops on them. A replayed older signed approval rolls an approval back silently. A forged earlier enrolment with a re-signed history shows only as a changed fingerprint.
- **Key origin is self-declared.** Enrolment records the origin the helper reports, or `undeclared`. The engine cannot verify it.
- **`workspace/probe/dependency-example`** still contains the agent-made approval from the 0.1.2 loophole demonstration (schema 1). It is git-ignored scratch; delete it when convenient.
- **Packaging**: the app has an ad-hoc signature, is not notarised and is arm64 only. Gatekeeper behaviour on a downloaded copy is untested. No JRE is bundled. All of this is in increment D.
- **Old projects**: projects from 0.1.0–0.1.2 (schema 1, no `project_id`) cannot use owner keys. Recreate them; only demo workspaces exist.

## 5. Owner checks (pending)
1. ~~Run `scripts/setup.sh`, then `.venv/bin/obai owner self-test`.~~ **Done 2026-11-26: `"ok": true`.**
2. Run `cd app && npm start`. Then:
   1. Click **Open example**.
   2. Click **Create owner key** (no prompt).
   3. Click **Enrol this Mac's key**. Touch ID or your password appears.
   4. The fingerprints match.
3. Click **Approve design**. Cancel once: `owner_cancelled` should appear and nothing changes. Then approve.
4. Click **Approve group**, then **Build, check, release**. The verify result should show 2 signatures checked and 2 valid.
5. Optionally run `scripts/demo.sh --interactive` for the same journey in the terminal.
6. Optionally open `build/app/OntologyBuilder-darwin-arm64/OntologyBuilder.app` from Finder after `scripts/package-spike.sh`.

## 6. Proposed next round for the rest of B (needs a short decision round)
1. Quality gate: ROBOT/HermiT/ELK need a JRE. Decide whether to use the system Java 17 in development and bundle a JRE in D. Add pyshacl and profile checks.
2. ORSD and design editing with a trace matrix, plus design fork and diff.
3. Import lock with checksum verification and a tiny original starter vocabulary.
4. More CQ oracle kinds (ASK, count, ordered), the compatibility report and the part 7 second and third releases.
5. Baseline and extension mode on a fixture ontology.
6. Event-log hash chain (BACKLOG 16), owner-key rotation and recovery (BACKLOG 12), and term TSV tables (BACKLOG 4).
