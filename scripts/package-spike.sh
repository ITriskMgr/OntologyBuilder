#!/usr/bin/env bash
# Packaging spike (increment B item 2): unsigned OntologyBuilder.app with a frozen engine.
# Not a release build: unsigned, not notarised, arm64 only. Output: build/app/
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[[ -x .venv/bin/pyinstaller ]] || .venv/bin/pip install -q -r engine/requirements-build.lock
[[ -x .venv/bin/obai-owner-key ]] || scripts/setup.sh
rm -rf build/engine build/pyi build/app
echo "== freeze the engine (PyInstaller onedir)"
.venv/bin/pyinstaller --noconfirm --log-level WARN --onedir --name obai-engine \
  --distpath build/engine --workpath build/pyi --specpath build/pyi \
  --paths engine --collect-submodules obai --collect-submodules rdflib --collect-submodules uvicorn \
  --collect-submodules pyshacl --collect-data pyshacl --collect-submodules owlrl \
  --collect-all rapidocr --collect-submodules onnxruntime --collect-submodules tokenizers \
  --collect-submodules anthropic --collect-submodules pypdfium2 --collect-data pypdfium2 \
  --collect-submodules docx --collect-data docx --collect-submodules openpyxl \
  --add-data "$ROOT/engine/obai/prompts:obai/prompts" --add-data "$ROOT/VERSION:." \
  --add-data "$ROOT/tools/robot.lock:tools" \
  tools/packaging/obai_entry.py
echo "== package the shell (@electron/packager, unsigned)"
(cd app && npm run -s build && npx --no-install electron-packager . OntologyBuilder \
  --platform=darwin --arch=arm64 --out=../build/app --overwrite --asar \
  --app-version="$(cat ../VERSION)" --ignore='^/src' --ignore='^/scripts' --ignore='^/README' \
  --extra-resource=../build/engine/obai-engine --extra-resource=../.venv/bin/obai-owner-key \
  --extra-resource=../examples > /dev/null)
APP="build/app/OntologyBuilder-darwin-arm64/OntologyBuilder.app"
echo "== sizes"
du -sh "$APP" build/engine/obai-engine | sed 's/^/   /'
echo "   app: $APP"
echo "== smoke the packaged app (bundled engine, temp workspace, no Touch ID)"
mkdir -p workspace/check
OBAI_SMOKE=1 OBAI_SMOKE_OUT="$ROOT/workspace/check/smoke-packaged.json" "$APP/Contents/MacOS/OntologyBuilder" >/dev/null 2>&1 \
  || { cat "$ROOT/workspace/check/smoke-packaged.json" 2>/dev/null; echo "PACKAGED SMOKE FAILED" >&2; exit 1; }
sleep 2
if ps -axo command | grep -F "$APP/Contents/Resources/obai-engine" | grep -v grep >/dev/null; then
  echo "PACKAGED SMOKE FAILED: an engine process outlived the app" >&2; exit 1
fi
echo "   smoke report: workspace/check/smoke-packaged.json — PACKAGED SMOKE PASSED"
