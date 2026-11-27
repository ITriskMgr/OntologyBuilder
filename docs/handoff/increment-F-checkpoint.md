# Increment F — checkpoint and release readiness

**Version 0.1.33 · 2026-11-27 · local commits only (nothing pushed, uploaded or sent to any model provider)**

Decisions taken on 2026-11-27:
- **Benchmark:** CRGO 0.11.2 instead of FCGO.
- **Reference:** the founding modules (gov, core, measure, crg) plus IAM.
- **Corpus:** your book and the CRG Desktop guides.
- **Runs:** oMLX and Claude Haiku 5.5, each started by you.
- **Grading:** deferred.
- **Accessibility:** axe-core in the smoke.
- **Security:** a review plus dependency audits.

## 0. Read first
- **The F exit test is partly met.** The spec asks for a full comparison, the unmet targets, and the evidence for a release decision. Everything is in place except the comparison itself: the benchmark is frozen and independent, but no model has run on it yet. Both runs are yours (§6).
- **Release decision: not ready for a public release.** It is ready for your own pilot use on this Mac (§5).
- **Still owed from earlier rounds:**
  - C: both live runs.
  - D: notarization, the Touch ID click-through, and the Java update.
  - E: the tool licence, and enabling remote destinations.

## 1. What changed
| Item | Version | Result |
|---|---|---|
| Benchmark harness, CRGO workspace, performance, security | 0.1.30 | **Benchmark:** freezes a reference slice (read-only) and a corpus; runs never merge; automatic alignment gives recall by kind, module and confidence band, hierarchy agreement and French labels; a tuning log clears the independence flag. **CRGO workspace** set up outside the repository. **Measurements:** reasoning and ingestion. **Security:** a review that fixed a DNS-rebinding gap. |
| Review round | 0.1.32 | **Domain/range agreement** replaces hierarchy agreement, which can't be measured (term-extraction@1 has no parent field). **Recall by source family**, with a declared calibration and held-out split. Alignment rules and engine version are recorded per run, and runs aligned under different rules are not compared. **Re-aligning a run** now actually rewrites the result. **Unmerged runs** keep a summary, so report rows show provider, model, status and passages. **A cloud run stopped by its cap** resumes under a new signed total cap. **The full CLI path** is tested on the stub. **The guides' dependence on CRGO** is disclosed. |
| Accessibility | 0.1.31 | axe-core on 36–38 states in EN and FR. Two critical, three serious and one minor rule fixed; now 0 violations and 0 focus failures. |

**Checks at 0.1.33:**
- `scripts/check.sh` passes in the repo and in a fresh clone: 166 engine tests, the offline demos, and both smokes including accessibility.
- A smoke race fixed in 0.1.33: under load, the approvals smoke read the remote panel before it had rendered.
- `scripts/package-app.sh`: signed; pre-flight clean (188 Mach-O files); release smoke and doctor pass; 825 MB app; axe-core is not in the package.
- `scripts/vm-install-test.sh`: **FRESH-MAC TEST PASSED.**

## 2. Benchmark (CRGO 0.11.2, founding + IAM)
| Item | Value |
|---|---|
| Reference (read-only; the CRGO commit and working tree are unchanged) | 146 classes, 135 object properties (281 eligible terms), plus 75 datatype properties reported separately (outside term-extraction@1). All have French labels. |
| Corpus | 29 sources, all your own text: 27 book chapters, plus the CRG Desktop guide in English and in French. 7,517 passages. Rights quote-limited (kept private, never redistributed). The workspace keeps a private normalized copy of the text. |
| **Independence (corrected)** | **The guides document CRGO:** each mentions CRGO about 78 times and "ontology" over 110 times, and quotes a few term IRIs. The book mentions CRGO once (Appendix A). I said earlier the whole corpus was independent of CRGO; that was true only of the book. The benchmark was re-frozen before any run: **book = held-out family, and its recall is the result; guides = calibration family, reported separately.** You decided on 2026-11-27 to keep the guides as the calibration family (BACKLOG 51). |
| Frozen (re-frozen before any run, 0.1.31) | Reference and corpus digests, prompt `term-extraction@1` and its hash, alignment rules `align@2`, source families, the calibration declaration and the disclosure. Independent: **yes** (for the book family) |
| Alignment rules `align@2` (fixed before any run) | **Exact:** labels or alternative labels in EN/FR, ignoring case, accents, punctuation and plural -s. **Close:** trigram ≥ 0.78 or MiniLM ≥ 0.85. Matching is always within the same kind. **Structure:** domain/range agreement of matched properties. Class hierarchy is not compared (no parent field). |
| Claude Haiku 5.5 estimate | 9.35 M input tokens. The planner's upper bound is **US$16.33**, because it reserves a maximum-length answer per passage. At typical answer lengths I'd expect roughly US$2, but that is my arithmetic, not a measurement. The cap you sign is enforced per call. |
| oMLX | Free, but 7,517 sequential calls. Duration **unmeasured**: hours, possibly more than a day. Cancel and resume work, and a resumed run can be re-aligned. |
| Cap stop | A Haiku run stopped by its cap resumes with `scripts/benchmark-run.sh resume RUN-ID NEW_TOTAL_CAP`. You sign the new total, and spending so far counts. |
| Results | **Pending: no run yet.** Reviewed precision is deferred (grading), so only "alignment precision" will be reported, and it is labelled automatic. |

## 3. Targets and measurements (reference Mac: Mac17,11, Apple M5 Max, 128 GB, macOS 27.2.1)
| Target (spec) | Measured | Status |
|---|---|---|
| Inbox p95 < 500 ms, 50,000 proposals, 30 runs | 187 ms overall; 190 ms after a write; 3.7 ms to open a proposal | **met** |
| Ingestion budget (to be set after a first run) | 29 sources (3 MB markdown) in 0.23 s; reference extraction 0.09 s | measured; budget proposal: 1 s per 10 MB of text |
| Reasoning budget (to be set after a first run) | CRGO's full import closure (606,159 axioms, 51,410 individuals): ELK 31 s, HermiT 66 s, bundled Java | measured; proposal: 180 s timeout for projects this size (default is 120 s; BACKLOG 49) |
| Clean install and first launch on the minimum Mac | macOS 26.6.2 VM, no Java, developer tools or Homebrew: install and journey pass; first launch 4–5 s | **met** (Gatekeeper not exercised) |
| Cancellation and recovery | Run cancel and resume, crash roll-forward, backup and restore | **met** (tests) |
| Accessibility | axe-core WCAG 2.1 A/AA plus best practice: 0 violations; visible focus; `lang` follows the UI | **met by automated checks**; no manual screen-reader test |
| Benchmark recall and precision; high-confidence precision ≥ 90 % on 100 graded items | — | **pending** (runs are yours; grading deferred) |
| Zero logical inconsistencies | Demo and extension pass HermiT; the CRGO reference reasons cleanly | met for what was built; the rebuild is pending |
| CQ pass rate | Demo CQ-001: every scenario as expected | met (fixture); the CRGO rebuild has no CQs yet |

## 4. Security (`docs/security/review-2026-11-27.md`)
- Dependency audits:
  - Python (74 pins): pip-audit, no known vulnerabilities.
  - npm: 0 vulnerabilities.
  - Electron 45.5.0 is the latest stable.
- **Fixed:** DNS rebinding past the private-address check for URL sources.
- **Open:**
  - **The outdated bundled Java (17.0.1 from 2021) is the main item before any distribution.**
  - Broad entitlements.
  - Java jars not scanned.
  - Same-user limits (BACKLOG 27, 31, 34, 47, 48).

## 5. Release readiness
**Not ready for a public release.** These must be done first, in this order:
1. **Tool licence:** your decision (BACKLOG 46).
2. **Bundled Java:** replace it with a current Java 17 or 21 (BACKLOG 35). Needs a JDK download decision.
3. **Notarization:** `scripts/notarize.sh PROFILE`, then the VM test with Gatekeeper on and a quarantined download.
4. **C exit test:** one live local and one live cloud run.
5. **F exit test:** the two benchmark runs, then the report (§6). Before 1.0, also the graded 100-item precision sample.

**Ready now for your own pilot use on this Mac**, on real projects, with these caveats:
- review rights flags yourself (BACKLOG 31);
- keep backups with `--include-private` (they hold the publication history);
- remote publication is not enabled.

**Version.** When items 1–5 are done, I propose 0.2.0 as the first public candidate. The middle digit is yours to approve.

## 6. Owner steps
1. **Estimate (nothing sent):**
   ```bash
   scripts/benchmark-run.sh estimate
   ```
2. **Local run (oMLX, free, hours):**
   ```bash
   scripts/benchmark-run.sh local MODEL
   ```
   Choose a model without thinking.
3. **Cloud run (Claude Haiku 5.5):**
   ```bash
   scripts/benchmark-run.sh cloud 5
   ```
   Pick the cap you're comfortable with; the run stops before it.
4. **Report:**
   ```bash
   scripts/benchmark-run.sh report
   ```
   It writes `benchmark/report.md` in the workspace, plus a counts-only `public-metrics.json`.
5. **Grading:** whenever you choose, a stratified sample can be exported as a review workbook. Grading is deferred for now.

**Important:** if you change the prompt, the corpus or the alignment rules after seeing the results, record it with `obai benchmark tune --note "…"`. The benchmark is then marked "not independent".
