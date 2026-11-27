#!/usr/bin/env bash
# Notarize and staple the signed release (owner step: this uploads the app to Apple).
#   scripts/notarize.sh PROFILE
# PROFILE is your notarytool keychain profile, created once with:
#   xcrun notarytool store-credentials PROFILE --apple-id YOU --team-id S277PB6538
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PROFILE="${1:?usage: scripts/notarize.sh PROFILE}"
VERSION="$(cat VERSION)"
APP=build/release/OntologyBuilder.app
ZIP="build/release/OntologyBuilder-$VERSION-arm64.zip"
DMG="build/release/OntologyBuilder-$VERSION-arm64.dmg"
codesign --verify --deep --strict "$APP"
echo "This uploads $ZIP and $DMG to Apple's notary service."
read -r -p "Proceed? [y/N] " a; [[ "$a" == y ]] || { echo "nothing sent"; exit 1; }
xcrun notarytool submit "$ZIP" --keychain-profile "$PROFILE" --wait
xcrun stapler staple "$APP"
# rebuild both archives from the stapled app, then notarize and staple the dmg itself
ditto -c -k --keepParent "$APP" "$ZIP"
hdiutil create -quiet -volname "OntologyBuilder $VERSION" -srcfolder "$APP" -ov -format UDZO "$DMG"
codesign -s "$(codesign -dv "$APP" 2>&1 | sed -n 's/^Authority=\(Developer ID Application:.*\)/\1/p' | head -1)" --timestamp "$DMG"
xcrun notarytool submit "$DMG" --keychain-profile "$PROFILE" --wait
xcrun stapler staple "$DMG"
spctl --assess --type execute -vv "$APP"
spctl --assess --type open --context context:primary-signature -vv "$DMG"
echo "notarized and stapled: $APP, $ZIP, $DMG"
