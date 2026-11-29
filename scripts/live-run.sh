#!/usr/bin/env bash
# Live extraction runs for the increment C exit test, on the synthetic demo corpus only.
# Run them yourself, in a terminal:
#   scripts/live-run.sh local [MODEL]   oMLX on this Mac (no charge); MODEL from `obai providers probe omlx`
#   scripts/live-run.sh cloud           Claude Haiku 5.5, hard cap US$1. On a new project you sign three times:
#                                       your key, the source rights, then the authorization of this run
# Before: `.venv/bin/obai secrets set omlx` (local) / `.venv/bin/obai secrets set anthropic` (cloud).
# Each run is a real (non-fixture) project under workspace/live-run/ so decisions are yours, not scripted.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OBAI="$ROOT/.venv/bin/obai"
MODE="${1:-}"
[[ "$MODE" == local || "$MODE" == cloud ]] || { echo "usage: scripts/live-run.sh local [MODEL] | cloud" >&2; exit 2; }
[[ -t 0 ]] || { echo "Run this in a terminal: it asks for your confirmation." >&2; exit 2; }
OUT="${OBAI_LIVE_DIR:-$ROOT/workspace/live-run}/$MODE-project"
if [[ ! -f "$OUT/project.yaml" ]]; then
  "$OBAI" init "$OUT" --name "Live $MODE run on the synthetic demo corpus" --base-iri "https://example.org/live/" \
    --owner "${OBAI_OWNER_NAME:-Project owner}" \
    --data-origin "Synthetic EN/FR demo corpus written for OntologyBuilder AI tests; LIVE $MODE model output." >/dev/null
  "$OBAI" --project "$OUT" --request-id s1 source add "$ROOT/examples/dependency-demo/sources/agent-a-manifest.md" \
    --title "Agent A manifest" --rights reusable >/dev/null
  "$OBAI" --project "$OUT" --request-id s2 source add "$ROOT/examples/dependency-demo/sources/background-note.md" \
    --title "Background note" --rights identifiers-only --confidential >/dev/null
  "$OBAI" --project "$OUT" --request-id s3 source root "$ROOT/examples/corpus-demo" --rights reusable >/dev/null
fi
echo "Project: $OUT"
if [[ "$MODE" == local ]]; then
  if [[ -n "${2:-}" ]]; then "$OBAI" providers configure omlx --model "$2" >/dev/null; fi
  echo "== probe oMLX"; "$OBAI" providers probe omlx | sed -n '1,25p' || true
  if ! "$OBAI" --json providers list | python3 -c 'import json,sys; d=json.load(sys.stdin); r=[p for p in (d if isinstance(d,list) else d.get("providers",[])) if p.get("id")=="omlx"]; sys.exit(0 if r and r[0].get("model") else 1)'; then
    echo "No oMLX model is set. Pick one from the probe above, then: scripts/live-run.sh local MODEL" >&2; exit 2
  fi
  echo "== plan and run (you confirm)"; "$OBAI" --project "$OUT" extract --provider omlx
else
  if ! "$OBAI" --project "$OUT" --json owner show | grep -q '"matches_this_mac": true'; then
    echo "== enrol your owner key in this project (Touch ID or password)"
    "$OBAI" owner show >/dev/null 2>&1 || true
    "$OBAI" --project "$OUT" owner enroll
  fi
  echo "== sign the source rights as they are (typed digest, then Touch ID or password); asks nothing if already signed"
  "$OBAI" --project "$OUT" safeguards sign
  echo "== plan, authorize (typed digest, then Touch ID or password) and run, cap US\$1"
  "$OBAI" --project "$OUT" extract --provider claude --model claude-haiku-5-5 --budget-usd 1
fi
echo "== run records"; "$OBAI" --project "$OUT" run list
