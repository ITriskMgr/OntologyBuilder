# OntologyBuilder AI
## Product specification and Claude Code implementation handoff

**Proposed revision 0.2 · 26 November 2026 · Prepared for Marc-André Léger**  
**Decision status.** D1–D14 in the owner's 0.1 draft form the product baseline. The changes below are engineering recommendations for review. Approval of an application specification, an individual ontology design, a proposed assertion and a public release are four separate decisions. None is implied by this handoff.

**How to use this document.** Parts 1–10 provide the proposed requirements, amendments and implementation instructions. Appendix A preserves the supplied baseline, including its full feature inventory, directory layout, original phases and open decisions. Use the baseline wherever these parts do not refine it. Where behavior differs, the proposed resolution is stated here. The Claude Code launch prompt is in part 10.

## 1. Product outcome and review of the draft

An ontology owner should be able to start with a question such as “Which version of a skill does each agent require, and what evidence supports that dependency?”, register the authoritative material, approve a modeling specification, build and inspect the ontology, and give another person a versioned package with which to reproduce the answer. An existing ontology owner should be able to follow the same process for a new module while retaining previously published identifiers and query behavior.

Retain Electron on macOS, a Python sidecar, local project files as authority, optional cloud or local inference, bilingual EN/FR, owner review, and headless operation. Retain CRGO as the default engineering profile and the independent FCGO or CAO rebuild as the acceptance benchmark. The first development fixture should use a small fictional domain that can travel with the repository.

| Draft location | Problem encountered in practice | Proposed change and test |
|---|---|---|
| §§7–9, requirements to extraction | An ORSD explains the need but does not define the structure Claude should implement. | Generate a separate ontology design specification and baseline its approved revision. Every release can identify both the ORSD and design it implements. |
| §§4, 9, term tables and imports | Starting from documents works for a new project. Extending CRGO also requires an inventory of existing modules, IDs, consumers and tests. | Add a read-only baseline and extension mode. A fixture extension preserves an existing IRI and passes its original query. |
| §§8–9, rights and evidence | Mandatory quotes conflict with identifier-only content. Copied chunks, embeddings, workbook cells and docs can disclose the same material. | Carry usage permissions through the entire pipeline. Accept a verifiable private locator when quoting is prohibited. Test every export surface. |
| §§5–6, mappings | A directional project predicate placed beneath a SKOS mapping property can imply unintended concept mappings. Similar labels can hide different meanings. | Choose predicates by entity type and intended entailments. Test direction and forbid unreviewed equivalence. |
| §§7, 9, quality | A valid query can pass on a stub, on the wrong row, or on an empty graph. Sibling classes need not be disjoint. | Require exact fixture answers and counterexamples. Treat heuristic findings as review items unless project policy makes them violations. |
| §§5, 9, group review | A bulk approval keyed only to a group name can approve items added after inspection. | Freeze member IDs and content hashes. Reject stale approval and workbook rows, then show the changed items. |
| §§4, 10, publication | Git ignores do not protect previously tracked files. A proposal file or generated HTML can disclose restricted evidence. | Build release and public repository staging directories from a positive file and field list. Test their complete contents and outgoing Git objects. |
| §§3, 12, automation | API parity and owner-only approval become ambiguous if an agent can enable owner mode. | Share application commands across interfaces. Require an authenticated human gesture or interactive local owner session for approval and publication. |
| §14, delivery order | The first normal user journey and installation are currently tested near the end. | Prove a small offline journey early, with a packaging spike. Retain all nine baseline phases as capability milestones. |

## 2. Prior projects and reusable requirements

| Project or handoff consulted | Product capability derived from it | Example acceptance question |
|---|---|---|
| CRGO v0.8→v1.0 and remaining-gaps specifications | Inventory first. Distinguish imported catalogues, proposed mappings, approved assertions and computations owned by CyberRiskGuardian. Preserve evidence date, denominator and scope where relevant. | Can the consumer identify which mapping, source revision and decision supported a result issued previously? |
| CRGO policy, compliance management, audit management and compliance handoff | Reuse shared evidence IDs and separate document, clause, obligation version, applicability and assessment. Give disagreements, exclusions and effective dates a place in the design. | Can a fictional as-issued assessment trace to the exact provision and evidence available on that date after the source changes? |
| CRGO SOAR extension and SIEM/SOAR implementation handoff | Separate design, observation and execution. Use synthetic fixtures for replay and declare data origin. The ontology tool describes operational concepts. | Can a query distinguish evidence expected by a playbook design from evidence observed during a recorded exercise? |
| Obsidian ontology reference and OpenCode prompt | Read registered roots in place. Preserve passage anchors, aliases, conflicting interpretations and editorial decisions. A backlink initiates investigation. | Does a note that merely links to a method stay out of the confirmed “uses method” results? |
| AAO brief and AgentFlow+ enterprise knowledge graph specification | Separate agent definition, skill release, runtime harness, evaluation and observed run. Preserve native artifact authority, versions and dependencies. | Can a consumer resolve a declared skill dependency at a given release independently of evidence that it ran? |
| FCGO and standalone CAO as described in the supplied draft | Support independent namespaces, EN/FR, modular publication and a rights-cleared comparison with a hand-built reference. Keep a standalone ontology distinct from a CRGO extension with similar subject matter. | Can two projects describe assurance while retaining separate identifiers, licenses and release histories? |
| WebResearch+ and the Obsidian research-gap workflow | Produce an actionable source-gap queue. Retain discovery URL, verified document URL, retrieval date, publication date when known, and reason for selection. | Does a search hit with no retrieved source remain a lead until its content and provenance have been checked? |

The original standalone FCGO, CAO and AAO prompt sets and repositories were not independently verified for this revision. Their mandates above use the supplied master draft and available project context. The other named engineering documents informed features, not claims about deployed code. At project setup, permit the owner to register additional historical prompts, author, version and project scope. Preserve their original text where authorized. Require an explicit decision before treating any project-specific instruction as a new default. Domain examples belong in documentation or separately supplied benchmark workspaces under D12.

## 3. Lifecycle, responsibilities and deliverables

| Stage | Owner's task | Durable deliverable | Completion evidence |
|---|---|---|---|
| 1. Define requirements and intended use | Name the decision, consumer, ranked use cases, scope, assumptions, vocabulary languages, intended queries and constraints. | ORSD in YAML and readable EN/FR Markdown, stable requirement/use-case/CQ IDs. | Owner accepts scope. Each mandatory use case has a named consumer, question, expected answer type and acceptance condition. |
| 2. Gather and assess content | Register authorized files and URLs, reuse candidates, existing ontologies, native manifests and source restrictions. Inspect coverage and gaps. | Versioned source register, local evidence index, import lock, source coverage matrix and unresolved questions. | Each in-scope requirement has evidence or a named gap with consequence, owner and disposition. |
| 3a. Specify the ontology | Compare design alternatives, resolve definitions, set module boundaries, choose modeling patterns, alignments and test contracts. | Versioned Ontology Design Specification (ODS), bilingual readable rendering, decision log and requirement trace matrix. | Owner accepts an exact ODS revision. Unresolved blockers prevent a release baseline. Draft exploration is possible throughout. |
| 3b. Build, review and validate | Generate candidate terms, vocabulary entries, links and axioms. Review changes and exact evidence. Build only eligible revisions. | Canonical tables, decision events, generated modules, tests, quality and semantic difference reports. | Every released assertion has a valid approval or a pinned imported authority. Required tests pass against the declared graph and dependencies. |
| 4. Publish, share and maintain | Inspect release preview, choose audience, approve destination and version, verify what consumers receive. Review feedback and future changes. | Local reproducible bundle, bilingual docs, machine-readable change report, checksums, publication receipts and maintenance queue. | A separate consumer opens docs, resolves published identifiers when applicable, verifies the package and reproduces sample answers. |

A project supports new ontology, extension of an existing ontology, and maintenance of a previous release. In extension mode, register the read-only baseline commit or archive digest, namespace and module ownership, existing prefix/IRI registry, import closure, shapes, downstream queries and release mechanism. Inventory unmapped or unsupported constructs. Preserve unowned modules as pinned dependencies. If lossless round-trip editing of a construct is unavailable, require an additive extension or external edit with re-import and diff. Never regenerate the original ontology from a partial table import.

### Ontology design specification contract

The ODS is a product output that a domain expert can review and a second team can implement without the app. Store canonical YAML under `design/revisions/` and generate Markdown with stable anchors and language tags. Record the ORSD revision, corpus snapshot, profile revision and parent design revision. Support states draft, in review, approved and superseded. If an input changes, show the affected sections and CQs. Preserve the as-approved design.

| Required section | Required contents |
|---|---|
| Purpose and scope | Decision to support, audience, excluded uses, use-case IDs, priority, data visibility and success conditions. |
| Conceptual model | Glossary with bilingual definitions and counterexamples, diagrams that distinguish types from instances, alternative interpretations, unresolved terms. |
| Formal design | Stable term namespace, ontology and version IRIs, module ownership/import DAG, class/property signatures, domain/range rationale, axiom patterns and permitted expressivity. |
| Reuse and alignment | Authority, pinned version, license, import/slice/reference/alignment decision, relation meaning and direction, likely unintended inferences, update policy. |
| Evidence and review | Admissible evidence kinds, provenance requirements, reviewer, effective dates, confidence method, exceptions and public disclosure fields. |
| Constraint and query catalog | Per CQ: relevant requirements, graph scope, asserted/inferred regime, schema or instance fixture, query, expected rows and empty/missing-data semantics. Per constraint: target, severity and fixture. |
| Publication and maintenance | Intended audiences, formats, metadata, license, persistent identifiers, compatibility promises, consumer migration and review triggers. |

Export the ORSD, ODS and trace matrix independently and as one handoff. Each statement tagged “required” must resolve to a test, an inspection record or an explicit deferred decision. A reviewer can jump from a failed test to the design decision, requirement and source. Confidence is an assessment of support for a proposal. Consumers such as CRG own probability estimates, calculations and organizational decisions.

## 4. Behavior contracts for the engine and interfaces

| ID | Required behavior | Acceptance at the normal entry point |
|---|---|---|
| REQ-01 | Guided ORSD starts with a human decision and consumer. Support multiple use cases, ranks, nonfunctional goals, languages, actors, governance and excluded questions. | Saving and reopening a bilingual ORSD preserves user edits, IDs and links. A missing consumer appears as a specific completeness finding. |
| CQ-01 | Each accepted CQ has an owner, graph and inference regime, test oracle, fixture references and query version. Offer ASK, SELECT row sets, counts, ordering where meaningful and tolerance for explicitly numeric outputs. | A syntactically valid but wrong query fails. Distinguish draft stub, blocked by missing data, failed assertion, passed and execution error in reports. |
| SRC-01 | Read PDF, DOCX, Markdown, TXT, HTML, CSV/XLSX, local roots and URL lists. Register files in place. Normalize by format and retain page/section, heading/block, sheet and cell range, or row/column locators. Report unsupported/encrypted/scanned items. OCR is optional and records method and confidence. | Corpus contains mixed formats, a moved file, duplicate content, broken URL and revised spreadsheet. Show matched, ambiguous, inaccessible and revised items separately. Sources remain untouched. |
| SRC-02 | Separate discovery leads from acquired evidence. Let the user accept a suggested source, supply a local copy or defer. Record unknown publication dates explicitly. Version immutable snapshots where retention is permitted. | Re-ingestion is idempotent. An edit creates a source revision and lists affected assertions. An offline run identifies unavailable materials without replacing them. |
| DES-01 | Generate design sections and requirement traceability from selected sources and owner decisions. Keep machine and readable versions synchronized. | Owner can approve a specific digest, export the design alone, fork a revision and compare module, constraint and CQ changes. |
| EXT-01 | Select a bounded extraction stage, source set, prompt version, model and budget. Check reuse before minting an IRI. Use normalized strings and embeddings as candidate retrieval aids. Collect similarities, differences, explicit support, contrary passages and reviewer rationale. | Identical rerun reuses candidates. Homonyms remain distinct pending review. Previously rejected unchanged suggestions stay rejected. Unmatched evidence becomes a finding. |
| MOD-01 | Support classes, object/data/annotation properties, simple restrictions, reviewed disjointness, SKOS schemes and versioned mapping assertions. Preserve distinction among class, concept, controlled individual and observed record. | A class-level mapping, a proposed label synonym and a controlled list member serialize using their declared semantics. Synthetic instance fixtures are kept outside the production ontology. |
| GOV-01 | Each approval binds the project, artifact revisions, reviewer identity, timestamp, action, reasons and frozen group membership. Reviewers may comment, grade, split, merge or request changes. | A stale workbook row yields a conflict, a duplicate import is a no-op, and mixed valid/stale rows receive an explicit per-row outcome before owner application. |
| BLD-01 | Compile reviewed canonical records and locked imports. Never allocate new IDs, call a model, or fetch a dependency during the deterministic build. Provide a working preview and separate release target. | Two clean offline builds match canonical Turtle bytes under pinned versions. Other serializations round-trip to isomorphic graphs. A checksum mismatch identifies the dependency and stops the release build. |
| QA-01 | Report reasoning, profile, constraints, CQs, evidence, translation coverage, rights and consumer compatibility independently. | Inject one defect per check and observe the expected check ID and severity. A skipped required check blocks release. |
| PUB-01 | Prepare release locally without credentials. Present exact version, destination, diff, license, approved count and excluded materials. Require separate explicit owner confirmation for remote changes and tag creation. | Revoking approval, changing the commit, destination or manifest invalidates confirmation. Retry after partial failure resumes from a verified receipt. |
| OPS-01 | Persist job ID, stage, corpus hash, input/output revision, checkpoints, errors, progress, cost and cancellation. Allow backup and restore of project plus permitted private evidence. | Terminating the engine during an ingest, approval or release leaves a recoverable state. A restored project rebuilds the same approved graph. |
| INT-01 | Use the same application service for Electron, CLI and MCP. Expose permitted capabilities explicitly. | An agent can obtain a coverage report and submit a proposal. It cannot impersonate an owner by passing a name, flag or environment variable. |

### Domain modeling rules

OWL reasoning establishes logical consequences; SHACL checks a specified data graph against shapes. Absence of an asserted value does not generally establish falsity in OWL. Configure closed completeness rules for the fixture or release graph where required. A missing domain or range may be intentional. Multiple domain axioms can imply membership in every listed domain. Demonstrate inferred types on positive and counterexample fixtures before accepting restrictive declarations. Check OWL 2 DL on the full import closure; use ELK for the EL-supported portion only and a suitable DL reasoner for claims about the full DL model. Record reasoner, limits and completeness of the run. A timeout yields an inconclusive result.

Use SKOS mapping properties where both endpoints and the intended semantics fit the concept-scheme design. For mappings between a class and a catalogue identifier, use an annotated correspondence record when an OWL or SKOS assertion would add unwanted inference. Record mapping direction separately from its display label. Test reverse queries and any symmetry/transitivity claimed. Do not infer class equivalence from a shared name or a SKOS exact match. Local governance annotations are a profile decision. Keep richer PROV-O activity and agent records in an optional provenance graph and validate the selected OWL profile directly.

Formal references: [OWL 2 Primer](https://www.w3.org/TR/owl2-primer/), [SHACL](https://www.w3.org/TR/shacl/), [SKOS Reference](https://www.w3.org/TR/skos-reference/), [SPARQL 1.1 Query](https://www.w3.org/TR/sparql11-query/), [PROV-O](https://www.w3.org/TR/prov-o/), [RDF vocabulary publication recipes](https://www.w3.org/TR/swbp-vocab-pub/).

## 5. Canonical records, state and reproducibility

Extend the baseline folder in Appendix A with `design/`, `prompt-registry/`, `imports/lock.yaml`, `reviews/events/`, private evidence storage and `release-staging/`. Keep private content outside the public Git tree by default. Store only safe logical source IDs in public projections. Separate authored and generated documentation roots. The project schema has its own version, independent of the app, profile and ontology release. Ship a migration preview, backup and validation report before converting an older project. An unsupported newer format opens read-only.

| Record and identity | Fields and invariants |
|---|---|
| Requirement, use case, CQ | Stable IDs and revision, language-tagged text, owner, priority, acceptance method and status. Trace joins permit many-to-many links and missing-link reports. |
| Source, revision, passage | Source ID survives path changes confirmed by owner. Revision binds byte hash, authority, retrieval, applicable dates, rights and normalizer version. Anchor binds an exact revision and a reproducible locator. |
| Evidence link | Assertion revision, source revision, locator, supports/contradicts/context, documented/external/expert/inference/estimate, permitted quote or private pointer. Attributed expert decisions can use a dated owner note as source. |
| Proposal and semantic entity | Proposal ID is distinct from persistent term IRI. Store typed payload, module, revision hash, alternative candidates, evidence IDs, origin/run, review state. Record identity merges and splits explicitly. Never recycle a minted IRI. |
| Approval event | Immutable event ID, event type, prior/next revision, reviewer, UTC time, rationale, member hashes and optional supersedes link. Derive current status by replay. Keep canonical event data in one place and generate approvals.tsv as its tabular projection. |
| Prompt and run | Prompt family, immutable version and hash, allowed inputs, JSON output schema, source project, language, scope, model/version as reported, settings, input snapshot and cost. Record model identity as unknown when provider cannot report an exact revision. |
| Release manifest | Project and release versions, ontology/version IRIs, approved design and graph digest, parent release, dependency lock, tool versions, quality report, files with hashes and publication target receipts. |

Use opaque persistent term IRIs independent of version and label. Give ontology modules separate stable ontology IRIs and immutable version IRIs. Maintain released terms, deprecation notes, replacements and migration guidance. Active and deprecated approved content are visible as such. Rejected and pending candidates stay in internal review exports by default. A separately authorized public preview has its own manifest and status declarations.

A project write command takes an expected project revision and request ID. Stage changes, validate references, reserve IDs under a project lock and commit the complete transaction using a journal and recoverable file replacements. Replaying a completed request returns its recorded result. Interrupted multi-file writes recover all-old or all-new before the project reopens. External edits or a second writer trigger a reload, merge preview or conflict. The SQLite index records the digest of its inputs and can be rebuilt after deletion. A source update marks dependent evidence stale and queues reassessment; a previously issued release remains reproducible. A changed approved assertion creates a proposed revision while the previous approved assertion remains identifiable.

## 6. Prompt workbench, model controls and corpus policy

The historical prompts should become versioned assets that an owner can inspect, adapt, compare and rerun. Distinguish instructions for building the software in Claude Code from prompts executed by the finished app. Default runtime inference uses the configured Claude adapter with separately configured credentials. The development tool's login confers no runtime entitlement. Local-only projects run without a cloud account.

| Prompt family | Input and intended output | Rejection or review trigger |
|---|---|---|
| Requirements interview | Owner brief, intended consumer, existing ORSD → suggested requirements, clarification questions, CQs and expected answers. | Missing consumer or unverifiable criterion goes to requirements review. |
| Source planning | Approved scope, corpus register, source gaps → prioritized acquisition leads and reuse candidates with reasons. | A suggested URL has no evidential status until retrieved and verified. |
| Design authoring | ORSD, relevant passages, import inventory → ODS patch with alternatives, rationale, constraints and affected CQs. | A proposed reuse or namespace change conflicts with the baseline. |
| Term, definition and taxonomy extraction | Revision-bound passages and permitted profile → typed candidates, bilingual labels, supporting/contrary evidence and possible existing IDs. | No valid locator, ambiguous identity, unsupported translation or category error. |
| Mappings and axioms | Reviewed candidates, external scheme edition, permissible predicates → direction, endpoints, expected entailments and counterexample. | Unjustified equivalence, unsupported universal claim, restricted source text or wrong endpoint type. |
| CQ and fixture authoring | Approved question, signatures, answer contract → draft query, positive, counterexample and absent-data fixtures. | Oracle derived solely from query output, tautological query, or fixture unrelated to the intended use. |
| Review and release writing | Accepted changes, approval and QA records → bilingual summary, examples, migration notes and known limitations. | Claim absent from manifest, unsupported approval statement or private detail in public projection. |

**Reusable extraction prompt body.** “Read the supplied passage as source material. Use the supplied profile, evidence policy and JSON schema. For each candidate, identify the proposed entity type or relation, context, exact locator, supporting or contradictory content, and plausible existing identifier. Give an EN and FR label when supported and mark proposed translations. If the passage only mentions a term, mark the relation unresolved. Return an empty candidate list with a reason when evidence is insufficient. Return proposals only.” Give prompts typed boundaries, record versions and validate outputs before writing proposals. A schema error can trigger a bounded retry. An evidence disagreement goes to review.

Implement a provider capability probe, local endpoint policy, per-stage routing, schema validation, context limits, retry ceilings, cancellation and budget reservation before dispatch. Avoid claiming repeatability of new LLM output. Guarantee reproducible builds from saved reviewed inputs. Provide a deterministic recorded provider for CI. Compute provider comparison results on the same permitted snapshot, report failure rate, grounded proposals, reviewer precision, latency and actual or estimated cost; label estimates and record the price assumption.

**Permissions follow derived content.** Store separately the rights to acquire, retain, quote internally, transmit to named processors and redistribute. Unknown rights default to a reference and owner review. Confidentiality is a separate attribute. Apply the most restrictive contributing policy to mixed-source prompts, translations, embeddings, caches, diagnostic logs, OCR services, external validation and review packs. Show the planned provider and data classes before the run. Enforce local-only at dispatch and redirect boundaries, including endpoint trust checks, and prohibit fallback to cloud. Keep permitted private excerpts in private storage. For identifier-only work, verify an anchor locally where allowed and export only the permitted descriptor. If the source cannot be examined under its policy, mark the assertion unverifiable. One test plants a distinctive restricted string in an input and checks that neither the outbound request log nor any public artifact contains it.

## 7. Example acceptance journey

Use an original, redistributable two-paragraph bilingual fixture. An agent manifest explicitly declares a skill release. A second note links to a different release as background reading. The intended consumer is an AgentFlow+ designer checking declared dependencies. In v1, the instance data in this example is hand-authored as a query fixture. The extraction pipeline proposes the *vocabulary* needed to describe the dependency.

| Trace object | Example content |
|---|---|
| UC-001 / R-001 | The designer can list the exact skill release declared by an agent revision. |
| SRC-001@1 §2 | “Agent A revision 1 declares skill S release 2 as a dependency.” A separate note mentions S release 1. |
| ODS-001 / DEC-001 | Model AgentRevision, SkillRelease and a directional declaresDependency property. Define the distinct meaning of mentionsResource. Illustrative names resolve to opaque project IRIs on approval. |
| CQ-001 | Which skill release does A revision 1 declare? Asserted fixture graph, exact unordered one-column result. |
| QA-001 | Expected set contains only S release 2. A graph containing only the mention yields zero rows. A missing manifest yields unknown source coverage in the report. |
| RC-001 | The consumer gets the approved vocabulary, synthetic fixture, query and expected result. Private passages, prompt logs and source paths are absent. |

Illustrative query using fixed fixture IRIs. The implementation binds the approved property IRI through a reviewed binding table and materializes the final runnable query for the release.

```sparql
PREFIX ob: <https://example.org/ob/>
PREFIX f:  <https://example.org/fixture/>
SELECT DISTINCT ?release WHERE {
  f:agentA_revision1 ob:OB_0000003 ?release .
}
```

The exact answer is the RDF IRI `https://example.org/fixture/skillS_release2`. Adding a mention of release 1 must leave the result unchanged. Reversing the asserted dependency must make the positive test fail. Replacing a missing manifest with an empty document cannot establish zero real dependencies. A second release changes the label in French, preserves the property IRI and records the translation decision. A third candidate changes the predicate meaning and triggers compatibility review and a consumer-facing migration note.

## 8. Review, release and operational acceptance

The main screens are Overview, Requirements, Sources, Design, Build/Review, Quality, Publish and Settings. The Design screen is the addition to the original navigation. Show scope items without evidence, evidence without approved design coverage, proposed vs approved graph counts, obsolete source revisions and consumer queries affected by pending changes. Every diagnostic identifies the item, consequence and available action. Keyboard review, bilingual runtime UI switching and source-location navigation are required. Keep side-by-side EN/FR editing independent of UI language.

The API exposes versioned project, requirement, source, design, proposal, review, job, build, check and release resources. Read operations return snapshot revision. Mutations accept expected revision and request ID. Return structured errors for policy denial, schema validation, stale revision, unsupported construct, missing dependency and unavailable provider. Report per-item failures for batch operations. Long commands return job IDs with progress and cancellation. Recommended CLI additions to the baseline are `obai design draft|diff|export`, `obai baseline inspect` and `obai release verify`. Owner actions use the same application service through a local interactive authority check. MCP gets scoped read, propose, validate and preview capabilities; assessments, Git changes and approvals have distinct permissions.

Package the Electron shell with context isolation, sandboxed renderer, a narrow IPC bridge, and a loopback sidecar authenticated per session. Constrain project paths and URL fetching, revalidate redirect targets, cap archive expansion and parser resources, and render source content as untrusted data. Use Keychain for secrets. Include offline dependency verification, bundled Java/Python and runtime diagnostics. Measure clean install, first-run launch, cancellation and recovery on the stated minimum supported Mac before distributing a signed build. Record machine, memory, dataset, renderer and toolchain versions for timing results. Baseline workload is 500 documents/~50 MB text and 50,000 proposals. Proposed initial usability target is p95 under 500 ms for paged inbox filtering after indexing, measured across 30 runs on the named reference machine. Set ingestion and reasoning budgets after the first measured run.

**Before packaging**, run profile, reasoner, SHACL and CQ checks over the intended release graph, with imports satisfied from the lock. Track hand-authored vs generated shapes separately. Unsatisfiable named classes and failed mandatory CQs block the release. An optional external pitfall scan requires deliberate data-sharing authorization. Warnings show rationale and an owner disposition. Release tests include EN/FR labels and definitions as specified, dereferenceable links, consistent version and license metadata, known gaps, and an approved-only public projection.

**On publication**, stage the allowlisted graph, formats, import catalog, reusable fixtures, queries, docs, change reports, metadata, checksums and licenses in a fresh output tree. Detect accidental exposure through public Git history, review workbooks, logs, file names, source paths, private IRIs and generator metadata. For an existing repository, inspect all reachable outgoing objects or use a clean publication repository. Generate WIDOCO EN/FR pages and example queries, stable and version-specific identifier redirects, GitHub release/tag/Pages preview and Zenodo metadata. Verify local redirect negotiation for HTML, Turtle, JSON-LD and RDF/XML. Track remote states independently: prepared, owner-authorized, submitted, externally verified, failed. Record DOI only when assigned. A local bundle is independently deliverable while a remote redirect or DOI is pending. Retain immutable old bundles and use a successor release to correct a publication. Each private or externally shared review pack has an audience policy and excludes content unavailable to that audience.

**After publication**, accept a change request linked to affected term IRIs, source editions and consumer questions. Classify editorial changes, additive changes and breaking changes by observed semantics, affected constraints and consumer queries. Show asserted changes and observable inferred changes separately. A tighter shape or new class disjointness can break a consumer without removing a single term. Preserve previous query fixtures and rerun them on the candidate. Record any intentionally changed answers and migration instructions.

## 9. Delivery plan and benchmark protocol

| Increment | Implement | Evidence required to exit |
|---|---|---|
| A. Walking skeleton (baseline 0, small parts of 1–7) | Discover repository; initialize project; one ORSD, design revision, Markdown source, recorded provider, proposal, interactive approval, deterministic Turtle, one CQ, local bundle and minimal Electron smoke screen. | From a clean checkout, run part 7 offline end to end. Rerun with an empty index. A recorded provider is clearly identified. Prove that an agent invocation cannot approve. |
| B. Formal model and requirements (1–2) | ORSD and design editing, trace matrix, import locks, reasoning, SHACL, exact query oracles, compatibility reports and existing-project inspection. | Positive and targeted negative fixtures yield expected diagnostics. An approved additive module loads beside an unchanged baseline. |
| C. Corpus and AI (3–4) | All v1 formats, privacy and rights enforcement, local and cloud adapters, prompt registry, resumable extraction, budget and comparison tools. | Mixed corpus retains anchors. Stubbed network proves local-only isolation. At least one permitted live local and one permitted live cloud run are distinguished from simulated tests. |
| D. Review and desktop (5–6) | Full EN/FR workflow, graph/tree/diff, workbooks, grouped approval, conflict recovery, app signing and installation tests. | Fresh Mac completes the normal journey. Stale, duplicate and partially invalid workbook imports preserve audit history. |
| E. Distribution (7) | WIDOCO docs, public allowlist, multi-format release, GitHub, w3id and Zenodo preparation and verification. | Local consumer runs sample queries, validates checksums and opens docs in both languages. Remote tests use separately authorized destinations and record what was verified. |
| F. Evaluation and hardening (8) | Rights-cleared FCGO or CAO benchmark, reference alignment, accessibility, performance, packaging and release readiness. | Deliver full comparison, unmet targets and evidence for the release decision. |

**Benchmark method.** Freeze the source corpus, reference ontology, source rights, modeling profile, model/prompt versions and predeclared CQs. Before tuning, separate calibration and held-out material by source family where possible. A reviewer adjudicates semantic matches by meaning, module, scope and direction, recording exact, defensible alternative, wrong, missing, ambiguous and out-of-scope. Compute strict precision as correct reviewed predictions divided by reviewed eligible predictions. Compute recall using recovered eligible reference items divided by all eligible reference items; an audit of proposals alone cannot measure omissions. Report class, property, mapping, axiom, translation and CQ results separately, plus per-band sample counts, confidence interval or small-sample limitation, review time, cost and excluded records. Record one-to-many correspondences and adjudication disagreements. The draft's 100-item sample and 90% high-confidence precision are provisional targets; stratify by type and confidence, disclose denominators, and never treat a tuned corpus as independent. When source rights or the reference are unavailable, ship fixture evidence and mark the real benchmark pending.

**Owner decisions that remain open.** Choose the application license before public release, confirm redistribution rights for actual starter slices, select the real benchmark and reference Mac, and approve measured thresholds and public destinations. These decisions need not block the offline prototype. The local test profile may use a tiny original vocabulary while import bundling rights are verified. An owner checkpoint closes each increment with commands, actual results, outstanding issues and the next authorized scope.

## 10. Paste into Claude Code

```text
Build OntologyBuilder AI from OntologyBuilder_AI_Claude_Code_Specification.md. Read parts 1–10 and Appendix A. Treat D1–D14 as the owner's baseline. Use the proposed refinements for the local prototype and record material assumptions in the handoff. Your first assignment is increment A, the offline walking skeleton. Implement and run it in this session.

Inspect the actual repository, AGENTS.md, current branch, runtime configuration and tests. Preserve existing work. Record what exists, what you will reuse and the first acceptance command. If this is an empty project, create a minimal Electron/TypeScript shell and Python engine with a shared application service and obai CLI. Keep business rules in the engine. Use original synthetic EN/FR data and a recorded provider; make their origin visible.

Implement the part 7 dependency example through the normal interfaces. Persist an ORSD, a separately reviewable design revision, a registered source and locator, a proposal, a revision-bound local owner decision, a generated approved graph, a fixture, an exact-answer SPARQL query and a locally verifiable release bundle. Provide a minimal screen to open the example and inspect progress/results, and an interactive local path for owner approval. Treat scripted owner actions as test-fixture behavior. Include one command to reproduce the demo and one to run the checks from a clean checkout.

Demonstrate that the mention-only fixture yields no declared dependency, a reversed dependency fails the oracle, an unapproved change stays out of the release, the same input rebuilds identical canonical Turtle and deleting the index preserves results. Confirm that an agent cannot approve and that the offline demo completes without provider credentials or network access. Keep the real CRGO, FCGO, CAO, AAO, Obsidian and AgentFlow+ projects outside the fixture. Leave external source folders untouched.

Finish the local implementation and tests before reporting. Give exact commands, actual results, paths, known limitations, completed requirement IDs and the proposed increment B scope. Distinguish a real test, a simulated integration and a pending check. Keep remote pushes, tags, publication and paid model runs for their explicit owner decisions.
```

---

# Appendix A. Owner-supplied version 0.1 baseline

The following is the original submission, preserved for comparison. Its statements about settled decisions describe the original draft. Proposed changes and precedence for this handoff appear above.

# OntologyBuilder AI — Master Specification and Phased Build Plan

Version 0.1 (draft for implementation) — 2026-11-26 Owner: Marc-André Léger. Audience: Claude Code (implementer) and the project owner (reviewer). Status of every decision below: **settled with the owner on 2026-11-26** unless listed in section 15 (open items).

---

## 1. Purpose and scope

OntologyBuilder AI turns a store of heterogeneous documents into a formal, domain-specific OWL 2 ontology. It is domain-independent in its engineering and domain-specific in its output. It generalises the workflow used for CRGO (cyber risk), FCGO (financial crime), CAO (compliance assurance) and AAO (AI applications, agents and operations), which were each built by hand as a Python/ROBOT pipeline driven by Claude.

The product covers four stages: **(1) requirements and intended use, (2) gathering data and content, (3) building the ontology, (4) publishing and sharing.** Governance (provenance, confidence, review, versioning) runs through all four.

### 1.1 Settled decisions

| #   | Decision                                                                                                                                                                                              |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D1  | Local desktop app for macOS, built with **Electron** (web UI) and a **Python engine** as a local sidecar. The engine is also usable headless (CLI, MCP) from Claude Code.                             |
| D2  | **Pluggable LLM backend**: Claude by default; optional oMLX, Ollama, LM Studio, OpenAI and others through one provider interface.                                                                     |
| D3  | **Free and open source**, in a repository under ITriskMgr. Licence of the tool: to be chosen at release (section 15); generated ontologies carry a user-chosen licence.                               |
| D4  | **Default engineering profile = CRGO conventions**, overridable per project (section 6).                                                                                                              |
| D5  | **Source of truth = git-friendly project folder** (TSV/YAML term tables); Turtle is generated; SQLite is a rebuildable index.                                                                         |
| D6  | **Fully bilingual EN/FR** UI and ontologies in v1.                                                                                                                                                    |
| D7  | Sources in v1: **local files and URLs** through a source-adapter interface. Other adapters later.                                                                                                     |
| D8  | Requirements stage produces a **guided ORSD plus competency questions that become executable SPARQL tests**.                                                                                          |
| D9  | Extraction scope: **TBox, SKOS vocabularies and cross-links to external vocabularies**, as proposals with source quotes. Simple axioms suggested. **No ABox/instance extraction in v1.**              |
| D10 | Review model: **single owner approves by group**; other reviewers work through an exported review workbook/report that is imported back. No in-app multi-user roles.                                  |
| D11 | Publishing targets: release bundle; bilingual WIDOCO documentation; GitHub repo, tag and Pages; w3id.org redirect rules; Zenodo DOI metadata. **Not in v1:** cPanel/leger.ca upload, SPARQL endpoint. |
| D12 | Starter content bundled: BFO-2020 and CCO slices, governance annotations, SHACL and test templates. CRGO/FCGO/CAO/AAO are documentation examples, not bundled.                                        |
| D13 | Acceptance benchmark: **rebuild FCGO (or CAO) from its source documents** and compare with the hand-built version.                                                                                    |
| D14 | Deliverable of this document: one master spec plus a phased build plan with acceptance tests per phase.                                                                                               |

### 1.2 Non-negotiable rules (carried from CRGO practice)

1. **AI output is never silently approved.** Every AI-created term, link or axiom starts as `proposed`. Only the owner changes status to `approved`, recorded with approver and date.
2. **Evidence kinds are kept apart** (documented, external, expert, inference, AI estimate). Library-style priors are never presented as evidence about an organisation.
3. **Source rights are respected.** Each source records its licence; the tool stores identifiers, short titles, paraphrases and counts rather than copying protected text, unless the source is marked reusable.
4. **Identifiers are opaque and persistent.** IRIs are never derived from labels; names live in labels.
5. **Reasoning, validation and numeric computation are separate steps** (reasoner, SHACL, SPARQL tests, Python).
6. **Confidential sources never go to a cloud model.** A source flagged confidential is only processed by a local backend.
7. **Pushing or releasing waits for the owner's explicit go-ahead.**

### 1.3 Out of scope for v1

ABox/instance extraction and record merging; in-app multi-user roles and sync; Windows/Linux builds; SPARQL endpoint hosting; leger.ca/cPanel upload; DOLCE or other alternative upper-ontology modules (kept as a documented extension point); automatic OWL import of arbitrary third-party ontologies beyond BOT-style slices.

---

## 2. Users and use cases

| User                                      | Need                                                                                 |
| ----------------------------------------- | ------------------------------------------------------------------------------------ |
| Ontology owner (primary; one per project) | Define requirements, supply sources, review and approve proposals, publish releases. |
| External reviewer                         | Review a subset of terms outside the app (workbook/report), return comments.         |
| Ontology consumer                         | Download a release bundle, read the docs site, resolve IRIs, run the CQ tests.       |
| Claude Code / agents                      | Drive the engine headless through CLI and MCP to build, test and release.            |

Main flows: create project → write requirements → add sources → run extraction → review and approve → run quality gate → publish release → export review pack for others → import review results → next version.

---

## 3. System architecture

```
Electron UI (TypeScript, React) ── HTTP/WebSocket on 127.0.0.1 ──► Python engine (FastAPI)
                                                                     │
        ┌────────────────┬──────────────┬───────────────┬────────────┴───────────┐
   Source adapters   LLM providers   Extraction     Build & gate            Publish
   (file, URL)    (Claude, oMLX,    pipelines     (ROBOT, HermiT,        (bundle, WIDOCO,
                   Ollama, LM       (staged,      SHACL, SPARQL,         GitHub, w3id,
                   Studio, OpenAI)  resumable)    pitfall scan)          Zenodo)
                                      │
                       Project folder (git) + SQLite index (rebuildable)
```

- **Engine:** Python 3.12, FastAPI, rdflib and Oxigraph for graphs, pyshacl, ROBOT/HermiT/ELK and WIDOCO through a bundled JRE (default 6 GB heap, overridable with `ROBOT_JAVA_ARGS`).
- **Engine API:** one versioned JSON API (OpenAPI) used by the UI, the CLI (`obai`) and an MCP server (`obai-mcp`). Anything the UI does must be possible headless.
- **Electron shell:** starts and supervises the engine, picks a free localhost port with a per-session token, never exposes the engine to the network.
- **Background jobs:** long operations (ingestion, extraction, reasoning, docs build) run as jobs with progress, cancel, resume and a persisted log.
- **Packaging:** signed and notarised macOS app bundling Python and a JRE; auto-update optional and off by default.
- **Secrets:** API keys in the macOS Keychain, never in the project folder.

---

## 4. Project folder (source of truth)

```
<project>/
  project.yaml            name, base IRI, version, licence, languages, profile, backends
  requirements/
    orsd.yaml             ORSD fields (section 7)
    cq/CQ-001.rq + CQ-001.yaml   SPARQL test + metadata + expected result
  sources/
    registry.tsv          one row per source (section 8)
    raw/ (git-ignored if confidential)   normalized/ (text + structure)   chunks/
  src/
    ids.tsv               minted opaque IDs: id, kind, first_version
    classes.tsv  properties.tsv  axioms.tsv
    valuesets/<scheme>.tsv      SKOS concepts per scheme
    mappings/<source>.tsv       cross-links with relation, confidence, status
    labels.tsv            id, lang, kind (label|definition|altLabel), text, status
    approvals.tsv         group, approver, date, decision
    proposals/            pending AI proposals (one file per run)
  imports/                seed lists and extracted slices (BFO, CCO, others)
  ontology/               GENERATED modules, full import file, vocab/
  shapes/                 SHACL (generated + hand-written)
  tests/                  fixtures: positive, negative, absent-data
  docs/                   generated site, hand-written sections, ADRs
  releases/               bundles, change reports, checksums
  .obai/index.sqlite      rebuildable index (git-ignored)
```

- Rule: **UI edits write to the TSV/YAML files**; the SQLite index is derived and can be deleted. A file watcher or explicit sync reconciles external edits (for example Claude Code or git pulls) and reports conflicts.
- The generator (`obai build`) is deterministic: same inputs, same Turtle. Every generated term gets governance annotations by construction, so none can be missing them.
- The project folder is a normal git repository; the app offers `git init`, status and commit but never pushes without confirmation.

---

## 5. Governance and provenance model

Carried from CRGO section 3.7. Local annotation properties (no PROV-O object properties, to stay in OWL 2 DL; a PROV-O mapping is published separately):

`governanceStatus` (proposed | approved | deprecated | rejected), `confidence` (high | medium | low), `confidenceRationale`, `evidenceSource` (⊑ dcterms:source), `derivedFrom`, `proposedBy`, `approvedBy`, `approvalDate`, `introducedIn`, `reviewNote`, `corroboratedBy`.

Additions for the tool:

- `sourceQuote`, `sourceLocation` (page/section/offset) and `sourceId` on every proposal, so a reviewer sees the evidence inline.
- `extractionRun` id and `model` (provider, model name, prompt version) on every AI proposal.
- Cross-links and axioms are assertions with axiom annotations (status, confidence, proposer, approver, date, group).
- **Approval by group**: groups such as `terms/<module>`, `links/<source>/<confidence>`, `axioms/<module>`, `valuesets/<scheme>`. Approving a group sets status on all members and records one row in `approvals.tsv`. Default recommendation: approve high and medium, keep low as `proposed`.
- Deprecation never deletes: terms keep their IRI, get `deprecated` status and `dcterms:isReplacedBy` where applicable.
- Changing an approved term returns it to `proposed` (re-approval needed), as with CRGO's reworded terms.

---

## 6. Default engineering profile (CRGO conventions, overridable)

| Setting           | Default                                                                                                             | Override                      |
| ----------------- | ------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| Upper ontology    | BFO-2020 (ISO/IEC 21838-2), core unmodified                                                                         | none, or another upper module |
| Mid-level         | ROBOT BOT slice of CCO from `imports/cco-seeds.txt`                                                                 | none, other slices            |
| OWL profile       | OWL 2 DL; stay in EL where possible; no inverse properties, no functional object properties (cardinality via SHACL) | any                           |
| IDs               | opaque `<PREFIX>_nnnnnnn`, minted once in `ids.tsv`                                                                 | pattern, width                |
| IRIs              | `https://w3id.org/<slug>/<version>/<module>` for version IRIs; base IRI per project                                 | any                           |
| Controlled lists  | SKOS scheme + OWL class with individuals                                                                            | SKOS only                     |
| Modules           | `gov`, `core`, `measure`, domain module(s); new content in new modules, approved modules unchanged                  | any layout                    |
| Labels            | language-tagged, `en` and `fr` required                                                                             | languages list                |
| Mapping relations | one typed sub-property of `skos:relatedMatch` per meaning and direction, with axiom annotations                     | skos only                     |
| Licence of output | chosen at project creation (e.g. CC BY, CC BY-NC)                                                                   | any                           |

Profile is a versioned `profile.yaml`; changing it triggers a rebuild and a diff of the generated ontology.

---

## 7. Stage 1 — Requirements and intended use

### 7.1 Guided ORSD (stored as `requirements/orsd.yaml`)

A step-by-step form, with Claude drafting suggestions that the owner accepts or edits:

1. Purpose and intended uses (several, ranked).
2. Scope and out-of-scope, with the domain definition.
3. Intended users and consuming systems (people, applications, agents).
4. Use cases and scenarios (each linked to the CQs that test it).
5. Non-functional requirements: languages, expressivity/profile, reasoner, size, performance of key queries.
6. Reuse: existing ontologies and vocabularies to import, align or avoid; licensing constraints per source.
7. Governance: approval rules, licence, release cadence, identifier policy.
8. Pre-glossary: initial list of domain terms with definitions and synonyms (EN/FR).

### 7.2 Competency questions

- Claude proposes CQs from the ORSD (natural language, EN/FR). The owner edits, ranks and approves.
- Each approved CQ is turned into a **SPARQL test** (`cq/CQ-nnn.rq`) with an expected result (`expected: rows | count | boolean | nonEmpty`) and optional negative and absent-data fixtures.
- At first the tests fail by design (the terms do not exist yet). The **requirements-coverage report** lists, per CQ and per use case: terms available, test status, and gaps.
- CQ types follow CRGO: identification, estimation, assessment, governance/quality.

### 7.3 Acceptance of the stage

ORSD complete (all required fields), at least one use case, at least one CQ per use case, every CQ with a runnable SPARQL stub.

---

## 8. Stage 2 — Gathering data and content

### 8.1 Source registry (`sources/registry.tsv`)

Fields: `source_id`, `title`, `type` (file | url | other), `origin` (path or URL), `retrieved_on`, `checksum` (SHA-256), `version/date of the source`, `language`, `licence/rights` (reusable | quote-limited | identifiers-only | private), `confidential` (yes/no), `authority` (primary | secondary | internal), `notes`, `status`.

### 8.2 Adapter interface

```
class SourceAdapter:
    name: str
    def discover(config) -> list[SourceRef]
    def fetch(ref) -> RawArtifact           # bytes + metadata
    def normalize(artifact) -> Document     # text, structure (headings, tables, pages), language
```

v1 adapters: **FileAdapter** (PDF, DOCX, MD, HTML, TXT, CSV/XLSX; folder drop and drag-and-drop) and **UrlAdapter** (page or list of pages; politeness, robots, snapshot stored with date and checksum). The interface and a test harness are documented so later adapters (WebResearch+ MCP, Google Drive, Obsidian vault, OWL/SKOS file import) plug in without engine changes. OCR for scanned PDFs is an optional normalizer step.

### 8.3 Processing

1. Normalize to structured text; keep page/section anchors for quote and location.
2. Language detection; sentence and section chunking with overlap; table extraction to rows.
3. Deduplicate near-identical documents (checksum, then shingle similarity); keep both registry rows with a `duplicateOf` link.
4. Rights gate: `identifiers-only` and `private` sources can be used for extraction, but quotes are limited or withheld from published output per their rights flag (the `sourceQuote` field is stripped from the release bundle for those sources).
5. Coverage view: which ORSD scope items and CQs have supporting sources, which have none (source-gap report); suggests searches/URLs to add.

### 8.4 Acceptance of the stage

Every source has a registry row, checksum and rights flag; re-ingesting an unchanged file is a no-op; changed files are detected and flagged as new versions; the source-gap report runs.

---

## 9. Stage 3 — Building the ontology

### 9.1 Pipeline (staged, resumable, each stage writes proposals, never approved terms)

1. **Term candidates**: per chunk, an LLM proposes candidate terms (noun phrases and relations) with the quote and location; terms are merged across chunks by normalized form and embedding similarity; frequency and source spread are recorded.
2. **Concepts and taxonomy**: cluster candidates into classes; propose `subClassOf` placement under the profile's upper/mid-level classes (BFO/CCO category chosen from a fixed list with a stated rationale); flag category mistakes (for example information entity placed under a material class).
3. **Properties**: propose object and data properties with domain/range (only where defined by the sources), characteristics kept within the profile, naming that avoids collisions with BFO/CCO relations.
4. **Definitions and labels**: genus-differentia definitions in EN and FR with source quote; synonyms; French terminology pass flags unverified translations.
5. **Value sets and vocabularies**: controlled lists as SKOS schemes with notations (official identifiers), broader links, and source/version.
6. **Cross-links**: propose mappings from ontology terms to external vocabularies (supplied as SKOS/OWL files or registry sources), with relation type, direction, confidence and rationale.
7. **Axioms (simple)**: domain/range, disjointness of siblings, some-values-from restrictions, with quote or rule as justification; each is a separate proposal.
8. **Reuse check**: before minting a term, search imported ontologies and vocabularies; propose reuse or alignment instead.

Each stage accepts a **prompt version** and **model** setting, logs prompts and responses (excluding confidential content when logging is off), and reports counts, cost and time.

### 9.2 LLM provider interface

```
class LLMProvider:
    id: str; capabilities: {json_mode, tools, max_context, local}
    def complete(messages, schema=None, params) -> Result
    def embed(texts) -> list[vector]       # optional; fallback to local embedding model
```

- Providers: Claude (default), OpenAI, oMLX, Ollama, LM Studio (OpenAI-compatible local servers), plus a generic OpenAI-compatible provider.
- Per-project settings: default provider and model, per-stage override, `local_only` switch, token and cost budget.
- Structured output is validated against JSON schemas; invalid output is retried, then recorded as a failed chunk.
- Confidential sources force `local` providers; the UI shows why a stage is blocked.
- Provider comparison tool: run one stage on a sample with two providers and show agreement and cost.

### 9.3 Review workspace (UI)

- **Proposal inbox** grouped by approval group and sorted by confidence; each item shows term, definition EN/FR, proposed parent, source quote with location and a link to the source viewer, confidence and rationale, and similar existing terms.
- Actions: approve, reject (with reason), edit and approve, defer, split, merge, mark deprecated. Bulk actions by group; confidence thresholds for bulk approval are shown, not auto-applied.
- **Graph and tree views** of the taxonomy; diff view against the previous version.
- **Review pack export/import**: an XLSX/CSV workbook (one row per proposal, with columns for decision and comment) and a printable bilingual HTML/PDF report for external reviewers; import validates IDs and applies decisions as `proposed` changes for the owner to confirm.
- Every decision is written to `approvals.tsv` and the term tables; nothing is applied silently.

### 9.4 Quality gate (`obai check`)

Runs on every build and before every release; each check has a pass/fail and a report:

1. **Build**: deterministic generation of modules, no term missing governance annotations, no orphan IDs.
2. **Reasoning**: HermiT consistency and unsatisfiable classes, ELK classification; profile check (OWL 2 DL, EL where claimed).
3. **SHACL**: generated shapes (value ranges, required labels EN/FR, required status and provenance, approved terms need approver and date) plus hand-written shapes; positive, negative and absent-data fixtures.
4. **Competency questions**: all approved CQs run; results and coverage report.
5. **Pitfall scan**: local implementation of the mechanically checkable OOPS! pitfalls (missing labels, domain/range omissions, unconnected classes, disjointness gaps); OOPS! service used when reachable.
6. **Governance**: no `approved` item without approver/date; no deprecated term without replacement or note; proposals confined to proposal files or marked.
7. **Language completeness**: EN/FR coverage report.
8. **Rights**: no restricted source text in output beyond its flag.
9. **Change report vs previous release** (section 10.4).

### 9.5 Iteration and accuracy measurement

- A **spot-check tool** draws a random sample (seeded) of proposals or links, shows them with evidence, records the reviewer's grade (correct, defensible, wrong, omission noted) and reports precision per confidence band, as done for CRGO's 50-family checks. Results are stored with the release and used to calibrate confidence labels.
- Prompt and rule changes made after seeing a benchmark's misses are recorded, and that benchmark is marked "no longer independent" (as in CRGO's blind-test log).

---

## 10. Stage 4 — Publishing and sharing

### 10.1 Release bundle (`releases/<version>/`)

- Modules and the full import file in **Turtle, JSON-LD and RDF/XML**; vocabularies as SKOS in separate files; proposals shipped separately from approved content (`*-proposed.ttl`).
- Version IRIs resolving to files at the release tag; ontology header with FAIR metadata (title, description, creators, contributors including the AI assistant with the statement that every element was approved by the owner, licence, version, previous version, issued date).
- `NOTICE.md`, `LICENSE`, `CITATION.cff` (version kept in sync by the release step), SHA-256 checksums, `CHANGELOG.md`.
- **Machine-readable change report** between two releases: added/removed/changed terms, altered axioms, deprecations, mapping changes, count of approvals; also in Markdown.
- Optional private-vocabulary exclusion: files from `private` sources are git-ignored and excluded from bundles.

### 10.2 Documentation site

- WIDOCO-generated **bilingual (EN/FR)** site; imported-ontology terms that are referenced keep labels and definitions so pages read well; introduction and references are replaced by hand-written sections from `docs/site-src/`, seeded from the ORSD (purpose, scope, use cases, competency questions and their test results).
- Generated "how to use" page with example SPARQL queries (from the CQs).
- Built to `docs/` for GitHub Pages.

### 10.3 GitHub

- The app prepares: repo scaffolding (README, LICENSE, `.gitignore` with private folders, CI workflow running `obai check`), commits, tag, release notes, Pages settings checklist. **Pushing, tag creation and release publication each require an explicit confirmation**; the app shows exactly what will be pushed. Uses the user's existing git credentials or `gh`, never stored in the project.

### 10.4 Persistent identifiers

- **w3id.org**: generates the `.htaccess` redirect rules (303: browsers to documentation, RDF clients to Turtle/JSON-LD/RDF-XML; version IRIs to release-tag files) and a ready-to-submit pull-request text; tracks submission status (not submitted | submitted | live). 1.0.0 is not released as "stable" until identifiers resolve (CRGO rule), configurable.
- **Zenodo**: generates `.zenodo.json` metadata (creators, licence, related identifiers, version) for the GitHub–Zenodo integration; records the DOI once minted.

### 10.5 Sharing

- Review pack (section 9.3) for external reviewers; read-only HTML report of the current state; downloadable bundle for consumers. No hosted service in v1.

### 10.6 Acceptance of the stage

Release bundle passes `obai check`; the generated docs build with no broken links; version IRIs resolve locally to the bundle files in a test harness; the change report matches a manual diff on a test pair; nothing is pushed without a confirmation event.

---

## 11. UI structure

Left navigation follows the stages: **Overview**, **Requirements**, **Sources**, **Build** (Proposals, Terms, Vocabularies, Mappings, Axioms), **Quality** (checks, CQ results, spot-checks), **Publish**, **Settings** (profile, providers, languages).

- Project dashboard: stage progress, counts by status and confidence, failing checks, language coverage.
- Everything has a keyboard-friendly review mode; long jobs show progress and can be cancelled.
- Fully bilingual: UI strings externalised in `en.json` and `fr.json`, language switch at runtime; project language list drives ontology-label columns. Design follows the owner's frontend aesthetics instruction (distinctive, no generic defaults).

---

## 12. Headless interface (Claude Code and agents)

CLI: `obai init | req | source add | ingest | extract <stage> | review export/import | build | check | release | docs | publish-prep`. MCP tools (read and propose only; approvals need the owner): `list_sources`, `search_terms`, `get_term`, `propose_term`, `list_proposals`, `run_check`, `run_cq`, `coverage_report`, `change_report`. `approve` is only exposed in an explicitly enabled owner mode and still writes the approver identity.

---

## 13. Non-functional requirements

| Area              | Requirement                                                                                                                                                                                                                          |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Privacy           | No telemetry by default; documents stay local unless a cloud provider is used for a non-confidential source; clear per-source indicator of where text will go.                                                                       |
| Reproducibility   | Deterministic builds; extraction runs record model, prompt version, parameters; runs are resumable.                                                                                                                                  |
| Performance       | Ingest 500 documents (\~50 MB text) in a background job; proposal inbox responsive at 50,000 proposals; HermiT/ROBOT run with configurable heap.                                                                                     |
| Robustness        | Crash-safe job log; atomic file writes; sync conflicts reported, never silently overwritten.                                                                                                                                         |
| Security          | Engine bound to localhost with session token; secrets in Keychain; sandboxed URL fetching with size and type limits; prompt-injection hygiene: document text is data, never instructions, and extraction output is schema-validated. |
| Accessibility     | Keyboard navigation, readable contrast, EN/FR.                                                                                                                                                                                       |
| Licensing hygiene | Dependency licence scan in CI; third-party ontologies listed in NOTICE with licence.                                                                                                                                                 |
| Testing           | Unit and integration tests for engine; end-to-end tests for UI flows; golden-file tests for generated Turtle.                                                                                                                        |

## 14. Phased build plan with acceptance tests

Each phase ends at a **checkpoint** for the owner (as with CRGO sprints). Phases are finite; scope growth moves to the next phase.

### Phase 0 — Foundations (engine skeleton and project folder)

Build: repo layout; project folder spec; `obai init`; TSV/YAML schemas with validation; deterministic generator for classes, properties, labels and governance annotations; ID minting; SQLite index rebuild. Accept: init creates a valid project; generator output is byte-identical on rerun; deleting the index and rebuilding gives identical queries; every generated term has annotations (test fails if one is dropped).

### Phase 1 — Quality gate

Build: ROBOT/HermiT/ELK wrappers with bundled JRE; profile check; SHACL generation and runner; CQ runner (Oxigraph); pitfall scan; governance and language checks; fixtures system (positive, negative, absent-data). Accept: a small hand-made fixture ontology passes; each negative fixture fails exactly the intended check; `obai check` runs in under a set time on the fixture; reports in Markdown and JSON.

### Phase 2 — Requirements stage

Build: ORSD model, guided flow (CLI first, UI later in Phase 6), CQ drafting with Claude, CQ-to-SPARQL step, coverage report. Accept: for a sample domain, ORSD completes; CQs yield runnable SPARQL stubs; the coverage report lists failing CQs and unmet use cases.

### Phase 3 — Sources and ingestion

Build: registry, FileAdapter, UrlAdapter, normalizers (PDF, DOCX, HTML, MD, CSV/XLSX, optional OCR), chunking, dedup, rights gate, source-gap report, adapter test harness. Accept: a mixed corpus of at least 6 formats ingests with correct checksums and anchors; reingest is a no-op; changed file detected; confidential flag blocks cloud providers in a test.

### Phase 4 — LLM provider layer and extraction pipeline

Build: provider interface and implementations (Claude, OpenAI, one local OpenAI-compatible, oMLX, Ollama, LM Studio); schema validation and retries; stages 9.1(1)–(8); proposal files with quotes and confidence; budget limits; provider comparison tool. Accept: end-to-end on the sample corpus with two providers produces valid proposals with quotes that match the source text (automated quote-in-source check, 100%); no stage writes `approved`; cancellation and resume work.

### Phase 5 — Review, approval and governance

Build: approval groups and `approvals.tsv`; apply/reject/edit logic; deprecation; review-pack export and import; spot-check tool and precision reporting; re-approval rule for changed terms. Accept: approving a group updates status and records approver/date; changing an approved term returns it to proposed; a review pack round trip applies decisions exactly; SHACL rejects approved-without-approver.

### Phase 6 — Electron UI

Build: shell, engine supervision, navigation by stage, requirements forms, source manager, proposal inbox, term and taxonomy views, quality dashboard, settings, EN/FR strings; signed, notarised build. Accept: every UI action maps to an engine API call also available in the CLI; full flow from empty project to approved terms completed in the UI on the sample corpus; language switch covers all strings (missing-string test).

### Phase 7 — Publishing

Build: release bundle, multi-format serialisation, change report, WIDOCO bilingual docs, repo scaffolding and CI, GitHub prepare/confirm flow, w3id rules generator, Zenodo metadata, CITATION sync. Accept: bundle passes the gate; docs build; change report matches manual diff; version IRIs resolve in a local harness; no push without confirmation.

### Phase 8 — Benchmark and hardening

Build: assemble the FCGO source corpus (and CAO if available) as a test project; run the full flow with the default and one alternative provider; produce the comparison report. Accept (targets to be confirmed after a first measurement, not promises): coverage of hand-built classes and relations reported with recall and precision; a seeded sample of at least 100 proposals graded, with precision per confidence band; high-confidence precision ≥ 90%; zero logical inconsistencies; CQ pass rate reported; benchmark marked "not independent" after any tuning done on it. Also: performance tests, security review, accessibility pass, documentation, first public release.

---

## 15. Open items and risks

| Item                          | Note                                                                                                                                                                    |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Licence of the tool           | Open-source licence to choose before first release (MIT/Apache-2.0 vs a copyleft licence); generated ontologies are independent of it.                                  |
| Benchmark corpus rights       | FCGO sources may include copyrighted material; the test project keeps raw sources private and publishes only identifiers and metrics.                                   |
| LLM quality variance          | Local models may produce weaker extraction; the provider comparison tool and per-band precision make this visible; confidence labels are calibrated per provider.       |
| Electron size and Java bundle | App size grows with a bundled JRE and Python; acceptable for v1, revisit packaging later.                                                                               |
| Windows support               | Not in v1; the engine avoids macOS-only code outside packaging and Keychain access.                                                                                     |
| Cloud use of documents        | Policies (for example university) may restrict cloud processing; the confidential flag and `local_only` mode are the controls.                                          |
| ABox and richer axioms        | Deferred; the pipeline stages are designed so a record-extraction stage can be added without changing the folder format.                                                |
| Unverified statistics         | Targets in Phase 8 are placeholders until measured; CRGO's own link-quality figures (83% correct, 99% defensible) are a reference point, not a guarantee for this tool. |

## 16. Glossary

**ORSD** ontology requirements specification document. **CQ** competency question. **TBox** terminological part (classes, properties, axioms). **ABox** assertional part (individuals). **BOT** ROBOT's bottom-up module extractor. **Approval group** set of proposals approved together. **Proposal** any AI-suggested term, link or axiom awaiting review.

## 17. Provenance of this specification

Built from the owner's project brief (OntologyBuilder AI) and the CRGO design decisions and Stage 0 gap analysis (conventions, governance, quality gate, release and w3id practice), together with the FCGO, CAO and AAO project decisions (autonomous ontologies, EN/FR labels, `proposed` until the owner approves, GitHub publication and v0.1.0 tags), and the 16 answers of the owner on 2026-11-26.