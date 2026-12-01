#!/usr/bin/env bash
# Notarize and staple the signed release (owner step: this uploads the app to Apple).
#   scripts/notarize.sh --check    everything that can be checked first; nothing is sent
#   scripts/notarize.sh PROFILE    the same checks, then upload, staple and verify
#   scripts/notarize.sh --verify   only the last checks, for a release that is already notarized; nothing is sent.
#                                  Use it when the script stopped there because Apple could not be reached
# PROFILE is your notarytool keychain profile. Create it once; it asks for an app-specific password, which stays in
# your Keychain:
#   xcrun notarytool store-credentials PROFILE --apple-id YOU --team-id S277PB6538
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PROFILE="${1:?usage: scripts/notarize.sh --check | --verify | PROFILE}"
VERSION="$(cat VERSION)"
APP=build/release/OntologyBuilder.app
ZIP="build/release/OntologyBuilder-$VERSION-arm64.zip"
DMG="build/release/OntologyBuilder-$VERSION-arm64.dmg"
stop() { echo "STOPPED: $*" >&2; exit 1; }

valid_ticket() {  # Apple's ticket service sometimes cannot be reached (error 68, BACKLOG 80): only that is tried again
  local n code
  for n in 1 2 3 4 5; do
    code=0; xcrun stapler validate "$1" || code=$?
    if [[ $code -eq 0 ]]; then return 0; fi
    [[ $code -eq 68 ]] || stop "the ticket of $1 is not valid (stapler error $code)"
    if [[ $n -lt 5 ]]; then echo "   Apple's ticket service did not answer (attempt $n of 5); trying again in ${STAPLE_WAIT:-30} s"; sleep "${STAPLE_WAIT:-30}"; fi
  done
  stop "Apple's ticket service did not answer, so $1 is NOT checked. Nothing has to be uploaded again: later, run scripts/notarize.sh --verify"
}

verify_release() {  # sends nothing; every check must pass
  echo "== verify"
  valid_ticket "$APP"
  valid_ticket "$DMG"
  syspolicy_check distribution "$APP" || stop "syspolicy_check does not accept $APP for distribution"
  spctl --assess --type execute -vv "$APP" || stop "Gatekeeper does not accept $APP"
  spctl --assess --type open --context context:primary-signature -vv "$DMG" || stop "Gatekeeper does not accept $DMG"
  shasum -a 256 "$ZIP" "$DMG"
}

echo "== checks before anything is sent"
for f in "$APP" "$ZIP" "$DMG"; do [[ -e "$f" ]] || stop "$f is missing: build this version first (scripts/package-app.sh)"; done
BUILT="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$APP/Contents/Info.plist")"
[[ "$BUILT" == "$VERSION" ]] || stop "the app is $BUILT but VERSION is $VERSION: rebuild before uploading"
codesign --verify --deep --strict "$APP" || stop "the app's signature is not valid"
codesign --verify --strict "$DMG" || stop "the disk image's signature is not valid"
# the Authority lines need --verbose=2; they are needed below to sign the rebuilt disk image
ID="$(codesign -dv --verbose=2 "$APP" 2>&1 | sed -n 's/^Authority=\(Developer ID Application:.*\)/\1/p' | head -1)"
[[ -n "$ID" ]] || stop "no Developer ID Application signature found on the app"
if [[ "$PROFILE" == "--verify" ]]; then
  verify_release
  echo "NOTARIZATION VERIFIED: $APP, $DMG (the app inside $ZIP is not checked here)"
  exit 0
fi
[[ "$PROFILE" != -* ]] || [[ "$PROFILE" == "--check" ]] || stop "unknown option $PROFILE"
security find-identity -v -p codesigning | grep -qF "\"$ID\"" || stop "the identity '$ID' is not in your Keychain"
scripts/preflight-notarize.sh "$APP" || stop "the pre-flight found problems (listed above)"
# Apple's own check (macOS 14 and later); it also finds the fault behind the 0.1.59 rejection
command -v syspolicy_check >/dev/null || stop "syspolicy_check is missing (it comes with macOS 14 and later)"
# it exits with an error even for a warning: scripts/syspolicy_verdict.py accepts only one known warning or, under
# strict conditions, one generic refusal (BACKLOG 95), never together or with anything else
POLICY=0; OUT="$(syspolicy_check notary-submission "$APP" --json 2>/dev/null)" || POLICY=$?
/usr/bin/env python3 scripts/syspolicy_verdict.py "$POLICY" "$APP" "$ID" <<<"$OUT" \
  || stop "Apple's syspolicy_check found problems (above). Details: syspolicy_check notary-submission $APP"
echo "   Apple's syspolicy_check: no problem that stops the upload"
echo "   version $VERSION, signed by $ID"
if [[ "$PROFILE" == "--check" ]]; then echo "READY TO NOTARIZE (nothing was sent)"; exit 0; fi

submit() {  # upload, wait, and require Apple's answer to be Accepted (not only a successful exit)
  local out id status
  out="$(xcrun notarytool submit "$1" --keychain-profile "$PROFILE" --wait --output-format json)" \
    || { echo "$out"; stop "the upload or the wait failed for $1"; }
  id="$(plutil -extract id raw -o - - <<<"$out" 2>/dev/null || true)"
  status="$(plutil -extract status raw -o - - <<<"$out" 2>/dev/null || true)"
  echo "   $1: ${status:-unknown} (submission ${id:-unknown})"
  [[ "$status" == "Accepted" ]] || stop "Apple did not accept $1. Its reasons: xcrun notarytool log ${id:-ID} --keychain-profile $PROFILE"
}

staple() {  # right after "Accepted", fetching the ticket can time out for a moment (BACKLOG 65)
  local n
  for n in 1 2 3 4 5; do
    if xcrun stapler staple "$1"; then return 0; fi
    if [[ $n -lt 5 ]]; then echo "   the ticket is not available yet (attempt $n of 5); trying again in ${STAPLE_WAIT:-30} s"; sleep "${STAPLE_WAIT:-30}"; fi
  done
  stop "Apple accepted the upload, but $1 could not be stapled. Wait a few minutes, then run this script again"
}

echo "This uploads $ZIP and then $DMG to Apple's notary service."
read -r -p "Proceed? [y/N] " a; [[ "$a" == y ]] || { echo "nothing sent"; exit 1; }
echo "== notarize and staple the app"
submit "$ZIP"
staple "$APP"
echo "== rebuild both archives from the stapled app, then notarize and staple the disk image"
ditto -c -k --keepParent "$APP" "$ZIP"
hdiutil create -quiet -volname "OntologyBuilder $VERSION" -srcfolder "$APP" -ov -format UDZO "$DMG"
codesign -s "$ID" --timestamp "$DMG"
submit "$DMG"
staple "$DMG"
verify_release
echo "NOTARIZED AND STAPLED: $APP, $ZIP, $DMG"
echo "Next: scripts/vm-install-test.sh --gatekeeper"
