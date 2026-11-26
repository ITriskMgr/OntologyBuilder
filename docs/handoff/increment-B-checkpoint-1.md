# Increment B — checkpoint 1 (owner key, packaging spike, MCP)

**Version 0.1.5 · 2026-11-26 · local commits only (nothing pushed, no tag, no paid model run)**

Scope agreed on 2026-11-26: the owner-key fix for BACKLOG 9 (Secure Enclave key, user presence = Touch ID or login password), the packaging spike, and a read/propose-only MCP server, then stop for this checkpoint. The rest of B (reasoner/SHACL via Java, ORSD and design editing, import locks, extension mode) waits for a short decision round.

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
| The Secure Enclave helper creates a key without a prompt, writes the file with mode 600, never overwrites it, and refuses to sign without a reason | `test_secure_enclave_helper_creates_keys_and_refuses_misuse` | real |
| A Secure Enclave signature after Touch ID or password, and a cancel giving `owner_cancelled` | owner steps in §5 | **pending** |
| MCP: the tool list has no owner decisions, an agent gets the coverage report and submits a proposal, requests for approve, enroll or release are refused, and preview writes no release | `tests/test_mcp.py` (4 tests, one over real stdio) | real |
| The packaged app spawns the bundled engine (process path inside `Contents/Resources`) and passes its smoke test | `package-spike.sh` smoke; process listing | real |
| The bundled engine serves the example with network denied and the repo's `.venv`, `engine/` and `examples/` unreadable | `sandbox-exec` run of `Resources/obai-engine` | real |
| The frozen engine builds the same graph digest (`dd6022e8…`) as the source engine | frozen and source `obai build` on the same project | real |
| No orphan engine after the shell crashes | crash replay under `sandbox-exec` (the app aborts) followed by a process check; `test_engine_exits_when_its_parent_pipe_closes` | real |
| The whole packaged app runs fully offline | not possible: Chromium's sandbox cannot run inside `sandbox-exec` (BACKLOG 15) | not run |

## 4. Known limitations
- **Trust-on-first-use enrolment** (BACKLOG 11): the engine cannot prove an enrolled key is a Secure Enclave key with a presence requirement. A same-user agent could enrol its own key on a project that has none yet. The fingerprint shows in status, in the app, in `obai owner show` (compared with this Mac's key) and in every release. Enrol your key as soon as you create a project.
- **No key rotation or recovery** yet (BACKLOG 12).
- **Direct file edits** by a same-user process are detected by signature re-verification at build, not prevented.
- **Packaging**: the app has an ad-hoc signature, is not notarised and is arm64 only. Gatekeeper behaviour on a downloaded copy is untested. No JRE is bundled. All of this is in increment D.
- **Old projects**: projects from 0.1.0–0.1.2 (schema 1, no `project_id`) cannot use owner keys. Recreate them; only demo workspaces exist.

## 5. Owner checks (pending)
1. Run `scripts/setup.sh` once; it builds `.venv/bin/obai-owner-key`.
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
6. Owner-key rotation and recovery (BACKLOG 12), and term TSV tables (BACKLOG 4).
