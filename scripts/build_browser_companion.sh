#!/usr/bin/env bash
# Build multi-arch Nido Browser Companion (nido-browser-companion) .deb packages
# with cross-compiled pure-Rust Linux binaries (amd64 + arm64), Firefox/Chromium/Chrome/Edge/Brave
# Native Messaging Host manifests, base enterprise policies, and GPG-signed integrity manifests.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SRC_DIR="${NIDO_BROWSER_COMPANION_SRC:-${REPO_ROOT}/../nido-browser-companion}"
OUT_DIR="${REPO_ROOT}/packages/vendor"
TARGET_ARCH="all"
APT_GPG_KEY="${APT_GPG_KEY:-AC980631CB8BA9D2602A0990528AF2083F61DC2F}"
DEB_VERSION_SUFFIX="${DEB_VERSION_SUFFIX:-}"
SIGNED_XPI=""
PKG_VERSION="0.1.5"
EXT_VERSION="0.1.1"
DRY_RUN=0

HOST_NAME="com.nidoholdings.nido_browser_host"
FIREFOX_ID="browser-companion@nido-holdings.com"
HOST_BIN_TARGET="/usr/libexec/nido-browser-companion/nido-browser-host"
POLICY_SYNC_TARGET="/usr/libexec/nido-browser-companion/nido-browser-policy-sync"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --arch)
      TARGET_ARCH="${2:-all}"
      shift 2
      ;;
    --src-dir)
      SRC_DIR="${2:-}"
      shift 2
      ;;
    --out-dir)
      OUT_DIR="${2:-${OUT_DIR}}"
      shift 2
      ;;
    --signed-xpi)
      SIGNED_XPI="${2:-}"
      shift 2
      ;;
    --gpg-key)
      APT_GPG_KEY="${2:-}"
      shift 2
      ;;
    --version-suffix)
      DEB_VERSION_SUFFIX="${2:-}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --help|-h)
      echo "Usage: build_browser_companion.sh [--arch amd64|arm64|all] [--src-dir DIR] [--out-dir DIR] [--signed-xpi FILE] [--gpg-key FPR] [--version-suffix +dev] [--dry-run]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

case "$TARGET_ARCH" in
  amd64|arm64) ARCHES=("$TARGET_ARCH") ;;
  all) ARCHES=("amd64" "arm64") ;;
  *)
    echo "Unsupported --arch: $TARGET_ARCH (expected amd64|arm64|all)" >&2
    exit 2
    ;;
esac

if [[ ! -f "${SRC_DIR}/native-host/Cargo.toml" ]]; then
  echo "ERROR: Missing nido-browser-companion source at ${SRC_DIR}" >&2
  exit 1
fi

if [[ -z "$SIGNED_XPI" ]] && [[ -f "${SRC_DIR}/extension/builds/${FIREFOX_ID}.signed.xpi" ]]; then
  SIGNED_XPI="${SRC_DIR}/extension/builds/${FIREFOX_ID}.signed.xpi"
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  for a in "${ARCHES[@]}"; do
    echo "Dry-run OK: nido-browser-companion_${PKG_VERSION}${DEB_VERSION_SUFFIX}_${a}.deb -> ${OUT_DIR}"
  done
  exit 0
fi

FF_ZIP="${SIGNED_XPI:-${SRC_DIR}/extension/builds/nido-browser-companion-${EXT_VERSION}-firefox.zip}"
CH_ZIP="${SRC_DIR}/extension/builds/nido-browser-companion-${EXT_VERSION}-chrome.zip"
if [[ ! -f "$FF_ZIP" || ! -f "$CH_ZIP" ]]; then
  echo "ERROR: Missing extension build artifacts (${FF_ZIP}, ${CH_ZIP}). Run npm run build in ${SRC_DIR}/extension first." >&2
  exit 1
fi
python3 - "$FF_ZIP" <<'PY'
import sys, zipfile
p = sys.argv[1]
with zipfile.ZipFile(p, "r") as zf:
    signed = any(n == "META-INF/mozilla.rsa" or (n.startswith("META-INF/") and n.endswith(".rsa")) for n in zf.namelist())
print(f"==> Firefox XPI source: {p} (AMO signed: {signed})")
PY

CHROME_EXT_ID="$(python3 - "$CH_ZIP" <<'PY'
import base64, hashlib, json, re, sys, zipfile
p = sys.argv[1]
with zipfile.ZipFile(p, "r") as zf:
    mf = json.loads(zf.read("manifest.json").decode("utf-8"))
pub_b64 = str(mf.get("key") or "").strip()
if not pub_b64:
    raise SystemExit("ERROR: Chrome manifest.json missing 'key' field for deterministic Extension ID.")
spki_der = base64.b64decode(pub_b64)
digest = hashlib.sha256(spki_der).hexdigest()[:32]
ext_id = "".join(chr(ord("a") + int(c, 16)) for c in digest)
if not re.match(r"^[a-p]{32}$", ext_id):
    raise SystemExit(f"ERROR: Derived invalid Chrome Extension ID: {ext_id!r}")
print(ext_id)
PY
)"
echo "==> Chrome Extension ID (derived from manifest key): ${CHROME_EXT_ID}"

LINUX_PKG_ASSETS="${SRC_DIR}/packaging/linux"
for req in \
  "${LINUX_PKG_ASSETS}/nido-browser-policy-sync" \
  "${LINUX_PKG_ASSETS}/firefox-policy-base.json" \
  "${LINUX_PKG_ASSETS}/chromium-policy-base.json"; do
  if [[ ! -f "$req" ]]; then
    echo "ERROR: Missing Linux packaging asset: ${req}" >&2
    exit 1
  fi
done

mkdir -p "$OUT_DIR"

compile_host_for_arch() {
  local arch="$1"
  local out_bin="$2"
  local rust_target=""
  local expected_arch_token=""

  case "$arch" in
    amd64)
      rust_target="x86_64-unknown-linux-musl"
      expected_arch_token="x86-64"
      ;;
    arm64)
      rust_target="aarch64-unknown-linux-musl"
      expected_arch_token="ARM aarch64"
      ;;
  esac

  if command -v cargo-zigbuild >/dev/null 2>&1 && command -v zig >/dev/null 2>&1; then
    echo "==> Cross-compiling nido-browser-host (${rust_target}) via cargo-zigbuild..."
    (
      cd "${SRC_DIR}/native-host"
      cargo zigbuild --release --target "$rust_target"
    )
    cp "${SRC_DIR}/native-host/target/${rust_target}/release/nido-browser-host" "$out_bin"
  elif command -v docker >/dev/null 2>&1; then
    echo "==> Cross-compiling nido-browser-host (linux/${arch}) via Docker rust:alpine..."
    docker run --rm --platform "linux/${arch}" \
      -v "${SRC_DIR}/native-host:/src:ro" \
      -v "$(dirname "$out_bin"):/out" \
      rust:1-alpine \
      sh -euxc "
        mkdir -p /tmp/build
        cp -R /src/. /tmp/build/
        cd /tmp/build
        cargo build --release
        cp target/release/nido-browser-host /out/nido-browser-host
      "
  else
    echo "ERROR: Neither cargo-zigbuild+zig nor Docker is available to compile ${rust_target}." >&2
    exit 1
  fi

  chmod 755 "$out_bin"
  local file_desc
  file_desc="$(file -b "$out_bin")"
  if [[ "$file_desc" != *"ELF 64-bit"* || "$file_desc" != *"$expected_arch_token"* ]]; then
    echo "ERROR: Unexpected ELF binary architecture for ${arch}: ${file_desc}" >&2
    exit 1
  fi
  echo "==> Verified ${arch} binary: ${file_desc}"
}

assemble_deb() {
  local arch="$1"
  local host_bin="$2"
  local work_tmp
  work_tmp="$(mktemp -d "${TMPDIR:-/tmp}/nido-bc-deb-${arch}.XXXXXX")"

  mkdir -p \
    "${work_tmp}/DEBIAN" \
    "${work_tmp}/files/usr/bin" \
    "${work_tmp}/files/usr/libexec/nido-browser-companion" \
    "${work_tmp}/files/usr/share/nido-browser-companion" \
    "${work_tmp}/files/usr/lib/mozilla/native-messaging-hosts" \
    "${work_tmp}/files/etc/chromium/native-messaging-hosts" \
    "${work_tmp}/files/etc/opt/chrome/native-messaging-hosts" \
    "${work_tmp}/files/etc/opt/edge/native-messaging-hosts" \
    "${work_tmp}/files/etc/brave/native-messaging-hosts"

  cat > "${work_tmp}/DEBIAN/control" <<CTRL
Package: nido-browser-companion
Version: ${PKG_VERSION}
Section: web
Priority: optional
Protected: yes
Architecture: ${arch}
Maintainer: Nido Holdings <support@nido-holdings.com>
Homepage: https://nido-holdings.com
Depends: ca-certificates, python3
Recommends: firefox | chromium, nidoai-gateway, nidooffice-cli
Description: Nido Browser Companion (AI Sidebar, NidoOffice Offline Viewer & NidoBox Bridge)
 Cross-browser extension bundles, pure-Rust Native Messaging Host, and NidoOS browser policies.
CTRL

  cat > "${work_tmp}/DEBIAN/postinst" <<POST
#!/bin/sh
set -e
if [ -x ${POLICY_SYNC_TARGET} ]; then
  ${POLICY_SYNC_TARGET} >/dev/null 2>&1 || true
fi
exit 0
POST

  cat > "${work_tmp}/DEBIAN/prerm" <<'PRERM'
#!/bin/sh
set -e
if [ "${1:-}" = "remove" ] && [ "${NIDOOS_FORCE_REMOVE_CORE:-0}" != "1" ]; then
  echo "ERROR: nido-browser-companion is a protected core NidoOS component." >&2
  echo "Set NIDOOS_FORCE_REMOVE_CORE=1 only for recovery maintenance." >&2
  exit 1
fi
exit 0
PRERM
  chmod 755 "${work_tmp}/DEBIAN/postinst" "${work_tmp}/DEBIAN/prerm"

  cp "$host_bin" "${work_tmp}/files${HOST_BIN_TARGET}"
  chmod 755 "${work_tmp}/files${HOST_BIN_TARGET}"

  cat > "${work_tmp}/files/usr/bin/nido-browser-host" <<WRAP
#!/bin/sh
exec ${HOST_BIN_TARGET} "\$@"
WRAP
  chmod 755 "${work_tmp}/files/usr/bin/nido-browser-host"

  cp "${LINUX_PKG_ASSETS}/nido-browser-policy-sync" "${work_tmp}/files${POLICY_SYNC_TARGET}"
  chmod 755 "${work_tmp}/files${POLICY_SYNC_TARGET}"
  cp "${LINUX_PKG_ASSETS}/firefox-policy-base.json" "${work_tmp}/files/usr/share/nido-browser-companion/firefox-policy-base.json"
  cp "${LINUX_PKG_ASSETS}/chromium-policy-base.json" "${work_tmp}/files/usr/share/nido-browser-companion/chromium-policy-base.json"
  cp "$FF_ZIP" "${work_tmp}/files/usr/share/nido-browser-companion/${FIREFOX_ID}.xpi"
  cp "$CH_ZIP" "${work_tmp}/files/usr/share/nido-browser-companion/nido-browser-companion-chrome.zip"
  chmod 644 \
    "${work_tmp}/files/usr/share/nido-browser-companion/firefox-policy-base.json" \
    "${work_tmp}/files/usr/share/nido-browser-companion/chromium-policy-base.json" \
    "${work_tmp}/files/usr/share/nido-browser-companion/${FIREFOX_ID}.xpi" \
    "${work_tmp}/files/usr/share/nido-browser-companion/nido-browser-companion-chrome.zip"

  cat > "${work_tmp}/files/usr/lib/mozilla/native-messaging-hosts/${HOST_NAME}.json" <<JSON
{
  "name": "${HOST_NAME}",
  "description": "Nido Browser Companion Native Messaging Host",
  "path": "${HOST_BIN_TARGET}",
  "type": "stdio",
  "allowed_extensions": [
    "${FIREFOX_ID}"
  ]
}
JSON

  for nm_dir in \
    "${work_tmp}/files/etc/chromium/native-messaging-hosts" \
    "${work_tmp}/files/etc/opt/chrome/native-messaging-hosts" \
    "${work_tmp}/files/etc/opt/edge/native-messaging-hosts" \
    "${work_tmp}/files/etc/brave/native-messaging-hosts"; do
    cat > "${nm_dir}/${HOST_NAME}.json" <<JSON
{
  "name": "${HOST_NAME}",
  "description": "Nido Browser Companion Native Messaging Host",
  "path": "${HOST_BIN_TARGET}",
  "type": "stdio",
  "allowed_origins": [
    "chrome-extension://${CHROME_EXT_ID}/"
  ]
}
JSON
  done

  local manifest_args=(--integrity-manifest)
  if [[ -n "$APT_GPG_KEY" ]]; then
    manifest_args+=(--gpg-key "$APT_GPG_KEY")
  fi
  local ver_args=()
  if [[ -n "$DEB_VERSION_SUFFIX" ]]; then
    ver_args=(--version-suffix "$DEB_VERSION_SUFFIX")
  fi

  local out_deb="${OUT_DIR}/nido-browser-companion_${PKG_VERSION}${DEB_VERSION_SUFFIX}_${arch}.deb"
  rm -f "${OUT_DIR}"/nido-browser-companion_*_"${arch}".deb
  python3 "${REPO_ROOT}/scripts/build_deb_portable.py" \
    --source-dir "$work_tmp" \
    --compression xz \
    "${manifest_args[@]}" \
    ${ver_args[@]+"${ver_args[@]}"} \
    --output "$out_deb"

  rm -rf "$work_tmp"
  echo "==> Assembled ${out_deb}"
}

for arch in "${ARCHES[@]}"; do
  stage_tmp="$(mktemp -d "${TMPDIR:-/tmp}/nido-bc-bin-${arch}.XXXXXX")"
  bin_out="${stage_tmp}/nido-browser-host"
  compile_host_for_arch "$arch" "$bin_out"
  assemble_deb "$arch" "$bin_out"
  rm -rf "$stage_tmp"
done

ls -lh "${OUT_DIR}"/nido-browser-companion_*_*.deb
