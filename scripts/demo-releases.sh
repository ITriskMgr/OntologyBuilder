#!/usr/bin/env bash
# Part 7 second and third releases on top of scripts/demo.sh (scripted fixture owner, offline).
#   0.2.0  French label of declaresDependency changes; the IRI stays; translation decision recorded → editorial
#   0.3.0  declaresDependency's range is broadened → breaking → blocked until a migration note exists and is signed
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OBAI="$ROOT/.venv/bin/obai"; PY="$ROOT/.venv/bin/python"
OUT="${OBAI_DEMO_DIR:-$ROOT/workspace/demo-project}"
step() { printf '\n== %s\n' "$*"; }
ob() { "$OBAI" --project "$OUT" "$@"; }
[[ -f "$OUT/releases/0.1.0/manifest.json" ]] || OBAI_DEMO_DIR="$OUT" "$ROOT/scripts/demo.sh" >/dev/null
step "Release 0.2.0: French label revised by the owner (editorial)"
ob --request-id rel2-revise proposal revise P-0003 --label "fr=déclare comme dépendance" --translation fr=revised-by-owner
"$PY" -m obai.testing --project "$OUT" approve-group terms/core >/dev/null
ob --request-id rel2-version version set 0.2.0
ob release prepare | grep -E '"status"|"path"'
"$PY" -c "import json,sys; c=json.load(open(sys.argv[1])); print('compatibility:', c['classification'])" "$OUT/releases/0.2.0/compatibility.json"
step "Release 0.3.0: the predicate's range is broadened (breaking)"
ob --request-id rel3-revise proposal revise P-0003 --range https://example.org/obuv/ArtifactRevision \
  --definition "en=Relates an agent revision to any artifact revision it declares it requires."
"$PY" -m obai.testing --project "$OUT" approve-group terms/core >/dev/null
ob --request-id rel3-version version set 0.3.0
if ob release prepare >/dev/null 2>"$OUT/../release-0.3.0.err"; then echo "unexpected: released without a migration note"; exit 1; fi
echo "blocked as expected: $(grep -o 'breaking changes since [0-9.]*' "$OUT/../release-0.3.0.err")"
mkdir -p "$OUT/docs/migrations"
printf '# Migration to 0.3.0\n\n`declaresDependency` now accepts any artifact revision as its object.\n' > "$OUT/docs/migrations/0.3.0.md"
if ob release prepare >/dev/null 2>"$OUT/../release-0.3.0.err"; then echo "unexpected: released with an unsigned migration note"; exit 1; fi
echo "blocked as expected: $(grep -o 'migration notes have changed since your signature' "$OUT/../release-0.3.0.err")"
ob --request-id rel3-note reconcile --accept >/dev/null   # the note was written outside OntologyBuilder
"$PY" -m obai.testing --project "$OUT" accept-safeguards >/dev/null
ob release prepare | grep -E '"status"|"path"'
for v in 0.1.0 0.2.0 0.3.0; do printf '%s verify: ' "$v"; "$OBAI" --json release verify "$OUT/releases/$v" | "$PY" -c "import json,sys; print(json.load(sys.stdin)['ok'])"; done
