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
- The session token and owner secret are generated in the main process (`crypto.randomBytes(32)`),
  written to the engine's stdin as one JSON line (never argv or env), and never reach the renderer.
- `window.obai` (preload) exposes only `api`, `approveDesign`, `approveGroup`, `info`, `i18n`, `smokeReport`.
  Main forwards only: GET `/api/health`, `/api/status`, `/api/proposals`, `/api/design`,
  `/api/review/terms/core`, `/api/jobs/JOB-<hex>`; POST `/api/example/open`, `/api/jobs/pipeline`.
  Everything else is refused in main (`path_not_allowed`).
- Approvals: main requires `canPromptTouchID()` and a successful `promptTouchID(reason)`; only then does it
  call the owner endpoints with `X-Obai-Owner-Proof`. The group approval sends exactly the members shown, so a
  stale view is rejected by the engine (409 conflict). Without Touch ID the user gets an error pointing to
  `obai design approve ODS-001` / `obai review approve terms/core`.

## Not verified by automation
The real Touch ID prompt and the approval click (owner only). Manual check:
1. `npm start`, click "Open example". The data-origin banner shows; no fixture badge (the example opened from the app is a normal project that you approve yourself).
2. Click "Approve design (Touch ID)": the macOS Touch ID sheet names ODS-001 and the first 8 digest chars.
   Cancel once (an error `touch_id_denied` appears, nothing changes), then approve (status becomes "approved").
3. Click "Approve group (Touch ID)"; after Touch ID the table empties (members approved).
4. Click "Build, check, release" and watch the four steps; the CQ table and `ok` appear.
Packaging, signing, and notarization are out of scope.
