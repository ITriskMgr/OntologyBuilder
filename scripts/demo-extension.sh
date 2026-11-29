#!/usr/bin/env bash
# Extension mode (increment B exit): an additive module beside an unchanged, pinned baseline.
# Scripted fixture owner, offline. Output: workspace/extension-project
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OBAI="$ROOT/.venv/bin/obai"; PY="$ROOT/.venv/bin/python"; X="$ROOT/examples/extension-demo"
OUT="${OBAI_EXT_DIR:-$ROOT/workspace/extension-project}"
[[ "$(basename "$OUT")" == extension-project* ]] || { echo "Refusing: OBAI_EXT_DIR must end in extension-project" >&2; exit 1; }
rm -rf "$OUT"
step() { printf '\n== %s\n' "$*"; }
ob() { "$OBAI" --project "$OUT" "$@"; }
step "Initialise the extension project (its own namespace)"
"$OBAI" init "$OUT" --name "Agent dependency extension" --base-iri "https://example.org/agentdep/" --owner "Demo owner" \
  --fixture --data-origin "Synthetic fixture: original text and a synthetic baseline written for OntologyBuilder AI tests." >/dev/null
ob --request-id e-orsd orsd save "$X/inputs/orsd.yaml" >/dev/null
mkdir -p "$OUT/../ext-fixtures" && cp "$X/fixtures/positive.ttl" "$OUT/../ext-fixtures/"
ob --request-id e-cq cq add "$X/inputs/CQ-001.yaml" "$X/inputs/CQ-001.rq" --fixtures "$OUT/../ext-fixtures" >/dev/null
ob --request-id e-src source add "$X/sources/integration-note.md" --title "Integration note" --rights reusable >/dev/null
step "Register the baseline read-only (pinned ontology + its own query, fixture and expected answer)"
ob --request-id e-base baseline add "$X/baseline" --id skillcat --version 1.0.0 --license CC0-1.0
ob baseline inspect skillcat | "$PY" -c "import json,sys; i=json.load(sys.stdin); print('inventory:', i['counts'], '| unsupported:', len(i['unsupported_constructs']), '|', i['ownership'])"
ob --request-id e-design design submit "$X/inputs/design.yaml" >/dev/null
ob --request-id e-publication publish metadata "$X/inputs/publication.yaml" >/dev/null
"$PY" -m obai.testing --project "$OUT" accept-requirements >/dev/null
"$PY" -m obai.testing --project "$OUT" approve-design ODS-001 >/dev/null
step "Propose the extension terms (the range reuses the baseline's SC_0000002)"
for f in "$X"/inputs/proposals/*.yaml; do ob --request-id "e-$(basename "$f" .yaml)" proposal add "$f"; done
"$PY" -m obai.testing --project "$OUT" approve-group terms/core >/dev/null
"$PY" -m obai.testing --project "$OUT" accept-safeguards >/dev/null
step "Build, gate (QA-BASELINE-01 reruns the baseline query), release, verify"
ob build >/dev/null
ob --json check | "$PY" -c "import json,sys; r=json.load(sys.stdin); print({c['id']: c['status'] for c in r['gate']['checks']}); print('ok:', r['ok'])"
ob release prepare | grep -E '"status"'
"$OBAI" --json release verify "$OUT/releases/0.1.0" | "$PY" -c "import json,sys; print('verify ok:', json.load(sys.stdin)['ok'])"
cmp -s "$X/baseline/skill-catalogue-1.0.0.ttl" "$OUT/releases/0.1.0/imports/skillcat-1.0.0.ttl" && echo "baseline shipped byte-identical"
