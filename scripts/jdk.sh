#!/usr/bin/env bash
# The pinned JDK (tools/java.lock) and the Java runtime made from it. The Java installed on this Mac is never used
# or changed here.
#   scripts/jdk.sh home         print the pinned JDK's home (fetched once, about 192 MB, and checked by SHA-256)
#   scripts/jdk.sh jre DIR      jlink the runtime into DIR (skipped when it already comes from the pinned JDK)
# For development: scripts/jdk.sh jre .tools/jre   (the engine prefers it to an installed Java 17)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
val() { sed -n "s/^$1=//p" "$ROOT/tools/java.lock"; }
VER="$(val version)"; URL="$(val url)"; SHA="$(val sha256)"
TGZ="$ROOT/.tools/jdk/download/$(basename "$URL")"
DEST="$ROOT/.tools/jdk/$VER"
if [[ ! -f "$TGZ" ]]; then
  mkdir -p "$(dirname "$TGZ")"
  echo "downloading the JDK $VER from $URL" >&2
  curl -fsSL --proto '=https' --max-time 900 -o "$TGZ.part" "$URL"
  mv "$TGZ.part" "$TGZ"
fi
if [[ "$(shasum -a 256 "$TGZ" | cut -d' ' -f1)" != "$SHA" ]]; then
  echo "JDK checksum mismatch (expected $SHA); remove $TGZ and rerun" >&2; exit 1
fi
HOME_DIR="$DEST/$(basename "$URL" .tar.gz)/Contents/Home"
if [[ ! -x "$HOME_DIR/bin/jlink" ]]; then
  mkdir -p "$DEST"
  tar -xzf "$TGZ" -C "$DEST"
fi
"$HOME_DIR/bin/java" -version 2>&1 | head -1 | grep -qF "\"$VER\"" || { echo "unexpected Java version in $HOME_DIR" >&2; exit 1; }
case "${1:-}" in
  home) echo "$HOME_DIR" ;;
  jre)
    OUT="${2:?usage: scripts/jdk.sh jre DIR}"
    MARK="$OUT.source"
    if [[ -x "$OUT/bin/java" && "$(cat "$MARK" 2>/dev/null || true)" == "$VER $SHA" ]]; then exit 0; fi
    [[ ! -e "$OUT" || -f "$OUT/release" ]] || { echo "$OUT exists and is not a Java runtime" >&2; exit 1; }
    mkdir -p "$(dirname "$OUT")"
    if [[ -d "$OUT" ]]; then rm -rf "${OUT:?}"; fi
    "$HOME_DIR/bin/jlink" --add-modules java.se,jdk.unsupported,jdk.crypto.ec,jdk.zipfs,jdk.charsets \
      --strip-debug --no-man-pages --no-header-files --compress=2 --output "$OUT"
    echo "$VER $SHA" > "$MARK" ;;
  *) echo "usage: scripts/jdk.sh home | jre DIR" >&2; exit 2 ;;
esac
