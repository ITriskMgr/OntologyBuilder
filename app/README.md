# OntologyBuilder AI desktop shell (increment A)

Minimal Electron + plain TypeScript shell around the local Python engine. One screen:
open the example, see progress, approve the design and the `terms/core` group (Touch ID),
and run build / check / release with live job status.

## Run
```
cd app
npm install
npm run build        # tsc + copy html/css/i18n into out/
npm start            # build, then launch the app
npm run smoke        # headless-ish self test, writes out/smoke.json (or $OBAI_SMOKE_OUT), 60 s timeout
npm run i18n-check   # en.json and fr.json must have the same keys
```
Workspace: `$OBAI_WORKSPACE` or `<repo>/workspace/app`. Smoke mode uses a fresh temp workspace.
The shell starts `<repo>/.venv/bin/python -m obai.cli serve --workspace <ws> --session-from-stdin`
(the engine has no `obai/__main__.py`, so `-m obai` alone does not work).

## Security model
- Renderer: `contextIsolation`, `sandbox`, no Node integration, CSP `default-src 'self'`,
  navigation / `window.open` / webview blocked, all permission requests denied, non-file requests cancelled.
- The shell holds no owner secret. The only secret in the main process is the per-run session token
  (`crypto.randomBytes(32)`), written to the engine's stdin as one JSON line (never argv or env) and never
  sent to the renderer. The session token gives read/propose access, never owner authority.
- Owner approvals are ECDSA P-256 signatures made by the owner's Secure Enclave key through
  `<repo>/.venv/bin/obai-owner-key` (run only from main; macOS asks for Touch ID or the login password).
  Flow: main POSTs `/api/owner/statement` to get the exact bytes, the helper signs them, main POSTs the
  approval with `signature`. The engine rebuilds the statement and verifies the signature against the
  project's enrolled public key, so a stale or altered view is rejected and a compromised shell cannot approve.
- `window.obai` exposes only `api`, `approveDesign`, `approveGroup`, `ownerKeyInfo`, `createOwnerKey`,
  `enrollOwnerKey`, `info`, `i18n`, `smokeReport`. The generic `api()` forwards only GET `/api/health`, `/api/status`,
  `/api/proposals`, `/api/design`, `/api/review/terms/core`, `/api/owner/key`, `/api/jobs/JOB-<hex>`; POST
  `/api/example/open`, `/api/jobs/pipeline`. Everything else (all other `/api/owner/*`) is refused in main.
- Key file: `$OBAI_OWNER_KEY_FILE` or `~/Library/Application Support/OntologyBuilder/owner-key.json`.
  Smoke mode points it at a non-existent temp path and never calls `sign` or `create`.

## Not verified by automation
The real Secure Enclave prompts, key creation, enrolment and approvals (owner only). Manual check:
1. `scripts/setup.sh` (builds the helper), then `npm start`; click "Open example".
2. Owner key card: click "Create owner key" (no prompt). This Mac's fingerprint appears.
3. Click "Enrol this Mac's key": Touch ID; the enrolled fingerprint appears and "Match" says yes.
4. Click "Approve design (Touch ID)"; cancel once (error `owner_cancelled`, nothing changes), then approve.
5. Click "Approve group (Touch ID)"; the table empties.
6. Click "Build, check, release"; the verify result should show signatures checked 2 / valid 2.
Packaging, signing, and notarization are out of scope.
