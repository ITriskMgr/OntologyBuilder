# Increment C — checkpoint (corpus and AI)

**Version 0.1.21 · 2026-11-26 · local commits only (nothing pushed, no tag; no model run of any kind against a real model has been made)**

Decisions taken on 2026-11-26:
- **Providers:** Claude, OpenAI, oMLX, Ollama, LM Studio and Google are all selectable. The "Default provider" setting is "Last used" or a pinned provider, and a project's rights policy always wins.
- **Keys:** stored as OntologyBuilder's own Keychain items.
- **Live runs:** only on the synthetic corpus; local is oMLX, cloud is Claude Haiku 5.5 with a US$1 cap; you start each one.
- **OpenAI and Gemini:** tested against stubs only.
- **OCR and embeddings:** onnxruntime with RapidOCR, plus paraphrase-multilingual-MiniLM-L12-v2 (int8, arm64) for embeddings, with lexical matching always on. You chose this after the 470 MB e5 model was rejected as too large.

## 0. Read first
- **The C exit test is not complete yet.** The spec needs at least one permitted **live local** run and one **live cloud** run, distinguished from simulated tests. Both are prepared (`scripts/live-run.sh local|cloud`) and both are yours to start. The cloud run asks for your signed authorization of the exact plan and the US$1 cap.
- **Real:**
  - the mixed-format corpus with verified anchors in every format;
  - OCR of a scanned French page (100 % character match);
  - rights at dispatch with the planted canary;
  - budget reservation, cancel and resume;
  - local-only isolation with the network stubbed;
  - the official Anthropic SDK path, exercised against a stub server.
- **Simulated:** every model call in the automated tests goes to a local stub server speaking the OpenAI, Anthropic Messages or Gemini protocol.
- **A new safeguard this round:** a paid cloud run is an owner decision. It needs a signed `run.authorize` event bound to the plan digest, provider, model and cap. Neither the CLI nor the API can start one otherwise.

## 1. What changed
| Item | Version | Result |
|---|---|---|
| Formats, OCR, rights, URLs | 0.1.17 | **Formats:** MD, TXT, HTML, DOCX, PDF (text, and scanned via OCR), CSV and XLSX, each with a format-specific locator. **Sources:** folder roots, duplicates, owner-confirmed moves, revisions listing affected proposals, and URL leads versus snapshots (robots.txt, redirect checks, no private addresses, size and type limits). **Rights:** retain, quote, transmit, redistribute and confidential, following the derived content. |
| Providers, runs, authorization, matching | 0.1.18 | **Providers:** six adapters, a default setting, Keychain secrets and endpoint trust rules. **Runs:** plan, withheld passages, budget reservation, a cached and resumable run with cancel and a metadata-only outbound log, then a single merge. **Paid runs:** need a signed authorization. **Also:** comparison, prompt registry, and lexical plus MiniLM review hints. |
| Second review round | 0.1.21 | Resume under a fresh signature rebinds (cap on total spend). Leak scan fails closed on an unscannable restricted source. Echo guard widened (short definitions, findings, confidential helper). Reasoning-only answers abort. Screen cancel uses the job's run. In-process CLI extract test. |
| Hardening after final review | 0.1.20 | Each run authorization covers one run (replay refused before anything is sent). Model free text from non-quotable sources stays in `private/`; tracked files get withheld markers, and a definition copying 8+ words of such a passage is withheld with a finding. Reasoning-only answers fail with a clear message. A 4xx configuration error aborts after the first call. Probe works without a model; `live-run.sh local` without MODEL stops with a hint. Leak scan copes with leads. |
| Screens | 0.1.19 | A Sonnet 5.5 subagent built three screens:
- **Sources:** register a file, folder or URL (main opens the native dialog), a rights form, the source table, the report in separate groups, and "confirm move".
- **Runs:** provider picker opening on your default, the plan with withheld passages and data classes made prominent, run progress, cancel and resume, run history, comparison reports and the prompt registry.
- **Settings → Providers:** LOCAL/CLOUD badge, model and URL, key present or not (keys are entered only in a terminal), probe, and the "Last used" or pinned default.

Every run starts in the main process, which re-plans and requires a signed owner decision for any priced plan. |

## 2. Commands
```bash
.venv/bin/obai secrets set omlx                   # and: secrets set anthropic | openai | google
.venv/bin/obai providers list | probe omlx | configure omlx --model NAME | default pin claude
.venv/bin/obai --project DIR source root FOLDER --rights reusable
.venv/bin/obai --project DIR source url https://… [--lead]
.venv/bin/obai --project DIR source report
.venv/bin/obai --project DIR extract --provider omlx            # plan, confirm, run, merge
.venv/bin/obai --project DIR extract --provider claude --budget-usd 1   # plan, signed authorization, run
.venv/bin/obai --project DIR run list | show RUN | cancel RUN
.venv/bin/obai --project DIR compare --providers omlx,lmstudio
scripts/live-run.sh local [MODEL]    # your live local run
scripts/live-run.sh cloud            # your live cloud run (Haiku 5.5, cap US$1)
```

## 3. Results
- 0.1.21: `scripts/check.sh` passes: 125 engine tests (10 in `tests/test_run_hardening.py`), the sandboxed demos and bundles, the untouched-sources check and both Electron smokes. Bundles from the repo and from a fresh clone differ only in the tool version recorded in `manifest.json`.
- 0.1.20: `scripts/check.sh` passed: 123 engine tests, the sandboxed demos and bundles, the untouched-sources check and both Electron smokes. A fresh clone of 0.1.19 passed `scripts/check.sh` on its own (setup from scratch, then all checks).
- 0.1.19: `scripts/check.sh` passed, with 115 tests, the sandboxed demos and their bundles, the untouched-sources check, and both Electron smokes:
  - the plain smoke renders 9 screens, does the form draft round-trip, lists 6 providers and makes a recorded run (7 passages, merged);
  - the approvals smoke ends with 4 of 4 signatures.
- `scripts/package-spike.sh` passes its packaged smoke. The app is now 570 MB, of which the frozen engine is 295 MB (OpenCV, onnxruntime, the OCR models).
- The frozen engine registers the mixed corpus, including OCR of the scanned PDF.

## 4. Evidence: real, simulated, pending
| Claim | Evidence | Kind |
|---|---|---|
| Every format normalizes, and every passage anchor verifies against its original; originals untouched; re-ingestion idempotent | `test_root_registration_reports_every_outcome_and_anchors_verify` | real |
| OCR of a scanned EN/FR page, offline, with method and confidence recorded | the same test; a separate spike page gave 100 % character similarity and 14 of 14 accents | real |
| Duplicates, owner-confirmed moves, a revised spreadsheet listing affected proposals, stale evidence | `tests/test_corpus.py` | real |
| URL lead versus acquired snapshot, redirect, 404, robots.txt refusal, content-type refusal, private address refused by default, no snapshot without retention | `tests/test_corpus.py` with a local HTTP server | real (local server) |
| Restricted passages withheld from cloud; the canary is absent from every stub-received request, the outbound log and the run record | `test_cloud_run_withholds_restricted_text_and_needs_authorization` | real policy, **simulated** model |
| Confidential material never goes to cloud even if transmit is widened; a local-only project refuses cloud | `tests/test_providers.py` | real |
| A paid run without a matching signed authorization sends nothing (CLI, service and HTTP) | `tests/test_providers.py`, `tests/test_runs_misc.py` | real |
| Budget reserved before dispatch; an unknown cloud price is refused; cost recorded with its price source | `tests/test_providers.py` | real arithmetic, **simulated** usage |
| Cancel and resume without duplicate calls; one schema retry; failures recorded; an unknown domain or range becomes a finding | `tests/test_providers.py` | **simulated** model |
| Claude via the official SDK (structured outputs), OpenAI and Gemini adapters | stub servers | **simulated** |
| Local-only isolation: any non-loopback connect raises, and a local run still completes | `test_local_only_isolation_with_the_network_stubbed` | real (stubbed network) |
| Comparison of two providers: agreement, grounded candidates, failure rate; nothing merged | `test_compare_two_local_providers` | **simulated** models |
| A run authorization cannot be replayed for a second run | `test_an_authorization_covers_one_run_only` | real policy, **simulated** model |
| A model echoing restricted text in rationale, unresolved text, definitions (long or short) and domain names: the canary appears only under `private/`. A close paraphrase is not detected (BACKLOG 32) | `test_model_echo_of_restricted_text_stays_private` | real policy, **simulated** model |
| Resume under a fresh signature; cap on the run's total; spent authorizations refused | `test_resume_under_a_fresh_signature_rebinds_and_keeps_the_total_cap` | real policy, **simulated** model |
| Leak scan: a lead passes; an unscannable restricted source blocks the release | `test_leak_scan_with_a_lead_and_with_an_unavailable_restricted_source` | real |
| `obai extract` on a local provider through the CLI (probe without model, refusal without terminal, merged with `--yes`) | `test_cli_extract_on_a_local_provider_in_process` | **simulated** model |
| Reasoning-only answer; 4xx configuration error aborts after one call (oMLX, Claude SDK, Gemini) | `tests/test_run_hardening.py` | **simulated** |
| `live-run.sh` end to end | not permitted in the build session (BACKLOG 33); `bash -n` passes | **not run** |
| Live local extraction (oMLX) | `scripts/live-run.sh local` | **pending (owner)** |
| Live cloud extraction (Claude Haiku 5.5, cap US$1) | `scripts/live-run.sh cloud` | **pending (owner)** |
| Reviewer precision of model proposals | spot-check on review | **pending** |

## 5. Assumptions and limits
1. Embeddings run through onnxruntime and tokenizers directly (not fastembed): the same runtime with one dependency fewer. The model is pinned by revision and SHA-256 in `tools/models.lock`.
2. Paid cloud runs need a signed authorization. This goes beyond the spec's wording ("explicit owner decisions"); local runs ask for a confirmation instead.
3. Prices come from `tools/prices.yaml`, an Anthropic table cached 2026-11-03. OpenAI and Gemini have no entries, so their cloud runs need an owner-supplied price.
4. BACKLOG 27: Keychain items created with `security` can be read by any same-user process. The authorization guard protects only OntologyBuilder's own interfaces.
5. BACKLOG 28: encrypted-PDF handling exists, but no fixture exercises it.
6. The frozen engine in the packaged app: it runs normalization and OCR; ROBOT and the MiniLM model are not bundled yet, so the reasoner checks report not_run and matching falls back to lexical (BACKLOG 20, 29).
7. BACKLOG 34: the authorization claim lives in untracked private state; the cap is OntologyBuilder's, not the provider's. Set a spending limit on the Anthropic account as well.
8. BACKLOG 31: rights flags live in a plain-text registry; "never sent to cloud" holds against OntologyBuilder's interfaces, not against a same-user process editing that file. BACKLOG 32: the verbatim-copy guard is a heuristic.

## 6. Owner steps
1. `.venv/bin/obai secrets set omlx`, then `scripts/live-run.sh local MODEL`. Pick MODEL from the probe's list, and prefer a model without thinking: a model that spends its answer on reasoning makes the run stop after the first passage.
2. `.venv/bin/obai secrets set anthropic`, then `scripts/live-run.sh cloud`. It enrols your key in that project and, since 0.1.62, asks you to sign the source rights. It then shows the plan and cap, and asks for the typed digest and Touch ID.
3. Look at the new screens (Sources, Runs, Settings → Providers) in `npm start`.

## 7. Next round (proposal): increment D
Full EN/FR review workflow (graph, tree, diff, workbooks, grouped approval, conflict recovery), signed and notarised app with a bundled JRE and ROBOT, and installation tests on a fresh Mac.
