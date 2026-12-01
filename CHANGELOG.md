# Changelog

## 0.1.84 — 2026-12-01 — The fresh-Mac test no longer hides a failed screen check
- **The fresh-Mac test reads each file's own result** (BACKLOG 96). Before, the step `app-launch` passed as soon as any part of `smoke.json` was ok. The final decision is now in `scripts/vm_verdict.py`. Every expected step must be there and ok, and so must the own result of `smoke.json`, `doctor.json`, `check.json` and `publish-verify.json`. A file is refused if it is missing, incomplete, from an earlier run, or (for `smoke.json` and `doctor.json`) from another version. A failure is shown with its reasons.
- In the test Mac, `app-launch` and `reasoner-checks` also read the file's own result, with macOS's `plutil`. With Gatekeeper, `app-launch` now waits for a complete `smoke.json`, not only for one that is not empty. Checked on this Mac only: **this version of the test has not been run in a VM yet.**
- Tried on the 8 reports kept: the three that hid a failure are refused, with the failed checks named. Four others pass. The report of 0.1.33 is refused only because it is older than one of the steps (`gatekeeper-not-tested`).
- **The smoke check no longer takes a closed window for the next one** (BACKLOG 97). A closed window stays in the page for a moment. The check now waits for a window that is really open (`windowOpen`) wherever it only waited for its name. In the "Add a term…" check, it also waits until the closed window has gone. If this check fails, it now records which windows were there and the form's error. The check that cancels leaving a project no longer depends on a fixed pause of 0.5 s.
- **Reproduced first:** when the removal of closed windows was delayed by 20 ms, only the "Add a term…" check failed, with exactly the two failures of the test Mac. At 50 ms and more, the form-size checks failed too. With the fix, the plain smoke check passes with delays of 20, 50, 400 and 1000 ms, and the approvals one with 400 ms (the pause above was fixed after a failure at 1000 ms). The delay was then removed. This fits the test Mac's failures, but does not prove what happened there.
- **Found while checking the app:** a form closed and opened again while its term is being sent keeps the old text (BACKLOG 98, open). The term is added only once, and nothing is signed.
- Tests: 37 new cases in `tests/test_vm_verdict.py`. The app's own screens and the engine are not changed, only the smoke check inside the app. No 0.1.84 app is built. 0.1.83 is notarized but not installed, and its test with Gatekeeper is not a pass. The installed app is 0.1.81.

## 0.1.83 — 2026-11-30 — The check before notarization understands an engine that is already notarized
- **`scripts/notarize.sh` no longer stops only because the engine program is already notarized** (BACKLOG 95, the owner's decision). It stopped on the 0.1.82 app, whose engine program is the same as in the notarized 0.1.81. Apple's `syspolicy_check` then leaves out the one warning that the script accepts, and gives only a generic refusal of the main program.
- **That refusal passes only if all of this is true:** it is the only finding, with the exact text, level, kind and exit code seen on 0.1.82; it is on the app's main program; the app's signature is valid; the engine program is already notarized; and Gatekeeper's answer is exactly "Unnotarized Developer ID", with the app's signing identity. If a condition is not met or cannot be checked (for example without a network), the script stops and says why. These conditions are checked only for this refusal.
- **Everything else is as before:** the one known warning passes, and any other answer stops the script before anything is sent. The checks of the signatures and of each program are unchanged. Apple does not document the generic refusal; its notary service still decides.
- Tried with real apps, with nothing uploaded. With 0.1.82, before the version changed, `notarize.sh --check` says "READY TO NOTARIZE". Through the same rule, 0.1.57, 0.1.59, 0.1.82 with another signing identity, and a copy of 0.1.82 with one byte added are refused. That copy passes before the change and after it is put back.
- Tests: 56 new cases in `tests/test_syspolicy_verdict.py` (75 in all), mostly refusals. An engine that is not notarized, most of Gatekeeper's other answers, and a tool that cannot run were tried only with stand-ins for macOS's tools, not with real apps.
- The app and the engine are not changed. The 0.1.82 app was not notarized. The installed app is still 0.1.81.
- **The signed 0.1.83 app is built, and the owner notarized it on 2026-12-01** (last point). Its packaged check passed four times out of four. Its engine program has the same CDHash as in the notarized 0.1.81, so `notarize.sh --check` used the new rule ("expected answer … BACKLOG 95") and says "READY TO NOTARIZE". Compared with the 0.1.82 app, it has the same files and modes. The differences are the version and the hash of `app.asar`, the order of the entries in `base_library.zip` (their content is the same), and the new signatures. Of the 188 programs, 136 have the same bytes, 45 keep their CDHash (as `codesign` shows them, only the signing time differs, and for some the signature size), and the 7 of the Electron shell have another CDHash. In `app.asar`, the version and the SHA-256 values were set aside for this comparison. It opens in an isolated test folder, shows version 0.1.83, and opens the example. The 89 and 94 fixes were not tried again in it by hand. It passes the fresh-Mac test without Gatekeeper (17 steps, on 2026-12-01, before the notarization).
- **Apple accepted the 0.1.83 app and its disk image.** The script went through the new rule before the upload, so this is the first app notarized with it. Both tickets were attached. The script then stopped at its first last check, without "NOTARIZED AND STAPLED": `stapler validate` on the app timed out (error 68, BACKLOG 80). Nothing was sent again. Repeated by hand, this check failed once more the same way, then passed. The checks that the script had not reached also pass: the disk image's ticket, `syspolicy_check distribution`, and `spctl` on the app and the disk image. The files of the app in the zip, its ticket included, are those of the notarized app. The app is not installed.
- **The fresh-Mac test with Gatekeeper is not a pass for 0.1.83** (2026-12-01), although it printed "PASSED" (20 steps). The Gatekeeper steps are good: the un-notarized 0.1.59 is refused, and 0.1.83, marked as downloaded, is accepted as notarized and opens. But the app's screen check failed in the "Add a term…" form ("the form closes" and "a name in use is refused"), and the step `app-launch` accepted it anyway (BACKLOG 96). The likely cause is in the check itself, but this is not proven (BACKLOG 97). In the test without Gatekeeper, the screen check really passed. Two earlier tests hid a failed screen check in the same way: 0.1.76 with Gatekeeper and 0.1.81 without it. Their notes below are corrected.

## 0.1.82 — 2026-11-30 — Only the ticked rows that are shown count
- **In Build / Review, a tick counts only while its row is in the list** (BACKLOG 89). Before, Reject in the list bar and the `r` key also included ticked rows that a filter or another page had hidden, while Merge left them out. Now Reject, `r`, Merge and the count all use the same rows.
- **Ticks are now removed when their row leaves the list:** after a filter, another page, a change to the term, or a button that opens another term (it filters the list). They do not come back on their own, so rows can no longer be ticked across several pages. A text next to the count says how many were unticked. Scrolling the list keeps the ticks.
- **If no tick is left, Reject in the list bar and `r` use the row with the cursor, as before.** The window lists its terms: read them before you sign.
- **A tick made with the mouse now updates the count, Merge and Reject at once.** Nothing is drawn again, so a note being typed is kept, and so are the focus and the list's position. The `x` key now does the same; before, it drew the screen again, and a note being typed was lost.
- **In windows, the buttons have space above them again, and stay in view with an error** (BACKLOG 94). In Split and Merge, they touched the field above since 0.1.81. An error could push a window's buttons partly out of view; the window now shows the error and the buttons. The long forms, which sign nothing, already had this space and do not change.
- Tests: the app's smoke check uses the real controls, in French: mouse ticks, `x`, filters, both page buttons, Merge and `r`. With the test key, it also uses Reject in the list bar. It first checks that each hidden row is really out of the list, and also tries a tick on a row that is not in the list. Nothing is changed or signed. At two window heights, the check with an error in Split first confirms that its buttons are out of view. The accessibility checks measure the space above the buttons of every window they open, in both languages (12 px or more). As a control, without this space, the measure sees 0 px in Split. The engine is not changed.
- The 0.1.82 app is built and signed, and its smoke check passed in 4 of 4 runs. **It cannot be notarized with the script yet:** `scripts/notarize.sh --check` stops (new BACKLOG 95). No fault was found in the app, and nothing was sent. A look at the app, in an isolated test folder, is recorded in BACKLOG 89 and 94. It is not notarized or installed. The notarized and installed app is 0.1.81, without these fixes.

## 0.1.81 — 2026-11-30 — Messages stay in view
- **Errors, confirmations and conflicts now stay at the top of the window when the page scrolls** (BACKLOG 67). Before, only the warning about work in progress did. After a save at the bottom of a long form, the confirmation could be far above the window, and an error could be missed.
- **They cover nothing you use.** Together they take at most 45% of the window's height, and scroll if they need more; the error comes first. The menu, a field that gets the focus and an opened term stay below them. In a small window with many messages, the menu scrolls too.
- **An error or a confirmation can be closed.** A conflict and a warning about work in progress stay for as long as they are true.
- **When a window is open, an error is also shown in it,** next to its buttons: Split, Merge, Reject, Deprecate, applying workbook rows and accepting outside changes. Before, Reject, Deprecate, applying rows and accepting changes showed it only on the page behind the window. This includes a cancelled Touch ID, which uses the same path as the other errors, but was not tried.
- **Each action that starts by clearing the last error now clears the last confirmation too,** so "saved" does not stand next to a new error. Those six windows now do this too, so an old error no longer stands next to their success.
- **In Requirements,** the two "Save draft" buttons now say what they save: "Save the ORSD draft" and, for example, "Save the draft of CQ-001". Their confirmations no longer repeat the sentence about drafts that is always shown on the screen.
- Tests: the app's smoke check runs in French at two window heights (the default, and 600 px). It checks that the top of the page is out of view, then uses the real buttons for both saves, an error and its Close button. It checks that nothing covers these messages. It also shows all four messages at once, with a list of 12 conflicts, and checks the menu, a field in use, an opened term and errors in windows. No signature is asked for. With the test key, it also tries Reject without a reason. The accessibility checks include all the messages together and an error in a window. These checks found that the menu could go under the messages in a small window: fixed before this version.
- The engine is not changed. No 0.1.80 app was built. The 0.1.81 app is built and signed, and its smoke check passed in 4 of 4 runs on this Mac. **Correction, 2026-12-01:** the fresh-Mac test without Gatekeeper printed "PASSED" (17 steps), but the app's screen check had failed in it, in the "Add a term…" form (BACKLOG 96 and 97). It passed in the test with Gatekeeper. A look at it, in an isolated test folder, is recorded in BACKLOG 67, 71, 91 and 92, and found 94 (open). The owner notarized it on 2026-11-30: Apple accepted the app and the disk image, and both tickets are valid. It also passes the fresh-Mac test with Gatekeeper (20 steps, on 2026-11-30): the un-notarized 0.1.59 is refused, and 0.1.81, marked as downloaded, is accepted as notarized and opens. A first run had stopped before testing anything, because the setting in the test Mac was not changed within 15 minutes. It is now the app installed on the owner's Mac, in place of 0.1.76 (an identical copy, accepted as notarized; not opened from there yet).

## 0.1.80 — 2026-11-30 — The page moves to the term that a button opens
- **"Open and complete" now shows the term** (BACKLOG 91), with the cursor in the text to complete. Before, the page stayed at the list of problems, at the bottom, so nothing seemed to happen.
- **"Open", the tree, the graph and a term that was just added** also move the page to the term's detail.
- **After "Remove this link" or "Add evidence…" in the list of problems, the page stays at the list**, where the remaining problems are. When none is left, it shows the approval digest, with Approve below it. After "Add evidence…" in a term's detail, it stays at the detail.
- **The focus moves with the page, but never to a button.** A key that is still held down could otherwise press it, and remove another link or ask for Touch ID. It goes to the text to complete, the detail, the list of problems or the approval digest. The detail now has an accessible name with its term.
- **Not changed:** messages can still be off-screen (BACKLOG 67). The notice after an added term or a removed link stays at the top of the page.
- Tests: the app's smoke check uses the real buttons, in French. It scrolls to the end of the page first. For "Open and complete", it also checks that the field to complete is out of view before the click. It then checks where the page and the focus are after "Open and complete", after changes from the list and from the detail, when no problem is left, and from the tree. "Open", the graph and a term that was just added use the same function as "Open and complete" and the tree, but their position is not checked separately. The engine is not changed.
- No 0.1.79 app was built. The notarized and installed app is 0.1.76, without 0.1.77 to 0.1.80.

## 0.1.79 — 2026-11-30 — The smoke check waits for the new Design screen
- **Only the smoke check changes** (BACKLOG 93); this code does not run in normal use. The first 0.1.78 build stopped at the packaged smoke check: in Design, the comparison of two revisions was not shown. It failed in 1 of 4 runs of the same app.
- **Cause:** after a new revision is saved, the old screen stays for a moment while the new one loads. The check could go on too early: it accepted that no revision was loaded yet, and the old Compare button was still there. Its click then did nothing.
- **Confirmed with two temporary controls,** with the Design screen's loading slowed by 400 ms. The old wait fails with exactly the same result, and the new one passes. An earlier control, which only checked more often, did not reproduce the failure. The check now waits until the new revision is loaded and can be chosen on screen. No other wait in the smoke check has this weakness.
- No 0.1.78 app is kept. The notarized and installed app is 0.1.76.

## 0.1.78 — 2026-11-30 — A source's authority can be seen and corrected
- **The Sources table now shows each source's authority**, next to its title (BACKLOG 92). Click it to correct it: choose the right value, then Save. This is how to correct a URL that was recorded as "secondary" by mistake before 0.1.77 (BACKLOG 71).
- **A correction changes only the authority and the note of the source's current revision.** The note keeps the old value. Earlier revisions, the content and the rights do not change. Nothing is signed or sent. A test shows that the owner's signature of the source rights still holds, and that a new source, as a control, does need a new one.
- **In the terminal:** `obai source list` shows the authority, and `obai source authority SRC-n --authority VALUE` corrects it. The value must be given. Adding a source without one still records "primary". Agents can see the authority, as before, but have no tool to change it.
- **"internal" can now be chosen too,** also when adding a source. It is in the specification and in the example project, but the app did not offer it. A correction accepts only primary, secondary, tertiary and internal. Another value, recorded earlier, is shown as it is, and the window then has nothing chosen in advance.
- **A correction is refused if the project has changed since the window was opened,** and the window explains what to do. It closes only once the screen is up to date. In a first version, the approvals smoke check opened the next window before the screen was up to date, and that correction was refused. Nothing wrong was saved.
- **Not changed:** adding a URL or a file again without a change in its content still keeps the recorded authority. The Sources table has one more column, and tables can already be too wide (BACKLOG 68).
- Tests: `tests/test_source_authority.py` (37 cases). The app's smoke check uses the real buttons, in French. It corrects a source and opens the next window without a pause, checks the refusals, and puts the value back. It also adds a URL as a lead, so nothing is fetched, and corrects it. It checks that no signature is asked for. The accessibility checks include the new window.
- No new app is built yet. The notarized and installed app is 0.1.76, without 0.1.77 and 0.1.78.

## 0.1.77 — 2026-11-30 — The authority chosen for a URL source is recorded
- **The authority chosen for a URL in Sources is now recorded** (BACKLOG 71). Before, every URL added in the app was recorded as "secondary": the app sent the choice, but the engine's `/api/sources/url` route did not pass it on. This also applied to leads. Files, folders and the terminal (`obai source url --authority`) were not affected. Without a choice, a URL is still "secondary".
- **What this value does today:** it is recorded in the source registry and shown to agents (`list_sources`). From the code, no check, release, publication or workbook uses it, and it is not part of what the owner signs.
- **Sources already recorded are not corrected** (new BACKLOG 92). Adding the same URL again with the same content, or a lead again as a lead, keeps the old value. A lead that is fetched takes the authority chosen at that time. The Sources screen and `obai source list` do not show the authority.
- Tests: 16 cases in `tests/test_corpus.py`, through the app's routes: the three choices for a lead, a fetched page (from a local test server), a file and a folder; no choice; a lead that is then fetched; and the sources that are not corrected.
- No new app is built yet. The notarized and installed app is 0.1.76, without this fix.

## 0.1.76 — 2026-11-30 — The packaged app's smoke check simulates a window in use
- **Only the smoke check changes** (BACKLOG 90); this code does not run in normal use. The first 0.1.75 build stopped at the packaged smoke check: in the "Add a term…" form, in French, two fields in use were not fully in view. It failed the same way in 4 runs.
- **Cause:** the smoke check's window is hidden, so Chromium sends no focus events, and the form uses one to bring the field in use into view. The development smoke check simulated a window in use, but the packaged one did not. This check of the form is from 0.1.73, and 0.1.75 was the first app built since 0.1.72. As a control, the development smoke check without the simulation fails on the same two fields.
- Both smoke checks now simulate it. If that does not work, the check fails and gives the reason (`focus_emulated`); before, this error was ignored. The form's check is not relaxed. A trial build of 0.1.75 with this change passed.
- The 0.1.76 app is built and signed, its smoke check passes, and it passes the fresh-Mac test without Gatekeeper (17 steps). The owner notarized it on 2026-11-30: Apple accepted the app and the disk image, and both tickets are valid. In the fresh-Mac test with Gatekeeper (on 2026-11-30), the un-notarized 0.1.59 is refused, and 0.1.76, marked as downloaded, is accepted as notarized and opens. **Correction, 2026-12-01:** that test printed "PASSED" (20 steps), but the app's screen check had failed in it, at the Design step (BACKLOG 96; the same step as in 93). It passed in the test without Gatekeeper. The owner changed the setting in the test Mac and clicked Open. It is now the app installed on the owner's Mac, in place of 0.1.72 (an identical copy, accepted as notarized; not opened from there yet). A look at the new app, in an isolated test folder, is recorded in BACKLOG 87 to 91 (91 is new and open).

## 0.1.75 — 2026-11-30 — The buttons of a term's detail act on the term shown
- **Reject, Split and Deprecate in a term's detail now act on the term shown** (BACKLOG 88). Before, they used the row with the cursor, which the `j` and `k` keys, a filter or another page can move or hide. Reject used the ticked rows first. Reject in the detail now ignores the ticked rows, and leaves the other ones ticked.
- **Save and the notes had a similar problem, found in the code:** for a short time after another term was opened, the old detail was still on screen, but these buttons already wrote to the new term. Each button now keeps the term it was drawn with. If several terms are opened quickly, the last one is shown, and a screen drawn while a term loads no longer mixes two terms.
- **The detail no longer depends on the list.** When a filter or another page hides its term, it still shows the name, status and group, and Deprecate stays available for an approved term.
- **Not changed:** Reject above the detail (in the list bar) and the `r` key still use the ticked rows, or else the row with the cursor. Merge still uses the ticked rows, also in the detail. Their windows list the terms: read them before you sign or merge. Two smaller points about ticked rows are the new BACKLOG 89.
- Tests: the app's smoke check uses the real buttons, in French. Most cases first check that the cursor, the ticked row or the term that is loading is another one. With the test key, it signs one rejection and one deprecation, checks that only the term shown changed, and that exactly two signatures were asked for. The engine is not changed.
- No new app is built yet. The notarized and installed app is still 0.1.72, without 0.1.73 to 0.1.75. With it, read the list in the Reject window before you sign, and check the term named in the Split and Deprecate windows.

## 0.1.74 — 2026-11-30 — Nothing incomplete is signed or approved
- **An approval that was accepted before can now be refused** (BACKLOG 87). A term could be approved, which creates its permanent address, and then block every release. Confirmed in temporary projects: a term without evidence or text in a project language, a class with a domain or range, or a link to a term of the wrong kind. Proposals from the terminal, agents or model runs could be like this. An empty name or empty text could even be released.
- **The check now comes before the signature.** Build / Review lists every problem of the group with its term, and Approve is not available until none is left. The engine refuses too, before it prepares anything to sign, so Touch ID does not open. It checks again when it approves. The terminal refuses before it asks for a confirmation. Nothing is recorded, and no address is created.
- **Three refusals that came after the signature now come before it, with the same error codes:** withheld text, a link to a term that is not approved or in the group (for example because it was rejected), and a link that no locked import declares. An unknown link gives a clear refusal, not a `KeyError`.
- **Ways out, in the app:** next to each problem, "Open and complete", "Add evidence…" or "Remove this link". An empty name or an unsupported type can only be rejected. Rejecting a proposal is always possible for the others; a term with a link to it then needs that link removed too.
- **"Add evidence…" also works for any live term.** It makes a new revision and signs nothing. This is how to repair a term that an earlier version approved without evidence: add evidence, then approve it again. Its address does not change. Text that you typed for that term and did not save yet is kept.
- **In the terminal:** `obai proposal evidence P-n --evidence SOURCE:BLOCK[:RELATION]` and `obai proposal revise P-n --clear parent|domain|range`.
- **Badly formed content is refused when it is proposed or changed:** an empty name, text that is not a list of languages, evidence without a passage or with an unknown role, and links of the wrong kind or to no term. An incomplete term can still be proposed and completed later. Only what is being changed is checked, so older content does not stop a repair.
- **This rule is less strict than the form "Add a term…" on purpose**, so that complete terms from model runs can still be approved: evidence that only gives context, a name with spaces, or a parent that a locked import declares. The demo projects have no problem. Model prompts, answers and how candidates are merged are not changed.
- A button that opens a term now clears all the filters of the list, because the group and type filters could still hide it. It also puts the cursor on that term, because Reject and Split act on the row with the cursor. With the keyboard, or after the list changes, the cursor can still be on another term than the one shown (new BACKLOG 88).
- **Not changed:** a term that was already deprecated without evidence still blocks releases and cannot be repaired. A rejected proposal's short name stays in use. A link to an imported vocabulary still cannot be added in the app (BACKLOG 77).
- Tests: `tests/test_complete.py` (74 cases). Most ways out are followed up to a passing check, including the repair of a term approved earlier without evidence. A new project whose recorded terms have external parents now also reaches a signed release with only the app's routes, after those links are removed. The app's smoke check goes through a whole repair with the real buttons, in French. With the test key, it also counts the signatures asked for: none for an incomplete group, and one after it is completed. It measures the new form at two window sizes and checks the accessibility of the form and of the list of problems.
- No new app is built yet. The notarized and installed app is still 0.1.72, without 0.1.73 and 0.1.74. With it, read each proposal before you approve its group.

## 0.1.73 — 2026-11-30 — Add a term by hand in the app
- **"Add a term…" in Build / Review** (BACKLOG 78). A new project can now get its first terms in the app, with no model, terminal or agent. The form takes the type (class or property), a short name, labels and definitions in English and French, optional links to this project's terms (a parent, and for a property a domain and a range), and passages from your sources as evidence. The term is only proposed: nothing is signed or sent, and you approve it with the other proposals. The new term opens after it is added, even if a filter would have hidden it. If you close the form, your text is kept until you open another project or quit the app.
- **A complete term only.** Before anything is written, the engine checks what a release needs (`obai/terms.py`): text in every project language, at least one supporting passage from a source that has not changed, a valid name that is not in use (also ignoring case), and links of the right kind to terms that are not rejected, superseded or deprecated. Tests in temporary projects showed why: a term without evidence or French text could be approved, which creates its permanent address, and then block every release.
- **Passages:** the form lists a source's passages, 10 at a time, with a search. Their text, headings and the search appear only if the source may be quoted in the project and is not confidential, the rule already used for workbooks. For other sources, including those with unknown rights, it shows only the numbers that say where each passage is. A source that is missing or has changed cannot be used. Only a pointer to a passage is saved, never its text.
- In the two long forms that sign nothing (Add a term and New project), the field in use is now always fully in view.
- **Not changed:** the app still cannot import a vocabulary or link a term to one (BACKLOG 77), or change a term's links or evidence after it is added. The terminal and agents can still propose an incomplete term (new BACKLOG 87).
- Tests: `tests/test_terms.py` (88 cases). For 16 rules, the same input is accepted the other way, as a control. One test takes a new project to a signed release with four terms added by hand, using only the app's routes, and with no run. The app's smoke check uses the real form, with both kinds of source, refusals, a double click and the text that is kept. It also measures the form in both languages at two window sizes and checks its accessibility.
- No new app is built yet. The notarized app is still 0.1.72, without this change.

## 0.1.72 — 2026-11-30 — Queries, quality rules and publication formats cannot use the network
- **Security fix.** Content that can come from someone else could contact a server (BACKLOG 86). Reproduced with made-up data and a stub server on this Mac, before the fix:
  - A competency-question query with SPARQL `SERVICE` contacted the server, and one form of it sent data. From the code, this could happen during quality checks, when comparing releases, with the queries of an import, and when verifying a release or a publication.
  - In hand-written SHACL rules, a SPARQL target with `SERVICE` sent data, and a SPARQL rule contacted the server.
  - JSON-LD with an `@context` made rdflib contact a server, or read another file on this Mac, and part of that file was then in the parsed data. This was shown with rdflib directly. From the code, `obai publish verify` and the app's verify button read a publication's JSON-LD the same way, but report only whether the data matches.
  It affects every earlier version, including the notarized 0.1.65. Until you use a newer app, use only your own projects, and do not verify a release or a publication that comes from someone else, in the app or in the terminal.
- **These steps now run in a separate helper, with the network denied by macOS's sandbox** (`obai/offline.py`). Name lookup (DNS) is denied too: an automated test checks that macOS's lookup service cannot be reached, and a lookup of a public name, without project data, failed in both sandboxes when tried by hand. The helper checks this itself and does nothing otherwise. The sandbox also denies all file writing, and reading files in the home folder, on other disks and in temporary folders, except the program's own. If OntologyBuilder already runs inside a sandbox that denies the network, only the network is guaranteed. Each task has a 300-second limit, and each query, set of shapes or format comparison now starts a process (about 0.1 s in development, not measured in a packaged app), so checks are slower. There is no way to run these steps without the helper.
- **Clear refusals come first.** A query or SHACL rule that uses `SERVICE` is not run, and neither is JSON-LD with an `@context` (OntologyBuilder never writes one). The report says why. Ordinary uses of the word, such as `?service` or `ex:Service`, still work. Without these text checks, the tests still contact nothing: the sandbox alone stops the request.
- **What did not run never counts as passed.** This includes a scenario that expects an error, a comparison (reported as breaking), and SHACL checks, which now fail or say "not run". Before, some SHACL rules that could not be applied crashed the check.
- `obai doctor` also checks the helper.
- Tests: `tests/test_offline.py` (77 cases), with controls that show that the stub and the file reads are seen. The packaged 0.1.65 engine starts in this sandbox; the helper itself has not run in a packaged engine yet.
- No new app is built yet. The notarized app is still 0.1.65, without the changes in 0.1.66 to 0.1.72.

## 0.1.71 — 2026-11-30 — Links in a publication's pages never look outside it
- **Security fix, the rest of BACKLOG 85.** `obai publish verify`, and the same check in the app's Publish screen, looked for the files that a publication's documentation pages link to, also outside its folder. With a crafted page, the report showed whether a file existed elsewhere on this Mac, but not its content. Reproduced before the fix.
- Such a link is now reported as leading outside the publication, without looking for the file. The answer is the same whether the file exists or not. Links between the publication's own folders still work.
- Tests: 3 more cases in `tests/test_release_names.py`. One shows that a tampered previous release stops both the comparison and the next release.
- No new app is built yet. The notarized app is still 0.1.65, without the changes in 0.1.66 to 0.1.71.

## 0.1.70 — 2026-11-30 — The names in a release's records never lead outside its folder
- **Security fix.** A release or a publication names some of its own files (fixtures, imports, checksums). With a crafted one, such a name could lead outside its folder, and that file was read (BACKLOG 85). It was more serious than first noted: `obai release verify` and `obai publish verify` **showed the text** of an outside Turtle file in their report, because the bundle's own query chose what to return. This was reproduced with made-up text before the fix. Comparing with a release also read such files, but did not show their text in the cases tested. It affects every earlier version, including the notarized 0.1.65. Until you use a newer app, do not verify a release or a publication that comes from someone else, and compare releases only in your own projects.
- A name that is absolute, contains `..`, goes through a link, or is not a file name is now refused before its file is read. A comparison with such a release, or preparing a release after it, stops with an error. Verification stops, reports the reason, and gives no scenario results; `WITHHELD.json` cannot hide the reason.
- Verification also refuses any link inside the folder (Git's own `.git` folder is not read). The folder you choose can itself be reached through a link.
- BACKLOG 85 is now fixed, not only covered by the 0.1.69 warnings. The warnings stay. 83 and 84 are still closed by warnings only.
- Tests: `tests/test_release_names.py` (32 cases), with controls for real releases, comparisons and a folder reached through a link.
- No new app is built yet. The notarized app is still 0.1.65, without the changes in 0.1.66 to 0.1.70.

## 0.1.69 — 2026-11-30 — Warnings before actions that can go wrong
By the owner's decision, BACKLOG 83, 84 and 85 are closed with these warnings. **Their causes are not fixed.** The warnings inform; they never block anything.
- **The same project in two places:** a banner in the app says when another window of the app, the terminal or an agent is also using the open project. It stays in view while you scroll. A terminal command warns on stderr (stdout does not change). An agent gets the warning in each tool reply, after the JSON result. While one of them uses a project, it holds a lock on a small file in `.obai`, separate from the write lock. The system releases it when the program ends, also after a crash.
- **During a run or a build:** a banner says what to avoid. Changing screen, refreshing, following a link to a source, making a backup or reviewing outside changes asks first. The question is asked once for screens and once for files until the work ends, so a run can still be cancelled easily. Reload and Force Reload are gone from the View menu, because they skipped these questions and the one about unsaved work.
- **Other people's projects:** before its macOS dialog opens, Open project says to open only your own projects, and Restore to restore only your own backups. Making a backup says not to share it if you received the project from someone else. `obai backup create` and `restore` print the same kind of warning on stderr. In all these questions, the safe button has the focus.
- **Limits:** no warning does not prove that nobody else is using the project. Versions before 0.1.69, direct edits (an editor or git) and folders that cannot be written to are not seen, and the banner checks every 5 seconds. Reading within a screen (filters, pages) and saving during work are not stopped; the work banner covers saving, not filters or pages. A recent project, the example, or a project used in the terminal or by an agent opens without the "only your own" warning, so a release comparison there has no warning of its own.
- Tests: `tests/test_sessions.py` (14 cases), including a killed program. The app's smoke check presses the real buttons, with controls for when nothing must be asked. It starts a real agent server on the open project and kills it, and it checks the accessibility of the banner and each question in English and French.
- No new app is built yet. The notarized app is still 0.1.65, without the changes in 0.1.66 to 0.1.69.

## 0.1.68 — 2026-11-30 — Opening a project no longer disturbs a change that is being written
- **Data safety fix.** Opening a project finishes or removes an interrupted change. It did this without the project's lock, so it could also do it to a change that another thread or program was still writing (BACKLOG 76). The app opens the project for each request, so this could happen while a run or a build was writing, or when the same project was used in the app and in the terminal. Before the fix, tests made the write fail at two chosen moments, from another thread and from another process, and also with ordinary repeated openings and no pause. From the code, a change could also be left half written. It affects every earlier version, including the notarized 0.1.65.
- An interrupted change is now recovered only with the lock. If its writer is gone, the system has released the lock, and the next opening recovers the change as before. If the lock is taken, opening leaves the change alone and does not wait. Without an interrupted change, opening neither takes the lock nor creates its file.
- Links are now checked before the lock file is opened. Before, from the code (not reproduced on the old version), a write could open, or create, a file outside the project if `.obai` or its lock file had been replaced by a link while the project was open.
- **Still open:** while a change is being written, the check for outside changes can report false ones (BACKLOG 83), and a page can briefly mix old and new information (BACKLOG 84). Until you use an app with this fix, do not use the same project in the app and in the terminal, or with an agent, at the same time.
- Tests: `tests/test_open_while_writing.py` (13 cases). Controls show that recovering at the paused moments does break the write.
- No new app is built yet. The notarized app is still 0.1.65, without the changes in 0.1.66 to 0.1.68.

## 0.1.67 — 2026-11-30 — A link never brings another file into a backup, a release or a publication
- **Security fix.** A backup included the content of any file that a link in the project pointed to (BACKLOG 75). With a crafted project, a backup that you then shared could contain another file from your Mac. A link inside the project could also put its private files in a backup made without them. Both were reproduced with made-up text before the fix. The preview of outside changes also read linked files. It affects every earlier version, including the notarized 0.1.65. Until you use a newer app, do not share a backup of a project that you received from someone else.
- **Links are never followed in a project, wherever they lead.** A backup is refused if the project contains a link (except in `.obai`, `release-staging` and `meta/txn`, which are never backed up), because leaving it out could silently lose part of the project. A link among the files that OntologyBuilder tracks also stops writes, and it cannot be accepted as an outside change. The message names the link and says what to do. This also applies to links made by other tools, such as a Python environment kept inside the project folder: move them out. OntologyBuilder itself never creates links; the five test projects checked contain none.
- The same rule now covers the other places that read a project folder directly: competency questions and their fixtures, quality rules, prompts, run records, reports, comparisons with a release (links only: see BACKLOG 85 for file names in the release's own records), and the files of a release or publication. A path that goes through a link is refused even when the link stays inside the project. Pipes and sockets are left out of backups and of outside-change checks, so they are never read there.
- **Limits:** a hard link cannot be told apart from an ordinary file. It cannot arrive in a backup or a clone, but another program on this Mac could make one. The source files that you register still stay outside the project, and are read from there.
- Tests: `tests/test_links.py` (34 cases). Every trap is built in a temporary folder, and controls cover a normal backup and restore, and a normal release.

## 0.1.66 — 2026-11-30 — The app remembers its language, and the New project buttons stay in view
- **Language:** the language you choose, with the header button or in Settings, is kept when the app is closed and opened again (BACKLOG 81). Before, the app always started in English. It is saved on this Mac in the app's workspace (`ui-settings.json`), never in a project. If nothing is saved, or the file cannot be used, the app starts in English.
- **New project:** only the fields scroll now, so the buttons and any error message stay in view (BACKLOG 82). Before, with a project open, "Choose the folder and create…" was partly cut off at the default window size. The cursor is now in the first field even when the form scrolls. In a very low window (480 px or less), the whole form still scrolls. The other dialogs have not changed: in those that sign a decision, the button stays after what is signed.
- Tests: the app's smoke check uses both language controls, reloads the page after each choice (it reads the saved file again, as at a new start), and checks that nothing else saves the language and that other values and a damaged file are handled. It also measures the New project form in French and English, at the default window size and at 600 px, with the fields confirmed to overflow. It uses its own temporary workspace, so the real setting is never read or changed.
- No new app is built yet. The notarized app is still 0.1.65, without these two changes.

## 0.1.65 — 2026-11-29 — The check before notarization accepts one known warning
- `scripts/notarize.sh` stopped before uploading the 0.1.64 app (BACKLOG 79). Apple's `syspolicy_check` exits with an error even for a warning, and it gives one for every build that is not notarized yet: the engine's program is in Resources. In 0.1.61 this step was tried only on 0.1.60 after its notarization, when the tool reports nothing. Apple accepted 0.1.60 with its programs in the same places.
- `scripts/syspolicy_verdict.py` now reads the tool's JSON answer. Only that exact warning, for that file, passes. Any other finding, an unexpected exit code, or an answer that cannot be read stops the upload. With the tool's real answers, 0.1.64 passes and the rejected 0.1.59 is still stopped.
- Tests: `tests/test_syspolicy_verdict.py` (19 cases). Nothing was uploaded.
- The app and the engine have not changed since 0.1.64, except for the version number.

## 0.1.64 — 2026-11-29 — Create and open your own projects in the app
- **New project, Open project and recent projects** are on the Overview screen (BACKLOG 73). Before, the app could open only the example, or a backup it had just restored. A project opened before can be reopened in one click, also after a restart. The open project's name and folder are shown on every screen.
- **An empty project can now be started in the app:** the first requirements (ORSD), new competency questions, and the first design. Before, these screens had no way to begin. Designs, and a question's scenarios and bindings, are still written as JSON, and the query in SPARQL. External vocabularies can still be imported only in the terminal (BACKLOG 77). Terms come only from a model run, the terminal or an agent: the app cannot add one by hand (BACKLOG 78).
- **Folders:** you choose them in macOS dialogs, or from the app's own list of recent projects. The page never sends a path. A new project goes only into a new or empty folder that is not inside another project, so no existing file is replaced, and it is never a fixture. If access to a folder is refused, the message says so.
- **Switching:** the other project is checked and opened before it replaces the open one, so a failure changes nothing. It is refused while a run or a build is working. After each switch, the main process reloads the whole page and clears what it remembered about the previous project, so an unsaved draft cannot be saved into another project. The app therefore asks before it leaves an open project, and choosing the project that is already open keeps its unsaved work. The example and restored projects use the same steps; opening a restored project no longer restarts the engine.
- Tests: `tests/test_projects.py` (31 cases), including a new project taken to a signed release with only the app's routes, and a signature that does not count in another project. The app's smoke check now creates two projects with the same revisions, switches between them with the real buttons, and looks for leaked drafts, with a control. It also checks every screen and its accessibility on an empty project.
- No new app is built yet. The notarized app is still 0.1.60, without this change or the security fix in 0.1.63.

## 0.1.63 — 2026-11-29 — Opening a project never changes files outside it
- **Security fix.** Opening a project finishes any interrupted change found in `meta/txn`. The paths listed there were not checked, so a crafted project folder or backup could write outside the project when it was opened or restored. A link in place of `meta/txn` could also make the engine delete folders elsewhere, and a link inside `.obai` could make it write to another file. It affects every earlier version (BACKLOG 74). Until you use 0.1.63, open and restore only projects and backups that you made.
- Every path of an interrupted change is now checked before its first file moves, and a manifest that is not a list of paths is refused.
- A project is refused if `project.yaml`, `meta`, `meta/txn`, `.obai`, or anything directly in `.obai` or in an interrupted change is a link. This is checked when a project is opened and before each write.
- Tests: `tests/test_open_safety.py` (19 cases), with traps built only in temporary folders, plus controls for a normal interrupted change and a normal restore.

## 0.1.62 — 2026-11-29 — The cloud live run asks for the source-rights signature
- `scripts/live-run.sh cloud` now runs `obai safeguards sign` after your key is enrolled and before the paid run is planned (BACKLOG 72). Since 0.1.56 a cloud run needs your signature on the source rights, but the script never asked for it, so on a new project the run would have been refused before anything was sent to the model. The step asks nothing when the rights, quality rules and migration notes are already signed as they are.
- A new project now needs three signatures: your key, the source rights, and this run. The US$1 cap and the authorization of the exact plan are unchanged.
- Tests: the order of the steps in the script, with a control, and the same project steps with a software test key and a stub server. The script itself was not run, and no model was called.
- `docs/handoff/increment-C-checkpoint.md` lists the new step, and BACKLOG 30 separates its paid checks from its free ones.
- The engine's code is unchanged, and no new app is built. The notarized app is still 0.1.60.

## 0.1.61 — 2026-11-29 — Gatekeeper tested on a notarized build; Apple's own check before upload
- **0.1.60 is notarized.** Apple accepted its app and its disk image on 2026-11-29, and both are stapled. This version changes only scripts and documents; no new app is built.
- `scripts/vm-install-test.sh --gatekeeper` now opens the VM in a window and waits for the owner to choose "App Store & Known Developers", Apple's default, and to click Open if macOS asks. After `spctl --global-enable`, the VM allows only App Store apps and refuses every Developer ID app, notarized or not. No `spctl` option that was tried could change this on macOS 26. If the setting is not changed in time, the result is NOT RUN, never a pass (BACKLOG 64).
- `OBAI_VM_CONTROL_ZIP` adds a control: an un-notarized build that must be refused under the same setting. The first launch now comes before any other program in the app is run, and must succeed.
- Result on 2026-11-29: the un-notarized 0.1.59 is refused; 0.1.60, marked as downloaded, is accepted ("Notarized Developer ID"), opens, and passes the whole journey (20 steps).
- `scripts/notarize.sh` also runs Apple's `syspolicy_check`: `notary-submission` before the upload (it refuses 0.1.59 and accepts 0.1.60), and `distribution` after stapling.

## 0.1.60 — 2026-11-29 — The Python framework is signed as a whole; every signature is checked before upload
- Apple rejected the 0.1.59 zip when it was submitted for notarization. The likely cause, to be confirmed with Apple's log: the signature of the library inside the bundled `Python.framework` is not valid on its own. PyInstaller signs it as a single file, but in a framework the resources must be sealed too. `scripts/package-app.sh` now signs the framework as a whole (BACKLOG 66).
- `scripts/preflight-notarize.sh`, which `scripts/notarize.sh` runs before uploading, now verifies each program's signature on its own and refuses `get-task-allow`. As a control, it fails on the rejected 0.1.59 app and names the library. Verifying the whole app did not find this.
- `scripts/notarize.sh` tries to staple up to five times, because Apple's ticket can be late after "Accepted" (BACKLOG 65).
- The engine's code is unchanged.

## 0.1.59 — 2026-11-29 — Notarization checks, and a real Gatekeeper test
- `scripts/notarize.sh` now checks everything it can before the first upload: the version, the signatures, the identity and the pre-flight. `--check` does only that and sends nothing. Before, it found no signing identity, so it would have stopped after the first upload, when signing the disk image (BACKLOG 63). It now also requires Apple's answer to be "Accepted" for both uploads, validates both staples, and gives the command that shows Apple's reasons. No upload has been made.
- `scripts/vm-install-test.sh --gatekeeper` is for a notarized build (BACKLOG 64). In the throwaway VM, it turns Gatekeeper on, marks the app as downloaded, and requires macOS to accept it as notarized. The VM image has Gatekeeper off, so the old step always passed. As a control, the un-notarized 0.1.57 app is rejected. The first launch is never waited for longer than 120 s: if macOS wants someone to click Open, the step fails and says so. Without the option, the result says that Gatekeeper was not tested.
- Security report: a verdict for each of the 37 advisories in ROBOT's and WIDOCO's libraries, with the evidence and its limits (BACKLOG 61). None was found to be reachable, which is not a proof.

## 0.1.58 — 2026-11-29 — ROBOT and WIDOCO run only with the network denied
- ROBOT and WIDOCO now run through one function, `engine/obai/javarun.py`, always in a macOS sandbox with all network access denied (BACKLOG 61, 62). Before, ROBOT had no sandbox. WIDOCO had one, but ran again without it when it could not be nested, or when its error text contained "sandbox_apply". This matters because WIDOCO tries to open addresses that an ontology names: in a control without the sandbox, it reached a local test server.
- A sandbox cannot be nested in a different one. The tool then runs only if the caller's sandbox already denies the network, which is checked without sending anything. Only `sandbox-exec`'s own exact message leads to this check. Otherwise nothing runs, and the gate and the documentation report `not_run` with the reason, which blocks a release.
- Both tools also refuse Java deserialization (they ran without it), get a fixed environment (no `JAVA_TOOL_OPTIONS` or `JDK_JAVA_OPTIONS` from the caller), and use their own working folder for temporary files.
- Tests: `tests/test_javarun.py` (12 cases), with controls and local connections only.

## 0.1.57 — 2026-11-29 — Moving the owner key to a new Mac
- An owner key can now hand over to a new key, for a planned move to a new Mac (BACKLOG 12). Both keys sign the same `owner.handover` statement, bound to the project, the current key, the new key and the current history. From then on only the new key decides, and everything the old key signed before stays valid. The event raises the project to schema 5.
- **How:** copy the project to the new Mac. There, run `obai owner create-key`, then `obai --project DIR owner handover-request FILE`. On the old Mac, run `obai --project DIR owner handover-approve FILE`, check that it shows the new Mac's fingerprint, and sign. Then copy the project back to the new Mac and work only there. A change to the history in between needs a new request. This is command line only.
- **A lost key cannot be replaced:** any path without the old key would let someone bypass the owner's signature. The scripted fixture owner cannot hand over, a key is never used twice, and enrolment stays closed. An older copy of the project that does not have the handover still accepts the old key.
- After a handover, releases also carry the key history in `approvals/approvals.json`. `obai release verify` checks each handover's two signatures, and each approval against the key in force at that point. Versions before 0.1.57 cannot verify these releases. Without a handover, releases and earlier signatures are unchanged.
- Tests: `tests/test_handover.py` (10 cases), with software keys in place of the Secure Enclave, including two copies of a project at real terminal prompts and nine tampered releases. Not tried on two real Macs.

## 0.1.56 — 2026-11-29 — One owner signature for source rights, quality rules and migration notes
- One owner signature (`safeguards.accept`, Touch ID or password) covers the project's source rights, its quality rules (`shapes/*.ttl`) and its migration notes, as they are at that moment (BACKLOG 18, 19, 31). Before, any process of the same user could edit these files and accept its own edit.
- **What it covers.** For every acquired source revision: the SHA-256 of its content, its title, rights, confidential flag and permissions. For every rule and note: its SHA-256. New content or a new source never inherits rights signed for something else.
- **When it is needed.** A cloud run and preparing a publication need the rights as signed; a release needs all three. A cloud run is refused before the owner is asked to authorize it, and again before anything is sent. The release check comes after the migration-note check, so one signature at the end is enough; a change during the release stops it. Local runs need none, nor does a part that is empty and was never signed.
- **Existing projects:** nothing is trusted without a signature, so each project with sources needs one signature before its next cloud run, release or publication. This includes the benchmark workspace. Signing changes no plan, corpus digest or frozen benchmark file.
- **How:** `obai safeguards show` and `obai safeguards sign`, or Quality → Safeguards in the app. Both show every source with its rights, every rule and note, and what changed since the last signature. Accept outside edits first (`obai reconcile`).
- The signed content stays in the private event log and never goes into a release. Statements for existing decisions are byte-identical, so earlier signatures stay valid. The first such signature raises the project to schema 4, and 0.1.55 and earlier, including the packaged 0.1.33 app, then refuse to open it.
- The demos, the fixture owner, the interactive demo and the app's approvals smoke include the new step. The fresh-Mac journey gets it through `demo.sh`, but has not been run.
- Tests: `tests/test_safeguards.py` (20), and the affected tests, including signing at a real terminal prompt and through the app's API with a stand-in signer.

## 0.1.55 — 2026-11-29 — The use of a paid-run authorization is recorded in the project
- Before a paid run sends anything, its authorization is recorded in a tracked file, `runs/claims/EV-nnnn.yaml` (BACKLOG 34). Deleting `private/run-cache/`, or copying the project without it, no longer makes an authorization usable again.
- If a run's private state is missing, its authorization is refused, because its spending is unknown. A claimed run ID is never reused. Runs started before this version are still recognised by their private state.
- The claim is a normal write: a paid run is refused, before anything is sent, if files changed outside OntologyBuilder are waiting for review, if a claim is damaged, or if the expected revision is out of date.
- Limit: a same-user process that accepts its own edit (`obai reconcile --accept`), or edits the spending in the private state, can still get around this. Set a spending limit on the provider account too.
- Tests: `tests/test_run_hardening.py` (7 new cases).

## 0.1.54 — 2026-11-29 — A release stops when the inferred comparison cannot finish
- Fixed (since 0.1.47): a release went ahead when the inferred comparison with its parent was not run, timed out or failed. A breaking change could be missed, and the bundle could depend on how fast the Mac was. The release is now blocked, as by the quality gate, and the message says how to allow more time. The app's quick comparison still does not run the reasoner.
- Test: `tests/test_releases.py` (1 new).

## 0.1.53 — 2026-11-29 — Java 17.0.21.1, pinned
- The Java runtime now comes from a pinned JDK: Azul Zulu 17.0.21.1 (2026-11-17), in `tools/java.lock` with Azul's published SHA-256. `scripts/jdk.sh` downloads it once (about 192 MB, approved by the owner), checks it every time, and builds the runtime from it (BACKLOG 35). The Java installed on the Mac is not used for packaging, and is never changed.
- `scripts/package-app.sh` builds its runtime from the pinned JDK. `scripts/jdk.sh jre .tools/jre` gives development and the checks the same runtime; without it, an installed Java 17 is still used.
- The packaged app has not been rebuilt: 0.1.33 still has Java 17.0.1.

## 0.1.52 — 2026-11-29 — Leak scans: ordinary long words no longer block
- The release and publication scans no longer forbid ordinary long words ("cybersecurity", "organisation") because a restricted source uses them. Confirmed first with made-up text: both example sentences were blocked. By the owner's decision, a run of 12 or more characters is now forbidden only if it has a digit or a hyphen, or is all capitals (BACKLOG 60). Copied paragraphs and longer sentences are forbidden as before.
- **This narrows a security check:** an ordinary-looking secret word of 12 or more letters is no longer caught by itself.
- Tests: `tests/test_run_hardening.py` (6 new cases).

## 0.1.51 — 2026-11-29 — Known advisories in the bundled Java libraries
- `scripts/scan_jars.py` lists the Java libraries inside the pinned ROBOT and WIDOCO jars. With `--osv`, it looks them up in OSV, sending only public library names and versions (BACKLOG 48).
- Results in `docs/security/java-libraries-2026-11-29.md`: 36 matches in ROBOT 1.9.11 (1 critical, 14 high) and 1 in WIDOCO 1.4.26 (high). A match means the library version is affected, not that OntologyBuilder can reach the flaw, which is not analysed. Both jars were the latest releases, so they are unchanged (BACKLOG 61).
- Test: `tests/test_known_limits.py` now shows that a deleted event is detected as an outside edit, with or without `.obai/` (BACKLOG 17).
- Backlog: items 5, 9, 20 and half of 29 closed with their evidence; 7 closed as by design.

## 0.1.50 — 2026-11-29 — Pitfall scan
- New check `QA-PITFALL-01` (BACKLOG 6, specification §"Pitfall scan"): properties with no domain or range (inherited ones count), classes not connected to any other term, hierarchies that loop, and two terms of the same kind with the same label. It covers only this project's terms that are not deprecated, and runs offline; the OOPS! web service is never called.
- It is a warning and never blocks a release. When it finds something, its status shows as "fail" with the severity "warning". Its result is added to quality reports and to the manifests of new releases. Missing labels and definitions stay errors (QA-SHACL-02). Missing disjointness is not checked, because terms cannot declare it yet.
- In the demo it reports one property left open on purpose ("mentions resource").
- Tests: `tests/test_quality.py` (11 new cases).

## 0.1.49 — 2026-11-29 — The smoke check uses the requirements and design forms
- Test only: the app's smoke check now works through the requirements and design forms (BACKLOG 25). In five fields, JSON that does not parse is refused and nothing is saved. A competency-question draft is edited in French, saved and reopened. A design is forked, then compared with the revision it came from, and the changed section is shown.
- Accepting a question stays in the approvals smoke, which uses the stand-in signer.

## 0.1.48 — 2026-11-29 — Term tables written by the build
- `obai build` now also writes `ontology/tables/classes.tsv`, `properties.tsv` and `labels.tsv`: the approved terms, for reading and for git diffs (BACKLOG 4). They are output only. Proposals and signed approvals stay the only source, nothing reads the tables back, and the next build replaces any change made by hand. They are not part of release bundles, so bundles are unchanged.
- The specification (D5) puts these tables under `src/`. They are in `ontology/` because `src/` holds authoritative files, where a build rewriting them would look like an outside edit.
- Tests: `tests/test_editing.py` (1 new).

## 0.1.47 — 2026-11-29 — Compatibility report: inferred changes and shapes
- The compatibility report of a release now includes inferred changes (BACKLOG 21). HermiT classifies the parent and the new release, each with the imports it ships, and the named superclasses, superproperties and equivalents of every released term are compared. A gained or lost one is breaking, unless it only shows where a new term sits (additive). An import that moves a term in the hierarchy is now seen: before, the report could say "none".
- **A release that was not breaking before can now need a migration note**, when only its inferences changed.
- Generated shapes are compared constraint by constraint. They apply only to the ontology's own terms, never to consumer data, so a change is editorial.
- If the reasoner cannot run, times out or fails, the report says so (`inferred`, `scope`) and the classification rests on the rest. Each check uses the project's reasoner time limit (0.1.42). Not compared: other consequences, hand-written shapes, and the app's quick comparison with the latest release, which does not run the reasoner and says so in its `scope` field.
- Tests: `tests/test_releases.py` (7 new), including a consequence only the reasoner finds.

## 0.1.46 — 2026-11-29 — Leak scans: refuse when a source cannot be read, and read escaped text
- Fixed: preparing a publication now refuses when a restricted source cannot be read, as a release already did. Before, the publication scan dropped that error and continued without scanning for restricted text (BACKLOG 58).
- The release and publication scans now also read each file with its HTML/XML entities decoded, and with its JSON/Turtle escapes decoded, so an escaped character no longer hides restricted text (BACKLOG 44). The checks on the text as stored are unchanged. Text escaped twice, paraphrases and very short strings are still not caught.
- Tests: `tests/test_run_hardening.py` (6 new cases).

## 0.1.45 — 2026-11-29 — Documentation pages: no draft banner, and a correct French label
- The generated pages no longer carry WIDOCO's "Ontology Specification Draft" banner. They now say "Ontology specification, version X" in English and « Spécification de l'ontologie, version X » in French. "Derniè re version" is now "Dernière version" (BACKLOG 41). Both are corrected after WIDOCO runs; the ontology itself is unchanged, and so are releases already made.
- Tests: `tests/test_publish.py` (1 extended).

## 0.1.44 — 2026-11-29 — Edits made outside the app: what changed, and detection without .obai/
- The preview of files changed outside OntologyBuilder (the app's window and `obai reconcile`) now shows what changed in each, up to 200 lines per file and 50 files (BACKLOG 37). To do this, the last content written or accepted is kept, compressed, in `.obai/last.sqlite`. That file is git-ignored and left out of backups, and it only serves this display: hashes still decide what changed. The differences are not written to the project's records. To discard an edit, restore the file yourself (for example with git).
- If `.obai/` is missing, changed or removed files are now detected when the project is next checked (BACKLOG 38). Each record in `meta/requests/` now holds the SHA-256 of the files it wrote or accepted. Still not detected while `.obai/` is missing: new files, files last written before 0.1.44, and a process that also edits the records. Signed decisions are checked as before. Releases and builds are unchanged.
- Fixed: if a competency question's query file had been deleted, the preview crashed. It now reports the accepted question as changed.
- Tests: `tests/test_ops.py` (9 new cases). The app's smoke check also confirms that its recovery window shows the change.

## 0.1.43 — 2026-11-29 — Copied text from restricted sources: a stronger check
- When candidates from a non-quotable source are merged, the check for copied text now ignores accents, punctuation, case and spacing, and also checks labels. A label is withheld only for 8 or more words in a row, because a short label is normally the passage's own term (BACKLOG 32).
- A term that still has withheld text in a label or definition can no longer be approved: the message names the fields to reword. Before, the `[withheld: …]` marker could be approved and released. Terms approved earlier are not rechecked.
- The check finds copying, not close paraphrases: those are still for the owner's review. It runs only when candidates are merged, so benchmark runs, which never merge, are unchanged.
- Tests: `tests/test_run_hardening.py` (8 new cases), including refusal to approve withheld text, then approval after rewording.

## 0.1.42 — 2026-11-29 — A reasoner time limit per project
- `obai reasoner-timeout set SECONDS` sets how long each reasoner or profile check may take on a project (10 to 7,200 s, kept in `project.yaml`); `show` gives the value in use. `OBAI_REASONER_TIMEOUT` still wins over it, and the default stays 120 s (BACKLOG 49). It is set from the command line only, not from the app.
- A check that runs out of time is still inconclusive, never a pass. Its message now says how to allow more time.
- Tests: `tests/test_quality.py` (1 new, 1 extended): order of the three settings, limits, the command, and the value passed to each ROBOT check. Not timed on a large ontology.

## 0.1.41 — 2026-11-29 — Password-protected PDFs are covered by a test
- Test only: a PDF that needs a password, built by the test itself, is registered as `encrypted`, with no passages, the reason shown and the file unchanged (BACKLOG 28). The test also opens the PDF with its password, to show the file is valid. `tests/test_corpus.py` (1 new).

## 0.1.40 — 2026-11-29 — URL sources connect only to a checked address
- URL sources: each connection resolves the host name once, refuses a non-public answer and connects to that address itself. A name that changes its answer after the check (DNS rebinding) can no longer make a request reach a private address; before, one GET could, and only its response was refused (BACKLOG 50). TLS still checks the certificate against the host name. The check on the connected address stays as a second line of defence.
- The check now also refuses shared addresses (100.64.0.0/10), IPv4 addresses written as IPv6 (`::ffff:127.0.0.1`), and names with even one non-public address. If a checked address does not answer, the next one is tried.
- URL fetching no longer uses proxies set in the environment: a proxy would resolve the name again, out of reach of the check.
- A URL whose server refuses the connection, times out or has a bad certificate is recorded as `inaccessible`; before, the error stopped the command.
- Tests: `tests/test_corpus.py` (14 new cases, replacing 1): a rebinding name sends no request, connections use the checked addresses and never the name, no proxy, refused addresses, and an unreachable URL.

## 0.1.39 — 2026-11-29 — An error body under HTTP 200 counts as unanswered
- An OpenAI-style server (oMLX, Ollama, LM Studio, OpenAI) that answers HTTP 200 with an `error` body and no answer is now recorded as unanswered, like a 5xx, with the server's own message. Before, it was recorded as a schema error, and repeated errors did not stop the run. After 5 such passages in a row the run stops as `interrupted`, and a resume retries them (BACKLOG 55).
- Only how the failure is recorded changes, and so when a run stops. The two attempts and the text sent, including the retry text, are the same, and an error followed by a good answer still succeeds.
- Tests: `tests/test_run_stops.py` (2 new), one of which compares the messages sent on both attempts. Stub servers only; not seen on a real server.

## 0.1.38 — 2026-11-29 — A cut-off answer is named as such
- When a passage's last answer stops at the output token limit, the recorded reason now says so ("gave no usable answer in two attempts: the last one was cut off at the output token limit") instead of "invalid JSON". It reads `finish_reason: length` from OpenAI-style servers (oMLX, Ollama, LM Studio, OpenAI) and `finishReason: MAX_TOKENS` from Gemini. Claude already reported it. Found on the owner's CRGO oMLX run (BACKLOG 56).
- Only the recorded reason changes. The limit (4,096 tokens), the two attempts and the text sent to the model, including the retry text, are the same, and a cut-off answer followed by a good one still succeeds, so benchmark runs stay comparable. Runs already finished keep their old message.
- The retry text still calls a cut-off answer invalid JSON. Changing it changes what the model receives, which can count as tuning and clear the benchmark's independence flag: BACKLOG 57, for the owner to decide.
- Tests: `tests/test_providers.py` (3 new, 5 cases): both attempts cut off on oMLX, OpenAI and Gemini stubs, with the retry text checked; a cut-off answer followed by a good one, then by one that is not JSON; the reason recorded by a run.

## 0.1.37 — 2026-11-28 — A stuck local call can no longer hang a run
- A call to a local server (oMLX, Ollama, LM Studio) now has a limit on its total time: 600 s, or `OBAI_LOCAL_CALL_TIMEOUT` seconds for a slow model. The old 300 s timeout restarted with every byte received, and oMLX sends a space every 10 s while a call is open. When oMLX unloaded the model during a call, the call never ended. Found on the owner's CRGO oMLX run, which stopped making progress at 3,421 of 7,517 passages.
- A call past the limit is closed and counts as unanswered: the run goes on to the next passage, stops as `interrupted` after 5 in a row, and a resume retries those passages. The message points at the model, not the network. The limit is checked as bytes arrive; a server that sends nothing still meets the 300 s read timeout, so one call can take up to 900 s by default.
- Cloud calls are unchanged. The plan digest does not include the app version, so a run started on an earlier version resumes on this one.
- Tests: `tests/test_run_stops.py` (3 new): a stub that sends spaces and no answer, one stuck call followed by good ones, and a slow answer after spaces.

## 0.1.36 — 2026-11-28 — Benchmark report leaves out runs that did no work
- A run with no passage done and no candidate (every call failed, or it stopped before its first passage) is no longer a row of `benchmark/report.md` or `public-metrics.json`, and is never compared with another run. It is named under the table ("Left out, no passage done: …") and in `skipped_runs`. Found on the CRGO benchmark: the first run's 7,517 failed calls appeared as a completed run, and the provider-agreement line compared the Haiku run against it (jaccard 0.0).
- Test: `tests/test_benchmark.py` (6).

## 0.1.35 — 2026-11-27 — Apache-2.0 licence; repository published
- The owner chose Apache-2.0 for the tool (BACKLOG 46, 8): `LICENSE` (the canonical text from apache.org) and `NOTICE` (copyright; third-party components downloaded at build time keep their own licences). Licence fields added to `app/package.json`, `app/package-lock.json` and `engine/pyproject.toml` (SPDX form, so the build floor is now setuptools 77).
- Before the first push, the whole history (44 commits) was scanned for keys, tokens, private keys, personal paths and addresses, private repository names and real project content: none found. The demo files are synthetic, and their embedded author is "OntologyBuilder fixture".
- README status: first live benchmark run in progress; pre-release, not notarized or distributed; usable for the owner's pilot projects.
- The repository is pushed to https://github.com/ITriskMgr/OntologyBuilder on the owner's instruction.

## 0.1.34 — 2026-11-27 — Runs stop on key and connection problems; resume fixes
Found on the owner's first CRGO benchmark run, where a key stored with a trailing space made every call fail and the run kept going through all 7,517 passages (nothing was sent or charged).
- Keys are trimmed when read from the Keychain. A key that is missing, or still holds a space, line break or non-ASCII character, is refused before the owner is asked to sign and before a run directory exists (`Provider.check_key`, called by `obai extract`, the API and `start_run`).
- A request that cannot be built (an HTTP header such as the key is malformed) is a configuration error: the run stops as `aborted` on the first passage, with a message that points at the key instead of "cannot reach".
- Unanswered calls (offline, the Mac asleep, rate limits, 5xx) are transient: after 5 in a row the run stops as `interrupted`, with the command to resume it. A model refusal or a schema error does not count.
- `--resume` names a run of this project: `RUN-ID` or an unknown run is refused before any prompt (CLI, API, `start_run(resume=True)`). A resume retries the failed passages with a fresh failure log; the earlier count is kept as `failures_before_resume`. Resume shows progress.
- `scripts/benchmark-run.sh resume` checks the run ID and enrols the owner key in the workspace before a paid resume, like `cloud`.
- Tests: `tests/test_run_stops.py` (11).

## 0.1.33 — 2026-11-27 — Smoke fix
- The approvals smoke waited only for the publication record before reading the remote panel and the rules text, which render afterwards; under load (two smokes at once) it read an empty panel. It now waits for both.

## 0.1.32 — 2026-11-27 — Increment F: review round before any benchmark run
- Alignment rules `align@2`: domain/range agreement of matched properties replaces hierarchy agreement (term-extraction@1 has no parent field, so class hierarchy is reported as not compared); recall per source family; rules and engine version recorded per run; the report refuses to compare runs aligned under different rules.
- `obai benchmark align` uses a unique request ID, so re-aligning a resumed run rewrites the result instead of replaying the old one. Every run writes a private `summary.json`, so unmerged runs show provider, model, status and passages done/planned in the report.
- `obai extract --resume RUN --budget-usd NEW` on a paid run asks for the owner's signed authorization of the new total cap (spending so far counts); `scripts/benchmark-run.sh resume RUN-ID NEW_TOTAL_CAP`.
- `obai benchmark init`: `--family PREFIX=NAME`, `--calibration`, `--disclosure`, `--refreeze` (only while no run exists).
- CRGO benchmark re-frozen before any run: the CRG Desktop guides document CRGO (about 78 mentions of CRGO each), so they are the calibration family and the book is the held-out family whose recall is the result; the disclosure is in the manifest and report (BACKLOG 51).
- Security note: the DNS-rebinding fix refuses the response from a private address; the request can still reach it (BACKLOG 50). The lock files cover all 72 installed packages, so the pip-audit result applies to the whole environment.
- Tests: CLI path init → extract --no-merge (cancelled) → align → resume → re-align → report; budget stop → resume under a new signed cap; alignment metrics for domain/range and families (`tests/test_benchmark.py`, 5).

## 0.1.31 — 2026-11-27 — Increment F, item 5: accessibility pass
- axe-core 4.14.0 (WCAG 2.0/2.1 A and AA plus best practice) runs in the development smoke on every screen in EN and FR, the review detail, graph, tree, pending and workbook views, and the help, split, merge, reject and deprecate dialogs (36 states in the plain smoke, 38 in the approvals smoke); any critical or serious violation fails the smoke. Also checked: a visible focus style on every Tab-reachable element, and `html[lang]` following the UI language.
- Fixed (Sonnet subagent): inbox list semantics (`aria-required-children`/`-parent` critical, `nested-interactive` serious), graph node names (`label-content-name-mismatch`), amber badge contrast (#9a4607), empty action-column headers. Result: 0 violations of any impact, 0 focus failures.
- axe-core is a dev dependency, injected only in the development smoke; the packaged app does not ship it and its smoke records the pass as skipped.
- `scripts/check.sh`: 164 engine tests and both smokes pass.

## 0.1.30 — 2026-11-27 — Increment F, items 1–4: benchmark harness, CRGO workspace, security review
- Benchmark harness (`benchmark.py`, `obai benchmark init|estimate|align|tune|report|show`, `obai extract --no-merge`): a reference slice extracted read-only from a hand-built ontology (labels, alternative labels, definitions, parents, domain/range, module, file SHA-256); frozen manifest (reference and corpus digests, prompt version and hash, independence flag, tuning log); runs never merge; alignment exact (labels EN/FR and alternative labels, case/accents/punctuation/plural folded) or close (trigram ≥ 0.78, MiniLM ≥ 0.85), same kind family; strict and lenient recall by kind, module and confidence band, alignment precision (automatic, not the reviewed precision), hierarchy agreement, French labels, one-to-many, missed terms; provider agreement; `report.md` and counts-only `public-metrics.json`. Datatype properties are reported but outside term-extraction@1's eligible set.
- CRGO benchmark workspace (`~/ClaudeCodeProjects/OntologyBuilder-benchmark/crgo`, outside the repository): reference CRGO 0.11.2 modules gov, core, measure, crg, iam read-only (146 classes, 135 object properties, 75 datatype properties, all with French labels; CRGO's working tree unchanged); corpus the owner's book (27 chapters) and CRG Desktop user guides EN/FR, 29 sources, 7,517 passages, rights quote-limited. Cloud estimate for Claude Haiku 5.5: upper bound US$16.33 (output reserved at the maximum per passage). `scripts/benchmark-run.sh estimate|local MODEL|cloud CAP|resume|report` for the owner's runs.
- Performance on the reference Mac (Apple M5 Max): reference extraction 0.09 s, corpus ingestion 0.23 s for 29 sources (3 MB); ELK 31 s and HermiT 66 s on CRGO 0.11.2's full import closure (606,159 axioms, 506 classes, 51,410 individuals) with the bundled Java.
- Security review (`docs/security/review-2026-11-27.md`): threat model and boundary review; pip-audit (74 pins) and npm audit clean; Electron 45.5.0 is the latest stable. Fixed: DNS rebinding could pass the private-address check for URL sources; the connected peer address is now checked on every request (`test_dns_rebinding_is_caught_at_the_connection`). Open: bundled Java outdated (BACKLOG 35), broad entitlements (47), Java jars unscanned (48), reasoner timeout for large ontologies (49).
- axe-core 4.14.0 added as an exact dev dependency for the accessibility pass.
- Tests: `tests/test_benchmark.py` (3).

## 0.1.29 — 2026-11-27 — Increment E: review round
- Public approvals carry only the decisions a release rests on (requirements, design, term approvals, deprecations). Rejections, workbook applications, run budgets and publication destinations (which hold local paths) stay in the private log; before this, one real signed publish to a folder under /Users would have blocked every later release at the leak scan (`test_a_signed_publication_never_leaks_into_later_releases`).
- A publication authorization is bound to the immutable release bundle, the publication tree and commit, the destination and a verifying event chain, not to the working graph: new approvals, a version bump or next-release metadata no longer void an existing release's authorization.
- Publication history: one repository (`private/publication/history.git`); each version's commit is the child of the previous version's, so a git destination fast-forwards `main`, tags are never moved, and pushing over unrelated history is refused.
- Folder destination is a web root: `<version>/` (never changed once published), `latest/` (replaced exactly, newest version only) and the generated `.htaccess`; a folder that is not empty and not an OntologyBuilder site is refused. Redirect rules match any version, and every redirect lands on a published file (the test follows them); `obai publish rules VERSION --site-base URL` and metadata `site_base` give absolute targets for w3id (`w3id/.htaccess` in the tree; the w3id row says when the site base is missing).
- Exposure scan: source file names need 8+ characters and are not generic (LICENSE.md, index.html…); pending names are checked as whole camel-case words only.
- CLI authorization summary shows the licence, approved terms, compatibility, excluded items and the parent commit (all bound through the publication digest).
- `obai doctor` checks WIDOCO; the app verifies `<site>/<version>`.
- Tests: `tests/test_publish.py` (14).

## 0.1.28 — 2026-11-27 — Increment E, items 6–7: Publish screen, publication without a git executable
- Publish screen (Sonnet subagent, `app/src/renderer/screens7.ts`): metadata form (licence presets or custom IRI, creators with ORCID, EN/FR title and description, keywords), "Open docs (EN/FR)" from inside the project's releases folder, prepare publication (commit, files, withheld, or the leak list), folder and local Git destinations through the owner decision "publish" (tag checkbox), receipts and retry, "needs a new authorization", remote panel (GitHub, Zenodo, w3id: prepared) with the .htaccess text, consumer verification. 681 i18n keys. The approvals smoke prepares, publishes to a folder and a bare repository with a tag, and verifies as a consumer.
- `gitlite.py`: publication writes Git objects itself (blob, tree, commit, refs), so a Mac without developer tools can publish; commit ids equal git's for the same files, author and date, and `git fsck --strict` accepts the result (`test_gitlite_commits_are_real_git_commits`). A new or empty git destination is initialised as a bare repository.
- WIDOCO inside an outer sandbox (the offline demo) runs without nesting its own; the docs detail says which.
- Governance annotation properties have French labels (the French docs list them in French).
- VM journey: consumer verification of the published folder and EN/FR documentation rendered by the system WebKit (Quick Look).
- BACKLOG 41–46.

## 0.1.27 — 2026-11-27 — Increment E, items 1–5: metadata, formats, bilingual docs, publication, local destinations
- Publication metadata (`docs.py`, `publication/metadata.yaml`, `obai publish metadata FILE`): licence (CC BY 4.0, CC0 1.0, CC BY-SA 4.0 or any https IRI with a name) and creators are required before a release; EN/FR title and description, keywords, optional ORCID. The ontology header carries `dcterms:license`, `dcterms:title`, `dcterms:description`, `dcterms:creator`, `vann:` prefix and namespace, and `owl:priorVersion`.
- Formats: RDF/XML, JSON-LD and N-Triples beside the canonical Turtle, written by deterministic serializers (rdflib's depend on the process hash seed) and checked to round-trip to the same graph.
- Documentation: WIDOCO 1.4.26 (pinned in `tools/widoco.lock`, Apache-2.0, 25.9 MB; downloaded by setup, bundled in the app) runs on the bundled Java with the network denied and writes EN and FR pages into the release (`docs/`). Output is normalised (release date instead of clock time, no WebVOWL, no remote images or scripts, the engine's serialisations), so rebuilds give the same bytes. A release is blocked if the docs are missing, fail, or would load anything remote.
- Publication (`publish.py`, `obai publish prepare|show|authorize|submit|verify|rules`): a fresh tree from the release with only allowlisted files (imports only under open licences; the rest listed in WITHHELD.json) plus CITATION.cff, .zenodo.json (DOI pending until assigned), LICENSE.md, RELEASE_NOTES.md and an Apache .htaccess; an exposure scan (local paths, user and host names, source paths and file names, restricted passage text, pending or rejected proposal names, review notes); a clean Git repository with a fixed author and date, so the same release gives the same commit on any Mac.
- Remote changes are owner decisions: signed `publication.authorize` binds version, commit, publication digest, approved-graph digest, destination and whether a tag may be made; a changed graph, commit, tree or destination invalidates it. States per destination with receipts per step; a retry resumes after the last good step. Destinations in this build: a local folder and a local bare Git repository. GitHub, Zenodo and w3id artefacts are prepared and checked; submitting to them is refused.
- Consumer verification (`obai publish verify DIR`): checksums, every format is the same graph, sample queries give the expected answers, both documentation languages present, offline and with working links. Redirect harness (`redirects.py`): interprets the generated .htaccess (content negotiation for HTML/Turtle/JSON-LD/RDF-XML/N-Triples, French by Accept-Language, stable, version-specific and term IRIs).
- `scripts/demo.sh` ends with a publication to a local folder and its verification; the fixture owner can authorize a publication (fixture projects only). Extension demo metadata.
- Tests: `tests/test_publish.py` (11).

## 0.1.26 — 2026-11-26 — Increment D: review round before the checkpoint
- Crash recovery records the files it rolls forward, so the next write after a crash is not refused as an external edit (the crash test now writes again after reopening).
- A workbook import record is bound by a recomputed digest: rows, comments or edits changed after import are refused in the report, the apply and the event check (`test_an_import_record_edited_after_import_is_refused`); a re-saved copy of an applied decision is a per-row duplicate (`test_an_applied_decision_resubmitted_in_a_new_file_is_a_duplicate`).
- External and non-quotable evidence in workbooks keeps only numeric locator parts.
- Index: incremental row updates after edits, notes, exports and imports (an owner decision still rebuilds); the index now follows every review record; one stat walk per call. Opening one proposal no longer computes every proposal's state. Benchmark at 50,000: overall p95 187 ms, page after a note 190 ms, open a proposal 3.7 ms (first index build 6.7 s).
- Owner-key helper built for macOS 26 (`-target arm64-apple-macos26.0`; the toolchain defaulted to macOS 28). `scripts/preflight-notarize.sh` checks every Mach-O file for the Developer ID, hardened runtime, timestamp and minimum OS, and archives for native code; `package-app.sh` runs it (0.1.26 build: 188 Mach-O files, 0 problems, no native code in archives). `notarize.sh` rebuilds the dmg from the stapled app. The VM test loads the helper.

## 0.1.25 — 2026-11-26 — Increment D, items 7–8: signed release build, fresh-Mac test
- Release build (`scripts/package-app.sh`): 800 MB app (zip 433 MB, dmg 463 MB), Apple silicon, `LSMinimumSystemVersion` 26.0. The frozen engine is signed by PyInstaller, the jlink'd Java runtime (49 MB) and the owner-key helper file by file, and the Electron shell by `@electron/osx-sign` (`app/scripts/sign_app.mjs`); all with the Developer ID, hardened runtime, Apple timestamp and `tools/packaging/entitlements.plist`. `codesign --verify --deep --strict` passes; Gatekeeper says "Unnotarized Developer ID" until the owner runs `scripts/notarize.sh PROFILE`.
- Fixed a packaging bug hidden since the B spike: electron-packager copied the frozen engine with its symlinks turned into absolute paths back into `build/`, so a packaged app worked only on the build Mac. The engine and runtime are now copied with `ditto`, and the build fails on any absolute symlink.
- The packaged smoke fills its test workbook with the frozen engine (`obai-engine fixture-owner fill-workbook`); `--reuse-engine` for faster retries.
- Fresh-Mac test (`scripts/vm-install-test.sh`): a throwaway clone of a clean macOS 26.6.2 VM (tart 2.42.0, Cirrus Labs vanilla image; no Java, developer tools or Homebrew) installs the signed zip, runs `doctor` (bundled Java, ROBOT, MiniLM, OCR all ok), completes the part 7 journey with the fixture owner (HermiT, ELK, DL profile, SHACL and CQs on the bundled Java), backs up and restores to identical Turtle, launches the app in the GUI session (screen smoke ok) and leaves no engine running: PASSED. The image has Gatekeeper disabled, so quarantine and notarization were not part of this run.
- BACKLOG 35–40.

## 0.1.24 — 2026-11-26 — Increment D, item 6: review screens; runtime bundling scripts
- Screens (Sonnet subagent, `app/src/renderer/screens6.ts` and others): paged inbox with filters, counts and sort; detail pane with side-by-side EN/FR editing independent of the UI language, evidence anchors that open the Sources screen at the locator, named reviewer notes ("unverified name"), split and merge dialogs, revision diff, pending changes and compare with the latest release; owner Reject… and Deprecate… through the owner-key decision; keyboard review (j/k, Enter, x, c, e, r, ?); SVG graph and collapsible tree; workbooks (export with audience, import with per-row outcomes, apply chosen valid rows as an owner decision); conflict banner with reconcile preview and accept, stale-revision reload; Settings backup (include-private warning) and restore. Paths come only from main-process dialogs; 611 i18n keys in EN and FR.
- Smokes: the plain smoke covers inbox paging and filters, notes, keyboard, graph, tree, pending, workbook export and import outcomes, backup and restore, evidence navigation, edit + diff, split, merge, stale reload and reconcile; the approvals smoke adds a signed workbook apply, reject and deprecate.
- Engine: `GET /api/proposals/{pid}` (revisions and anchors, no passage text); `obai doctor` (runtime diagnostics); `runtime.py` finds the bundled Java, ROBOT and MiniLM next to the frozen engine and verifies the model files against `tools/models.lock`; the frozen engine can run the fixture owner (`obai-engine fixture-owner`, fixture projects only); `scripts/demo.sh` accepts `OBAI_BIN` and `OBAI_EXAMPLES_DIR`.
- Packaging: `scripts/package-app.sh` (jlink'd Java runtime, ROBOT, MiniLM, frozen engine, Developer ID signing with hardened runtime and timestamp, zip and dmg, packaged smoke and doctor), `scripts/notarize.sh PROFILE` (owner step), `scripts/vm-install-test.sh` + `scripts/vm/guest-journey.sh` (fresh macOS 26 VM, tart).
- `scripts/check.sh` passes: 143 engine tests, demos, bundles, untouched sources, both smokes.

## 0.1.23 — 2026-11-26 — Increment D, items 4–5: views, inbox performance, interfaces
- Views (`views.py`): paged, filtered inbox from the SQLite index (status, group, kind, text, change requests, sort); graph (approved or preview scope; rejected and superseded left out; external parents shown); class and property tree with cycle reporting; field-level revision diff with evidence changes; pending changes against what is approved; asserted diff against a release.
- Index: label, note and change-request columns with indexes; freshness from file names, sizes and times (content integrity stays with the store); C YAML loader.
- Performance on the reference Mac (Mac17,11, 128 GB, macOS 27.2.1): 50,000 synthetic proposals, 30 runs × 6 query types, overall p95 139 ms (target 500 ms); first index build 6.1 s. `scripts/perf_inbox.py`, report in `workspace/perf/report.json`.
- CLI: `obai curate inbox|note|notes|split|merge|diff|reject|deprecate`, `obai workbook export|import|report|apply`, `obai reconcile [--accept]`, `obai backup create|restore`, `obai view graph|tree|release-diff`; owner decisions use the typed digest then Touch ID or password.
- API: inbox, notes, split, merge, diffs, graph, tree, workbook export/import/imports, reconcile, backup, restore; owner decision kinds reject, deprecate, apply. MCP: read-only inbox, graph, pending changes and review notes (no agent tool adds notes or decides).
- Tests: `tests/test_views.py` (3), `tests/test_api_review.py` (2).

## 0.1.22 — 2026-11-26 — Increment D, items 1–3: review actions, workbooks, conflict recovery, backup
- Review (`review.py`): named, unsigned reviewer notes (comment, grade, request changes, recommend); split and merge of not-yet-approved proposals with explicit identity records; owner-signed `proposal.reject` (an unchanged suggestion stays rejected) and `term.deprecate` (flagged with `owl:deprecated`, note, version and `dcterms:isReplacedBy`; IRI kept). New statuses: rejected, superseded, deprecated; change requests attach to the revision they were made on. `src/approvals.tsv` is regenerated from the event log after every owner decision.
- Workbooks (`workbooks.py`): XLSX export (hidden identity columns, drop-downs, internal or external audience; external packs quote only quotable and redistributable, non-confidential sources); import stages rows as valid, stale, duplicate, invalid or no-action without changing anything; re-importing a file is a no-op; owner-signed `workbook.apply` over the chosen valid rows turns edits into revisions, rejections into owner rejections and the rest into reviewer notes; every record names the workbook row.
- Conflict recovery (`store.py`, `ops.py`): the store remembers the hash of every authoritative file; a file changed outside OntologyBuilder stops the next write with the file list; `reconcile` previews (parses, revision hashes, event chain) and accepts valid changes as a new revision. A second writer still gets `stale_revision`.
- Backup and restore (`ops.py`): zip with a SHA-256 manifest, private evidence only on request and only for retained sources; restore verifies every hash, refuses unsafe paths, oversized archives and non-empty targets; a restored project rebuilds byte-identical Turtle.
- Tests: `tests/test_review.py` (7), `tests/test_ops.py` (6).

## 0.1.21 — 2026-11-26 — Increment C: second review round
- Resume under a fresh owner signature (the app signs again on every start) rebinds the run to the new authorization; the cap applies to the run's total spend, which carries over; every authorization the run used stays spent.
- Release leak scan fails closed: a restricted source whose text is not retained and whose original is gone blocks the release ("cannot scan"); URL leads (no text) pass.
- Echo guard widened: confidentiality read through `sources.is_confidential`; a short definition that appears whole in a non-quotable passage is withheld; unknown domain/range names from such passages are withheld in findings. The echo test now makes the model return a candidate for every passage with the passage as its definition.
- A reasoning-only answer aborts the run after the first call and says to pick a model without thinking or turn thinking off in the server.
- The Runs screen cancels the job's own run (no guessing from the run list).
- In-process CLI test: `obai providers probe ollama` with no model, then `obai extract --provider ollama` refused without a terminal or `--yes`, then merged with `--yes` (stub server).

## 0.1.20 — 2026-11-26 — Increment C: hardening after the final review
- A run authorization covers one run. The run claims its authorization event in its private state when it starts; a second run with the same event is refused before anything is sent; resuming the same run keeps working (`tests/test_run_hardening.py`).
- Model free text from non-quotable or confidential sources (candidate rationale, unresolved text and reason, a definition that copies 8 or more consecutive words of the passage) is replaced in tracked files (`runs/`, `src/proposals/`, `meta/requests/`) by a withheld marker with a hash; the full text stays in `private/run-cache/`. Failure messages are kept out of `runs/RUN-*.yaml` (private run state only). A planted canary echoed by the model now appears only under `private/`.
- A reasoning model that answers with thinking and no content fails that passage with "turn the model's thinking off or raise its output limit".
- A configuration error (HTTP 4xx other than 429, bad key, unknown model) aborts the run after the first call instead of failing every passage; status `aborted`.
- `obai providers probe` works before a model is set; `scripts/live-run.sh local` without MODEL shows the probe and stops with a hint instead of exiting under pipefail; `OBAI_LIVE_DIR` can move the live-run projects.
- Release leak scan copes with URL leads and non-retained sources that are no longer available.

## 0.1.19 — 2026-11-26 — Increment C, item 7: screens; checkpoint
- Screens (Sonnet subagent): Sources (register file/folder via native dialog in main, URL with lead option, rights form, table, report groups, confirm move), Runs (provider picker on the default, plan with withheld passages and data classes, progress, cancel, resume, history, comparisons, prompt registry), Settings → Providers (badges, model/URL, key status without key entry, probe, default last-used or pinned). Run starts go through main, which re-plans and requires the signed owner decision for any priced plan.
- Run jobs carry their run ID (cancel no longer guesses).
- Packaging spike collects OCR, ONNX, PDF/DOCX/XLSX and the Anthropic SDK; frozen engine 295 MB, app 570 MB.
- Handoff `docs/handoff/increment-C-checkpoint.md`.

## 0.1.18 — 2026-11-26 — Increment C, items 3–6: providers, rights at dispatch, runs, matching
- Providers (`providers.py`): Claude (official `anthropic` SDK 2.7.0, structured outputs), OpenAI, Google Gemini, oMLX, Ollama, LM Studio, all selectable; app setting "Default provider: Last used (initial) or pinned"; per-provider model/base URL; capability probe; local providers must be on loopback; cloud providers only on official endpoints unless settings allow (tests); no fallback between providers; keys in the macOS Keychain (`obai secrets set|status|delete`), typed by the owner.
- Runs (`runs.py`): plan (passages planned/withheld with reasons, data classes, estimate, cap); rights at dispatch (perm_transmit, confidential never to cloud, project local_only); budget reserved before each call (prices in `tools/prices.yaml`, unknown cloud price refused); responses cached privately; cancel and resume without duplicate calls; outbound log keeps metadata and hashes only; one bounded schema retry; failures recorded; one merge transaction; unknown domain/range names dropped with a finding.
- A paid cloud run needs the owner's signed authorization (`run.authorize` event: plan digest, provider, model, cap; typed digest then Touch ID or password). `obai extract` asks for it; the HTTP API refuses without it.
- Comparison (`obai compare`, local providers): failure rate, grounded candidates, agreement, latency, cost; reviewer precision pending human review.
- Prompt registry: built-in versions plus project `prompt-registry/` overrides (`obai prompts list|show|add`), hash recorded per run.
- Matching (`matching.py`): lexical always; semantic with the pinned MiniLM int8 arm64 model; review hints only, never merges.
- API: providers, runs (plan, start as job, list, cancel), prompts, compare reports, source registration (file, root, URL).
- `scripts/live-run.sh local|cloud` for the owner's live runs on the synthetic corpus (cloud: Claude Haiku 5.5, cap US$1).

## 0.1.17 — 2026-11-26 — Increment C, items 1–2: corpus formats, OCR, rights permissions
- Normalizers (`engine/obai/normalize.py`, version blocks@2) for Markdown, TXT, HTML (scripts dropped), DOCX (paragraphs, table rows), PDF (page + offsets; pypdfium2), CSV (rows), XLSX (sheet + cell range); scanned PDF pages are OCR'd with RapidOCR 3.10 (PP-OCRv6 models bundled in the wheel, onnxruntime, offline; method and confidence recorded); encrypted, unreadable, too-large and unsupported items are reported, not guessed. French OCR proven on a test page (100 % character match, all accents).
- Sources (`corpus.py`): folder roots, duplicates (`duplicate_of`), moves (source ID kept only when the owner confirms), revisions listing affected proposals and stale evidence, URL leads vs acquired snapshots (http(s) only, non-public addresses refused unless a fixture project allows local URLs, redirects revalidated, robots.txt, 20 MB cap, content-type allowlist), `obai source root|url|report`, `/api/sources`.
- Rights follow the spec: per-source perm_retain, perm_quote, perm_transmit (none | local | any | provider list) and perm_redistribute, plus confidential (never sent to a cloud processor). Unknown rights default to reference only. Without retention, only hashes and locators are kept and text is re-read from the original.
- Embedding model pinned in `tools/models.lock` (paraphrase-multilingual-MiniLM-L12-v2 int8 arm64, Apache-2.0, 127 MB, SHA-256 verified by setup).
- Synthetic mixed corpus `examples/corpus-demo/` from `scripts/make_corpus.py`.

## 0.1.16 — 2026-11-26 — Owner click-through recorded
- The owner ran the full decision flow with the real Secure Enclave key in the desktop app: 5 signed events, release 0.1.0 verified with 4 of 4 signatures, all gate checks passing (handoff §0a).
- Electron smoke saves the ORSD draft through the form (types into an FR field, clicks Save draft) instead of through the bridge directly; passes. BACKLOG 26 records two click-through saves that came back unchanged.

## 0.1.15 — 2026-11-26 — Checkpoint 2 review fixes
- Store: every read and write path must resolve inside the project root; IDs used as path segments (CQ, design, proposal) must match `[A-Za-z0-9][A-Za-z0-9_-]{0,39}`; fixture names and import versions validated (BACKLOG 22: a crafted CQ or design ID could write outside the project).
- Design lock snapshots include a digest of baseline companion files, so the approval binds a baseline's expected answers (BACKLOG 23).
- QA-REQ-01 fails when the approved design was built on an ORSD other than the accepted one (BACKLOG 24).
- Design revisions sort numerically; pipeline poll windows 60 s; handoff wording corrected; checkpoint 1 marked superseded.

## 0.1.14 — 2026-11-26 — Increment B round 2, item 7: editing screens (checkpoint 2)
- Shell: eight screens (Overview, Requirements with ORSD and CQ editors EN|FR side by side, Sources, Design with fork and diff, Build/Review, Quality with gate, CQ results and trace matrix, Publish, Settings); owner decisions only through signing IPC (accept ORSD, accept CQ, approve design, approve group, enrol); bridge allowlist extended with tight patterns, every other `/api/owner/` route refused. Renderer split into modules; 235 i18n keys in sync.
- Smoke: renders all screens, French render, ORSD draft round-trip, refusal of owner routes; approvals smoke re-renders every screen after the signed chain.
- Packaging spike collects pyshacl; the frozen engine runs SHACL and reports ROBOT checks not_run.
- MCP tests for `propose_term` and `inspect_import`; AGENTS.md and README updated; handoff `docs/handoff/increment-B-checkpoint-2.md`.

## 0.1.13 — 2026-11-26 — Increment B round 2, item 6: editing API
- HTTP: `POST /api/orsd` and `POST /api/cqs` (draft revisions), `GET /api/orsd/{rev}`, `GET /api/cqs/{id}/{rev}`, `GET /api/design/{id}/{rev}`, `POST /api/design`, `POST /api/design/fork` (revision + patch, null removes a key), `GET /api/design/{id}/diff`, `GET /api/trace`, `GET /api/quality`, `GET /api/releases`.
- CLI: `obai design diff ID A B`, `obai design fork ID --revision N --patch FILE`, `obai trace`.
- Trace matrix: requirement → use cases → design decisions → CQs/checks → acceptance and latest test status, with findings (item, consequence, action) for missing links.

## 0.1.12 — 2026-11-26 — Increment B round 2, item 5: extension mode (B exit criterion)
- `obai baseline add|inspect`: a baseline is a pinned, read-only dependency (role `baseline`) with its own queries, fixtures and expected answers pinned beside it; the inventory lists IRIs, counts, import closure, constructs the table model cannot round-trip (they make it an unowned module that is never regenerated) and downstream queries.
- QA-BASELINE-01: the baseline's own queries are rerun against baseline + extension; a changed answer fails only this check.
- `propose_term` (`obai proposal add`, `POST /api/proposals`, MCP `propose_term`): author a proposal directly with source-block evidence; it stays proposed until the owner approves. MCP also gets `inspect_import`.
- Extension terms reuse baseline IRIs (here `skillcat:SC_0000002`); reusing an undeclared IRI, minting in the baseline namespace or a changed baseline companion are refused.
- `scripts/demo-extension.sh` (synthetic skill-catalogue baseline in `examples/extension-demo/`); `check.sh` now runs the releases and extension demos in the offline sandbox and verifies all four bundles.

## 0.1.11 — 2026-11-26 — Increment B round 2, item 4: oracle kinds, releases 2–3, compatibility
- CQ oracle kinds: unordered or ordered rows, ASK (boolean), count with an explicit numeric tolerance; a wrong query kind is an execution error.
- `obai version set`; each release records its parent and ships `compatibility.json`: terms removed or logically changed (type, domain, range, superclass/superproperty) and changed answers to the parent's own consumer queries are breaking; new terms additive; labels, definitions, translation and governance annotations editorial.
- A breaking release needs `docs/migrations/<version>.md` (shipped as MIGRATION.md). Proposal revisions may now change domain, range and parent.
- `scripts/demo-releases.sh`: part 7's second release (French label, same IRI, translation decision recorded: editorial) and third (range broadened: breaking, blocked until a migration note exists).
- Store fix: a transaction that edits project.yaml keeps its edit when the revision is bumped.

## 0.1.10 — 2026-11-26 — Increment B round 2, item 3: import lock
- `obai import add|list`, `/api/imports`: an import is copied into `imports/` and pinned in `imports/lock.yaml` (ontology and version IRI, SHA-256, licence, role); the original is read once and never modified; an import namespace may not overlap the project's.
- A submitted design snapshots the lock; its approval binds the checksums. Build stops with the dependency named on a missing or changed file, or when lock and approved design disagree (QA-IMPORT-01).
- Terms may sit under imported classes (`parent`); external IRIs must be declared in a locked import. Build emits `owl:imports` and `rdfs:subClassOf`; the gate checks ontology + imports.
- Bundles ship the locked files and `catalog-v001.xml`; manifests list the dependency lock.
- Example: an original synthetic upper vocabulary, `examples/dependency-demo/imports/obuv-0.1.0.ttl` (CC0).

## 0.1.9 — 2026-11-26 — Increment B round 2, item 2: quality gate
- ROBOT 1.9.11 (BSD-3-Clause) pinned in `tools/robot.lock` with its SHA-256; `setup.sh` downloads it to `.tools/` and refuses a mismatch; runs on the installed Java 17 (JRE bundling in D).
- `obai check` runs the gate (`engine/obai/quality.py`): QA-REQ-01, QA-CQ-01, QA-REASON-01/02 (HermiT), QA-ELK-01, QA-PROFILE-01 (OWL 2 DL), QA-SHACL-01/02 (generated governance and language shapes, pyshacl 0.40.2), QA-SHACL-03 (hand-written shapes on positive CQ fixtures), QA-IMPORT-01. Missing toolchain → not_run, timeout → inconclusive; both block a release.
- One injected defect per check fires exactly that check (`tests/test_quality.py`). The gate found a real defect in our output: `skos:definition` was undeclared (not OWL 2 DL); the build now declares it.
- Builds write `ontology/shapes.ttl`; bundles ship it; manifests record each check status and the ROBOT version (no timings or temp paths).

## 0.1.8 — 2026-11-26 — Increment B round 2, item 1: event chain and signed requirements
- Project schema 3. Event log is a hash chain over event files (`prev`, contiguous IDs); every signed statement includes `prev`; a decision prepared against an older head is a conflict.
- Group approvals sign the term IDs they mint; term IRIs come from signed events, `src/ids.tsv` is a projection.
- ORSD and CQ revisions are immutable folders; drafts are open to anyone, `obai orsd accept` and `obai cq accept` are signed owner decisions; checks and releases use only accepted revisions, and a design must build on the accepted ORSD.
- Accepted ORSD, CQ, design and proposal content is re-hashed on read; an in-place edit stops the build.
- Release manifests record the chain head and parent release; the next release must descend from it.
- API: `/api/owner/statement` and one `/api/owner/decide` route for enrol, ORSD, CQ, design and group; `/api/orsd`, `/api/cqs`. Shell signs through one generic path. Schema 1–2 projects get a clear refusal.

## 0.1.7 — 2026-11-26
- Recorded the owner's `obai owner self-test` result (`ok: true`): real Secure Enclave signing, verified by the engine, on the reference Mac. Handoff and BACKLOG 13 updated.

## 0.1.6 — 2026-11-26 — Checkpoint 1 review fixes
- `obai owner self-test`: throw-away Secure Enclave key, one Touch ID/password prompt, engine verification (the owner's first check).
- Shell smoke can run its own approval chain end to end with a software stand-in signer (`OBAI_SMOKE_APPROVALS=1`, `tools/testing/soft-owner-key`); `check.sh` runs it. Smoke workspaces are removed afterwards.
- `scripts/demo.sh --interactive` is tested end to end through a pseudo-terminal with the stand-in signer.
- Enrolment origin defaults to `undeclared`; the CLI and shell record what the helper reports.
- Known limits asserted by tests: trust-on-first-use enrolment (BACKLOG 11), event-log replay (BACKLOG 16, new).
- Opening an example created before owner keys gives a clear error instead of failing at approval.
- Docs: increment A §7 marked superseded; README quick start covers the owner key and MCP; authority docstring states only signature-breaking edits are caught.

## 0.1.5 — 2026-11-26 — Increment B, item 2: packaging spike (BACKLOG 1)
- `scripts/package-spike.sh`: freezes the engine with PyInstaller 6.22.3 (onedir, 59 MB) and packages an unsigned arm64 `OntologyBuilder.app` (319 MB, ad-hoc signature) with @electron/packager 20.3.0; bundles the engine, the owner-key helper and the example in Resources; ends with a smoke test of the packaged app and an orphan-process check.
- Shell resolves the engine, helper, example and workspace (`~/Library/Application Support/<app>/workspace`) from Resources when packaged.
- Engine exits when its parent's stdin pipe closes, so a crashed shell leaves no orphaned engine (seen during the spike).
- Build-only Python deps pinned in `engine/requirements-build.lock`; `build/` ignored.

## 0.1.4 — 2026-11-26 — Increment B, item 3: MCP server (closes BACKLOG 2)
- `obai --project DIR mcp`: MCP over stdio (JSON-RPC 2.0, protocol 2025-06-18), hand-written, no new dependency.
- Tools: project_status, coverage_report, list_sources, list_proposals, get_proposal, search_terms (read); propose_revision (propose); run_checks (validate; rewrites the derived ontology/core.ttl and reports/quality.json); preview_release (preview; writes no release).
- No tool approves, enrols a key, prepares or publishes a release, or touches Git; asking for one returns policy_denied. Tests also assert the module has no code path to those service calls.

## 0.1.3 — 2026-11-26 — Increment B, item 1: owner-key signatures (closes BACKLOG 9)
- `tools/owner-key`: Swift helper that creates a Secure Enclave P-256 key (user presence: Touch ID or password per signature) and signs statements; built by `scripts/setup.sh`.
- Engine: project schema 2 with `project_id`; `obai owner create-key | enroll | show`; design and group approvals require a signature over a canonical statement (project, design digest, exact members); events are verified on read and build stops on any invalid event; the scripted fixture owner still works on fixture projects only.
- HTTP API: owner secret removed; `/api/owner/statement`, `/api/owner/enroll`, `/api/owner/key`; approve routes take signatures. An agent that starts its own engine cannot approve.
- Release bundles carry `approvals/approvals.json` (owner public key, signed statements); `obai release verify` checks every signature.
- New dependency: cryptography 50.0.2 (Apache-2.0 OR BSD-3-Clause).

## 0.1.2 — 2026-11-26
- Engine prints `OBAI_READY` only once the HTTP socket accepts connections (startup race).
- Desktop-shell approvals are recorded as `desktop-shell-session-touchid-unverified`: the engine cannot see Touch ID, and whoever starts `obai serve --session-from-stdin` chooses the owner secret (BACKLOG 9, asserted by a test).
- Source coverage counts only registered sources whose file is present and unchanged; a removed manifest makes CQ results unknown and blocks the release (real test added).
- Agent-approval CLI test asserts `policy_denied` only and covers group approval on a design-approved project.
- Docs and app README corrected (no fixture badge on the app's example project).

## 0.1.1 — 2026-11-26
- Increment A handoff (`docs/handoff/increment-A.md`): commands, actual results, real/simulated/pending evidence, requirement clauses demonstrated, assumptions, limitations, proposed increment B.

## 0.1.0 — 2026-11-26 — Increment A, offline walking skeleton
- Python engine `obai` (Python 3.12): project store with journaled writes, expected revision and request IDs; ORSD and CQ records; in-place Markdown source registration with revision-bound locators; ODS design revisions with Markdown rendering; recorded provider and term-extraction run; proposals with revisions and hashes; owner-only design and group approval events with frozen member hashes and opaque ID minting; deterministic canonical Turtle; exact-answer CQ oracle (pyoxigraph); local release bundle with manifest, checksums and leak scan; consumer-side `obai release verify`; rebuildable SQLite index.
- Owner authority: interactive terminal with typed digest, Electron shell secret over the spawn pipe after Touch ID (asserted by shell), scripted fixture owner for fixture projects only.
- Local HTTP API for the Electron shell; synthetic EN/FR dependency example; `scripts/setup.sh`, `demo.sh`, `check.sh`.
