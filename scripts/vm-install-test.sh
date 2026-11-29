#!/usr/bin/env bash
# Fresh-Mac install test (increment D exit): a clean macOS 26 VM (tart, Cirrus Labs vanilla image) installs the
# release zip and completes the normal journey. Approvals use the fixture owner (no Secure Enclave in a VM).
# Each run works on a throwaway clone of VM "obai-fresh-26", which itself is never booted or modified.
#   scripts/vm-install-test.sh                install and journey; the image has Gatekeeper off, so it is not tested
#   scripts/vm-install-test.sh --gatekeeper   for a notarized build, with you at the Mac: the VM opens in a window,
#       Gatekeeper is turned on, and you choose "App Store & Known Developers" there (Apple's default, which only
#       System Settings or a configuration profile can set). The app is marked as downloaded, and macOS must accept
#       it as notarized. Then you click Open, as after a download.
# OBAI_VM_ZIP tests another zip than this version's. OBAI_VM_CONTROL_ZIP (--gatekeeper): an un-notarized build that
# must be refused. Output: workspace/vm-test/report.jsonl (+ doctor.json, journey.log, check.json, smoke.json from the guest)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
TART="${TART:-$HOME/.local/tart-2.42.0/tart.app/Contents/MacOS/tart}"
BASE_VM="${OBAI_VM:-obai-fresh-26}"
RUN_VM="obai-test-run"
VERSION="$(cat VERSION)"
ZIP="${OBAI_VM_ZIP:-build/release/OntologyBuilder-$VERSION-arm64.zip}"
MODE="${1:-}"
[[ -z "$MODE" || "$MODE" == "--gatekeeper" ]] || { echo "usage: scripts/vm-install-test.sh [--gatekeeper]" >&2; exit 2; }
[[ -f "$ZIP" ]] || { echo "build the release first: scripts/package-app.sh" >&2; exit 1; }
OUT="$ROOT/workspace/vm-test"; mkdir -p "$OUT"
SHARE="$ROOT/build/vm-share"; mkdir -p "$SHARE"
find "$SHARE" -mindepth 1 -maxdepth 1 -type f -delete
cp "$ZIP" scripts/demo.sh scripts/vm/guest-journey.sh "$SHARE/"
mkdir -p "$SHARE/control"; find "$SHARE/control" -mindepth 1 -maxdepth 1 -type f -delete
if [[ -n "${OBAI_VM_CONTROL_ZIP:-}" ]]; then cp "$OBAI_VM_CONTROL_ZIP" "$SHARE/control/"; fi
VIEW=(--no-graphics); [[ "$MODE" == "--gatekeeper" && -z "${OBAI_VM_HEADLESS:-}" ]] && VIEW=()
KEY="$ROOT/build/vm-key"; [[ -f "$KEY" ]] || ssh-keygen -q -t ed25519 -N "" -f "$KEY" -C obai-vm-test
"$TART" delete "$RUN_VM" >/dev/null 2>&1 || true
"$TART" clone "$BASE_VM" "$RUN_VM"
"$TART" run "$RUN_VM" ${VIEW[@]+"${VIEW[@]}"} --dir="share:$SHARE:ro" > "$OUT/tart-run.log" 2>&1 &
TPID=$!
cleanup() { "$TART" stop "$RUN_VM" >/dev/null 2>&1 || true; wait "$TPID" 2>/dev/null || true
            "$TART" delete "$RUN_VM" >/dev/null 2>&1 || true; }
trap cleanup EXIT
IP="$("$TART" ip "$RUN_VM" --wait 300)"
echo "== VM $RUN_VM at $IP"
SSHO=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=10)
for _ in $(seq 1 60); do nc -z "$IP" 22 2>/dev/null && break; sleep 3; done
# Install the throwaway key once, with the image's documented default login (admin/admin; private VM network).
PUB="$(cat "$KEY.pub")"
/usr/bin/expect > "$OUT/ssh-setup.log" 2>&1 <<EXP
set timeout 90
spawn ssh ${SSHO[*]} admin@$IP "mkdir -p ~/.ssh && echo '$PUB' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && echo KEY-OK"
expect {
  "assword:" { send "admin\r"; exp_continue }
  "KEY-OK" {}
  timeout { exit 1 }
}
expect eof
EXP
if [[ "$MODE" == "--gatekeeper" ]]; then
  ssh "${SSHO[@]}" -i "$KEY" "admin@$IP" "echo admin | sudo -S -p '' spctl --global-enable; open 'x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Security'" >/dev/null 2>&1 || true
  cat <<'TXT'

== YOUR TURN, in the VM window (login and password: admin) / À VOUS, dans la fenêtre du Mac de test (admin / admin)
   1. System Settings > Privacy & Security > Security: choose "App Store & Known Developers".
      Réglages Système > Confidentialité et sécurité > Sécurité : choisissez « App Store et développeurs connus ».
   2. Soon after, macOS asks about OntologyBuilder: click Open.
      Peu après, macOS pose une question sur OntologyBuilder : cliquez sur Ouvrir.
TXT
  WAIT="${OBAI_VM_WAIT:-900}"; ready=0
  for ((i = 0; i < WAIT; i += 5)); do
    if ssh "${SSHO[@]}" -i "$KEY" "admin@$IP" 'spctl --status --verbose 2>&1' 2>/dev/null | grep -q "developer id enabled"; then ready=1; break; fi
    sleep 5
  done
  [[ $ready == 1 ]] || { echo "FRESH-MAC TEST (Gatekeeper on) NOT RUN: the setting was not changed within $WAIT s" >&2; exit 3; }
  echo "== the setting is right; testing now. Click Open when macOS asks / Le réglage est bon ; cliquez sur Ouvrir quand macOS le demande"
fi
ssh "${SSHO[@]}" -i "$KEY" "admin@$IP" 'bash "/Volumes/My Shared Files/share/guest-journey.sh" '"$MODE" | tee "$OUT/report.jsonl" || true
for f in doctor.json journey.log check.json smoke.json publish-verify.json index-en.html.png index-fr.html.png; do
  scp "${SSHO[@]}" -i "$KEY" -q "admin@$IP:obai-fresh/$f" "$OUT/$f" 2>/dev/null || true
done
python3 - "$OUT/report.jsonl" "$MODE" "${OBAI_VM_CONTROL_ZIP:-}" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]) if l.startswith("{")]
bad = [r["step"] for r in rows if not r["ok"]]
steps = {r["step"] for r in rows if r["ok"]}
gk = sys.argv[2] == "--gatekeeper"
need = {"gatekeeper-on", "quarantined", "gatekeeper", "app-launch"} | ({"control-refused"} if sys.argv[3] else set())
missing = ({"done"} | (need if gk else set())) - steps
ok = not bad and not missing
print("FRESH-MAC TEST", "(Gatekeeper on)" if gk else "(Gatekeeper not tested)",
      "PASSED" if ok else f"FAILED: {bad or 'incomplete: ' + ', '.join(sorted(missing))}")
sys.exit(0 if ok else 1)
PY
