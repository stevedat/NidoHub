#!/usr/bin/env bash
# Dual-arch (arm64 + amd64) Stage 0 lifecycle & protection verification inside an Ubuntu Linux container.
set -euo pipefail

REPO_DIR="${NIDO_REPO_DIR:-/repo}"
if [ "$(id -u)" -ne 0 ]; then
  echo "ERROR: test_core_protection_lifecycle.sh must run as root inside a disposable Linux container." >&2
  exit 1
fi
if [ ! -f /etc/debian_version ]; then
  echo "ERROR: Debian/Ubuntu environment required." >&2
  exit 1
fi

ARCH="$(dpkg --print-architecture)"
echo "=== Stage 0 Core Protection Lifecycle Verification (arch=${ARCH}) ==="

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends ca-certificates gpg nodejs python3 zstd >/dev/null

# Ensure NidoOS release marker exists in valid KEY=VALUE format so postinst & vendor prerm guards activate cleanly.
CREATED_NIDO_RELEASE=0
if [ ! -f /etc/nido-release ]; then
  printf 'VERSION_ID="0.2.0"\nUBUNTU_CODENAME="noble"\n' > /etc/nido-release
  CREATED_NIDO_RELEASE=1
fi
cleanup() {
  if [ "$CREATED_NIDO_RELEASE" -eq 1 ]; then
    rm -f /etc/nido-release
  fi
}
trap cleanup EXIT

DIST_DIR="${REPO_DIR}/packages/dist"
VENDOR_DIR="${REPO_DIR}/packages/vendor"

if [ ! -f "${DIST_DIR}/nido-hub_0.3.14_all.deb" ]; then
  bash "${REPO_DIR}/packages/build-all.sh"
fi

# 1. Fresh install of portable Stage 1 core stack + arch-matched vendor browser companion
CORE_DEBS=(
  "${DIST_DIR}/nidoai-gateway_0.2.11_all.deb"
  "${DIST_DIR}/nidoagent-cli_0.2.13_all.deb"
  "${DIST_DIR}/nido-hub_0.3.14_all.deb"
  "${DIST_DIR}/nido-desktop-settings_0.2.56_all.deb"
  "${DIST_DIR}/nidooffice-cli_0.2.4_all.deb"
  "${VENDOR_DIR}/nido-browser-companion_0.1.5_${ARCH}.deb"
)

echo "[1/5] Fresh install test..."
apt-get install -y -qq --no-install-recommends "${CORE_DEBS[@]}" >/dev/null
for pkg in nidoai-gateway nidoagent-cli nido-hub nido-desktop-settings nidooffice-cli nido-browser-companion; do
  st="$(dpkg-query -W -f='${Status}\n' "$pkg")"
  if [ "$st" != "install ok installed" ]; then
    echo "FAIL: $pkg status after fresh install = '$st'" >&2
    exit 1
  fi
done
echo "[PASS] 1/5 Fresh install succeeded for all 6 testable core packages (${ARCH})."

# 2. Upgrade / reinstall test (prerm MUST NOT block upgrade/reinstall)
echo "[2/5] Reinstall / in-place upgrade test..."
dpkg -i "${DIST_DIR}/nido-hub_0.3.14_all.deb" "${DIST_DIR}/nido-desktop-settings_0.2.56_all.deb" >/dev/null
st_hub="$(dpkg-query -W -f='${Status}\n' nido-hub)"
st_set="$(dpkg-query -W -f='${Status}\n' nido-desktop-settings)"
if [ "$st_hub" != "install ok installed" ] || [ "$st_set" != "install ok installed" ]; then
  echo "FAIL: Reinstall left broken state: nido-hub='$st_hub', nido-desktop-settings='$st_set'" >&2
  exit 1
fi
echo "[PASS] 2/5 Reinstall/upgrade succeeded cleanly without false prerm block."

# 3. Accidental removal blocked by Protected: yes and DEBIAN/prerm
echo "[3/5] Accidental removal blocking test..."
if apt-get remove -y nido-hub >/dev/null 2>&1; then
  echo "FAIL: apt-get remove nido-hub unexpectedly succeeded" >&2
  exit 1
fi
if apt-get remove -y nido-browser-companion >/dev/null 2>&1; then
  echo "FAIL: apt-get remove nido-browser-companion unexpectedly succeeded" >&2
  exit 1
fi
st_hub_after_apt="$(dpkg-query -W -f='${Status}\n' nido-hub)"
st_cmp_after_apt="$(dpkg-query -W -f='${Status}\n' nido-browser-companion)"
if [ "$st_hub_after_apt" != "install ok installed" ] || [ "$st_cmp_after_apt" != "install ok installed" ]; then
  echo "FAIL: status changed after blocked apt-get remove: hub='$st_hub_after_apt' cmp='$st_cmp_after_apt'" >&2
  exit 1
fi
if dpkg --remove nido-hub >/dev/null 2>&1; then
  echo "FAIL: dpkg --remove nido-hub unexpectedly succeeded" >&2
  exit 1
fi
st_hub_after_dpkg="$(dpkg-query -W -f='${Status}\n' nido-hub)"
case "$st_hub_after_dpkg" in
  *" ok installed") ;;
  *)
    echo "FAIL: nido-hub unexpectedly uninstalled after dpkg Protected block: '$st_hub_after_dpkg'" >&2
    exit 1
    ;;
esac
if dpkg --remove --force-remove-protected --force-depends nido-hub >/dev/null 2>&1; then
  echo "FAIL: dpkg --remove --force-remove-protected nido-hub bypassed prerm guard unexpectedly" >&2
  exit 1
fi
st_hub_forced="$(dpkg-query -W -f='${Status}\n' nido-hub)"
case "$st_hub_forced" in
  *" ok installed") ;;
  *)
    echo "FAIL: nido-hub unexpectedly uninstalled after prerm block: '$st_hub_forced'" >&2
    exit 1
    ;;
esac
printf 'nido-hub install\n' | dpkg --set-selections >/dev/null 2>&1 || dpkg -i "${DIST_DIR}/nido-hub_0.3.14_all.deb" >/dev/null
[ -x /usr/bin/nido-hub ] || { echo "FAIL: /usr/bin/nido-hub missing after blocked remove" >&2; exit 1; }

# Verify nidobox vendor .deb conditional prerm guard directly under /etc/nido-release
NIDOBOX_DEB="${VENDOR_DIR}/nidobox_1.5.17+nido2_${ARCH}.deb"
NIDOBOX_PRERM_TMP="$(mktemp -d /tmp/nidobox-prerm-check.XXXXXX)"
dpkg-deb --control "$NIDOBOX_DEB" "$NIDOBOX_PRERM_TMP"
if [ ! -f "${NIDOBOX_PRERM_TMP}/prerm" ]; then
  echo "FAIL: nidobox vendor .deb missing DEBIAN/prerm" >&2
  rm -rf "$NIDOBOX_PRERM_TMP"
  exit 1
fi
if sh "${NIDOBOX_PRERM_TMP}/prerm" remove >/dev/null 2>&1; then
  echo "FAIL: nidobox prerm guard allowed removal while /etc/nido-release exists" >&2
  rm -rf "$NIDOBOX_PRERM_TMP"
  exit 1
fi
rm -rf "$NIDOBOX_PRERM_TMP"
echo "[PASS] 3/5 Accidental removal blocked for apt-get, dpkg, nido-browser-companion, and nidobox prerm."

# 4. Broken / half-configured recovery test
echo "[4/5] Unpacked / broken dependency repair test..."
dpkg --unpack "${DIST_DIR}/nidooffice-cli_0.2.4_all.deb" >/dev/null
st_unpacked="$(dpkg-query -W -f='${Status}\n' nidooffice-cli)"
if [ "$st_unpacked" = "install ok installed" ]; then
  echo "FAIL: expected unpacked state for nidooffice-cli before repair, got '$st_unpacked'" >&2
  exit 1
fi
dpkg --configure -a >/dev/null
apt-get install -f -y -qq >/dev/null
st_repaired="$(dpkg-query -W -f='${Status}\n' nidooffice-cli)"
if [ "$st_repaired" != "install ok installed" ]; then
  echo "FAIL: nidooffice-cli failed recovery, status='$st_repaired'" >&2
  exit 1
fi
echo "[PASS] 4/5 Broken/unpacked package recovered cleanly via dpkg --configure -a && apt-get install -f."

# 5. nido-pkg-helper PROTECTED_PACKAGES guard test
echo "[5/5] Hub helper remove-apt protection check..."
python3 - "${REPO_DIR}/packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper" <<'PY'
import subprocess, sys

helper = sys.argv[1]
for pkg in ("nido-hub", "nidooffice-desktop", "nidobox", "vielotus", "nido-desktop", "nido-desktop-settings"):
    res = subprocess.run(
        [sys.executable, helper, "--action", "remove-apt", "--dry-run", "--packages", pkg],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0, f"nido-pkg-helper allowed remove-apt for protected package {pkg}"
print("All core packages rejected by nido-pkg-helper remove-apt guard.")
PY
echo "[PASS] 5/5 nido-pkg-helper rejected removal of all required-core packages."
echo "✅ Stage 0 lifecycle verification passed on arch=${ARCH}."
