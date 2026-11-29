#!/usr/bin/env bash
# Fresh-Mac install test (increment D exit): a clean macOS 26 VM (tart, Cirrus Labs vanilla image) installs the
# release zip and completes the normal journey. Approvals use the fixture owner (no Secure Enclave in a VM).
# Each run works on a throwaway clone of VM "obai-fresh-26", which itself is never booted or modified.
#   scripts/vm-install-test.sh                install and journey; the image has Gatekeeper off, so it is not tested
#   scripts/vm-install-test.sh --gatekeeper   for a notarized build: Gatekeeper on, the app marked as downloaded, and
#                                             macOS must accept it as notarized (an un-notarized build must fail)
# OBAI_VM_ZIP tests another zip than this version's. Output: workspace/vm-test/report.jsonl (+ doctor.json, journey.log, check.json, smoke.json from the guest)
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
KEY="$ROOT/build/vm-key"; [[ -f "$KEY" ]] || ssh-keygen -q -t ed25519 -N "" -f "$KEY" -C obai-vm-test
"$TART" delete "$RUN_VM" >/dev/null 2>&1 || true
"$TART" clone "$BASE_VM" "$RUN_VM"
"$TART" run "$RUN_VM" --no-graphics --dir="share:$SHARE:ro" > "$OUT/tart-run.log" 2>&1 &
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
ssh "${SSHO[@]}" -i "$KEY" "admin@$IP" 'bash "/Volumes/My Shared Files/share/guest-journey.sh" '"$MODE" | tee "$OUT/report.jsonl" || true
for f in doctor.json journey.log check.json smoke.json publish-verify.json index-en.html.png index-fr.html.png; do
  scp "${SSHO[@]}" -i "$KEY" -q "admin@$IP:obai-fresh/$f" "$OUT/$f" 2>/dev/null || true
done
python3 - "$OUT/report.jsonl" "$MODE" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]) if l.startswith("{")]
bad = [r["step"] for r in rows if not r["ok"]]
steps = {r["step"] for r in rows if r["ok"]}
gk = sys.argv[2] == "--gatekeeper"
missing = ({"done"} | ({"gatekeeper-on", "quarantined", "gatekeeper"} if gk else set())) - steps
ok = not bad and not missing
print("FRESH-MAC TEST", "(Gatekeeper on)" if gk else "(Gatekeeper not tested)",
      "PASSED" if ok else f"FAILED: {bad or 'incomplete: ' + ', '.join(sorted(missing))}")
sys.exit(0 if ok else 1)
PY
