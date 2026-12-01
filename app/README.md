# OntologyBuilder AI desktop shell (increment A)

Electron + plain TypeScript shell around the local Python engine, with a left navigation of nine screens
(keyboard-operable; arrow keys move between entries). The UI language (EN/FR, Settings or the header button) is independent
of content editing: ORSD, CQ question and design title text is always edited side by side, EN | FR. The choice is kept in
`<workspace>/ui-settings.json`; main accepts only `en` or `fr`, and uses English if the file is missing or unusable.

## Screens
1. **Overview**: status checklist (including requirements and CQs accepted), owner-key card, pipeline button and results.
2. **Requirements**: ORSD editor (decision, consumer, use cases, requirements, languages, excluded questions), revisions
   with draft/accepted status and findings, owner "Accept revision N"; CQ editor (question EN|FR, query, oracle, scenarios and
   bindings as validated JSON, fixtures add/remove). Saving writes a draft; drafts are not used by checks or releases until the
   owner accepts them (shown as "pending draft").
3. **Sources**: registration (Add file, Add folder through native dialogs opened by the main process; Add URL with a "lead only"
   option; rights, confidential and authority asked each time, rights default `unknown`), the source table (status, rights,
   permissions, duplicates, notes), the source report in separate groups with consequence and action (needs-OCR, changed or
   missing, leads, inaccessible, revised, duplicates, moved, stale evidence), "Confirm move to keep SRC-xxx" for a possible move,
   plus the pinned imports and baseline inventory.
4. **Design**: revisions with status, rendered document, edit = fork a new draft revision (title EN|FR, sections, decisions and
   trace as validated JSON), diff of two revisions, owner "Approve design".
5. **Build / Review** (increment D), five views:
   - *Inbox*: paged and filtered proposals (status, group, kind, text, changes requested, sort, counts), a detail pane (label and
     definition EN | FR side by side, saved as a new revision; evidence anchors that open the source in Sources; notes: comment,
     grade, request changes, recommend, named but unsigned and shown as "unverified name"; split, merge, revision diff), owner
     "Reject…" and "Deprecate…" (signed), and the group approval table as before. Keyboard: j/k or arrows, Enter, x, c, e, r, ?
     (never while typing in a field).
   - *Graph* (own SVG, layered; status colours, external nodes dashed; click or Enter opens the term) and *Tree* (collapsible).
   - *Pending changes* (new and changed proposals; compare with the latest release).
   - *Workbooks*: export (save dialog in main; internal or external audience), import (open dialog in main), imports list, per-row
     outcomes (valid, stale, duplicate, invalid, no action, with the reason) and owner "Apply valid rows…" with row selection.
   - Conflict recovery: a banner for files edited outside the app ("Review and accept" shows the preview, then reconciles; if a
     file is unreadable it says to fix or restore it, e.g. with git); a stale revision reloads the screen and says why.
6. **Quality**: gate checks (blocking ones highlighted), CQ scenarios, trace matrix with findings.
7. **Publish** (increment E): publication metadata form (licence preset or custom IRI and name, creators with ORCID IRI, title and
   description EN | FR, keywords; a release fails with policy_denied until licence and creators are set, and the pipeline error links to
   the form), the pipeline and releases list, then per release: "Open docs (EN/FR)" (opened by main from the project's releases folder
   only), "Prepare publication" (commit, files, withheld files, or the leak list), "Publish to a folder…" and "Push to a local Git
   repository…" (the folder comes from a native dialog; the owner signs this exact release and destination, then main submits with the
   returned authorization; Retry resumes; "needs a new authorization" when the authorization no longer applies), the remote panel
   (GitHub, Zenodo, w3id: prepared only, with the .htaccess rules and a copy button) and "Verify as a consumer…" (main runs the
   engine's `obai publish verify`).
8. **Settings**: Backup (save dialog; include-private checkbox with a warning), Restore (zip and empty folder from dialogs, then
   "Open the restored project" restarts the engine on it); UI language, owner-key card, engine and shell version, and **Providers**: per provider LOCAL/CLOUD badge, model,
   base URL (saved through the engine), key present or the terminal command to set it (keys are never entered in the app),
   Probe, and the default provider (last used, or pinned).
9. **Runs**: provider, model, budget and optional price; **Plan** shows what would be sent and what is withheld and why, data
   classes, estimate and budget cap; **Run** starts it and polls progress; cancel, resume, result summary (passages, usage, cost with
   basis and price source, failures, findings); run history with origin labels; comparison reports (read-only; reviewer precision
   stays pending); prompt registry. A paid cloud run first asks the owner to sign this exact plan and budget.

## Run
```
cd app
npm install
npm run build        # tsc + copy html/css/i18n into out/
npm start            # build, then launch the app
npm run smoke        # headless-ish self test, writes out/smoke.json (or $OBAI_SMOKE_OUT), 60 s timeout
# approvals chain with the software stand-in signer (no Touch ID):
OBAI_SMOKE=1 OBAI_SMOKE_APPROVALS=1 OBAI_OWNER_KEY_HELPER=<repo>/tools/testing/soft-owner-key npx --no-install electron .
npm run i18n-check   # en.json and fr.json must have the same keys, and every literal key used by the renderer must exist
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
- `window.obai` exposes only `api`, `approveDesign`, `approveGroup`, `acceptOrsd`, `acceptCq`, `ownerKeyInfo`, `createOwnerKey`,
  `enrollOwnerKey`, `info`, `i18n`, `smokeReport`. The generic `api()` forwards only these, with tight patterns:
  GET `/api/health`, `/status`, `/proposals`, `/design`, `/review/terms/core`, `/owner/key`, `/orsd`, `/orsd/<n>`, `/cqs`,
  `/cqs/CQ-<id>/<n>`, `/design/<id>/<n>`, `/design/<id>/diff?a=<n>&b=<n>`, `/trace`, `/quality`, `/releases`, `/imports`,
  `/imports/<id>/inventory`, `/sources`, `/providers`, `/providers/<id>/probe` (six known ids), `/runs`, `/prompts`,
  `/reports/compare`, `/jobs/JOB-<hex>`; POST `/jobs/pipeline`, `/orsd`, `/cqs`, `/design`, `/design/fork`, `/runs/plan`,
  `/providers/default`, `/providers/<id>/configure`, `/runs/RUN-<n>/cancel`. Source registration and run starts are not forwarded:
  `registerSource` (main opens the dialog, so the renderer never supplies a path), `confirmSourceMove` (main remembers the file) and
  `startRun` (main re-plans; a plan with a price needs a fresh owner signature of that plan and budget in the same call) build their
  own bodies. `newProject`, `openProject`, `openRecent`, `openExample` and `openRestored` are not forwarded either: main opens the
  dialog, or looks up an id in its own list (`<workspace>/recent-projects.json`), and reloads the page after each change of project.
  Everything else, in particular every other `/api/owner/*` route, is refused in main (`path_not_allowed`). Owner decisions
  (accept ORSD / CQ, approve design / group, enrol) exist only as dedicated IPC handlers that sign with the owner's key.
- Key file: `$OBAI_OWNER_KEY_FILE` or `~/Library/Application Support/OntologyBuilder/owner-key.json`.
  Smoke mode points it at a non-existent temp path and never calls `sign` or `create`.

## Accessibility (increment F)
In smoke mode only, main injects `node_modules/axe-core/axe.min.js` (dev dependency, never packaged or loaded in a normal run) and runs it
(wcag2a, wcag2aa, wcag21a, wcag21aa, best-practice) on every screen in EN and FR, the review detail/graph/tree/pending/workbooks views and
the help, split, merge, reject and deprecate dialogs. `a11y` in the smoke JSON lists violations per screen and language; any critical or
serious one fails the smoke. Two further checks: every Tab-reachable element has a visible focus style (outline or box-shadow, SVG graph
nodes by stroke), and `html[lang]` follows the UI language. The page is light-only, so there is no dark-mode pass. The smoke time limit is
300 s because the pass adds about 40 axe runs.

## Smoke (projects, 0.1.64)
`projects` in the smoke JSON runs last, because each switch reloads the page. Main replaces the native dialogs. The page's own buttons
create two projects with the same revisions, start them with the forms, and switch between them, the example and a folder that is not a
project. It checks for leaked drafts (with a control), the question asked before leaving, and that choosing the open project keeps its draft.
Since 0.1.66 it also measures the New project form (default size and 600 px, EN and FR): buttons, error and the field in use must be in
view and on top, and the fields must overflow (control). It then sets the language with both controls; after each choice, a page reload
must show the saved language.

## Warnings (0.1.69)
`/api/health` also says whether a run or a build is at work (`working`) and which other kinds of program use the open project
(`also_used_by`). The page asks every 5 seconds, and again before each guarded action. `whenIdle` asks before a screen change, a refresh,
a backup or a review of outside changes during work; `warnThen` and `leaveThen(…, warning)` warn before the macOS dialogs of Restore,
Backup and Open project. Main removes Reload from the View menu. `projects.warnings` in the smoke JSON presses the real buttons, and
main then starts and kills a real agent server on the open project.

## Add a term (0.1.73)
"Add a term…" in Build / Review (`screens8.ts`) sends `POST /api/terms`. It lists passages with `GET /api/sources/SRC-n/passages`, and main
forwards only its exact form (`offset`, `limit` and `q`). `POST /api/proposals`, which is less strict, is forwarded only in the smoke check.
`projects.add_term` in the smoke JSON uses the real form on the example project, and `term_form_default` and `term_form_small` measure it.

## Problems before an approval, and evidence (0.1.74)
`GET /api/review/terms/core` gives the group's `problems`. `problemList` (`screens8.ts`) shows each one with its way out, and Approve is not
available until none is left. "Add evidence…" sends `POST /api/proposals/P-n/evidence`; both forms use the same list of passages.
In the smoke JSON, `projects.problems` goes through a whole repair with the real buttons, and `evidence_form_default` and
`evidence_form_small` measure the form. In the approvals smoke, `problems_then_approved` counts the signatures asked for.

## Which term a button acts on (0.1.75)
In a term's detail, every button except Merge acts on the term shown. It keeps the term it was drawn with, even if a filter hides it or
another term is loading. Reject in the list bar and the `r` key use the ticked rows, or else the row with the cursor. Merge always uses the
ticked rows. Since 0.1.82, a tick counts only while its row is in the list (`ticked`, `projects.ticks` in the smoke JSON;
`ticks_sign_nothing` checks that no signature was asked for). In the smoke JSON, `projects.detail` covers this with the real buttons. In the approvals smoke it also signs one rejection and
one deprecation, and `projects.detail_signatures` checks that exactly two signatures were asked for (none in the plain smoke).

## Focus in the smoke (0.1.76)
The smoke window is hidden, so both smokes, development and packaged, emulate page focus. Without it, focus events are not sent and
the forms do not bring the field in use into view. `focus_emulated` in the smoke JSON is `true`, or the reason why it did not work (the
smoke then fails).

## A source's authority (0.1.78)
`GET /api/sources` includes the authority. In the Sources table it is a button that opens a small window, which sends
`POST /api/sources/SRC-n/authority` with the project revision that was shown. The window closes only after the screen is drawn again, so that
the next one does not start from old data. In the smoke JSON, `projects.authority` covers this with the real buttons, and
`projects.authority_signs_nothing` checks that no signature was asked for.

## Where the page goes after a button (0.1.80)
`moveTo` (`screens6.ts`) moves the page and the focus: to a term's detail or the text to complete, or, after a change made from the list of
problems, to that list (or the approval digest when no problem is left). It never gives a button the focus. In the smoke JSON,
`projects.problems` checks where the page and the focus are.

## Messages (0.1.81)
`#messages` holds the error, the notice, the conflict and the warning about work, in that order. It is sticky and takes at most 45% of the
window's height. `layoutMessages` writes its height to `--messages`, for the menu's position and the page's `scroll-padding-top`.
`setError` also writes to the `.dialog-message` of the open window, and shows its buttons with it. In the accessibility results, `gaps` is the
space above the buttons of each window (at least 8 px), and `gap_control` is the same measure without it. In the smoke JSON, `projects.messages_default` and `messages_small` (600 px)
cover this; `messages_sign_nothing` checks that no signature was asked for, and `messages_with_key` that Reject was tried in the approvals smoke.

## Answers after a window was closed (0.1.85)
`showRefusal` (`core.ts`) shows a form's refusal in its window, or on the page if the window was closed before the answer. While a term is being
sent (`termSending`, `screens8.ts`), "Add a term…" waits for the answer before it opens the form. The term, evidence and authority forms send
through `sendForm`, so that `projects.late` in the smoke JSON can hold made-up answers back; `late_signs_nothing` checks that no signature was
asked for. `refused_after_closing` covers New project with the engine's real refusal.

## Problems before an approval, and double clicks (0.1.91)
`problemList` (`screens8.ts`) has a button for each new problem: `mismatch` ("Save it again"), `language`, `translation` and `character` in
another language than English or French ("Remove this text", which sends `null` for that language). `repair` sends all of them once.
`saveVersion` and `openImport` keep their flag outside the window, because the window is drawn again. In the smoke JSON:
`publish_form.version.double_click`, and held answers in `projects.vocabulary`.

## Links and imported vocabularies (0.1.90)
`openLinks` (`screens8.ts`) changes the links of the term its button was drawn with, through `POST /api/proposals/<id>/links`. `linkSelects` is
shared with "Add a term…": live proposals first, then the terms from `GET /api/imports/terms`. `openImport` asks main
(`obai:import-vocabulary`) to open the native dialog; `POST /api/imports` is not forwarded from the page. In the smoke JSON:
`projects.links`, `links_deprecated` (approvals smoke), `links_sign_nothing` and `vocabulary`.

## Wide tables, and texts in the interface language (0.1.88)
`table()` (`core.ts`) puts each table in a `.tablewrap`. `tableFocus` makes it reachable with Tab only while it scrolls: after each draw, and
when a size changes. `errorText` and `findingText` give the engine's messages that the app can say in the interface language; every other one
keeps the engine's text. In the smoke JSON: `projects.width_default`, `width_868`, `width_661` (`scrolled` lists where a table scrolls),
`words`, `menu_names` and `settings_folder_kept`.

## Next release version, and the button after a failed build (0.1.87)
`versionCard` (`screens7.ts`) sets the version through `POST /api/version`, which the engine refuses while a run or a build is at work.
`pipelineCard` chooses its button only from the error's `details` (`metadata`, `safeguards` or `version`). `goTo` shows a part of a screen and
gives the focus to a field or to the title, never to a button. In the smoke JSON: `publish_form.version`, `publish_form.links`,
`approvals.publish.version` and `approvals.release_after_deprecation`.

## Smoke (increment E)
Plain smoke: the metadata form path (fill the form, save, read back), the policy_denied link to the form, docs path checks, the panels.
A release needs accepted requirements and approvals, so the release-dependent steps run in the approvals smoke, driven from main after
the pipeline: prepare, remote panel and rules, docs, authorize and submit to a folder and to a bare Git repository with a tag (created
in main with `git init --bare` in the temp workspace, smoke only; dialogs are fixed paths in smoke mode), and consumer verify.

## Smoke (increment D)
`review` in the smoke JSON covers: inbox paging (page size 2, distinct pages) and filters (status, text), adding a note, keyboard
(j, Enter, x, k, `?`, and that j does nothing while typing), graph and tree rendering, the pending view, workbook export (internal and
external), import of a reviewer's filled copy with per-row outcomes, backup and restore, the conflict banner, and the settings buttons.
In smoke mode the file dialogs are replaced by fixed files in the temp workspace, and main fills one row of the exported workbook with
the engine's openpyxl (smoke only). With `OBAI_SMOKE_APPROVALS` the stand-in signer also signs one workbook apply and one reject.

## Smoke
Also: lists the six providers, plans the `recorded` provider (planned > 0) and starts a recorded run through `startRun`, waiting for the
job to reach `merged`; the bridge must refuse `POST /api/runs` and `/api/sources/file|root|url`. Smoke sets `OBAI_SETTINGS_FILE` to the
temp workspace so the real provider settings are never touched, and never opens a dialog or a cloud connection.

Renders all eight screens (`screens_rendered`, `render_errors`), switches to French, checks the bridge refuses
`/api/owner/decide`, `/statement`, `/enroll`, `/design/approve` and path-traversal variants, and does one ORSD draft round-trip
(save via the bridge, expect status `draft`, revision 2). With `OBAI_SMOKE_APPROVALS` the draft round-trip is skipped
(`draft_roundtrip.skipped`): a new ORSD draft would move the accepted-ORSD basis the example design was built on, and the signed
chain accepts the latest ORSD revision. In that mode the screens are rendered again after the pipeline has run, so releases,
quality and trace are drawn with real data (`approvals.after_chain_screens`). Smoke never calls `sign` unless the stand-in
helper is given.

## Not verified by automation
The real Secure Enclave prompts, key creation, enrolment and approvals (owner only). Manual check:
1. `scripts/setup.sh` (builds the helper), then `npm start`; click "Open example".
2. Owner key card: click "Create owner key" (no prompt). This Mac's fingerprint appears.
3. Click "Enrol this Mac's key": Touch ID; the enrolled fingerprint appears and "Match" says yes.
4. Requirements: edit a text in EN and FR side by side, "Save draft": a new revision appears as draft, with the note that
   drafts are unused until accepted. "Accept revision N" (Touch ID); do the same for the CQ (edit the question, scenarios JSON
   with a deliberate syntax error should be refused before saving).
5. Design: view a revision, change the title, "Save as new draft revision", compare the two revisions, then
   "Approve design (Touch ID)"; cancel once (error `owner_cancelled`, nothing changes), then approve.
6. Build / Review: "Approve group (Touch ID)"; the table empties.
7. Overview or Publish: "Build, check, release"; Quality shows the gate and trace; the verify result lists the signatures
   checked and valid, and Publish shows the release with its approvals.
8. Sources: "Add file…" with rights `unknown`, then re-add with `reusable`; move a registered file, add it from its new place and use
   "Confirm move to keep SRC-xxx". Providers (Settings): probe a local server, change a model, pin a default. Runs: Plan then Run with
   a local model; for a cloud provider enter a budget, Plan, Run, and expect the Touch ID sheet naming the model, cap and plan digest;
   cancelling it starts nothing.
9. Keyboard: Tab to the navigation, move with the arrow keys, Enter opens a screen; all buttons and fields are reachable by Tab.
Packaging, signing, and notarization are out of scope.
