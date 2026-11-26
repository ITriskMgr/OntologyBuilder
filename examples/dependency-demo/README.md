# Dependency demo fixture (synthetic)

Everything in this folder is **original synthetic text written for OntologyBuilder AI tests**. Agent A, skill S and their releases are fictional. No real project (CRGO, FCGO, CAO, AAO, Obsidian, AgentFlow+) is represented.

- `sources/` — two bilingual Markdown sources, registered in place and never modified by the engine.
  - `agent-a-manifest.md` (SRC-001, reusable): declares skill S release 2 as a dependency.
  - `background-note.md` (SRC-002, identifiers-only, confidential): only mentions skill S release 1. It carries a planted canary string that must never reach a release.
- `recordings/term-extraction@1.json` — the **recorded provider**: hand-authored responses keyed by prompt version and passage hash. Not language-model output.
- `inputs/` — ORSD, design revision and CQ-001 with its query template.
- `fixtures/` — hand-authored instance graphs for CQ-001 (kept outside the ontology).
