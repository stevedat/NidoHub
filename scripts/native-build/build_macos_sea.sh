#!/usr/bin/env bash
# macOS arm64 Closed-Source Native Builder for NidoAI Gateway + NidoAgent CLI:
# downloads SHA-256-verified official Node 22.23.5 (with NODE_SEA_FUSE), compiles
# nidoai-gateway + nidoagent-cli into eager V8 bytecode (--no-lazy), seals them with
# per-build AES-256-GCM inside a single stripped, Hardened-Runtime, Developer-ID-signed
# Mach-O executable (`~/.nidoai/bin/nidoai-sea`) — ZERO plaintext JS shipped.
#
# Usage: scripts/native-build/build_macos_sea.sh [--output <path>] [--no-sign]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
OUT_BIN="${HOME}/.nidoai/bin/nidoai-sea"
SIGN_BIN=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output) OUT_BIN="$2"; shift 2 ;;
    --no-sign) SIGN_BIN=0; shift ;;
    --help|-h)
      echo "Usage: build_macos_sea.sh [--output <path>] [--no-sign]"
      exit 0
      ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

[[ "$(uname -s)" == "Darwin" ]] || { echo "ERROR: build_macos_sea.sh requires macOS" >&2; exit 1; }
[[ "$(uname -m)" == "arm64" ]] || { echo "ERROR: build_macos_sea.sh currently targets darwin-arm64" >&2; exit 1; }

NODE_VER="v22.23.5"
TARBALL="node-${NODE_VER}-darwin-arm64.tar.xz"
EXPECTED_SHA="d0c68c321161bb2c6483efea9a343010dea8e5e7f60d73c6a7eba140016d662f"
CACHE_DIR="/tmp/nidoos-native-cache/darwin-arm64"
mkdir -p "${CACHE_DIR}/node" "${CACHE_DIR}/npm-tools"

if [[ ! -f "${CACHE_DIR}/node/${TARBALL}" ]] || ! echo "${EXPECTED_SHA}  ${CACHE_DIR}/node/${TARBALL}" | shasum -a 256 -c - >/dev/null 2>&1; then
  echo "==> Downloading official Node ${NODE_VER} darwin-arm64 tarball..."
  curl -fsSL "https://nodejs.org/dist/${NODE_VER}/${TARBALL}" -o "${CACHE_DIR}/node/${TARBALL}"
  echo "${EXPECTED_SHA}  ${CACHE_DIR}/node/${TARBALL}" | shasum -a 256 -c -
fi

NODE_DIR="${CACHE_DIR}/node/extracted-${NODE_VER}"
NODE_BIN="${NODE_DIR}/bin/node"
if [[ ! -x "$NODE_BIN" ]]; then
  rm -rf "$NODE_DIR"
  mkdir -p "$NODE_DIR"
  tar -xJf "${CACHE_DIR}/node/${TARBALL}" --strip-components=1 -C "$NODE_DIR"
fi

grep -a -q "NODE_SEA_FUSE_fce680ab2cc467b6e072b8b5df1996b2" "$NODE_BIN" || {
  echo "ERROR: ${NODE_BIN} does not contain NODE_SEA_FUSE" >&2
  exit 1
}

ESBUILD_BIN="${CACHE_DIR}/npm-tools/node_modules/.bin/esbuild"
POSTJECT_BIN="${CACHE_DIR}/npm-tools/node_modules/.bin/postject"
if [[ ! -x "$ESBUILD_BIN" || ! -x "$POSTJECT_BIN" ]]; then
  echo "==> Installing cached esbuild + postject into ${CACHE_DIR}/npm-tools..."
  PATH="${NODE_DIR}/bin:${PATH}" "${NODE_DIR}/bin/npm" install --prefix "${CACHE_DIR}/npm-tools" --no-audit --no-fund esbuild postject >/dev/null
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "==> [1/5] Bundling nidoai-gateway + nidoagent-cli (macOS arm64)..."
"$ESBUILD_BIN" "${REPO_ROOT}/packages/nidoai-gateway/src/cli.mjs" \
  --bundle --platform=node --target=node22 --format=cjs --minify \
  --outfile="${WORK}/gateway.cjs"
"$ESBUILD_BIN" "${REPO_ROOT}/packages/nidoagent-cli/files/usr/lib/nidoagent-cli/cli.mjs" \
  --bundle --platform=node --target=node22 --format=cjs --minify \
  --outfile="${WORK}/agent.cjs"

echo "==> [2/5] Compiling eager V8 bytecode (--no-lazy) with Node ${NODE_VER} and sealing with AES-256-GCM..."
"$NODE_BIN" "${SCRIPT_DIR}/compile_v8_bytecode.cjs" \
  --gateway "${WORK}/gateway.cjs" \
  --agent "${WORK}/agent.cjs" \
  --out-dir "${WORK}/sealed"

"$ESBUILD_BIN" "${WORK}/sealed/sea-loader.cjs" \
  --bundle --platform=node --target=node22 --format=cjs --minify \
  --outfile="${WORK}/nidoai-sea.cjs"

rm -f "${WORK}/gateway.cjs" "${WORK}/agent.cjs" "${WORK}/sealed/sea-loader.cjs"

cat > "${WORK}/nidoai-sea.json" <<EOF
{
  "main": "${WORK}/nidoai-sea.cjs",
  "output": "${WORK}/nidoai-sea.blob",
  "disableExperimentalSEAWarning": true,
  "useCodeCache": false,
  "assets": {
    "gw.bin": "${WORK}/sealed/gw.bin",
    "ag.bin": "${WORK}/sealed/ag.bin"
  }
}
EOF

echo "==> [3/5] Generating sealed SEA blob & injecting into macOS Mach-O executable..."
"$NODE_BIN" --experimental-sea-config "${WORK}/nidoai-sea.json"

mkdir -p "$(dirname "$OUT_BIN")"
STAGED_BIN="${WORK}/nidoai-sea"
cp "$NODE_BIN" "$STAGED_BIN"
chmod 755 "$STAGED_BIN"
codesign --remove-signature "$STAGED_BIN"
PATH="${NODE_DIR}/bin:${PATH}" "$POSTJECT_BIN" "$STAGED_BIN" NODE_SEA_BLOB "${WORK}/nidoai-sea.blob" \
  --sentinel-fuse NODE_SEA_FUSE_fce680ab2cc467b6e072b8b5df1996b2 \
  --macho-segment-name NODE_SEA

echo "==> [4/5] Auditing zero plaintext JS source leaks & signing Mach-O binary..."
for marker in \
  "buildSanitizedAccountPayload" \
  "executeNidoAccountUpstreamCall" \
  "NIDO_ACCOUNT_ACCESS_TOKEN" \
  "Unsupported endpoint" \
  "NidoOS Agent Chat" \
  "nido-account-adapter"; do
  if grep -a -F -q "$marker" "$STAGED_BIN"; then
    echo "ERROR: Closed-source audit FAILED — plaintext marker '$marker' leaked in ${STAGED_BIN}!" >&2
    exit 1
  fi
done
echo "    Closed-source strings audit passed (0 leaked JS source markers)."

if [[ "$SIGN_BIN" -eq 1 ]]; then
  IDENTITY="${NIDO_MACOS_SIGN_IDENTITY:-$(security find-identity -v -p codesigning 2>/dev/null \
    | awk -F'"' '/Developer ID Application:/ { print $2; exit }')}"
  ENT_FILE="${WORK}/nidoai-sea.entitlements"
  cat > "$ENT_FILE" <<'ENTEOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>com.apple.security.cs.allow-jit</key>
  <true/>
  <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
  <true/>
</dict>
</plist>
ENTEOF
  if [[ -n "$IDENTITY" ]]; then
    codesign --force --options runtime --timestamp --entitlements "$ENT_FILE" --sign "$IDENTITY" "$STAGED_BIN"
    echo "    Signed with Hardened Runtime: ${IDENTITY}"
  else
    codesign --force --sign - "$STAGED_BIN"
    echo "    WARN: Developer ID not found; applied ad-hoc signature" >&2
  fi
fi

echo "==> [5/5] Live E2E smoke test on sealed Mach-O binary..."
AGENT_VER="$("$STAGED_BIN" --nido-sea-mode=agent --version)"
echo "    Mach-O agent --version: ${AGENT_VER}"
[[ "$AGENT_VER" == nidoagent* ]] || { echo "ERROR: Unexpected agent version: ${AGENT_VER}" >&2; exit 1; }

SMOKE_HOME="${WORK}/smoke-home"
mkdir -p "${SMOKE_HOME}/.nidoai" "${SMOKE_HOME}/.config/ubuntu-nido"
printf '{"aiEnabled": true}\n' > "${SMOKE_HOME}/.config/ubuntu-nido/ai-policy.json"
cat > "${SMOKE_HOME}/.nidoai/.env.local" <<'ENVEOF'
NIDOAI_ENABLED=1
NIDOAI_PORT=18997
NIDOAI_HOST=127.0.0.1
NIDOAI_CLIENT_TOKEN=nidoai_macos_sea_smoke_0123456789
NIDOAI_PRIMARY_BACKEND=gemini
NIDOAI_EPHEMERAL_TOKEN=0
ENVEOF
chmod 600 "${SMOKE_HOME}/.nidoai/.env.local"

HOME="$SMOKE_HOME" NIDOAI_HOME="${SMOKE_HOME}/.nidoai" NIDOAI_SECRET_STORE=file NIDOAI_EPHEMERAL_TOKEN=0 \
  "$STAGED_BIN" serve > "${WORK}/gw.log" 2>&1 &
GW_PID=$!
cleanup_gw() {
  kill "$GW_PID" 2>/dev/null || true
  wait "$GW_PID" 2>/dev/null || true
}
trap 'cleanup_gw; rm -rf "$WORK"' EXIT

for _ in $(seq 1 40); do
  if curl -fsS --noproxy "*" http://127.0.0.1:18997/healthz >/dev/null 2>&1; then
    break
  fi
  sleep 0.2
done

HEALTH_JSON="$(curl -fsS --noproxy "*" http://127.0.0.1:18997/healthz)"
echo "    Mach-O /healthz: ${HEALTH_JSON}"
echo "$HEALTH_JSON" | grep -q '"status":"ok"' || { echo "ERROR: /healthz failed" >&2; cat "${WORK}/gw.log" >&2; exit 1; }
echo "$HEALTH_JSON" | grep -q '"stream_options"' || { echo "ERROR: missing stream_options" >&2; exit 1; }

ACCT_CODE="$(curl -s --noproxy "*" -o /dev/null -w '%{http_code}' -H "Authorization: Bearer nidoai_macos_sea_smoke_0123456789" http://127.0.0.1:18997/v1/account)"
[[ "$ACCT_CODE" == "200" ]] || { echo "ERROR: /v1/account returned ${ACCT_CODE}" >&2; exit 1; }

AGENT_STATUS="$(HOME="$SMOKE_HOME" NIDOAI_HOME="${SMOKE_HOME}/.nidoai" "$STAGED_BIN" --nido-sea-mode=agent status)"
echo "$AGENT_STATUS" | grep -q "127.0.0.1:18997" || { echo "ERROR: agent status failed" >&2; exit 1; }

cleanup_gw

mv -f "$STAGED_BIN" "$OUT_BIN"
chmod 755 "$OUT_BIN"
echo "✅ Installed sealed macOS Mach-O nidoai-sea -> ${OUT_BIN} ($(du -sh "$OUT_BIN" | awk '{print $1}'))"
