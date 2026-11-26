#!/usr/bin/env bash
# One-time setup from a clean checkout (needs network for pip and npm only).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${OBAI_PYTHON:-$(command -v python3.12 || true)}"
[[ -n "$PY" ]] || { echo "Python 3.12 is required (set OBAI_PYTHON)." >&2; exit 1; }
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  "$PY" -m venv "$ROOT/.venv"
fi
"$ROOT/.venv/bin/pip" install -q --upgrade pip
"$ROOT/.venv/bin/pip" install -q -r "$ROOT/engine/requirements.lock"
"$ROOT/.venv/bin/pip" install -q --no-deps -e "$ROOT/engine"
if [[ -f "$ROOT/app/package-lock.json" && ! -d "$ROOT/app/node_modules" ]]; then
  (cd "$ROOT/app" && npm ci --no-audit --no-fund)
fi
echo "setup complete: $("$ROOT/.venv/bin/obai" --version)"
