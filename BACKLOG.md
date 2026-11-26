# Backlog

Findings and deferred work. Numbered; never renumber.

| # | Item | Source | Status |
|---|---|---|---|
| 1 | Packaging spike: unsigned .app bundling the Python engine (first item of increment B, full packaging in D). | Grilling Q6 | open |
| 2 | MCP server (`obai-mcp`) with read/propose/validate/preview only, on the same ApplicationService. | Grilling Q5 | open (B) |
| 3 | Same-user processes can fake a terminal (`script`, pty) or spawn their own engine with their own owner secret; owner authority stops name/flag/env impersonation, not a hostile same-user process. Consider a signed-helper or Keychain-bound owner key. | Increment A | open |
| 4 | Term tables (`classes.tsv`, `labels.tsv`) from D5 are not generated yet; proposals + approval events are canonical and the build reads them. Decide in B whether the TSV tables become an authored source or a projection. | Increment A | open |
| 5 | Only Markdown sources are normalized; SRC-01 formats (PDF, DOCX, HTML, CSV/XLSX, URLs) arrive in C. | Increment A | open |
| 6 | Reasoner, SHACL, profile checks and the OOPS-style pitfall scan are not run; increment A's quality gate is the CQ oracle plus governance/leak checks. | Increment A | open (B) |
| 7 | The CLI request ID defaults to a random value, so `meta/requests/` differs between runs (content and bundles do not). | Increment A | open |
| 8 | The tool licence must be chosen before anything is pushed to the public GitHub repo. | Spec §9 | owner decision |
