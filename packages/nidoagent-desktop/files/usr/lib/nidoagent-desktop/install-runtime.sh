#!/usr/bin/env bash
# Shared idempotent runtime installer & updater for NidoAgent Desktop on NidoOS
# (used by .deb postinst and `nidoagent-desktop --update`).
# Resolves the latest release from GitHub Releases by default and verifies SHA256.
set -euo pipefail

NIDOAGENT_REPO="${NIDOAGENT_REPO:-stevedat/nidoagent-releases}"
NIDOAGENT_VERSION="${NIDOAGENT_VERSION:-latest}"
NIDOAGENT_FALLBACK_VERSION="${NIDOAGENT_FALLBACK_VERSION:-1.4.214}"
NIDOAGENT_INSTALL_DIR="${NIDOAGENT_INSTALL_DIR:-/opt/NidoAgent}"
FORCE=0
CHECK_ONLY=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --force)
      FORCE=1
      shift
      ;;
    --check)
      CHECK_ONLY=1
      shift
      ;;
    --version)
      if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
        echo "ERROR: --version requires a value (e.g. latest or 1.4.214)" >&2
        exit 2
      fi
      NIDOAGENT_VERSION="$2"
      shift 2
      ;;
    --help|-h)
      cat <<'EOF'
Usage: install-runtime.sh [--check] [--force] [--version <latest|X.Y.Z>]
  --check            Check installed vs latest GitHub Release without modifying disk
  --force            Re-download and re-extract even if already on target version
  --version <ver>    Install a specific version (default: latest)
EOF
      exit 0
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

detect_arch() {
  if [ -n "${NIDOAGENT_ARCH:-}" ]; then
    printf '%s\n' "$NIDOAGENT_ARCH"
    return
  fi
  if command -v dpkg >/dev/null 2>&1; then
    dpkg --print-architecture
    return
  fi
  case "$(uname -m)" in
    x86_64|amd64) printf 'amd64\n' ;;
    aarch64|arm64) printf 'arm64\n' ;;
    *) uname -m ;;
  esac
}

is_valid_version() {
  printf '%s' "$1" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.+-]+)?$'
}

read_installed_version() {
  if [ -f "${NIDOAGENT_INSTALL_DIR}/.installed-version" ]; then
    tr -d '[:space:]' < "${NIDOAGENT_INSTALL_DIR}/.installed-version"
  fi
}

read_installed_sha256() {
  if [ -f "${NIDOAGENT_INSTALL_DIR}/.installed-sha256" ]; then
    tr -d '[:space:]' < "${NIDOAGENT_INSTALL_DIR}/.installed-sha256"
  fi
}

select_asset_from_sums() {
  local sums_file="$1"
  local cand sha
  shift
  for cand in "$@"; do
    sha="$(awk -v target="$cand" '
      $1 ~ /^[0-9a-fA-F]{64}$/ {
        f = $2
        sub(/^\*/, "", f)
        if (f == target) {
          print tolower($1)
          exit
        }
      }
    ' "$sums_file" 2>/dev/null || true)"
    if [ -n "$sha" ]; then
      printf '%s %s\n' "$cand" "$sha"
      return 0
    fi
  done
  return 1
}

parse_yaml_version() {
  awk '/^[[:space:]]*version:[[:space:]]*/ {
    val = $0
    sub(/^[[:space:]]*version:[[:space:]]*/, "", val)
    gsub(/["'\''[:space:]]/, "", val)
    sub(/^v/, "", val)
    print val
    exit
  }'
}

resolve_latest_version() {
  local yml_name="$1"
  local effective_url=""
  local tag=""
  local ver=""

  if [ -z "${NIDOAGENT_RELEASE_BASE_URL:-}" ]; then
    effective_url="$(curl -fsSLI --connect-timeout 10 --max-time 20 -o /dev/null -w '%{url_effective}' \
      "https://github.com/${NIDOAGENT_REPO}/releases/latest" 2>/dev/null || true)"
    case "$effective_url" in
      */releases/tag/*)
        tag="${effective_url##*/releases/tag/}"
        tag="${tag%%\?*}"
        ver="${tag#v}"
        if is_valid_version "$ver"; then
          printf '%s\n' "$ver"
          return 0
        fi
        ;;
    esac
  fi

  local yml_base="${NIDOAGENT_RELEASE_BASE_URL:-https://github.com/${NIDOAGENT_REPO}/releases/latest/download}"
  yml_base="${yml_base%/}"
  ver="$(curl -fsSL --connect-timeout 10 --max-time 20 "${yml_base}/${yml_name}" 2>/dev/null | parse_yaml_version || true)"
  if is_valid_version "$ver"; then
    printf '%s\n' "$ver"
    return 0
  fi

  return 1
}

ARCH="$(detect_arch)"
case "$ARCH" in
  amd64)
    DEB_NAME="NidoAgent-linux-x64.deb"
    APPIMAGE_NAME="NidoAgent-linux-x64.AppImage"
    LATEST_YML="latest-linux.yml"
    ;;
  arm64)
    DEB_NAME="NidoAgent-linux-arm64.deb"
    APPIMAGE_NAME="NidoAgent-linux-arm64.AppImage"
    LATEST_YML="latest-linux-arm64.yml"
    ;;
  *)
    echo "ERROR: Unsupported architecture for NidoAgent Desktop: ${ARCH}" >&2
    exit 1
    ;;
esac

INSTALLED_VERSION="$(read_installed_version)"
INSTALLED_SHA256="$(read_installed_sha256)"
REQ_VERSION="${NIDOAGENT_VERSION#v}"
RESOLVED_ONLINE=1

if [ "$REQ_VERSION" = "latest" ]; then
  if TARGET_VERSION="$(resolve_latest_version "$LATEST_YML")"; then
    RESOLVED_ONLINE=1
  else
    RESOLVED_ONLINE=0
    if [ -n "$INSTALLED_VERSION" ] && is_valid_version "$INSTALLED_VERSION"; then
      echo "[NidoOS] WARN: Could not reach GitHub Releases; keeping installed NidoAgent v${INSTALLED_VERSION}." >&2
      TARGET_VERSION="$INSTALLED_VERSION"
    else
      echo "[NidoOS] WARN: Could not resolve latest NidoAgent release; falling back to v${NIDOAGENT_FALLBACK_VERSION}." >&2
      TARGET_VERSION="${NIDOAGENT_FALLBACK_VERSION#v}"
    fi
  fi
else
  TARGET_VERSION="$REQ_VERSION"
fi

if ! is_valid_version "$TARGET_VERSION"; then
  echo "ERROR: Invalid NidoAgent version string: ${TARGET_VERSION}" >&2
  exit 1
fi

if [ -n "${NIDOAGENT_RELEASE_BASE_URL:-}" ]; then
  BASE_URL="${NIDOAGENT_RELEASE_BASE_URL%/}"
else
  BASE_URL="https://github.com/${NIDOAGENT_REPO}/releases/download/v${TARGET_VERSION}"
fi

# Prefer .deb over AppImage (drops ~120 MB redundant AppImage node-runtime)
if [ "$ARCH" = "amd64" ]; then
  ASSET_CANDIDATES=(
    "$DEB_NAME"
    "NidoAgent_${TARGET_VERSION}_amd64.deb"
    "nidoagent_${TARGET_VERSION}_amd64.deb"
    "$APPIMAGE_NAME"
    "NidoAgent-linux.AppImage"
    "NidoAgent-${TARGET_VERSION}-x86_64.AppImage"
  )
else
  ASSET_CANDIDATES=(
    "$DEB_NAME"
    "NidoAgent_${TARGET_VERSION}_arm64.deb"
    "nidoagent_${TARGET_VERSION}_arm64.deb"
    "$APPIMAGE_NAME"
    "NidoAgent-${TARGET_VERSION}-arm64.AppImage"
  )
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
  UPDATE_AVAIL="true"
  if [ -n "$INSTALLED_VERSION" ] && [ "$INSTALLED_VERSION" = "$TARGET_VERSION" ]; then
    UPDATE_AVAIL="false"
    CHECK_SUMS="$(mktemp "${TMPDIR:-/tmp}/nidoagent-check-sums.XXXXXX")"
    if curl -fsSL --connect-timeout 8 --max-time 15 "${BASE_URL}/SHA256SUMS.txt" -o "$CHECK_SUMS" 2>/dev/null; then
      if ASSET_LINE="$(select_asset_from_sums "$CHECK_SUMS" "${ASSET_CANDIDATES[@]}")"; then
        TARGET_SHA256="${ASSET_LINE#* }"
        if [ -z "$INSTALLED_SHA256" ] || [ "$INSTALLED_SHA256" != "$TARGET_SHA256" ]; then
          UPDATE_AVAIL="true"
        fi
      fi
    fi
    rm -f "$CHECK_SUMS"
  fi
  printf 'installed=%s\nlatest=%s\narch=%s\nresolved_online=%s\nupdate_available=%s\n' \
    "${INSTALLED_VERSION:-none}" "$TARGET_VERSION" "$ARCH" "$RESOLVED_ONLINE" "$UPDATE_AVAIL"
  exit 0
fi

HAVE_RUNTIME=0
if [ -n "$INSTALLED_VERSION" ] && \
   [ "$INSTALLED_VERSION" = "$TARGET_VERSION" ] && \
   { [ -x "${NIDOAGENT_INSTALL_DIR}/orca-ide" ] || [ -x "${NIDOAGENT_INSTALL_DIR}/nidoagent" ]; }; then
  HAVE_RUNTIME=1
fi

TMP_PARENT="/var/tmp"
[ -d "$TMP_PARENT" ] || TMP_PARENT="${TMPDIR:-/tmp}"
WORK_TMP="$(mktemp -d "${TMP_PARENT}/nidoagent-install.XXXXXX")"
cleanup_tmp() {
  rm -rf "$WORK_TMP"
}
trap cleanup_tmp EXIT

DL_DIR="${WORK_TMP}/dl"
EXTRACT_DIR="${WORK_TMP}/extract"
mkdir -p "$DL_DIR" "$EXTRACT_DIR"

NEED_DOWNLOAD=0
SELECTED_ASSET=""
TARGET_SHA256=""

if [ "$FORCE" -eq 1 ] || [ "$HAVE_RUNTIME" -eq 0 ]; then
  NEED_DOWNLOAD=1
fi

if [ "$NEED_DOWNLOAD" -eq 1 ]; then
  echo "[NidoOS] Downloading NidoAgent Desktop v${TARGET_VERSION} metadata (${BASE_URL})..."
  curl -fsSL --retry 3 --retry-delay 2 "${BASE_URL}/SHA256SUMS.txt" -o "${DL_DIR}/SHA256SUMS.txt"
  if ASSET_LINE="$(select_asset_from_sums "${DL_DIR}/SHA256SUMS.txt" "${ASSET_CANDIDATES[@]}")"; then
    SELECTED_ASSET="${ASSET_LINE%% *}"
    TARGET_SHA256="${ASSET_LINE#* }"
  else
    echo "ERROR: None of (${ASSET_CANDIDATES[*]}) found in SHA256SUMS.txt for v${TARGET_VERSION}" >&2
    exit 1
  fi
elif curl -fsSL --connect-timeout 10 --max-time 20 "${BASE_URL}/SHA256SUMS.txt" -o "${DL_DIR}/SHA256SUMS.txt" 2>/dev/null; then
  if ASSET_LINE="$(select_asset_from_sums "${DL_DIR}/SHA256SUMS.txt" "${ASSET_CANDIDATES[@]}")"; then
    SELECTED_ASSET="${ASSET_LINE%% *}"
    TARGET_SHA256="${ASSET_LINE#* }"
    if [ -z "$INSTALLED_SHA256" ] || [ "$INSTALLED_SHA256" != "$TARGET_SHA256" ]; then
      echo "[NidoOS] Refreshing NidoAgent Desktop v${TARGET_VERSION} runtime (${SELECTED_ASSET}, updated checksum)..."
      NEED_DOWNLOAD=1
    fi
  fi
else
  echo "[NidoOS] WARN: Could not reach ${BASE_URL}/SHA256SUMS.txt; keeping installed NidoAgent v${INSTALLED_VERSION}." >&2
fi

if [ "$NEED_DOWNLOAD" -eq 1 ]; then
  echo "[NidoOS] Downloading NidoAgent Desktop v${TARGET_VERSION} (${SELECTED_ASSET})..."
  curl -fsSL --retry 3 --retry-delay 2 "${BASE_URL}/${SELECTED_ASSET}" -o "${DL_DIR}/${SELECTED_ASSET}"
  (
    cd "$DL_DIR"
    VERIFY_CMD=(sha256sum -c -)
    if ! command -v sha256sum >/dev/null 2>&1; then
      VERIFY_CMD=(shasum -a 256 -c -)
    fi
    awk -v target="$SELECTED_ASSET" '
      $1 ~ /^[0-9a-fA-F]{64}$/ {
        f = $2
        sub(/^\*/, "", f)
        if (f == target) {
          print tolower($1) "  " target
          exit
        }
      }
    ' SHA256SUMS.txt | "${VERIFY_CMD[@]}"
  )

  APP_SRC_DIR=""
  case "$SELECTED_ASSET" in
    *.deb)
      echo "[NidoOS] Extracting native DEB ${SELECTED_ASSET} into ${NIDOAGENT_INSTALL_DIR}..."
      mkdir -p "${EXTRACT_DIR}/deb-root"
      if command -v dpkg-deb >/dev/null 2>&1; then
        dpkg-deb -x "${DL_DIR}/${SELECTED_ASSET}" "${EXTRACT_DIR}/deb-root"
      else
        python3 - "${DL_DIR}/${SELECTED_ASSET}" "${EXTRACT_DIR}/deb-root" <<'PY'
import gzip, io, lzma, subprocess, sys, tarfile
from pathlib import Path

raw = Path(sys.argv[1]).read_bytes()
dest = Path(sys.argv[2])
assert raw.startswith(b"!<arch>\n"), "Invalid deb ar archive"
pos = 8
data_tar = None
while pos + 60 <= len(raw):
    hdr = raw[pos : pos + 60]
    pos += 60
    name = hdr[:16].decode("ascii").strip().rstrip("/")
    size = int(hdr[48:58].decode("ascii").strip())
    payload = raw[pos : pos + size]
    pos += size + (size % 2)
    if name.startswith("data.tar"):
        if name.endswith(".xz"):
            data_tar = lzma.decompress(payload)
        elif name.endswith(".gz"):
            data_tar = gzip.decompress(payload)
        elif name.endswith(".zst"):
            data_tar = subprocess.run(["zstd", "-dc"], input=payload, check=True, capture_output=True).stdout
        else:
            data_tar = payload
        break
assert data_tar is not None, "Missing data.tar in deb"
with tarfile.open(fileobj=io.BytesIO(data_tar), mode="r:") as tf:
    if sys.version_info >= (3, 12):
        tf.extractall(dest, filter="tar")
    else:
        tf.extractall(dest)
PY
      fi
      for cand_dir in \
        "${EXTRACT_DIR}/deb-root/opt/NidoAgent" \
        "${EXTRACT_DIR}/deb-root/opt/Orca" \
        "${EXTRACT_DIR}/deb-root/opt/orca-ide"; do
        if [ -d "$cand_dir" ]; then
          APP_SRC_DIR="$cand_dir"
          break
        fi
      done
      if [ -z "$APP_SRC_DIR" ]; then
        echo "ERROR: Expected /opt/NidoAgent inside ${SELECTED_ASSET}" >&2
        exit 1
      fi
      if [ -d "${EXTRACT_DIR}/deb-root/usr/share/icons/hicolor" ]; then
        mkdir -p "${APP_SRC_DIR}/usr/share/icons/hicolor"
        cp -a "${EXTRACT_DIR}/deb-root/usr/share/icons/hicolor/"* "${APP_SRC_DIR}/usr/share/icons/hicolor/"
      fi
      ;;
    *)
      chmod +x "${DL_DIR}/${SELECTED_ASSET}"
      echo "[NidoOS] Extracting ${SELECTED_ASSET} into ${NIDOAGENT_INSTALL_DIR}..."
      SQFS_OFFSET="$(python3 - "${DL_DIR}/${SELECTED_ASSET}" <<'PY'
import sys
with open(sys.argv[1], "rb") as fh:
    data = fh.read(4 * 1024 * 1024)
print(data.rfind(b"hsqs"))
PY
)"
      if [ "$SQFS_OFFSET" -gt 0 ] 2>/dev/null && command -v unsquashfs >/dev/null 2>&1; then
        unsquashfs -o "$SQFS_OFFSET" -d "${EXTRACT_DIR}/squashfs-root" "${DL_DIR}/${SELECTED_ASSET}" >/dev/null
      fi
      if [ ! -d "${EXTRACT_DIR}/squashfs-root" ]; then
        (cd "$EXTRACT_DIR" && "${DL_DIR}/${SELECTED_ASSET}" --appimage-extract >/dev/null 2>&1)
      fi
      APP_SRC_DIR="${EXTRACT_DIR}/squashfs-root"
      ;;
  esac
  test -d "$APP_SRC_DIR"

  # Mark as deb-managed so electron-updater never triggers AppImage self-replace inside /opt
  if [ -d "${APP_SRC_DIR}/resources" ]; then
    printf 'deb\n' > "${APP_SRC_DIR}/resources/package-type"
  fi

  mkdir -p "$(dirname "$NIDOAGENT_INSTALL_DIR")"
  rm -rf "$NIDOAGENT_INSTALL_DIR"
  mv "$APP_SRC_DIR" "$NIDOAGENT_INSTALL_DIR"
  printf '%s\n' "$TARGET_VERSION" > "${NIDOAGENT_INSTALL_DIR}/.installed-version"
  printf '%s\n' "$TARGET_SHA256" > "${NIDOAGENT_INSTALL_DIR}/.installed-sha256"
fi

chmod -R a+rX "$NIDOAGENT_INSTALL_DIR"
if [ -x "${NIDOAGENT_INSTALL_DIR}/orca-ide" ]; then
  NIDOAGENT_BIN="${NIDOAGENT_INSTALL_DIR}/orca-ide"
elif [ -x "${NIDOAGENT_INSTALL_DIR}/nidoagent" ]; then
  NIDOAGENT_BIN="${NIDOAGENT_INSTALL_DIR}/nidoagent"
elif [ -x "${NIDOAGENT_INSTALL_DIR}/NidoAgent" ]; then
  NIDOAGENT_BIN="${NIDOAGENT_INSTALL_DIR}/NidoAgent"
else
  echo "ERROR: Missing NidoAgent executable inside ${NIDOAGENT_INSTALL_DIR}" >&2
  exit 1
fi
test -x "$NIDOAGENT_BIN"

if [ "${NIDOAGENT_SKIP_SYSTEM_INTEGRATION:-0}" = "1" ]; then
  echo "[NidoOS] NidoAgent Desktop v${TARGET_VERSION} ready at ${NIDOAGENT_INSTALL_DIR}."
  exit 0
fi

if [ -f "${NIDOAGENT_INSTALL_DIR}/chrome-sandbox" ]; then
  chown root:root "${NIDOAGENT_INSTALL_DIR}/chrome-sandbox"
  chmod 4755 "${NIDOAGENT_INSTALL_DIR}/chrome-sandbox"
fi

# Register isolated IDE CLI commands without shadowing /usr/bin/nidoagent (owned by nidoagent-cli)
if [ -x "${NIDOAGENT_INSTALL_DIR}/resources/bin/orca-ide" ]; then
  mkdir -p /usr/local/bin
  ln -sfn "${NIDOAGENT_INSTALL_DIR}/resources/bin/orca-ide" /usr/local/bin/nidoagent-ide
  if [ ! -e /usr/local/bin/orca-ide ] || [ -L /usr/local/bin/orca-ide ]; then
    ln -sfn "${NIDOAGENT_INSTALL_DIR}/resources/bin/orca-ide" /usr/local/bin/orca-ide
  fi
fi

if [ -d "${NIDOAGENT_INSTALL_DIR}/usr/share/icons/hicolor" ]; then
  mkdir -p /usr/share/icons/hicolor
  cp -a "${NIDOAGENT_INSTALL_DIR}/usr/share/icons/hicolor/"* /usr/share/icons/hicolor/
  while IFS= read -r -d '' app_icon_dir; do
    if [ -f "${app_icon_dir}/orca-ide.png" ] && [ ! -e "${app_icon_dir}/nidoagent.png" ]; then
      cp -f "${app_icon_dir}/orca-ide.png" "${app_icon_dir}/nidoagent.png"
    fi
  done < <(find /usr/share/icons/hicolor -type d -name apps -print0 2>/dev/null)
fi
if [ ! -f /usr/share/icons/hicolor/256x256/apps/nidoagent.png ] && [ -f "${NIDOAGENT_INSTALL_DIR}/.DirIcon" ]; then
  mkdir -p /usr/share/icons/hicolor/256x256/apps
  cp -Lf "${NIDOAGENT_INSTALL_DIR}/.DirIcon" /usr/share/icons/hicolor/256x256/apps/nidoagent.png
fi

if [ -d /sys/kernel/security/apparmor ] && [ -f /etc/apparmor.d/nidoagent ] && command -v apparmor_parser >/dev/null 2>&1; then
  touch /etc/apparmor.d/nidoagent >/dev/null 2>&1 || true
  rm -f /var/cache/apparmor/*/nidoagent /etc/apparmor.d/cache/nidoagent >/dev/null 2>&1 || true
  apparmor_parser -r -T -W /etc/apparmor.d/nidoagent >/dev/null 2>&1 || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi

echo "[NidoOS] NidoAgent Desktop v${TARGET_VERSION} ready at ${NIDOAGENT_INSTALL_DIR}."
