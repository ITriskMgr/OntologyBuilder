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
# WIDOCO (bilingual ontology documentation): pinned in tools/widoco.lock, verified by SHA-256.
WIDOCO_VER="$(sed -n 's/^version=//p' "$ROOT/tools/widoco.lock")"
WIDOCO_URL="$(sed -n 's/^url=//p' "$ROOT/tools/widoco.lock")"
WIDOCO_SHA="$(sed -n 's/^sha256=//p' "$ROOT/tools/widoco.lock")"
WIDOCO_JAR="$ROOT/.tools/widoco/$WIDOCO_VER/widoco.jar"
if [[ ! -f "$WIDOCO_JAR" ]]; then
  mkdir -p "$(dirname "$WIDOCO_JAR")"
  echo "downloading widoco.jar $WIDOCO_VER from $WIDOCO_URL"
  curl -fsSL --max-time 600 -o "$WIDOCO_JAR.part" "$WIDOCO_URL"
  mv "$WIDOCO_JAR.part" "$WIDOCO_JAR"
fi
if [[ "$(shasum -a 256 "$WIDOCO_JAR" | cut -d' ' -f1)" != "$WIDOCO_SHA" ]]; then
  echo "widoco.jar checksum mismatch (expected $WIDOCO_SHA); remove $WIDOCO_JAR and rerun" >&2; exit 1
fi
# ROBOT (HermiT, ELK, profile checks): pinned in tools/robot.lock, verified by SHA-256; never run unverified.
ROBOT_VER="$(sed -n 's/^version=//p' "$ROOT/tools/robot.lock")"
ROBOT_URL="$(sed -n 's/^url=//p' "$ROOT/tools/robot.lock")"
ROBOT_SHA="$(sed -n 's/^sha256=//p' "$ROOT/tools/robot.lock")"
ROBOT_JAR="$ROOT/.tools/robot/$ROBOT_VER/robot.jar"
if [[ ! -f "$ROBOT_JAR" ]]; then
  mkdir -p "$(dirname "$ROBOT_JAR")"
  echo "downloading robot.jar $ROBOT_VER from $ROBOT_URL"
  curl -fsSL --max-time 600 -o "$ROBOT_JAR.part" "$ROBOT_URL"
  mv "$ROBOT_JAR.part" "$ROBOT_JAR"
fi
if [[ "$(shasum -a 256 "$ROBOT_JAR" | cut -d' ' -f1)" != "$ROBOT_SHA" ]]; then
  echo "robot.jar checksum mismatch (expected $ROBOT_SHA); remove $ROBOT_JAR and rerun" >&2; exit 1
fi
[[ -x "$ROOT/.tools/jre/bin/java" ]] || /usr/libexec/java_home -v 17 >/dev/null 2>&1 || { echo "Java 17 is required for the quality gate (or run: scripts/jdk.sh jre .tools/jre)" >&2; exit 1; }
# Embedding model (semantic candidate matching): pinned files and SHA-256 in tools/models.lock.
MODEL_DIR="$ROOT/.tools/models/minilm-$(sed -n 's/^revision=//p' "$ROOT/tools/models.lock" | cut -c1-7)"
mkdir -p "$MODEL_DIR"
grep '^file=' "$ROOT/tools/models.lock" | while IFS='|' read -r nameurl url sha size; do
  name="${nameurl#file=}"
  if [[ ! -f "$MODEL_DIR/$name" ]]; then
    echo "downloading $name ($size bytes) from Hugging Face"
    curl -fsSL --max-time 900 -o "$MODEL_DIR/$name.part" "$url"
    mv "$MODEL_DIR/$name.part" "$MODEL_DIR/$name"
  fi
  if [[ "$(shasum -a 256 "$MODEL_DIR/$name" | cut -d' ' -f1)" != "$sha" ]]; then
    echo "$name checksum mismatch (expected $sha); remove it and rerun" >&2; exit 1
  fi
done
# Owner-key helper (Secure Enclave). Rebuilt when the source is newer than the binary.
HELPER="$ROOT/.venv/bin/obai-owner-key"
if command -v swiftc >/dev/null 2>&1; then
  if [[ ! -x "$HELPER" || "$ROOT/tools/owner-key/main.swift" -nt "$HELPER" ]]; then
    swiftc -O -target arm64-apple-macos26.0 "$ROOT/tools/owner-key/main.swift" -o "$HELPER"  # minimum macOS 26
  fi
else
  echo "warning: swiftc not found; owner approvals (Touch ID signing) will be unavailable" >&2
fi
if [[ -f "$ROOT/app/package-lock.json" && ! -d "$ROOT/app/node_modules" ]]; then
  (cd "$ROOT/app" && npm ci --no-audit --no-fund)
fi
echo "setup complete: $("$ROOT/.venv/bin/obai" --version)"
