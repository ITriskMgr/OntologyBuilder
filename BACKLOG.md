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
| 8 | The tool licence must be chosen before anything is pushed to the public GitHub repo. `docs/spec/` (committed) names the owner and private projects: decide whether it is published. | Spec §9 | owner decision |
| 9 | **`obai serve --session-from-stdin` lets whoever starts the engine choose the owner secret**, so a same-user agent can approve through its own engine (recorded as `desktop-shell-session-touchid-unverified`). First decision of increment B: e.g. a Keychain item with user-presence access control that only the signed shell can use, or approvals signed by a Secure Enclave key after Touch ID. | Increment A review | open — first in B |
| 10 | `OBAI_READY` was printed before uvicorn listened (fixed in 0.1.2); the shell smoke test did not catch it. | Increment A review | fixed |
