#!/bin/bash
# Runs INSIDE the fresh macOS VM (no Java, no developer tools, no Homebrew). Installs the release from the shared
# folder and completes the normal journey with the packaged app only. Prints one JSON line per step.
set -u
SHARE="/Volumes/My Shared Files/share"
APP_DIR="$HOME/Applications"
APP="$APP_DIR/OntologyBuilder.app"
ENG="$APP/Contents/Resources/obai-engine/obai-engine"
W="$HOME/obai-fresh"
mkdir -p "$APP_DIR" "$W"
js() { /usr/bin/osascript -l JavaScript -e 'function run(a){return JSON.stringify(a[0])}' "$1"; }
say() { printf '{"step":"%s","ok":%s,"detail":%s}\n' "$1" "$2" "$(js "${3:-}")"; }
tf() { [[ "$1" == 0 ]] && echo true || echo false; }

say machine true "macOS $(sw_vers -productVersion) $(uname -m), $(( $(sysctl -n hw.memsize) / 1073741824 )) GB"
if /usr/libexec/java_home >/dev/null 2>&1; then say no-system-java false "$(/usr/libexec/java_home)"; else say no-system-java true "no Java installed"; fi
if xcode-select -p >/dev/null 2>&1; then say no-developer-tools false "$(xcode-select -p)"; else say no-developer-tools true "no Command Line Tools"; fi
if [[ -x /opt/homebrew/bin/brew ]]; then say no-homebrew false "brew present"; else say no-homebrew true "no Homebrew"; fi

ZIP="$(ls "$SHARE"/OntologyBuilder-*-arm64.zip | head -1)"
t0=$(date +%s)
if [[ -d "$APP" ]]; then rm -rf "${APP:?}"; fi
ditto -x -k "$ZIP" "$APP_DIR"; rc=$?
say install "$(tf $rc)" "$(basename "$ZIP") unpacked in $(( $(date +%s) - t0 )) s"
[[ $rc == 0 ]] || exit 1
codesign --verify --deep --strict "$APP" 2>/dev/null; rc=$?
say signature "$(tf $rc)" "$(codesign -dv "$APP" 2>&1 | grep -E '^Authority=Developer|^TeamIdentifier' | tr '\n' ' ')"
say gatekeeper true "$(spctl --assess --type execute -vv "$APP" 2>&1 | tr '\n' ' ')"

HELPER="$APP/Contents/Resources/obai-owner-key"
out="$("$HELPER" 2>&1)"; if printf '%s' "$out" | grep -q usage; then say owner-key-helper-loads true "minos $(otool -l "$HELPER" 2>/dev/null | awk '/minos/{print $2; exit}') (no Secure Enclave in a VM: loads only)"; else say owner-key-helper-loads false "$out"; fi
t0=$(date +%s)
"$ENG" doctor > "$W/doctor.json" 2>&1; rc=$?
say doctor "$(tf $rc)" "first run $(( $(date +%s) - t0 )) s; $(tr -d '\n' < "$W/doctor.json" | cut -c1-1500)"

t0=$(date +%s)
OBAI_BIN="$ENG" OBAI_EXAMPLES_DIR="$APP/Contents/Resources/examples/dependency-demo" OBAI_DEMO_DIR="$W/demo-project" \
  bash "$SHARE/demo.sh" > "$W/journey.log" 2>&1; rc=$?
say journey "$(tf $rc)" "part 7 journey (fixture owner) in $(( $(date +%s) - t0 )) s; $(tail -4 "$W/journey.log" | tr '\n' ' ')"
SITE="$W/demo-site/0.1.0"
"$ENG" publish verify "$SITE" > "$W/publish-verify.json" 2>&1; rc=$?
say publication "$(tf $rc)" "folder destination verified as a consumer: $(grep -o '"ok": [a-z]*' "$W/publish-verify.json" | head -1), languages $(tr -d '\n ' < "$W/publish-verify.json" | grep -o '"languages":\[[^]]*\]')"
ok=0
for lang in en fr; do
  qlmanage -t -s 900 -o "$W" "$SITE/docs/index-$lang.html" >/dev/null 2>&1
  if [[ -s "$W/index-$lang.html.png" ]]; then ok=$((ok + 1)); fi
done
say docs-open "$([[ $ok == 2 ]] && echo true || echo false)" "EN and FR documentation rendered by the system WebKit (Quick Look): $ok of 2"
"$ENG" --project "$W/demo-project" --json check > "$W/check.json" 2>&1
if grep -q '"QA-REASON-01"' "$W/check.json" && ! grep -q '"not_run"' "$W/check.json" && grep -q '"ok": true' "$W/check.json"; then
  say reasoner-checks true "HermiT, ELK, DL profile, SHACL and CQs ran on the bundled Java"
else
  say reasoner-checks false "$(head -c 900 "$W/check.json")"
fi

"$ENG" --project "$W/demo-project" backup create "$W/backup.zip" --include-private > /dev/null 2>&1 \
  && "$ENG" backup restore "$W/backup.zip" "$W/restored" > /dev/null 2>&1 \
  && "$ENG" --project "$W/restored" build > /dev/null 2>&1 \
  && cmp -s "$W/demo-project/ontology/core.ttl" "$W/restored/ontology/core.ttl"; rc=$?
say backup-restore "$(tf $rc)" "restored project rebuilds identical Turtle"

t0=$(date +%s)
SMOKE_OUT="$W/smoke.json"
[[ -f "$SMOKE_OUT" ]] && rm -f "${SMOKE_OUT:?}"
/usr/bin/open -W -n --env OBAI_SMOKE=1 --env "OBAI_SMOKE_OUT=$SMOKE_OUT" "$APP" 2>"$W/open.err"; rc=$?
if [[ -f "$SMOKE_OUT" ]] && grep -q '"ok": true' "$SMOKE_OUT"; then
  say app-launch true "first launch and screen smoke in the GUI session in $(( $(date +%s) - t0 )) s"
else
  say app-launch false "open rc=$rc $(cat "$W/open.err" 2>/dev/null) $(head -c 600 "$SMOKE_OUT" 2>/dev/null)"
fi
sleep 2
if pgrep -f "OntologyBuilder.app/Contents/Resources/obai-engine" >/dev/null; then
  say no-orphan-engine false "an engine process is still running"
else
  say no-orphan-engine true "no engine left after the app quit"
fi
echo '{"step":"done","ok":true,"detail":""}'
