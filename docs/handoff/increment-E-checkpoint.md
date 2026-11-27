# Increment E — checkpoint (distribution)

**Version 0.1.29 · 2026-11-27 · local commits only (nothing pushed, no tag, nothing sent to GitHub, Zenodo, w3id or Apple)**

Decisions taken on 2026-11-27:
- **Tool licence:** deferred. The OntologyBuilder repository stays unpushed.
- **Documentation:** WIDOCO is bundled.
- **Remote publication:** local only. GitHub, Zenodo and w3id are prepared, never submitted.
- **Ontology licence:** required per project, with no default.
- **Approvals:** the public release keeps the signed approval events.
- **Publication repository:** a clean repository per release.

## 0. Read first
- **The E exit test is met locally.** On the fresh macOS 26 VM, a consumer:
  - verified a published folder: checksums, every format the same graph, and the sample queries;
  - opened the documentation in both languages.

  The spec's remote tests ran against separately authorized **local** destinations: a folder, and a bare Git repository with a tag. Each records what was verified, as you chose. No GitHub, Zenodo or w3id call was made; their artefacts are built and checked.
- **Still open from earlier rounds:**
  - C: both live model runs.
  - D: notarization, the Touch ID click-through, and the Java update (BACKLOG 35).
- **Remote publication needs two decisions from you:** the tool licence, for the tool's own repository; and the go-ahead to enable a remote destination (BACKLOG 42, 46).

## 1. What changed
| Item | Version | Result |
|---|---|---|
| Metadata, formats, docs, publication, destinations | 0.1.27 | **Licence gate:** a release needs a licence and creators. **Ontology header:** licence, EN/FR title and description, creators, prefix and prior version. **Formats:** deterministic RDF/XML, JSON-LD and N-Triples beside Turtle. **Docs:** WIDOCO EN/FR pages in every release, made offline and deterministic. **Publication tree:** clean, with CITATION.cff, .zenodo.json, LICENSE.md, release notes and .htaccess; an exposure scan; a clean repository with a reproducible commit. **Your signature (`publication.authorize`):** binds version, commit, digests, destination and tag. **Delivery:** receipts, and a resume after failure. **Checking:** consumer verify and the redirect harness. |
| Review round | 0.1.29 | **Public approvals:** only the decisions a release rests on. Publication destinations (local paths), rejections and run budgets stay private. Before this, one real signed publish under /Users would have blocked every later release. **Authorization:** bound to the immutable release bundle, so later work no longer voids it. **Publication history:** each version's commit is the child of the previous one; `main` fast-forwards and tags never move. **Folder site:** a web root with `<version>/`, `latest/` and `.htaccess`, and every redirect lands on a real file. **w3id:** `site_base` for absolute targets. **Exposure scan:** fewer false positives. **`doctor`:** checks WIDOCO. |
| Publish screen, gitlite, VM steps | 0.1.28 | **Publish screen** (Sonnet subagent). **Publishing without developer tools:** a fresh Mac has only Apple's git stub, so publication writes Git objects itself; commit ids equal git's. **French labels** on the governance annotations. **VM journey:** publication and EN/FR docs steps. |

## 2. Commands
```bash
.venv/bin/obai --project DIR publish metadata publication.yaml    # licence, creators, EN/FR title (required)
.venv/bin/obai --project DIR release prepare                      # now with formats and EN/FR docs
.venv/bin/obai --project DIR publish prepare 0.1.0                # clean tree + commit; exposure scan
.venv/bin/obai --project DIR publish authorize 0.1.0 --to folder:/path/site          # owner: digest + Touch ID
.venv/bin/obai --project DIR publish authorize 0.1.0 --to git:/path/repo.git --tag   # tag needs its own yes
.venv/bin/obai --project DIR publish submit 0.1.0 --authorization EV-0012           # resumes from receipts
.venv/bin/obai publish verify /path/site                           # what a consumer checks
.venv/bin/obai --project DIR publish rules 0.1.0                   # the .htaccess for w3id or Apache
```

## 3. Results
- `scripts/check.sh` passes in the repo and **in a fresh clone** (setup now downloads WIDOCO and verifies it):
  - 160 engine tests;
  - the network-denied offline demos, which now end with a publication to a folder and its verification;
  - bundles, untouched sources;
  - both smokes. The approvals smoke prepares a publication, publishes to a folder and to a bare repository with a tag, and verifies as a consumer.
- `scripts/package-app.sh` passes at 0.1.29:
  - app 825 MB, zip 449 MB, dmg 484 MB;
  - pre-flight: 188 Mach-O files, 0 problems.
- `scripts/vm-install-test.sh` on the 0.1.29 zip: **FRESH-MAC TEST PASSED**, now including WIDOCO in `doctor`, publication, and the EN/FR docs-open steps. The rendered pages are in `workspace/vm-test/index-en.html.png` and `index-fr.html.png`.
- **Reproducibility:** the demo's publication commit is the same on this Mac and on the fresh VM at 0.1.29 (`beb0914…`). It changes with the tool version, which the manifest records.

## 4. Evidence: real, simulated, pending
| Claim | Evidence | Kind |
|---|---|---|
| No release without a licence and creators; the header carries them | `tests/test_publish.py` | real |
| The four formats are the same graph and byte-identical on every Mac | `test_formats_round_trip…`, `test_publication_tree_is_clean_and_reproducible`, and the same commit on this Mac and the VM | real |
| A signed publish never leaks into later releases; later work does not void a release's authorization; the next version extends the folder site and fast-forwards the repository | `test_a_signed_publication_never_leaks…` (stand-in key), `test_later_work_does_not_void…` | real |
| EN/FR docs are offline, dated by the release and anchored by term ID | `test_bilingual_docs…`, VM docs-open step | real |
| The exposure scan names what would leak | `test_exposure_scan_names_what_would_leak` | real |
| Publishing needs your signature; a changed graph, commit, tree or destination voids it; a tag needs its own yes; a failed submit resumes from its receipt | `tests/test_publish.py` | real (fixture owner and stand-in key) |
| Consumer verification fails on a corrupted format | `test_folder_destination…` | real |
| Redirects: format negotiation, French, version-specific and term IRIs, each landing on a published file | `test_redirect_rules…` (interprets the deployed .htaccess) | real (local harness, not Apache) |
| Git objects are real Git | `test_gitlite_commits_are_real_git_commits` (`git fsck --strict`) | real |
| A fresh Mac publishes, verifies and opens EN/FR docs | VM test | real (fixture owner) |
| GitHub release and Pages, Zenodo deposit and DOI, w3id redirect | artefacts only | **prepared (owner decision)** |
| Real Touch ID for "publish"; the Publish screen in a real window | your click-through | **pending (owner)** |

## 5. Assumptions and limits
1. WIDOCO's default "Ontology Specification Draft" banner and a French template glitch remain (BACKLOG 41). Normalisation is tied to WIDOCO 1.4.26 (BACKLOG 43).
2. The exposure scan matches strings (BACKLOG 44). Signed approvals are public by your choice (BACKLOG 45).
3. Imports are published only under an open licence; anything else is listed in WITHHELD.json.
4. The redirect harness checks the rules OntologyBuilder writes, not a live Apache or w3id server.
5. Inside the sandboxed offline demo, WIDOCO relies on that sandbox, because sandboxes cannot be nested. Everywhere else it runs with the network denied.

## 6. Owner steps
1. Look at the docs: `open workspace/check/demo-site/latest/docs/index-fr.html`, or use "Open docs" on the Publish screen.
2. Try the Publish screen with Touch ID: publish to a folder, then to a new folder as a Git destination with a tag.
3. Decide when to choose the tool licence and enable a first remote destination. A Zenodo sandbox deposit and a private GitHub test repository are the gentlest first steps.
4. Owed from earlier rounds: notarization, the C live runs, and the Java update.

## 7. Next round (proposal): increment F
Evaluation and hardening:
- a rights-cleared benchmark (FCGO or CAO) with reference alignment and per-band precision;
- an accessibility pass;
- performance budgets;
- release readiness.

That needs your choice of benchmark corpus and confirmation of its rights.
