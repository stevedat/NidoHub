#!/usr/bin/env bash
# =============================================================================
# scripts/build_hylki_deb.sh
# Downloads pinned upstream Hylki (Rust + GTK4/Libadwaita + built-in MCP) .deb
# releases for Ubuntu 26.04 LTS (`resolute`, amd64 & arm64), verifies SHA-256,
# audits zero maintainer scripts, strips third-party /etc/apt/sources.list.d/
# repository files so NidoOS trusts only Ubuntu + apt.nido-holdings.com, and
# stages sanitized `+nido1` .deb packages into packages/vendor/.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
OUT_DIR="${REPO_ROOT}/packages/vendor"
TARGET_ARCH="all"
DRY_RUN=0

HYLKI_TAG="v1.50.1"
HYLKI_UPSTREAM_VER="1.50.1-1"
HYLKI_NIDO_SUFFIX="+nido1"
SHA256_AMD64="840e8f5011a61af1aab318b54f580168e86c539265448db2cab6689d013b21fc"
SHA256_ARM64="2a582b8425d7e1b9a1e27596d128594155684e46df7c9ec9b3d906e6c1099b43"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --arch)
      TARGET_ARCH="${2:-all}"
      shift 2
      ;;
    --out-dir)
      OUT_DIR="${2:-${OUT_DIR}}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --help|-h)
      echo "Usage: build_hylki_deb.sh [--arch amd64|arm64|all] [--out-dir DIR] [--dry-run]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

case "$TARGET_ARCH" in
  amd64) ARCHES=("amd64") ;;
  arm64) ARCHES=("arm64") ;;
  all)   ARCHES=("amd64" "arm64") ;;
  *)     echo "Unsupported --arch: ${TARGET_ARCH}" >&2; exit 2 ;;
esac

if [[ "$DRY_RUN" -eq 1 ]]; then
  for arch in "${ARCHES[@]}"; do
    echo "[DRY-RUN] Would sanitize Hylki ${HYLKI_TAG} (${arch}) -> ${OUT_DIR}/hylki_${HYLKI_UPSTREAM_VER}${HYLKI_NIDO_SUFFIX}_${arch}.deb"
  done
  exit 0
fi

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

mkdir -p "$OUT_DIR"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/nido-hylki-build.XXXXXX")"
trap 'rm -rf "$TMP_ROOT"' EXIT

for arch in "${ARCHES[@]}"; do
  if [[ "$arch" == "amd64" ]]; then
    expected="$SHA256_AMD64"
  else
    expected="$SHA256_ARM64"
  fi
  url="https://github.com/hyprlab/hylki/releases/download/${HYLKI_TAG}/hylki_${HYLKI_UPSTREAM_VER}_${arch}.deb"
  raw_deb="${TMP_ROOT}/hylki_${HYLKI_UPSTREAM_VER}_${arch}.deb"
  out_deb="${OUT_DIR}/hylki_${HYLKI_UPSTREAM_VER}${HYLKI_NIDO_SUFFIX}_${arch}.deb"

  echo "==> Downloading Hylki ${HYLKI_TAG} (${arch})..."
  curl -fSL --retry 3 --connect-timeout 20 --max-time 180 "$url" -o "$raw_deb"
  actual="$(sha256_file "$raw_deb")"
  if [[ "$actual" != "$expected" ]]; then
    echo "ERROR: SHA-256 mismatch for ${arch}! expected=${expected} actual=${actual}" >&2
    exit 1
  fi
  echo "    SHA-256 OK: ${actual}"

  stage_dir="${TMP_ROOT}/stage_${arch}"
  pkg_dir="${stage_dir}/pkg"
  mkdir -p "${pkg_dir}/DEBIAN" "${pkg_dir}/files"
  (cd "$stage_dir" && ar x "$raw_deb")
  tar -xf "${stage_dir}"/control.tar.* -C "${pkg_dir}/DEBIAN"
  tar -xf "${stage_dir}"/data.tar.* -C "${pkg_dir}/files"

  for s in preinst postinst prerm postrm; do
    if [[ -f "${pkg_dir}/DEBIAN/${s}" ]]; then
      echo "ERROR: Unexpected upstream maintainer script DEBIAN/${s} found; refusing blind repack." >&2
      exit 1
    fi
  done

  # Strip upstream third-party APT repo configs (NidoOS uses apt.nido-holdings.com exclusively).
  rm -f "${pkg_dir}/files/etc/apt/sources.list.d/hylki.sources" \
        "${pkg_dir}/files/etc/apt/sources.list.d/hylki-beta.sources"
  rm -f "${pkg_dir}/DEBIAN/conffiles"
  for sub in "etc/apt/sources.list.d" "etc/apt" "etc"; do
    if [[ -d "${pkg_dir}/files/${sub}" ]]; then
      rmdir "${pkg_dir}/files/${sub}" 2>/dev/null || true
    fi
  done

  python3 "${REPO_ROOT}/scripts/build_deb_portable.py" \
    --source-dir "$pkg_dir" \
    --version-suffix "$HYLKI_NIDO_SUFFIX" \
    --compression xz \
    --output "$out_deb"

  echo "[PASS] Staged sanitized package: ${out_deb}"
done
