#!/usr/bin/env bash
# Local pre-flight before notarization: every Mach-O file in the app must have a signature that is valid on its own
# (Apple checks each one; verifying the whole app does not), carry the Developer ID authority, the
# hardened-runtime flag and a secure timestamp, target macOS 26 or older, and no archive may hide native code.
#   scripts/preflight-notarize.sh build/release/OntologyBuilder.app
set -euo pipefail
APP="${1:?usage: preflight-notarize.sh APP}"
n=0; bad=0
while IFS= read -r -d '' f; do
  case "$(file -b "$f")" in *Mach-O*) ;; *) continue;; esac
  n=$((n + 1))
  info="$(codesign -dv --verbose=2 "$f" 2>&1 || true)"
  problems=""
  if ! why="$(codesign --verify --strict "$f" 2>&1)"; then problems+=" invalid-signature (${why##*: })"; fi
  if codesign -d --entitlements - --xml "$f" 2>/dev/null | grep -aq "get-task-allow"; then problems+=" get-task-allow"; fi
  grep -q "^Authority=Developer ID Application:" <<<"$info" || problems+=" no-developer-id"
  grep -q "flags=.*runtime" <<<"$info" || problems+=" no-hardened-runtime"
  grep -q "^Timestamp=" <<<"$info" || problems+=" no-timestamp"
  minos="$( (otool -l "$f" 2>/dev/null || true) | awk '/LC_BUILD_VERSION/{b=1} b&&/minos/{v=$2} END{print v}')"
  if [[ -n "$minos" && "${minos%%.*}" -gt 26 ]]; then problems+=" minos-$minos"; fi
  if [[ -n "$problems" ]]; then bad=$((bad + 1)); echo "   ${f#"$APP"/}:$problems"; fi
done < <(find "$APP" -type f -print0)
arch=0
while IFS= read -r -d '' z; do
  if (unzip -l "$z" 2>/dev/null || true) | grep -E '\.(dylib|jnilib|so|node)$' >/dev/null; then echo "   native code inside ${z#"$APP"/}"; arch=$((arch + 1)); fi
done < <(find "$APP" -type f \( -name '*.jar' -o -name '*.zip' \) -print0)
echo "   pre-flight: $n Mach-O files, $bad with problems, $arch archives with native code"
[[ $bad == 0 && $arch == 0 ]]
