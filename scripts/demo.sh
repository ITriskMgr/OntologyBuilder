#!/usr/bin/env bash
# Reproduce the part 7 dependency demo offline through the normal obai commands.
#   scripts/demo.sh                 scripted fixture owner (test-fixture behavior)
#   scripts/demo.sh --interactive   you approve: typed digest, then Touch ID or your password
# Output project: workspace/demo-project (or $OBAI_DEMO_DIR, which must end in demo-project)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OBAI="${OBAI_BIN:-$ROOT/.venv/bin/obai}"          # OBAI_BIN: e.g. the packaged app's frozen engine
PY="$ROOT/.venv/bin/python"
DEMO="${OBAI_EXAMPLES_DIR:-$ROOT/examples/dependency-demo}"
if [[ -n "${OBAI_BIN:-}" ]]; then FIX=("$OBAI" fixture-owner); else FIX=("$PY" -m obai.testing); fi
OUT="${OBAI_DEMO_DIR:-$ROOT/workspace/demo-project}"
MODE="scripted"
[[ "${1:-}" == "--interactive" ]] && MODE="interactive"
[[ -x "$OBAI" ]] || { echo "Run scripts/setup.sh first (or set OBAI_BIN)." >&2; exit 1; }
[[ "$(basename "$OUT")" == demo-project* ]] || { echo "Refusing: OBAI_DEMO_DIR must end in demo-project" >&2; exit 1; }
rm -rf "$OUT"
step() { printf '\n== %s\n' "$*"; }
ob() { "$OBAI" --project "$OUT" "$@"; }

ORIGIN="Synthetic fixture: original EN/FR text written for OntologyBuilder AI tests; vocabulary candidates from the recorded provider (hand-authored, not model output)."
step "1. Initialise project ($MODE owner)"
if [[ $MODE == scripted ]]; then
  "$OBAI" init "$OUT" --name "Agent skill dependency demo" --base-iri "https://example.org/ob/" \
    --owner "Demo owner" --fixture --data-origin "$ORIGIN" >/dev/null
else
  "$OBAI" init "$OUT" --name "Agent skill dependency demo" --base-iri "https://example.org/ob/" \
    --owner "${OBAI_OWNER_NAME:-Project owner}" --data-origin "$ORIGIN" >/dev/null
fi
if [[ $MODE == interactive ]]; then
  step "1b. Owner key (Secure Enclave): create once per Mac, enrol for this project (Touch ID or password)"
  [[ "$("$OBAI" --json owner show | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["local_fingerprint"] or "")')" ]] \
    || "$OBAI" owner create-key
  ob owner enroll
fi
step "2. ORSD, competency question CQ-001 and fixtures"
ob --request-id demo-orsd orsd save "$DEMO/inputs/orsd.yaml"
ob --request-id demo-cq cq add "$DEMO/inputs/CQ-001.yaml" "$DEMO/inputs/CQ-001.rq" --fixtures "$DEMO/fixtures"
step "2b. Owner accepts the ORSD and CQ-001 (the test oracle)"
if [[ $MODE == scripted ]]; then
  "${FIX[@]}" --project "$OUT" accept-requirements
else
  ob orsd accept
  ob cq accept CQ-001
fi
step "3. Register sources in place (read-only)"
ob --request-id demo-src1 source add "$DEMO/sources/agent-a-manifest.md" --title "Agent A manifest" --rights reusable --authority primary
ob --request-id demo-src2 source add "$DEMO/sources/background-note.md" --title "Background note" --rights identifiers-only --confidential --authority internal
step "3b. Pin the original upper vocabulary in the import lock (copy + checksum)"
ob --request-id demo-import import add "$DEMO/imports/obuv-0.1.0.ttl" --id obuv --version 0.1.0 --license CC0-1.0
step "4. Submit design revision ODS-001 (it snapshots the import lock)"
ob --request-id demo-design design submit "$DEMO/inputs/design.yaml"
ob --request-id demo-publication publish metadata "$DEMO/inputs/publication.yaml"
step "5. Owner approves the design"
if [[ $MODE == scripted ]]; then
  "${FIX[@]}" --project "$OUT" approve-design ODS-001
else
  ob design approve ODS-001
fi
step "6. Term extraction with the RECORDED provider (no network, no credentials)"
ob --request-id demo-extract extract --provider recorded --recording "$DEMO/recordings/term-extraction@1.json"
step "7. Owner approves group terms/core"
ob review show terms/core
if [[ $MODE == scripted ]]; then
  "${FIX[@]}" --project "$OUT" approve-group terms/core
else
  ob review approve terms/core
fi
step "7b. Owner signs the source rights, quality rules and migration notes (needed before a release)"
if [[ $MODE == scripted ]]; then
  "${FIX[@]}" --project "$OUT" accept-safeguards
else
  ob safeguards sign
fi
step "8. An unapproved change: propose a new French label for declaresDependency"
ob --request-id demo-revise proposal revise P-0003 --label "fr=déclare comme dépendance"
step "9. Build, check and prepare the local release bundle"
ob build
ob check >/dev/null && echo "CQ checks: all scenarios as expected"
ob release prepare
step "10. Verify the bundle as a consumer would"
"$OBAI" release verify "$OUT/releases/0.1.0"
if [[ $MODE == scripted ]]; then
  step "11. Publication: clean tree, owner authorization, local folder destination, consumer verification"
  ob --request-id demo-pub-prepare publish prepare 0.1.0 | grep -E '"commit"|"files"'
  SITE="$(dirname "$OUT")/demo-site"
  if [[ -d "$SITE" ]]; then rm -rf "${SITE:?}"; fi
  AUTH="$("${FIX[@]}" --project "$OUT" authorize-publication 0.1.0 "folder:$SITE" | sed -n 's/.*"event": "\(EV-[0-9]*\)".*/\1/p' | head -1)"
  ob --request-id demo-pub-submit publish submit 0.1.0 --authorization "$AUTH" | grep -E '"state"'
  "$OBAI" publish verify "$SITE/0.1.0" | grep -E '"ok"' | head -1
  echo "Site:    $SITE (0.1.0/, latest/, .htaccess; docs in latest/docs/index-en.html and index-fr.html)"
fi
step "Done"
echo "Project: $OUT"
echo "Bundle:  $OUT/releases/0.1.0"
