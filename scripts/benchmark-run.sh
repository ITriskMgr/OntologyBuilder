#!/usr/bin/env bash
# Benchmark extraction runs (increment F), started by the owner in a terminal. Runs never merge into proposals:
# candidates stay in the run, then they are aligned with the frozen reference and the report is refreshed.
#   scripts/benchmark-run.sh estimate                 cost and size of a cloud run (nothing sent)
#   scripts/benchmark-run.sh local MODEL              oMLX on this Mac, no charge (7,517 passages: hours)
#   scripts/benchmark-run.sh cloud CAP_USD            Claude Haiku 5.5, hard cap CAP_USD, your signed authorization
#   scripts/benchmark-run.sh resume RUN-ID [CAP_USD]  continue a cancelled run (oMLX), or a budget-stopped cloud run
#                                                     under a new TOTAL cap that you sign (spending so far counts)
#   scripts/benchmark-run.sh report                   refresh benchmark/report.md and public-metrics.json
# Workspace: $OBAI_BENCH_DIR or ~/ClaudeCodeProjects/OntologyBuilder-benchmark/crgo
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OBAI="$ROOT/.venv/bin/obai"
W="${OBAI_BENCH_DIR:-$HOME/ClaudeCodeProjects/OntologyBuilder-benchmark/crgo}"
[[ -f "$W/benchmark/manifest.yaml" ]] || { echo "no frozen benchmark at $W (obai benchmark init)" >&2; exit 2; }
ob() { "$OBAI" --project "$W" "$@"; }
enrol() {  # the owner key signs paid runs: enrol it in the benchmark workspace once (Touch ID or password)
  if ! ob --json owner show | grep -q '"matches_this_mac": true'; then
    echo "== enrol your owner key in the benchmark workspace (Touch ID or password)"
    "$OBAI" owner show >/dev/null 2>&1 || true
    ob owner enroll
  fi
}
MODE="${1:-}"
case "$MODE" in
  estimate)
    ob --json benchmark estimate --provider claude --model claude-haiku-5-5 --budget-usd 5 ;;
  local)
    [[ -t 0 ]] || { echo "Run this in a terminal: it asks for your confirmation." >&2; exit 2; }
    [[ -n "${2:-}" ]] || { echo "usage: benchmark-run.sh local MODEL   (MODEL from: obai providers probe omlx)" >&2; exit 2; }
    "$OBAI" providers configure omlx --model "$2" >/dev/null
    echo "== frozen inputs"; ob --json benchmark show | python3 -c 'import json,sys; d=json.load(sys.stdin); print("problems:", d["frozen_problems"] or "none")'
    echo "== oMLX extraction (no merge); progress follows"
    ob extract --provider omlx --no-merge | tee "$W/.last-run.txt"
    RID="$(grep -oE 'RUN-[0-9]+' "$W/.last-run.txt" | tail -1)"
    ob --json benchmark align --run "$RID"; ob benchmark report >/dev/null; echo "report: $W/benchmark/report.md" ;;
  cloud)
    [[ -t 0 ]] || { echo "Run this in a terminal: it asks for your signed authorization." >&2; exit 2; }
    CAP="${2:?usage: benchmark-run.sh cloud CAP_USD}"
    enrol
    echo "== Claude Haiku 5.5, cap US\$$CAP: plan, typed digest, Touch ID, run (no merge)"
    ob extract --provider claude --model claude-haiku-5-5 --budget-usd "$CAP" --no-merge | tee "$W/.last-run.txt"
    RID="$(grep -oE 'RUN-[0-9]+' "$W/.last-run.txt" | tail -1)"
    ob --json benchmark align --run "$RID"; ob benchmark report >/dev/null; echo "report: $W/benchmark/report.md" ;;
  resume)
    RID="${2:?usage: benchmark-run.sh resume RUN-ID [NEW_TOTAL_CAP_USD]}"
    [[ "$RID" =~ ^RUN-[0-9]+$ ]] || { echo "RUN-ID is the ID a run printed, such as RUN-0003" >&2; exit 2; }
    [[ -f "$W/private/run-cache/$RID/state.json" ]] || { echo "no run $RID in $W; start one with: cloud CAP or local MODEL" >&2; exit 2; }
    if [[ -n "${3:-}" ]]; then
      [[ -t 0 ]] || { echo "Run this in a terminal: a paid resume asks for your signed authorization." >&2; exit 2; }
      enrol
      echo "== resume $RID on Claude Haiku 5.5 with a new TOTAL cap of US\$$3 (spending so far counts; you sign it)"
      ob extract --provider claude --model claude-haiku-5-5 --budget-usd "$3" --resume "$RID" --no-merge
    else ob extract --provider omlx --resume "$RID" --no-merge; fi
    ob --json benchmark align --run "$RID"; ob benchmark report >/dev/null; echo "report: $W/benchmark/report.md" ;;
  report)
    ob benchmark report >/dev/null; cat "$W/benchmark/report.md" ;;
  *) echo "usage: scripts/benchmark-run.sh estimate | local MODEL | cloud CAP_USD | resume RUN-ID [CAP_USD] | report" >&2; exit 2 ;;
esac
