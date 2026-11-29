#!/usr/bin/env bash
# Release build (increment D): OntologyBuilder.app for Apple silicon, macOS 26+, with the frozen engine and a
# bundled runtime (jlink'd Java 17, ROBOT, MiniLM), signed with the owner's Developer ID (hardened runtime).
# Notarization is separate and started by the owner: scripts/notarize.sh PROFILE.
#   scripts/package-app.sh            build + sign (identity from OBAI_SIGN_IDENTITY or the single Developer ID)
#   scripts/package-app.sh --unsigned build only (ad-hoc), e.g. for CI
#   --reuse-engine                    keep build/engine from the previous run (faster retries)
# Output: build/release/OntologyBuilder.app, OntologyBuilder-<version>-arm64.zip and .dmg
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
VERSION="$(cat VERSION)"
SIGN=1; REUSE=0
for a in "$@"; do case "$a" in --unsigned) SIGN=0;; --reuse-engine) REUSE=1;; esac; done
[[ -x .venv/bin/pyinstaller ]] || .venv/bin/pip install -q -r engine/requirements-build.lock
[[ -x .venv/bin/obai-owner-key && -f .tools/robot/1.9.11/robot.jar ]] || scripts/setup.sh
.venv/bin/obai doctor > /dev/null || { .venv/bin/obai doctor; echo "fix the development runtime first" >&2; exit 1; }

ID=""; ENTS="$ROOT/tools/packaging/entitlements.plist"
if [[ $SIGN == 1 ]]; then
  ID="${OBAI_SIGN_IDENTITY:-$(security find-identity -v -p codesigning | sed -n 's/.*"\(Developer ID Application: [^"]*\)".*/\1/p' | head -1)}"
  [[ -n "$ID" ]] || { echo "no Developer ID Application identity found" >&2; exit 1; }
fi
macho_sign() {  # sign every Mach-O file under $1 (inside out: libraries before executables)
  local dir="$1"
  find "$dir" -type f -print0 | while IFS= read -r -d '' f; do
    if file -b "$f" | grep -q "Mach-O"; then
      codesign -s "$ID" --force --timestamp --options runtime --entitlements "$ENTS" "$f" >/dev/null
    fi
  done
}

RT=build/runtime
echo "== Java runtime from the pinned JDK (tools/java.lock)"
mkdir -p "$RT"
scripts/jdk.sh jre "$ROOT/$RT/jre"
ROBOT_VER="$(sed -n 's/^version=//p' tools/robot.lock)"
mkdir -p "$RT/robot/$ROBOT_VER"; cp -p ".tools/robot/$ROBOT_VER/robot.jar" "$RT/robot/$ROBOT_VER/robot.jar"
REV="$(sed -n 's/^revision=//p' tools/models.lock)"
mkdir -p "$RT/models"; if [[ -d "$RT/models/minilm-${REV:0:7}" ]]; then rm -rf "${RT:?}/models/minilm-${REV:0:7}"; fi; cp -Rp ".tools/models/minilm-${REV:0:7}" "$RT/models/"
WID_VER="$(sed -n 's/^version=//p' tools/widoco.lock)"
mkdir -p "$RT/widoco/$WID_VER"; cp -p ".tools/widoco/$WID_VER/widoco.jar" "$RT/widoco/$WID_VER/widoco.jar"
cp -p tools/robot.lock tools/models.lock tools/widoco.lock "$RT/"
echo "== verify the bundled runtime against its locks"
OBAI_RUNTIME_DIR="$ROOT/$RT" OBAI_JAVA= .venv/bin/obai doctor > build/runtime-doctor.json || { cat build/runtime-doctor.json; exit 1; }

for d in build/release build/release-tmp; do if [[ -d "$d" ]]; then rm -rf "./$d"; fi; done
if [[ $REUSE == 1 && -x build/engine/obai-engine/obai-engine ]]; then echo "== reuse the frozen engine in build/engine"; else
for d in build/engine build/pyi; do if [[ -d "$d" ]]; then rm -rf "./$d"; fi; done
echo "== freeze the engine (PyInstaller onedir)"
PYI_SIGN=(); [[ $SIGN == 1 ]] && PYI_SIGN=(--codesign-identity "$ID" --osx-entitlements-file "$ENTS")
.venv/bin/pyinstaller --noconfirm --log-level WARN --onedir --name obai-engine "${PYI_SIGN[@]}" \
  --distpath build/engine --workpath build/pyi --specpath build/pyi \
  --paths engine --collect-submodules obai --collect-submodules rdflib --collect-submodules uvicorn \
  --collect-submodules pyshacl --collect-data pyshacl --collect-submodules owlrl \
  --collect-all rapidocr --collect-submodules onnxruntime --collect-submodules tokenizers \
  --collect-submodules anthropic --collect-submodules pypdfium2 --collect-data pypdfium2 \
  --collect-submodules docx --collect-data docx --collect-submodules openpyxl \
  --add-data "$ROOT/engine/obai/prompts:obai/prompts" --add-data "$ROOT/VERSION:." \
  --add-data "$ROOT/tools/robot.lock:tools" --add-data "$ROOT/tools/models.lock:tools" \
  --add-data "$ROOT/tools/widoco.lock:tools" \
  tools/packaging/obai_entry.py
fi

swiftc -O -target arm64-apple-macos26.0 tools/owner-key/main.swift -o build/obai-owner-key  # minimum macOS 26
if [[ $SIGN == 1 ]]; then
  echo "== sign the bundled Java runtime and the owner-key helper"
  macho_sign "$RT/jre"
  codesign -s "$ID" --force --timestamp --options runtime build/obai-owner-key >/dev/null
  # PyInstaller signs the library inside Python.framework as a single file. In a framework that signature is not
  # valid (it needs sealed resources), and Apple checks it on its own: sign the framework as a whole (BACKLOG 66).
  for fw in build/engine/obai-engine/_internal/Python.framework/Versions/[0-9]*; do
    codesign -s "$ID" --force --timestamp --options runtime --entitlements "$ENTS" "$fw" >/dev/null
    codesign --verify --strict "$fw/Python"
  done
  codesign --verify --strict build/engine/obai-engine/obai-engine
fi
echo "== package the shell"
(cd app && npm run -s build && npx --no-install electron-packager . OntologyBuilder \
  --platform=darwin --arch=arm64 --out=../build/release-tmp --overwrite --asar \
  --app-version="$VERSION" --build-version="$VERSION" --app-bundle-id=org.ontologybuilder.app \
  --darwin-dark-mode-support --ignore='^/src' --ignore='^/scripts' --ignore='^/README' \
  --extend-info=../tools/packaging/Info-extra.plist \
  --extra-resource=../build/engine/obai-engine --extra-resource=../build/obai-owner-key \
  --extra-resource=../build/runtime --extra-resource=../examples > /dev/null)
mkdir -p build/release
mv build/release-tmp/OntologyBuilder-darwin-arm64/OntologyBuilder.app build/release/
if [[ -d build/release-tmp ]]; then rm -rf ./build/release-tmp; fi
APP=build/release/OntologyBuilder.app
# electron-packager copies extra resources with symlinks resolved to absolute paths (they would point back into
# build/ and break on any other Mac). Replace them with ditto copies, which keep PyInstaller's relative links.
for r in obai-engine runtime; do
  rm -rf "./$APP/Contents/Resources/$r"
done
ditto build/engine/obai-engine "$APP/Contents/Resources/obai-engine"
ditto build/runtime "$APP/Contents/Resources/runtime"
BAD="$(find "$APP" -type l -lname '/*' | head -5)"
[[ -z "$BAD" ]] || { echo "absolute symlinks left in the bundle:"; echo "$BAD"; exit 1; } >&2

if [[ $SIGN == 1 ]]; then
  echo "== sign the Electron shell with $ID (hardened runtime, timestamp)"
  (cd app && node scripts/sign_app.mjs "$ROOT/$APP" "$ID")
  codesign --verify --deep --strict --verbose=1 "$APP"
  echo "   Gatekeeper before notarization (expected: rejected/unnotarized):"
  spctl --assess --type execute -vv "$APP" 2>&1 | sed 's/^/   /' || true
fi

if [[ $SIGN == 1 ]]; then scripts/preflight-notarize.sh "$APP"; fi
echo "== archives"
ditto -c -k --keepParent "$APP" "build/release/OntologyBuilder-$VERSION-arm64.zip"
hdiutil create -quiet -volname "OntologyBuilder $VERSION" -srcfolder "$APP" -ov -format UDZO \
  "build/release/OntologyBuilder-$VERSION-arm64.dmg"
[[ $SIGN == 1 ]] && codesign -s "$ID" --timestamp "build/release/OntologyBuilder-$VERSION-arm64.dmg"
du -sh "$APP" build/release/*.zip build/release/*.dmg | sed 's/^/   /'

echo "== smoke the packaged app (bundled engine and runtime, temp workspace, no Touch ID)"
mkdir -p workspace/check
OBAI_SMOKE=1 OBAI_SMOKE_OUT="$ROOT/workspace/check/smoke-release.json" "$APP/Contents/MacOS/OntologyBuilder" >/dev/null 2>&1 \
  || { cat "$ROOT/workspace/check/smoke-release.json" 2>/dev/null; echo "RELEASE SMOKE FAILED" >&2; exit 1; }
"$APP/Contents/Resources/obai-engine/obai-engine" doctor > build/release/doctor.json \
  || { cat build/release/doctor.json; echo "BUNDLED RUNTIME CHECK FAILED" >&2; exit 1; }
echo "   doctor: build/release/doctor.json; smoke: workspace/check/smoke-release.json — RELEASE BUILD PASSED"
