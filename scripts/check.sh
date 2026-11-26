#!/usr/bin/env bash
# Run every increment A check from a clean checkout:
#   engine tests, the offline demo inside a network-denying sandbox with an empty
#   environment, bundle verification, source-folder integrity and the Electron smoke test.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[[ -x .venv/bin/obai ]] || scripts/setup.sh
[[ -f .tools/robot/$(sed -n 's/^version=//p' tools/robot.lock)/robot.jar ]] || scripts/setup.sh
[[ -f ".tools/models/minilm-$(sed -n 's/^revision=//p' tools/models.lock | cut -c1-7)/tokenizer.json" ]] || scripts/setup.sh
[[ -d app/node_modules || ! -f app/package-lock.json ]] || scripts/setup.sh
fail() { echo "CHECK FAILED: $*" >&2; exit 1; }
src_snapshot() { find examples -type f -print0 | sort -z | xargs -0 stat -f '%N %m %z' | shasum -a 256; }
mkdir -p "$ROOT/workspace/check"
BEFORE="$(src_snapshot)"

echo "== 1/5 engine tests (pytest)"
(cd engine && ../.venv/bin/pytest -q -p no:cacheprovider) || fail "engine tests"

echo "== 2/5 offline demo: sandbox-exec (network denied) + env -i (no credentials)"
OUT="$ROOT/workspace/check/demo-project"
/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  /usr/bin/env -i PATH=/usr/bin:/bin HOME="$HOME" OBAI_DEMO_DIR="$OUT" /bin/bash scripts/demo.sh \
  > "$ROOT/workspace/check/demo.log" 2>&1 || { tail -30 "$ROOT/workspace/check/demo.log"; fail "sandboxed demo"; }
echo "   demo log: workspace/check/demo.log"

for script in demo-releases demo-extension; do
  /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    /usr/bin/env -i PATH=/usr/bin:/bin HOME="$HOME" OBAI_DEMO_DIR="$OUT" OBAI_EXT_DIR="$ROOT/workspace/check/extension-project" \
    /bin/bash "scripts/$script.sh" > "$ROOT/workspace/check/$script.log" 2>&1 \
    || { tail -30 "$ROOT/workspace/check/$script.log"; fail "sandboxed $script"; }
  echo "   $script log: workspace/check/$script.log"
done

echo "== 3/5 consumer verification of the bundle"
for v in 0.1.0 0.2.0 0.3.0; do
  .venv/bin/obai --json release verify "$OUT/releases/$v" > "$ROOT/workspace/check/verify-$v.json" || fail "bundle verify $v"
done
.venv/bin/obai --json release verify "$ROOT/workspace/check/extension-project/releases/0.1.0" > "$ROOT/workspace/check/verify-extension.json" || fail "extension bundle verify"
if grep -rq -e "CANARY-OBAI" -e "/Users/" "$OUT/releases" "$ROOT/workspace/check/extension-project/releases"; then fail "restricted text or local path in a bundle"; fi
echo "   verify reports: workspace/check/verify-*.json"

echo "== 4/5 example sources untouched"
[[ "$(src_snapshot)" == "$BEFORE" ]] || fail "example sources changed"

echo "== 5/5 Electron shell smoke test"
if [[ -f app/package.json ]]; then
  (cd app && npm run -s i18n-check && npx tsc --noEmit && OBAI_SMOKE_OUT="$ROOT/workspace/check/smoke.json" npm run -s smoke) \
    || fail "electron smoke"
  echo "   smoke report: workspace/check/smoke.json"
  # The shell's approval chain end to end, with the software stand-in signer instead of Touch ID.
  (cd app && OBAI_SMOKE=1 OBAI_SMOKE_APPROVALS=1 OBAI_OWNER_KEY_HELPER="$ROOT/tools/testing/soft-owner-key" \
    OBAI_SMOKE_OUT="$ROOT/workspace/check/smoke-approvals.json" npx --no-install electron . >/dev/null 2>&1) \
    || fail "electron smoke with approvals (stand-in signer)"
  echo "   approvals smoke (stand-in signer): workspace/check/smoke-approvals.json"
else
  echo "   skipped: app/ not present"
fi
echo "ALL CHECKS PASSED"
