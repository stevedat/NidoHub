#!/usr/bin/env python3
"""Native-First Software Management backend for NidoHub.

Supports 4 official sources in strict preference order:
1. nido-apt   (Ubuntu-Nido APT .deb packages)
2. vendor-apt (Verified official upstream vendor APT .deb repositories)
3. ubuntu-apt (Official upstream Ubuntu APT .deb repositories)
4. flatpak    (Optional user-scoped Flathub applications)

Features:
- Dynamic host & repository architecture detection (never assumes static arch limits).
- Narrowly scoped privilege elevation via Polkit (`/usr/libexec/nido-hub/nido-pkg-helper`).
- Real-time progress callbacks, safe cancellation gating (disabled during dpkg commits),
  and 1-click APT/dpkg error recovery.
- Independent read-only health inspection for Ubuntu security updates & fwupd firmware.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from i18n import get_lang, is_en, tx

SOURCE_PRIORITY = {
    "nido-apt": 0,
    "vendor-apt": 1,
    "direct-deb": 2,
    "ubuntu-apt": 3,
    "flatpak": 4,
    "webapp": 5,
}

SOURCE_LABELS = {
    "nido-apt": "NidoOS",
    "vendor-apt": "Chính hãng",
    "direct-deb": "Chính hãng",
    "ubuntu-apt": "Kho NidoOS",
    "flatpak": "Kho mở rộng",
    "webapp": "Ứng dụng Web",
}

SOURCE_LABELS_EN = {
    "nido-apt": "NidoOS",
    "vendor-apt": "Official",
    "direct-deb": "Official",
    "ubuntu-apt": "NidoOS Catalog",
    "flatpak": "App Library",
    "webapp": "Web App",
}

CATEGORY_LABELS = {
    "all": "Tất cả",
    "recommended": "Đề xuất",
    "browser": "Trình duyệt",
    "dev": "Lập trình",
    "media": "Đồ họa & Media",
    "social": "Giao tiếp",
    "system": "Hệ thống",
}

CATEGORY_LABELS_EN = {
    "all": "All",
    "recommended": "Recommended",
    "browser": "Browsers",
    "dev": "Developer",
    "media": "Media",
    "social": "Communication",
    "system": "System",
}


def get_source_label(source: str) -> str:
    if is_en():
        return SOURCE_LABELS_EN.get(source, SOURCE_LABELS.get(source, source))
    return SOURCE_LABELS.get(source, source)


def get_category_label(category: str) -> str:
    if is_en():
        return CATEGORY_LABELS_EN.get(category, CATEGORY_LABELS.get(category, category))
    return CATEGORY_LABELS.get(category, category)

PKG_HELPER_DEFAULT = Path("/usr/libexec/nido-hub/nido-pkg-helper")
VENDORS_DEFAULT = Path("/usr/share/nido-hub/vendors.json")

NIDO_CORE_PACKAGE_NAMES = frozenset(
    {
        "nido-browser-companion",
        "nido-desktop",
        "nido-desktop-settings",
        "nido-hub",
        "nidoai-gateway",
        "nidoagent-cli",
        "nidooffice-cli",
        "nidooffice-desktop",
        "nidobox",
        "vielotus",
        "nido-ime-bridge",
    }
)

SYSTEM_APP_UPDATE_KEY_MAP = {
    "core": "core",
    "office-cli": "nidooffice",
    "sen-viet": "senboard",
    "nidobox": "nidobox",
    "browser-companion": "browser",
}


def split_system_and_store_items(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separate built-in protected NidoOS system apps from optional Hub App Store apps."""
    system_items: list[dict[str, Any]] = []
    store_items: list[dict[str, Any]] = []
    for item in items:
        if bool(item.get("systemApp", False)):
            system_items.append(item)
        else:
            store_items.append(item)
    return system_items, store_items


def build_system_app_update_statuses(
    system_items: list[dict[str, Any]],
    buckets: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build per-app system update status rows for every built-in NidoOS system app."""
    nido_pending_map: dict[str, dict[str, str]] = {}
    if isinstance(buckets, dict):
        for entry in buckets.get("nido", []) or []:
            pkg = str(entry.get("package") or "").strip()
            if pkg:
                nido_pending_map[pkg] = entry

    statuses: list[dict[str, Any]] = []
    for item in system_items:
        ed_id = str(item.get("id") or "").strip()
        app_key = SYSTEM_APP_UPDATE_KEY_MAP.get(ed_id, ed_id or "core")
        pkgs = [str(p) for p in item.get("packages", []) if p]
        pending_entries = [nido_pending_map[p] for p in pkgs if p in nido_pending_map]
        inst_ver = str(item.get("installedVersion") or "").strip()
        cand_ver = str(item.get("candidateVersion") or "").strip()
        if pending_entries:
            if not inst_ver:
                inst_ver = str(pending_entries[0].get("oldVersion") or "").strip()
            cand_ver = str(pending_entries[0].get("newVersion") or cand_ver).strip()
        has_update = bool(pending_entries or (item.get("installed") and item.get("updateAvailable")))
        statuses.append(
            {
                "key": app_key,
                "id": ed_id,
                "name": str(item.get("name") or ed_id),
                "installed": bool(item.get("installed", True)),
                "installedVersion": inst_ver,
                "candidateVersion": cand_ver,
                "updateAvailable": has_update,
                "pendingPackages": [e.get("package", "") for e in pending_entries if e.get("package")],
                "packages": pkgs,
                "item": item,
            }
        )
    return statuses


def write_update_status_cache(
    system_statuses: list[dict[str, Any]],
    buckets: dict[str, Any] | None = None,
    home_dir: Path | None = None,
) -> Path | None:
    """Persist shared NidoOS system & per-app update state for in-app update notices."""
    root = Path(home_dir) if home_dir is not None else Path.home()
    cache_dir = root / ".cache" / "ubuntu-nido"
    target = cache_dir / "update-status.json"
    apps_payload: dict[str, dict[str, Any]] = {}
    for st in system_statuses:
        key = str(st.get("key") or "").strip()
        if not key:
            continue
        apps_payload[key] = {
            "id": str(st.get("id") or ""),
            "name": str(st.get("name") or key),
            "installedVersion": str(st.get("installedVersion") or ""),
            "candidateVersion": str(st.get("candidateVersion") or ""),
            "updateAvailable": bool(st.get("updateAvailable")),
            "pendingPackages": list(st.get("pendingPackages") or []),
            "packages": list(st.get("packages") or []),
        }
    nido_cnt = len((buckets or {}).get("nido", []) or []) if isinstance(buckets, dict) else 0
    sys_cnt = int((buckets or {}).get("totalCount", 0) or 0) if isinstance(buckets, dict) else 0
    if nido_cnt == 0:
        nido_cnt = sum(1 for v in apps_payload.values() if v.get("updateAvailable"))
    payload = {
        "schemaVersion": 1,
        "checkedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "nidoUpdateCount": nido_cnt,
        "systemUpdateCount": max(sys_cnt, nido_cnt),
        "rebootRequired": bool((buckets or {}).get("rebootRequired")) if isinstance(buckets, dict) else False,
        "apps": apps_payload,
    }
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache_dir / f".update-status.{os.getpid()}.tmp"
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, target)
        return target
    except OSError:
        return None
INST_UPGRADE_RE = re.compile(
    r"^Inst\s+([a-z0-9][a-z0-9+.-]*)(?::[a-z0-9-]+)?\s+\[([^\]]+)\]\s+\((\S+)\s+(.+?)\s+\[([^\]]+)\]\)\s*$"
)


def classify_apt_update_origin(pkg_name: str, origin: str) -> str:
    """Classify an APT upgrade origin string into nido / ubuntu-security / ubuntu-system / apps."""
    o = origin.strip().lower()
    pkg = pkg_name.strip().lower()
    if (
        o.startswith(("ubuntu-nido:", "nidoos:"))
        or "apt.nido-holdings.com" in o
        or "ubuntu-nido-apt" in o
        or pkg in NIDO_CORE_PACKAGE_NAMES
    ):
        return "nido"
    if (o.startswith(("ubuntu:", "ubuntuesm")) or "ubuntu" in o) and ("-security" in o or "/security" in o):
        return "ubuntu-security"
    if o.startswith(("ubuntu:", "ubuntuesm")):
        return "ubuntu-system"
    return "apps"


def parse_apt_upgradable_sim(sim_output: str) -> list[dict[str, str]]:
    """Parse `apt-get -s upgrade --with-new-pkgs` Inst lines for already-installed packages."""
    items: list[dict[str, str]] = []
    for raw in (sim_output or "").splitlines():
        m = INST_UPGRADE_RE.match(raw.strip())
        if not m:
            continue
        pkg, old_v, new_v, origin, arch = m.groups()
        items.append(
            {
                "package": pkg,
                "oldVersion": old_v,
                "newVersion": new_v,
                "origin": origin.strip(),
                "arch": arch,
                "bucket": classify_apt_update_origin(pkg, origin),
            }
        )
    return items


def summarize_update_buckets(
    apt_updates: list[dict[str, str]],
    flatpak_updates: set[str] | list[str] = (),
    reboot_required: bool = False,
    checked: bool = True,
) -> dict[str, Any]:
    """Group pending APT & Flatpak updates into NidoOS, Ubuntu security, Ubuntu base, and app buckets."""
    nido: list[dict[str, str]] = []
    ubuntu_sec: list[dict[str, str]] = []
    ubuntu_sys: list[dict[str, str]] = []
    third_party_apt: list[dict[str, str]] = []
    seen_pkgs: set[str] = set()
    for entry in apt_updates:
        pkg = str(entry.get("package") or "").strip()
        if not pkg or pkg in seen_pkgs:
            continue
        seen_pkgs.add(pkg)
        bucket = entry.get("bucket") or classify_apt_update_origin(pkg, str(entry.get("origin") or ""))
        item = dict(entry, bucket=bucket)
        if bucket == "nido":
            nido.append(item)
        elif bucket == "ubuntu-security":
            ubuntu_sec.append(item)
        elif bucket == "ubuntu-system":
            ubuntu_sys.append(item)
        else:
            third_party_apt.append(item)
    ubuntu_all = [*ubuntu_sec, *ubuntu_sys]
    flatpak_list = sorted({str(a).strip() for a in flatpak_updates if str(a).strip()})
    return {
        "nido": nido,
        "ubuntuSecurity": ubuntu_sec,
        "ubuntuSystem": ubuntu_sys,
        "ubuntuAll": ubuntu_all,
        "thirdPartyApt": third_party_apt,
        "flatpak": flatpak_list,
        "totalCount": len(nido) + len(ubuntu_all) + len(third_party_apt) + len(flatpak_list),
        "rebootRequired": bool(reboot_required),
        "checked": bool(checked),
    }
FLATHUB_API_BASE = "https://flathub.org/api/v2"
FLATHUB_REPO_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"

PROGRESS_LINE_RE = re.compile(r"^NIDO_PROGRESS:([^:]+):(\d+):([01]):(.*)$")
FLATPAK_PCT_RE = re.compile(r"(\d{1,3})%")

ProgressCallback = Callable[[int, str, bool], None]
UrlFetcher = Callable[[str, float], bytes]
JsonPoster = Callable[[str, dict[str, Any], float], dict[str, Any]]
AptCandidateProber = Callable[[str, str], bool | None]


def _c_locale_env() -> dict[str, str]:
    """Force POSIX/C.UTF-8 locale so apt-cache/dpkg output is never localized."""
    env = os.environ.copy()
    env["LC_ALL"] = "C.UTF-8"
    env["LANG"] = "C.UTF-8"
    return env


def parse_apt_policy_output(stdout: str) -> tuple[str, str]:
    """Parse ``Installed`` and ``Candidate`` versions from ``LC_ALL=C.UTF-8 apt-cache policy``."""
    installed = ""
    candidate = ""
    for line in (stdout or "").splitlines():
        s = line.strip()
        if s.startswith("Installed:"):
            val = s.split(":", 1)[1].strip()
            installed = "" if (not val or val == "(none)") else val
        elif s.startswith("Candidate:"):
            val = s.split(":", 1)[1].strip()
            candidate = "" if (not val or val == "(none)") else val
    return installed, candidate


def _fallback_deb_version_key(ver: str) -> tuple[int, list[tuple[int, int | str]]]:
    clean = str(ver or "").strip()
    epoch = 0
    if ":" in clean:
        ep_raw, rest = clean.split(":", 1)
        if ep_raw.isdigit():
            epoch = int(ep_raw)
            clean = rest
    tokens: list[tuple[int, int | str]] = []
    for part in re.findall(r"\d+|~|[A-Za-z]+|[^0-9A-Za-z~]+", clean):
        if part == "~":
            tokens.append((-1, ""))
        elif part.isdigit():
            tokens.append((1, int(part)))
        else:
            tokens.append((0, part))
    return epoch, tokens


def is_version_newer(candidate: str, installed: str) -> bool:
    """Return True strictly when Debian version ``candidate`` is greater than ``installed``."""
    cand = str(candidate or "").strip()
    inst = str(installed or "").strip()
    if not cand or not inst or cand == inst:
        return False
    dpkg = shutil.which("dpkg")
    if dpkg:
        try:
            res = subprocess.run(
                [dpkg, "--compare-versions", cand, "gt", inst],
                check=False,
                capture_output=True,
                text=True,
                env=_c_locale_env(),
            )
            return res.returncode == 0
        except OSError:
            pass
    return _fallback_deb_version_key(cand) > _fallback_deb_version_key(inst)


def has_populated_apt_lists(
    source: str,
    lists_dir: Path = Path("/var/lib/apt/lists"),
) -> bool:
    """Return True only when local APT index lists for the given source are populated."""
    if not lists_dir.is_dir():
        return False
    try:
        entries = list(lists_dir.iterdir())
    except OSError:
        return False
    pkg_files: list[str] = []
    for p in entries:
        if "_Packages" not in p.name:
            continue
        try:
            if p.is_file() and p.stat().st_size > 0:
                pkg_files.append(p.name)
        except OSError:
            continue
    if not pkg_files:
        return False
    if source == "ubuntu-apt":
        return any("_universe_" in name for name in pkg_files)
    if source == "nido-apt":
        return any(("apt.nido-holdings.com" in name or "ubuntu-nido" in name) for name in pkg_files)
    return True


def default_url_fetcher(url: str, timeout: float = 6.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "NidoHub-AppStore/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def default_json_poster(url: str, payload: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "NidoHub-AppStore/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}


WEBAPP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
WEBAPP_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def validate_webapp_spec(webapp_id: str, url: str) -> tuple[str, str]:
    wid = str(webapp_id or "").strip().lower()
    if not WEBAPP_ID_RE.match(wid):
        raise ValueError(tx(f"Mã ứng dụng web không hợp lệ: {webapp_id!r}", f"Invalid web app ID: {webapp_id!r}"))
    clean_url = str(url or "").strip()
    if (
        not clean_url.startswith("https://")
        or len(clean_url) <= 8
        or any(c.isspace() or ord(c) < 32 for c in clean_url)
    ):
        raise ValueError(tx(f"Địa chỉ ứng dụng web không hợp lệ: {url!r}", f"Invalid web app URL: {url!r}"))
    return wid, clean_url


def render_webapp_svg(glyph: str, color: str) -> str:
    safe_color = color.strip() if WEBAPP_COLOR_RE.match(str(color or "").strip()) else "#0D9488"
    raw_glyph = str(glyph or "W").strip()[:2] or "W"
    safe_glyph = html.escape(raw_glyph, quote=True)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">\n'
        f'  <rect x="8" y="8" width="112" height="112" rx="28" fill="{safe_color}"/>\n'
        '  <text x="64" y="82" text-anchor="middle" fill="#FFFFFF" '
        'font-family="Be Vietnam Pro, Noto Sans, sans-serif" font-size="60" font-weight="700">'
        f"{safe_glyph}</text>\n"
        "</svg>\n"
    )


def render_webapp_launcher(webapp_id: str, url: str) -> str:
    wid, clean_url = validate_webapp_spec(webapp_id, url)
    q_url = shlex.quote(clean_url)
    q_app_flag = shlex.quote(f"--app={clean_url}")
    q_cls = shlex.quote(f"--class=nido-webapp-{wid}")
    profile_dir = f"$HOME/.local/share/nido-webapps/{wid}"
    return (
        "#!/bin/sh\n"
        "set -eu\n"
        f'mkdir -p "{profile_dir}"\n'
        "for browser in google-chrome-stable google-chrome microsoft-edge-stable microsoft-edge brave-browser chromium chromium-browser; do\n"
        '  if command -v "$browser" >/dev/null 2>&1; then\n'
        f'    exec "$browser" {q_app_flag} {q_cls} --user-data-dir="{profile_dir}" "$@"\n'
        "  fi\n"
        "done\n"
        "if command -v firefox >/dev/null 2>&1; then\n"
        f"  exec firefox --new-window {q_url}\n"
        "fi\n"
        f"exec xdg-open {q_url}\n"
    )


def render_webapp_desktop_entry(webapp_id: str, name: str, description: str, exec_path: str) -> str:
    wid = webapp_id.strip().lower()
    if not WEBAPP_ID_RE.match(wid):
        raise ValueError(tx(f"Mã ứng dụng web không hợp lệ: {webapp_id!r}", f"Invalid web app ID: {webapp_id!r}"))
    safe_name = str(name or wid).replace("\n", " ").replace("\r", " ").strip()
    safe_desc = str(description or safe_name).replace("\n", " ").replace("\r", " ").strip()
    safe_exec = str(exec_path).replace("\n", " ").replace("\r", " ").strip()
    return (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        f"Name={safe_name}\n"
        f"Comment={safe_desc}\n"
        f"Exec={safe_exec}\n"
        f"Icon=nido-webapp-{wid}\n"
        "Terminal=false\n"
        "Categories=Network;InstantMessaging;\n"
        f"StartupWMClass=nido-webapp-{wid}\n"
        "StartupNotify=true\n"
    )


def did_package_version_change(before_ver: str, after_ver: str) -> bool:
    """Return True when a package transitions cleanly from one non-empty version to another."""
    b = str(before_ver or "").strip()
    a = str(after_ver or "").strip()
    return bool(b and a and b != a)


DIRECT_DEB_ALLOWED_HOSTS = frozenset({"download.runkiri.com"})
DIRECT_DEB_MAX_BYTES = 512 * 1024 * 1024
DIRECT_DEB_PREFIX_RE = re.compile(r"^[a-z0-9][a-z0-9+-]*$")


def validate_direct_deb_url(url: str, *, require_path: bool = True) -> str:
    clean = str(url or "").strip()
    if not clean or any(c.isspace() or ord(c) < 32 for c in clean):
        raise ValueError(tx("Địa chỉ tải ứng dụng không hợp lệ.", "Invalid download URL."))
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme != "https" or parsed.username or parsed.password or not parsed.hostname:
        raise ValueError(tx("Chỉ hỗ trợ địa chỉ HTTPS chính thức.", "Only official HTTPS URLs are permitted."))
    host = parsed.hostname.lower()
    if host not in DIRECT_DEB_ALLOWED_HOSTS:
        raise ValueError(tx(f"Nguồn tải chưa được kiểm duyệt: {host}", f"Untrusted download host: {host}"))
    if ".." in parsed.path.split("/"):
        raise ValueError(tx("Đường dẫn tệp tải về không hợp lệ.", "Invalid download file path."))
    if require_path and (not parsed.path or not parsed.path.startswith("/") or len(parsed.path) <= 1):
        raise ValueError(tx("Đường dẫn tệp tải về không hợp lệ.", "Invalid download file path."))
    return clean


def parse_direct_deb_checksums(
    checksums_text: str, deb_prefix: str, arch: str
) -> tuple[str, str, str] | None:
    prefix = str(deb_prefix or "").strip()
    if not DIRECT_DEB_PREFIX_RE.match(prefix):
        return None
    norm_arch = normalize_arch_name(arch)
    if norm_arch not in ("amd64", "arm64", "all"):
        return None
    line_re = re.compile(
        rf"^([0-9a-fA-F]{{64}})\s+\*?({re.escape(prefix)}_([0-9][0-9A-Za-z.+~-]*)_{re.escape(norm_arch)}\.deb)$"
    )
    best: tuple[str, str, str] | None = None
    for raw in str(checksums_text or "").splitlines():
        m = line_re.match(raw.strip())
        if not m:
            continue
        sha_hex = m.group(1).lower()
        filename = m.group(2)
        ver = m.group(3)
        if best is None or is_version_newer(ver, best[0]):
            best = (ver, filename, sha_hex)
    return best


def normalize_arch_name(arch: str) -> str:
    val = str(arch or "").strip().lower()
    mapping = {
        "x86_64": "amd64",
        "amd64": "amd64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "arm": "armhf",
        "armhf": "armhf",
        "i386": "i386",
        "i686": "i386",
        "all": "all",
        "any": "all",
        "noarch": "all",
    }
    return mapping.get(val, val)


def is_declared_arch_supported(declared_arches: Any, host_arch: str) -> bool | None:
    """Evaluate a declared architecture list (Debian or Flatpak names) against ``host_arch``."""
    if not isinstance(declared_arches, (list, tuple, set)) or not declared_arches:
        return None
    norm_host = normalize_arch_name(host_arch)
    norm_set = {normalize_arch_name(str(a)) for a in declared_arches if str(a).strip()}
    if not norm_set:
        return None
    return "all" in norm_set or norm_host in norm_set


def detect_host_arch() -> str:
    env_arch = os.environ.get("NIDO_HOST_ARCH", "").strip()
    if env_arch:
        return env_arch
    dpkg = shutil.which("dpkg")
    if dpkg:
        res = subprocess.run([dpkg, "--print-architecture"], capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    machine = os.uname().machine.lower()
    if machine in ("x86_64", "amd64"):
        return "amd64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    return machine


def debian_arch_to_flatpak(deb_arch: str) -> str:
    mapping = {
        "amd64": "x86_64",
        "arm64": "aarch64",
        "armhf": "arm",
        "i386": "i386",
    }
    return mapping.get(deb_arch, deb_arch)


def detect_ubuntu_codename() -> str:
    env_code = os.environ.get("NIDO_UBUNTU_CODENAME", "").strip()
    if env_code:
        return env_code
    for path in (Path("/etc/os-release"), Path("/usr/lib/os-release")):
        if path.is_file():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("UBUNTU_CODENAME=") or line.startswith("VERSION_CODENAME="):
                    val = line.split("=", 1)[1].strip().strip("\"'")
                    if val:
                        return val
    return "resolute"


def parse_release_architectures(release_text: str) -> set[str]:
    for line in release_text.splitlines():
        if line.startswith("Architectures:"):
            return {tok.strip() for tok in line.split(":", 1)[1].split() if tok.strip()}
    return set()


@dataclass
class OperationHandle:
    """Tracks a running install/remove/update/agent subprocess for safe cancellation."""

    label: str
    _lock: threading.Lock = None  # type: ignore[assignment]
    _proc: subprocess.Popen[str] | None = None
    _safe_to_cancel: bool = True
    _cancelled: bool = False
    _use_pgid: bool = False

    def __post_init__(self) -> None:
        self._lock = threading.Lock()

    def attach(self, proc: subprocess.Popen[str], use_pgid: bool = False) -> None:
        with self._lock:
            self._proc = proc
            self._use_pgid = bool(use_pgid)

    def set_safe_to_cancel(self, safe: bool) -> None:
        with self._lock:
            self._safe_to_cancel = safe

    @property
    def safe_to_cancel(self) -> bool:
        with self._lock:
            return self._safe_to_cancel

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def cancel(self) -> tuple[bool, str]:
        with self._lock:
            if not self._safe_to_cancel:
                return (
                    False,
                    tx(
                        "NidoOS đang hoàn tất cài đặt — không thể hủy giữa chừng để bảo toàn hệ thống.",
                        "NidoOS is finishing installation — cancellation is disabled to protect your system.",
                    ),
                )
            self._cancelled = True
            proc = self._proc
            use_pgid = self._use_pgid
        if proc is not None and proc.poll() is None:
            if use_pgid:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        proc.terminate()
                    except OSError:
                        pass

                def _escalate_kill() -> None:
                    if proc.poll() is None:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError, OSError):
                            try:
                                proc.kill()
                            except OSError:
                                pass

                timer = threading.Timer(3.0, _escalate_kill)
                timer.daemon = True
                timer.start()
            else:
                try:
                    proc.terminate()
                except OSError:
                    pass
        return True, tx("Đã gửi tín hiệu hủy thao tác an toàn.", "Sent safe cancellation request.")


class NidoAppStore:
    """Native-First package catalog, dynamic arch checker, and scoped executor."""

    def __init__(
        self,
        catalog_path: Path,
        vendors_path: Path | None = None,
        pkg_helper_path: Path | None = None,
        host_arch: str | None = None,
        url_fetcher: UrlFetcher | None = None,
        json_poster: JsonPoster | None = None,
        apt_candidate_prober: AptCandidateProber | None = None,
        apt_lists_dir: Path | None = None,
        home_dir: Path | None = None,
    ) -> None:
        self.catalog_path = catalog_path
        self.vendors_path = vendors_path or Path(
            os.environ.get("NIDOHUB_VENDORS", str(VENDORS_DEFAULT))
        )
        self.pkg_helper_path = pkg_helper_path or Path(
            os.environ.get("NIDOHUB_PKG_HELPER", str(PKG_HELPER_DEFAULT))
        )
        self.host_arch = normalize_arch_name(host_arch or detect_host_arch())
        self.flatpak_arch = debian_arch_to_flatpak(self.host_arch)
        self.codename = detect_ubuntu_codename()
        self.url_fetcher = url_fetcher or default_url_fetcher
        self.json_poster = json_poster or default_json_poster
        self.apt_candidate_prober = apt_candidate_prober
        self.apt_lists_dir = apt_lists_dir or Path("/var/lib/apt/lists")
        self.home_dir = home_dir or Path.home()
        self._arch_cache: dict[str, tuple[float, bool | None, str]] = {}
        self._flatpak_updates_cache: tuple[float, set[str]] | None = None
        self._direct_deb_cache: dict[str, tuple[float, tuple[str, str, str] | None]] = {}
        self._cache_ttl_sec = 300.0

    def load_vendors(self) -> dict[str, dict[str, Any]]:
        if not self.vendors_path.is_file():
            return {}
        try:
            raw = json.loads(self.vendors_path.read_text(encoding="utf-8"))
            vendors = raw.get("vendors", {})
            return vendors if isinstance(vendors, dict) else {}
        except Exception:
            return {}

    def is_deb_installed(self, pkg_name: str) -> bool:
        dpkg_query = shutil.which("dpkg-query")
        if not dpkg_query:
            return False
        res = subprocess.run(
            [dpkg_query, "-W", "-f=${Status}", pkg_name],
            check=False,
            capture_output=True,
            text=True,
            env=_c_locale_env(),
        )
        return res.returncode == 0 and "install ok installed" in res.stdout

    def get_installed_deb_version(self, pkg_name: str) -> str:
        """Return installed Debian package version or empty string when not installed."""
        dpkg_query = shutil.which("dpkg-query")
        if not dpkg_query:
            return ""
        res = subprocess.run(
            [dpkg_query, "-W", "-f=${Status}\t${Version}", pkg_name],
            check=False,
            capture_output=True,
            text=True,
            env=_c_locale_env(),
        )
        if res.returncode != 0 or "\t" not in res.stdout:
            return ""
        status, ver = res.stdout.split("\t", 1)
        return ver.strip() if "ok installed" in status else ""

    def is_flatpak_installed(self, app_id: str) -> bool:
        fp = shutil.which("flatpak")
        if not fp:
            return False
        res = subprocess.run(
            [fp, "info", app_id],
            check=False,
            capture_output=True,
            text=True,
            env=_c_locale_env(),
        )
        return res.returncode == 0

    def is_webapp_installed(self, webapp_id: str) -> bool:
        wid = str(webapp_id or "").strip().lower()
        if not WEBAPP_ID_RE.match(wid):
            return False
        return (
            self.home_dir / ".local/share/applications" / f"nido-webapp-{wid}.desktop"
        ).is_file()

    def probe_apt_package_policy(
        self, pkg_name: str, source: str = "ubuntu-apt"
    ) -> dict[str, Any]:
        """Inspect Installed & Candidate versions via locale-safe ``apt-cache policy``."""
        if self.apt_candidate_prober is not None:
            avail_override = self.apt_candidate_prober(pkg_name, source)
            return {
                "available": avail_override,
                "installedVersion": "",
                "candidateVersion": "",
                "updateAvailable": False,
            }
        apt_cache = shutil.which("apt-cache")
        if not apt_cache:
            return {
                "available": None,
                "installedVersion": "",
                "candidateVersion": "",
                "updateAvailable": False,
            }
        res = subprocess.run(
            [apt_cache, "policy", pkg_name],
            check=False,
            capture_output=True,
            text=True,
            env=_c_locale_env(),
        )
        installed_ver = ""
        candidate_ver = ""
        if res.returncode == 0:
            installed_ver, candidate_ver = parse_apt_policy_output(res.stdout)
        if candidate_ver:
            avail: bool | None = True
        elif not has_populated_apt_lists(source, self.apt_lists_dir):
            avail = None
        else:
            avail = False
        return {
            "available": avail,
            "installedVersion": installed_ver,
            "candidateVersion": candidate_ver,
            "updateAvailable": bool(
                installed_ver and candidate_ver and is_version_newer(candidate_ver, installed_ver)
            ),
        }

    def probe_apt_candidate_available(
        self, pkg_name: str, source: str = "ubuntu-apt"
    ) -> bool | None:
        return self.probe_apt_package_policy(pkg_name, source=source)["available"]

    def probe_flatpak_updates(self) -> set[str]:
        now = time.monotonic()
        if self._flatpak_updates_cache is not None:
            ts, cached_ids = self._flatpak_updates_cache
            if now - ts < self._cache_ttl_sec:
                return set(cached_ids)
        fp = shutil.which("flatpak")
        updates: set[str] = set()
        if fp:
            try:
                res = subprocess.run(
                    [fp, "remote-ls", "--user", "--updates", "--columns=application"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=6,
                    env=_c_locale_env(),
                )
                if res.returncode == 0:
                    for ln in res.stdout.splitlines():
                        app_id = ln.strip()
                        if app_id:
                            updates.add(app_id)
            except Exception:
                pass
        self._flatpak_updates_cache = (now, set(updates))
        return updates

    def probe_item_update_status(
        self, item: dict[str, Any], installed: bool
    ) -> dict[str, Any]:
        """Check whether an installed item actually has a newer version available."""
        if not installed:
            return {
                "updateAvailable": False,
                "updateChecked": True,
                "installedVersion": "",
                "candidateVersion": "",
            }
        source = str(item.get("source", "nido-apt"))
        if source == "webapp":
            return {
                "updateAvailable": False,
                "updateChecked": True,
                "installedVersion": "",
                "candidateVersion": "",
            }
        if source == "flatpak":
            app_id = str(item.get("flatpakId", "")).strip()
            has_upd = bool(app_id and app_id in self.probe_flatpak_updates())
            return {
                "updateAvailable": has_upd,
                "updateChecked": True,
                "installedVersion": "",
                "candidateVersion": "",
            }
        if source == "direct-deb":
            pkgs = [str(p) for p in item.get("packages", []) if p]
            inst_ver = self.get_installed_deb_version(pkgs[0]) if pkgs else ""
            try:
                latest = self.probe_direct_deb_latest(item)
            except Exception:
                return {
                    "updateAvailable": False,
                    "updateChecked": False,
                    "installedVersion": inst_ver,
                    "candidateVersion": "",
                }
            if latest is None:
                return {
                    "updateAvailable": False,
                    "updateChecked": False,
                    "installedVersion": inst_ver,
                    "candidateVersion": "",
                }
            cand_ver = latest[0]
            return {
                "updateAvailable": bool(inst_ver and cand_ver and is_version_newer(cand_ver, inst_ver)),
                "updateChecked": True,
                "installedVersion": inst_ver,
                "candidateVersion": cand_ver,
            }
        pkgs = [str(p) for p in item.get("packages", []) if p]
        first_inst = ""
        first_cand = ""
        for pkg in pkgs:
            pol = self.probe_apt_package_policy(pkg, source=source)
            if not first_inst and pol["installedVersion"]:
                first_inst = str(pol["installedVersion"])
            if not first_cand and pol["candidateVersion"]:
                first_cand = str(pol["candidateVersion"])
            if pol["updateAvailable"]:
                return {
                    "updateAvailable": True,
                    "updateChecked": True,
                    "installedVersion": str(pol["installedVersion"]),
                    "candidateVersion": str(pol["candidateVersion"]),
                }
        return {
            "updateAvailable": False,
            "updateChecked": True,
            "installedVersion": first_inst,
            "candidateVersion": first_cand,
        }

    def probe_vendor_arch_support(self, vendor_id: str) -> tuple[bool | None, str]:
        """Dynamically check host architecture support from the vendor's live Release index."""
        cache_key = f"vendor:{vendor_id}:{self.host_arch}"
        now = time.monotonic()
        if cache_key in self._arch_cache:
            ts, ok_cached, note = self._arch_cache[cache_key]
            if now - ts < self._cache_ttl_sec:
                return ok_cached, note

        vendors = self.load_vendors()
        vendor = vendors.get(vendor_id)
        if not vendor:
            return False, tx(f"Không tìm thấy nguồn chính hãng cho '{vendor_id}'", f"Official source not found for '{vendor_id}'")

        declared_vendor_arches = vendor.get("supportedArches")
        if is_declared_arch_supported(declared_vendor_arches, self.host_arch) is False:
            res: tuple[bool | None, str] = (
                False,
                tx(
                    f"{vendor['name']} chưa có phiên bản cho dòng máy này",
                    f"{vendor['name']} is not yet available for this device type",
                ),
            )
            self._arch_cache[cache_key] = (now, res[0], res[1])
            return res

        uri = str(vendor["uri"]).rstrip("/")
        suites = [str(s).replace("{codename}", self.codename) for s in vendor.get("suites", [])]
        suite = suites[0] if suites else "stable"
        release_url = f"{uri}/dists/{suite}/Release"
        try:
            raw = self.url_fetcher(release_url, 6.0).decode("utf-8", errors="replace")
            arches = parse_release_architectures(raw)
            if not arches:
                res = (None, tx("Chưa rõ thông tin tương thích từ nhà phát hành", "Could not verify device compatibility yet"))
            elif self.host_arch in arches or "all" in arches:
                res = (True, tx("Tương thích sẵn với máy NidoOS của bạn", "Compatible with your NidoOS device"))
            else:
                res = (
                    False,
                    tx(
                        f"{vendor['name']} chưa có phiên bản cho dòng máy này",
                        f"{vendor['name']} is not yet available for this device type",
                    ),
                )
        except Exception:
            # Offline or unreachable: never falsely block an architecture
            res = (None, tx("Chưa kiểm tra trực tuyến (sẽ kiểm tra lại khi cài)", "Not checked online yet (will verify on install)"))

        self._arch_cache[cache_key] = (now, res[0], res[1])
        return res

    def probe_flathub_arch_support(self, app_id: str) -> tuple[bool | None, str]:
        """Dynamically check Flathub API v2 summary arches for host Flatpak arch."""
        cache_key = f"flatpak:{app_id}:{self.flatpak_arch}"
        now = time.monotonic()
        if cache_key in self._arch_cache:
            ts, ok_cached, note = self._arch_cache[cache_key]
            if now - ts < self._cache_ttl_sec:
                return ok_cached, note

        url = f"{FLATHUB_API_BASE}/summary/{urllib.parse.quote(app_id, safe='')}"
        try:
            raw = self.url_fetcher(url, 6.0).decode("utf-8", errors="replace")
            data = json.loads(raw)
            arches = data.get("arches")
            if isinstance(arches, list) and arches:
                if self.flatpak_arch in arches:
                    dl_mb = round(int(data.get("download_size", 0)) / (1024 * 1024))
                    size_note = f" (~{dl_mb} MB)" if dl_mb > 0 else ""
                    res = (True, tx(f"Sẵn sàng trên Kho mở rộng NidoOS{size_note}", f"Available in NidoOS App Library{size_note}"))
                else:
                    res = (
                        False,
                        tx(
                            "Ứng dụng này chưa có phiên bản cho dòng máy của bạn",
                            "This app is not yet available for this device type",
                        ),
                    )
            else:
                res = (None, tx("Chưa rõ thông tin tương thích", "Compatibility details unavailable"))
        except Exception:
            res = (None, tx("Chưa kiểm tra trực tuyến Kho mở rộng", "Extended library check skipped"))

        self._arch_cache[cache_key] = (now, res[0], res[1])
        return res

    def _cached_arch_support(self, item: dict[str, Any]) -> tuple[bool | None, str] | None:
        now = time.monotonic()
        source = item.get("source", "nido-apt")
        cache_key = ""
        if source == "vendor-apt" and item.get("vendorId"):
            cache_key = f"vendor:{item['vendorId']}:{self.host_arch}"
        elif source == "flatpak" and item.get("flatpakId"):
            cache_key = f"flatpak:{item['flatpakId']}:{self.flatpak_arch}"
        if cache_key and cache_key in self._arch_cache:
            ts, ok_cached, note = self._arch_cache[cache_key]
            if now - ts < self._cache_ttl_sec and ok_cached is not None:
                return ok_cached, note
        return None

    def check_item_arch_support(self, item: dict[str, Any]) -> tuple[bool | None, str]:
        source = item.get("source", "nido-apt")
        live_ok: bool | None = None
        live_note = tx("Tương thích với máy NidoOS của bạn", "Compatible with your NidoOS device")
        if source == "vendor-apt" and item.get("vendorId"):
            live_ok, live_note = self.probe_vendor_arch_support(str(item["vendorId"]))
        elif source == "flatpak" and item.get("flatpakId"):
            live_ok, live_note = self.probe_flathub_arch_support(str(item["flatpakId"]))
        elif source == "webapp":
            return True, tx("Ứng dụng web dùng được trên mọi máy", "Web app works on any device")
        elif source == "direct-deb":
            declared_ok = is_declared_arch_supported(item.get("arches"), self.host_arch)
            if declared_ok is False:
                return False, tx("Chưa hỗ trợ dòng máy hiện tại", "Not supported on this device")
            return True, tx("Tương thích sẵn với máy NidoOS của bạn", "Compatible with your NidoOS device")
        elif source in ("ubuntu-apt", "nido-apt"):
            pkgs = item.get("packages", [])
            if pkgs:
                avail = self.probe_apt_candidate_available(str(pkgs[0]), source=source)
                if avail is True:
                    live_ok, live_note = True, tx("Tương thích sẵn với máy NidoOS của bạn", "Compatible with your NidoOS device")
                elif avail is False:
                    live_ok, live_note = False, tx("Chưa có phiên bản cho dòng máy này", "No version available for this device")
                else:
                    live_ok, live_note = None, tx("Đang chờ làm mới danh sách ứng dụng", "Waiting to refresh app list")

        if live_ok is not None:
            return live_ok, live_note

        declared_ok = is_declared_arch_supported(item.get("arches"), self.host_arch)
        if declared_ok is False:
            return False, tx("Chưa hỗ trợ dòng máy hiện tại", "Not supported on this device")
        return live_ok, live_note

    def load_catalog_entries(
        self,
        include_arch_probe: bool = False,
        hide_unsupported: bool = True,
    ) -> list[dict[str, Any]]:
        if not self.catalog_path.is_file():
            return []
        raw = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        combined_raw: list[dict[str, Any]] = []
        for ed in raw.get("editions", []):
            entry = dict(ed)
            entry.setdefault("source", "nido-apt")
            entry.setdefault("category", "nido")
            combined_raw.append(entry)
        for app in raw.get("apps", []):
            entry = dict(app)
            entry.setdefault("source", "ubuntu-apt")
            entry.setdefault("category", "system")
            combined_raw.append(entry)

        items: list[dict[str, Any]] = []
        for entry in combined_raw:
            source = str(entry.get("source", "nido-apt"))
            pkgs = [str(p) for p in entry.get("packages", []) if p]
            flatpak_id = str(entry.get("flatpakId", "")).strip()
            vendor_id = str(entry.get("vendorId", "")).strip()
            webapp_id = str(entry.get("webappId", "")).strip().lower()
            webapp_url = str(entry.get("webappUrl", "")).strip()
            webapp_color = str(entry.get("webappColor", "#0D9488")).strip()
            webapp_glyph = str(entry.get("webappGlyph", "")).strip()
            declared_arches = entry.get("arches") if isinstance(entry.get("arches"), list) else []

            if source == "flatpak" and flatpak_id:
                installed = self.is_flatpak_installed(flatpak_id)
            elif source == "webapp" and webapp_id:
                installed = self.is_webapp_installed(webapp_id)
            else:
                installed = bool(pkgs) and all(self.is_deb_installed(p) for p in pkgs)

            arch_supported: bool | None = None
            arch_note = ""
            update_available = False
            update_checked = False
            installed_ver = ""
            candidate_ver = ""
            if include_arch_probe:
                arch_supported, arch_note = self.check_item_arch_support(entry)
                upd = self.probe_item_update_status(entry, installed)
                update_available = bool(upd["updateAvailable"])
                update_checked = bool(upd["updateChecked"])
                installed_ver = str(upd["installedVersion"])
                candidate_ver = str(upd["candidateVersion"])
            else:
                cached = self._cached_arch_support(entry)
                if cached is not None:
                    arch_supported, arch_note = cached
                else:
                    declared_ok = is_declared_arch_supported(declared_arches, self.host_arch)
                    if declared_ok is False:
                        arch_supported = False
                        arch_note = tx(f"Không hỗ trợ kiến trúc {self.host_arch}", f"Does not support {self.host_arch}")

            if hide_unsupported and arch_supported is False and not installed:
                continue

            is_core_pkg = any(p in NIDO_CORE_PACKAGE_NAMES for p in pkgs)
            is_system_app = bool(entry.get("systemApp", source == "nido-apt")) or is_core_pkg
            is_protected = bool(entry.get("protected", False) or is_system_app or is_core_pkg)
            disp_name = str((entry.get("nameEn") if is_en() and entry.get("nameEn") else entry.get("name")) or "")
            disp_desc = str((entry.get("descriptionEn") if is_en() and entry.get("descriptionEn") else entry.get("description")) or "")

            items.append(
                {
                    "id": str(entry.get("id", "")),
                    "name": disp_name,
                    "description": disp_desc,
                    "category": str(entry.get("category", "system")),
                    "source": source,
                    "sourceLabel": get_source_label(source),
                    "vendorId": vendor_id,
                    "packages": pkgs,
                    "flatpakId": flatpak_id,
                    "webappId": webapp_id,
                    "webappUrl": webapp_url,
                    "webappColor": webapp_color,
                    "webappGlyph": webapp_glyph,
                    "checksumsUrl": str(entry.get("checksumsUrl", "")).strip(),
                    "downloadBaseUrl": str(entry.get("downloadBaseUrl", "")).strip(),
                    "debPrefix": str(entry.get("debPrefix", "")).strip(),
                    "homepageUrl": str(entry.get("homepageUrl", "")).strip(),
                    "arches": list(declared_arches),
                    "recommended": bool(entry.get("recommended", False)),
                    "systemApp": is_system_app,
                    "protected": is_protected,
                    "installed": installed,
                    "updateAvailable": update_available,
                    "updateChecked": update_checked,
                    "installedVersion": installed_ver,
                    "candidateVersion": candidate_ver,
                    "archSupported": arch_supported,
                    "archNote": arch_note,
                }
            )

        items.sort(
            key=lambda it: (
                0 if (not it.get("systemApp") and it.get("recommended")) else 1,
                SOURCE_PRIORITY.get(it["source"], 99),
                it["name"].lower(),
            )
        )
        return items

    def search_packages_native_first(
        self,
        query: str,
        include_flathub: bool = True,
        limit: int = 12,
        hide_unsupported: bool = True,
    ) -> list[dict[str, Any]]:
        """Search local catalog, Ubuntu APT (preferred native DEB), then optional Flathub API v2."""
        q = query.strip()
        if not q:
            return self.load_catalog_entries(
                include_arch_probe=False,
                hide_unsupported=hide_unsupported,
            )

        q_low = q.lower()
        results: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        curated_ids: set[str] = set()

        # 1. Matching curated entries first (preserving Native-First priority & arch filter)
        for item in self.load_catalog_entries(
            include_arch_probe=False,
            hide_unsupported=hide_unsupported,
        ):
            hay = f"{item['name']} {item['description']} {' '.join(item['packages'])} {item['flatpakId']}".lower()
            if q_low in hay:
                results.append(item)
                curated_ids.add(item["id"])
                for p in item["packages"]:
                    seen_keys.add(f"apt:{p}")
                if item["flatpakId"]:
                    seen_keys.add(f"flatpak:{item['flatpakId']}")

        # 2. Ubuntu APT native DEB search (filter internal libraries unless explicitly requested)
        allow_lib_search = q_low.startswith(("lib", "python", "node-", "php-", "ruby-", "golang-", "perl"))
        apt_cache = shutil.which("apt-cache")
        if apt_cache and re.match(r"^[a-zA-Z0-9.+_ -]{2,64}$", q):
            res = subprocess.run(
                [apt_cache, "search", "--names-only", q],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
                env=_c_locale_env(),
            )
            if res.returncode == 0:
                added_apt = 0
                for line in res.stdout.splitlines():
                    if " - " not in line:
                        continue
                    pkg_name, summary = line.split(" - ", 1)
                    pkg_name = pkg_name.strip()
                    if not pkg_name or f"apt:{pkg_name}" in seen_keys:
                        continue
                    if not allow_lib_search and (
                        pkg_name.startswith(
                            (
                                "lib",
                                "python3-",
                                "node-",
                                "php-",
                                "ruby-",
                                "golang-",
                                "gir1.2-",
                                "qml-",
                                "qml6-",
                                "gem-plugin-",
                            )
                        )
                        or pkg_name.endswith(
                            ("-dev", "-doc", "-dbg", "-dbgsym", "-common", "-perl", "-data", "-l10n")
                        )
                    ):
                        continue
                    seen_keys.add(f"apt:{pkg_name}")
                    is_inst = self.is_deb_installed(pkg_name)
                    upd_st = self.probe_apt_package_policy(pkg_name, source="ubuntu-apt") if is_inst else {
                        "updateAvailable": False,
                        "installedVersion": "",
                        "candidateVersion": "",
                    }
                    results.append(
                        {
                            "id": f"apt-{pkg_name}",
                            "name": pkg_name,
                            "description": summary.strip(),
                            "category": "system",
                            "source": "ubuntu-apt",
                            "sourceLabel": SOURCE_LABELS["ubuntu-apt"],
                            "vendorId": "",
                            "packages": [pkg_name],
                            "flatpakId": "",
                            "systemApp": False,
                            "protected": False,
                            "installed": is_inst,
                            "updateAvailable": bool(upd_st["updateAvailable"]),
                            "updateChecked": True,
                            "installedVersion": str(upd_st["installedVersion"]),
                            "candidateVersion": str(upd_st["candidateVersion"]),
                            "archSupported": True,
                            "archNote": "",
                        }
                    )
                    added_apt += 1
                    if added_apt >= limit:
                        break

        # 3. Optional Flathub API v2 live search (ranked strictly after native DEB)
        if include_flathub and len(q) >= 2:
            try:
                sdata = self.json_poster(
                    f"{FLATHUB_API_BASE}/search",
                    {"query": q, "hits_per_page": min(max(limit * 2, 12), 20)},
                    5.0,
                )
                added_flathub = 0
                flathub_cap = min(limit, 8)
                for hit in sdata.get("hits", []):
                    app_id = str(hit.get("app_id", "")).strip()
                    if not app_id or f"flatpak:{app_id}" in seen_keys:
                        continue
                    seen_keys.add(f"flatpak:{app_id}")
                    is_installed = self.is_flatpak_installed(app_id)
                    arches = hit.get("arches")
                    arch_ok: bool | None = None
                    arch_note = ""
                    if isinstance(arches, list) and arches:
                        arch_ok = is_declared_arch_supported(arches, self.host_arch)
                        if hide_unsupported and arch_ok is False and not is_installed:
                            continue
                        arch_note = (
                            tx(
                                "Sẵn sàng trên Kho mở rộng NidoOS",
                                "Available in NidoOS App Library",
                            )
                            if arch_ok
                            else tx(
                                "Ứng dụng này chưa hỗ trợ dòng máy hiện tại",
                                "This app is not supported on this device",
                            )
                        )
                    results.append(
                        {
                            "id": f"flatpak-{app_id}",
                            "name": str(hit.get("name") or app_id),
                            "description": str(hit.get("summary") or tx("Ứng dụng từ Kho mở rộng NidoOS", "Application from NidoOS App Library")),
                            "category": "social",
                            "source": "flatpak",
                            "sourceLabel": get_source_label("flatpak"),
                            "vendorId": "",
                            "packages": [],
                            "flatpakId": app_id,
                            "arches": list(arches) if isinstance(arches, list) else [],
                            "systemApp": False,
                            "protected": False,
                            "installed": is_installed,
                            "updateAvailable": bool(is_installed and app_id in self.probe_flatpak_updates()),
                            "updateChecked": True,
                            "installedVersion": "",
                            "candidateVersion": "",
                            "archSupported": arch_ok,
                            "archNote": arch_note,
                        }
                    )
                    added_flathub += 1
                    if added_flathub >= flathub_cap:
                        break
            except Exception:
                pass

        def _rank(it: dict[str, Any]) -> tuple[int, int, int, str]:
            is_curated = it["id"] in curated_ids
            is_native = it["source"] != "flatpak"
            name_low = it["name"].lower()
            exact_hit = 0 if (name_low == q_low or q_low in it["packages"] or name_low.startswith(q_low)) else 1
            if is_curated and is_native:
                tier = 0
            elif is_native and exact_hit == 0:
                tier = 1
            elif is_curated:
                tier = 2
            elif is_native:
                tier = 3
            else:
                tier = 4
            return (tier, SOURCE_PRIORITY.get(it["source"], 99), exact_hit, name_low)

        results.sort(key=_rank)
        return results

    def build_privileged_command(self, helper_args: list[str]) -> list[str]:
        helper = str(self.pkg_helper_path)
        full_args = ["--lang", get_lang(), *helper_args]
        if os.geteuid() == 0:
            return [helper, *full_args]
        pkexec = shutil.which("pkexec")
        if not pkexec:
            raise RuntimeError(tx("Cần xác nhận mật khẩu quản trị để cài đặt ứng dụng.", "Administrator authentication is required to install apps."))
        return [pkexec, helper, *full_args]

    def _run_streaming_helper(
        self,
        helper_args: list[str],
        handle: OperationHandle,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        """Run nido-pkg-helper with structured progress. Returns (ok, message, needs_apt_repair)."""
        try:
            cmd = self.build_privileged_command(helper_args)
        except Exception as exc:
            return False, str(exc), False

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        handle.attach(proc)
        assert proc.stdout is not None
        last_msg = ""
        error_lines: deque[str] = deque(maxlen=50)

        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            m = PROGRESS_LINE_RE.match(line)
            if m:
                pct = int(m.group(2))
                safe = m.group(3) == "1"
                msg = m.group(4).strip()
                last_msg = msg
                handle.set_safe_to_cancel(safe)
                if on_progress:
                    on_progress(pct, msg, safe)
            else:
                error_lines.append(line)
                if on_progress:
                    on_progress(50, line[:140], handle.safe_to_cancel)

        rc = proc.wait()
        if handle.cancelled:
            return False, tx("Đã hủy thao tác cài đặt/cập nhật.", "Install or update canceled."), False
        if rc == 0:
            return True, last_msg or tx("Hoàn tất thành công.", "Completed successfully."), False

        joined_err = " | ".join(list(error_lines)[-3:]) if error_lines else last_msg
        low = joined_err.lower()
        needs_repair = any(
            k in low for k in ("dpkg was interrupted", "unmet dependencies", "dpkg --configure", "broken packages")
        )
        if rc in (126, 127) and "dismissed" in low:
            return False, tx("Đã hủy xác nhận mật khẩu quản trị.", "Administrator authentication canceled."), False
        if "textual authentication agent" in low or "no polkit authentication agent" in low:
            return (
                False,
                tx(
                    "Không mở được hộp thoại nhập mật khẩu (hãy mở NidoHub từ biểu tượng trên màn hình hoặc thanh Dock).",
                    "Authentication prompt unavailable in this session (launch NidoHub from the Dock or App Grid).",
                ),
                False,
            )
        return False, joined_err or tx(f"Cài đặt không thành công (mã lỗi {rc}).", f"Installation failed (exit code {rc})."), needs_repair

    def invalidate_caches(self) -> None:
        self._flatpak_updates_cache = None
        self._direct_deb_cache.clear()

    def probe_direct_deb_latest(self, item: dict[str, Any]) -> tuple[str, str, str] | None:
        """Resolve (version, filename, sha256) from an allowlisted HTTPS SHA256SUMS manifest."""
        checksums_url = validate_direct_deb_url(str(item.get("checksumsUrl", "")))
        prefix = str(item.get("debPrefix") or (item.get("packages") or [""])[0]).strip()
        cache_key = f"{checksums_url}:{prefix}:{self.host_arch}"
        now = time.monotonic()
        if cache_key in self._direct_deb_cache:
            ts, cached = self._direct_deb_cache[cache_key]
            if now - ts < self._cache_ttl_sec and cached is not None:
                return cached
        raw_sums = self.url_fetcher(checksums_url, 12.0).decode("utf-8", errors="replace")
        parsed = parse_direct_deb_checksums(raw_sums, prefix, self.host_arch)
        if parsed is not None:
            self._direct_deb_cache[cache_key] = (now, parsed)
        return parsed

    def _download_url_to_file(
        self,
        url: str,
        dest_path: Path,
        op: OperationHandle,
        on_progress: ProgressCallback | None = None,
        start_pct: int = 25,
        end_pct: int = 62,
    ) -> str:
        clean_url = validate_direct_deb_url(url)
        req = urllib.request.Request(clean_url, headers={"User-Agent": "NidoHub/0.3"})
        hasher = hashlib.sha256()
        total_written = 0
        with urllib.request.urlopen(req, timeout=60) as resp:
            final_url = str(resp.geturl() or clean_url)
            if not final_url.startswith("https://"):
                raise ValueError(tx("Chuyển hướng tải về không dùng HTTPS.", "Download redirected away from HTTPS."))
            try:
                content_len = int(resp.headers.get("Content-Length") or "0")
            except ValueError:
                content_len = 0
            if content_len > DIRECT_DEB_MAX_BYTES:
                raise ValueError(tx("Tệp cài đặt vượt quá dung lượng cho phép.", "Installer exceeds allowed size limit."))
            with dest_path.open("wb") as out_f:
                last_pct = start_pct
                while True:
                    if op.cancelled:
                        raise InterruptedError("cancelled")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > DIRECT_DEB_MAX_BYTES:
                        raise ValueError(tx("Tệp cài đặt vượt quá dung lượng cho phép.", "Installer exceeds allowed size limit."))
                    hasher.update(chunk)
                    out_f.write(chunk)
                    if on_progress and content_len > 0:
                        pct = start_pct + int(((total_written / content_len) * (end_pct - start_pct)))
                        pct = min(end_pct, max(start_pct, pct))
                        if pct > last_pct:
                            last_pct = pct
                            mb_done = total_written / (1024 * 1024)
                            mb_all = content_len / (1024 * 1024)
                            on_progress(
                                pct,
                                tx(
                                    f"Đang tải {dest_path.name} ({mb_done:.1f}/{mb_all:.1f} MB)...",
                                    f"Downloading {dest_path.name} ({mb_done:.1f}/{mb_all:.1f} MB)...",
                                ),
                                True,
                            )
        return hasher.hexdigest().lower()

    def _run_mutating_helper(
        self,
        helper_args: list[str],
        handle: OperationHandle,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        ok, msg, needs_rep = self._run_streaming_helper(helper_args, handle, on_progress=on_progress)
        if ok:
            self.invalidate_caches()
        return ok, msg, needs_rep

    def install_item(
        self,
        item: dict[str, Any],
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        op = handle or OperationHandle(label=tx(f"Cài đặt {item.get('name', '')}", f"Install {item.get('name', '')}"))
        source = item.get("source", "nido-apt")

        if source == "vendor-apt":
            vendor_id = str(item.get("vendorId", "")).strip()
            pkgs = [str(p) for p in item.get("packages", []) if p]
            if not vendor_id or not pkgs:
                return False, tx("Thiếu thông tin ứng dụng để cài đặt.", "Missing app installation details."), False
            ok_arch, arch_note = self.probe_vendor_arch_support(vendor_id)
            if ok_arch is False:
                return False, arch_note, False
            return self._run_mutating_helper(
                ["install-vendor", vendor_id, *pkgs], op, on_progress=on_progress
            )

        if source in ("nido-apt", "ubuntu-apt"):
            pkgs = [str(p) for p in item.get("packages", []) if p]
            if not pkgs:
                return False, tx("Không có thành phần ứng dụng nào để cài đặt.", "No app components to install."), False
            return self._run_mutating_helper(
                ["install-apt", *pkgs], op, on_progress=on_progress
            )

        if source == "direct-deb":
            app_name = str(item.get("name") or item.get("id") or "App")
            prefix = str(item.get("debPrefix") or (item.get("packages") or [""])[0]).strip()
            if not DIRECT_DEB_PREFIX_RE.match(prefix):
                return False, tx("Thiếu cấu hình gói cài đặt.", "Missing installer package prefix."), False
            try:
                checksums_url = validate_direct_deb_url(str(item.get("checksumsUrl", "")))
                base_url = validate_direct_deb_url(str(item.get("downloadBaseUrl", "")), require_path=False)
            except ValueError as exc:
                return False, str(exc), False

            op.set_safe_to_cancel(True)
            if on_progress:
                on_progress(10, tx(f"Đang kiểm tra bản mới nhất của {app_name}...", f"Checking latest {app_name} release..."), True)
            try:
                raw_sums = self.url_fetcher(checksums_url, 15.0).decode("utf-8", errors="replace")
            except Exception as exc:
                return False, tx(f"Không thể kết nối máy chủ {app_name}: {exc}", f"Could not reach {app_name} server: {exc}"), False
            if op.cancelled:
                return False, tx("Đã hủy cài đặt.", "Installation canceled."), False

            parsed = parse_direct_deb_checksums(raw_sums, prefix, self.host_arch)
            if parsed is None:
                return False, tx(f"{app_name} chưa có gói .deb cho kiến trúc {self.host_arch}.", f"{app_name} has no .deb package for {self.host_arch}."), False
            _ver, filename, expected_sha = parsed
            try:
                deb_url = validate_direct_deb_url(f"{base_url.rstrip('/')}/{filename}")
            except ValueError as exc:
                return False, str(exc), False

            tmp_dir = Path(tempfile.mkdtemp(prefix="nido-direct-deb-"))
            os.chmod(tmp_dir, 0o755)
            tmp_deb = tmp_dir / filename
            try:
                if on_progress:
                    on_progress(25, tx(f"Đang tải {filename}...", f"Downloading {filename}..."), True)
                actual_sha = self._download_url_to_file(deb_url, tmp_deb, op, on_progress=on_progress)
                if op.cancelled:
                    return False, tx("Đã hủy cài đặt.", "Installation canceled."), False
                if not hmac.compare_digest(actual_sha, expected_sha):
                    return (
                        False,
                        tx(
                            "Tệp tải về không khớp mã kiểm tra SHA-256 — đã hủy cài đặt để đảm bảo an toàn.",
                            "Downloaded file failed SHA-256 verification — installation aborted.",
                        ),
                        False,
                    )
                os.chmod(tmp_deb, 0o644)
                if on_progress:
                    on_progress(65, tx(f"Đã kiểm tra chữ ký SHA-256 — đang cài đặt {filename}...", f"SHA-256 verified — installing {filename}..."), True)
                return self.install_local_deb(tmp_deb, handle=op, on_progress=on_progress)
            except InterruptedError:
                return False, tx("Đã hủy tải ứng dụng.", "App download canceled."), False
            except Exception as exc:
                return False, tx(f"Không thể tải hoặc cài đặt {app_name}: {exc}", f"Failed to download or install {app_name}: {exc}"), False
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)

        if source == "flatpak":
            app_id = str(item.get("flatpakId", "")).strip()
            if not app_id or not re.match(r"^[A-Za-z0-9_.-]+$", app_id):
                return False, tx(f"Mã ứng dụng không hợp lệ: {app_id!r}", f"Invalid app ID: {app_id!r}"), False
            ok_arch, arch_note = self.probe_flathub_arch_support(app_id)
            if ok_arch is False:
                return False, arch_note, False
            ok_fp, msg_fp, rep_fp = self._install_flatpak_user(app_id, op, on_progress=on_progress)
            if ok_fp:
                self.invalidate_caches()
            return ok_fp, msg_fp, rep_fp

        if source == "webapp":
            try:
                wid, clean_url = validate_webapp_spec(
                    str(item.get("webappId", "")), str(item.get("webappUrl", ""))
                )
            except ValueError as exc:
                return False, str(exc), False
            name = str(item.get("name") or wid)
            desc = str(item.get("description") or name)
            color = str(item.get("webappColor") or "#0D9488")
            glyph = str(item.get("webappGlyph") or name[:1] or "W")
            if on_progress:
                on_progress(35, tx(f"Đang tạo lối tắt ứng dụng web {name}...", f"Creating web app shortcut for {name}..."), False)
            icon_dir = self.home_dir / ".local/share/icons/hicolor/scalable/apps"
            bin_dir = self.home_dir / ".local/bin"
            apps_dir = self.home_dir / ".local/share/applications"
            icon_dir.mkdir(parents=True, exist_ok=True)
            bin_dir.mkdir(parents=True, exist_ok=True)
            apps_dir.mkdir(parents=True, exist_ok=True)

            icon_path = icon_dir / f"nido-webapp-{wid}.svg"
            bin_path = bin_dir / f"nido-webapp-{wid}"
            desktop_path = apps_dir / f"nido-webapp-{wid}.desktop"

            icon_path.write_text(render_webapp_svg(glyph, color), encoding="utf-8")
            bin_path.write_text(render_webapp_launcher(wid, clean_url), encoding="utf-8")
            os.chmod(bin_path, 0o755)
            desktop_path.write_text(
                render_webapp_desktop_entry(wid, name, desc, str(bin_path)),
                encoding="utf-8",
            )
            os.chmod(desktop_path, 0o644)
            upd_db = shutil.which("update-desktop-database")
            if upd_db:
                subprocess.run([upd_db, str(apps_dir)], capture_output=True, check=False)
            self.invalidate_caches()
            if on_progress:
                on_progress(100, tx(f"Đã cài đặt ứng dụng web {name}.", f"Installed web app {name}."), False)
            return True, tx(f"Đã cài đặt ứng dụng web {name}.", f"Installed web app {name}."), False

        return False, tx(f"Nguồn cài đặt không hỗ trợ: {source}", f"Unsupported install source: {source}"), False

    def remove_item(
        self,
        item: dict[str, Any],
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        op = handle or OperationHandle(label=tx(f"Gỡ {item.get('name', '')}", f"Remove {item.get('name', '')}"))
        pkgs_rem = [str(p) for p in item.get("packages", []) if p]
        is_core_pkg = any(p in NIDO_CORE_PACKAGE_NAMES for p in pkgs_rem)
        explicit_optional = (
            item.get("systemApp") is False
            and item.get("protected") is False
            and not is_core_pkg
        )
        if not explicit_optional and (
            item.get("protected")
            or item.get("systemApp")
            or item.get("source") == "nido-apt"
            or is_core_pkg
        ):
            return False, tx("Ứng dụng này đi kèm NidoOS nên không hỗ trợ gỡ bỏ.", "This app is included with NidoOS and cannot be removed."), False

        source = item.get("source", "nido-apt")
        if source == "webapp":
            wid = str(item.get("webappId", "")).strip().lower()
            if not WEBAPP_ID_RE.match(wid):
                return False, tx(f"Mã ứng dụng web không hợp lệ: {item.get('webappId')!r}", f"Invalid web app ID: {item.get('webappId')!r}"), False
            apps_dir = self.home_dir / ".local/share/applications"
            targets = (
                apps_dir / f"nido-webapp-{wid}.desktop",
                self.home_dir / ".local/bin" / f"nido-webapp-{wid}",
                self.home_dir / ".local/share/icons/hicolor/scalable/apps" / f"nido-webapp-{wid}.svg",
            )
            for p in targets:
                if p.exists() or p.is_symlink():
                    p.unlink()
            upd_db = shutil.which("update-desktop-database")
            if upd_db and apps_dir.is_dir():
                subprocess.run([upd_db, str(apps_dir)], capture_output=True, check=False)
            self.invalidate_caches()
            name = str(item.get("name") or wid)
            if on_progress:
                on_progress(100, tx(f"Đã gỡ {name}.", f"Removed {name}."), False)
            return True, tx(f"Đã gỡ {name}.", f"Removed {name}."), False
        if source == "flatpak":
            app_id = str(item.get("flatpakId", "")).strip()
            app_name = str(item.get("name") or app_id)
            fp = shutil.which("flatpak")
            if not fp:
                return False, tx("Kho ứng dụng mở rộng chưa được bật trên máy này.", "Extended app library is not enabled yet."), False
            op.set_safe_to_cancel(False)
            if on_progress:
                on_progress(35, tx(f"Đang gỡ {app_name}...", f"Removing {app_name}..."), False)
            res = subprocess.run(
                [fp, "uninstall", "--user", "-y", "--noninteractive", app_id],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                self.invalidate_caches()
                if on_progress:
                    on_progress(100, tx(f"Đã gỡ {app_name}.", f"Removed {app_name}."), False)
                return True, tx(f"Đã gỡ thành công {app_name}.", f"Removed {app_name}."), False
            return False, (res.stderr or res.stdout or tx("Không thể gỡ ứng dụng", "Could not remove app")).strip(), False

        pkgs = [str(p) for p in item.get("packages", []) if p]
        return self._run_mutating_helper(["remove-apt", *pkgs], op, on_progress=on_progress)

    def _install_flatpak_user(
        self,
        app_id: str,
        op: OperationHandle,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        fp = shutil.which("flatpak")
        if not fp:
            if on_progress:
                on_progress(
                    5,
                    tx(
                        "Đang chuẩn bị Kho ứng dụng mở rộng NidoOS lần đầu (~2 MB)...",
                        "Preparing NidoOS App Library for first use (~2 MB)...",
                    ),
                    True,
                )
            ok_fp, msg_fp, needs_rep = self._run_streaming_helper(
                ["ensure-flathub"], op, on_progress=on_progress
            )
            if not ok_fp:
                return False, msg_fp, needs_rep
            fp = shutil.which("flatpak")
            if not fp:
                return False, tx("Không thể khởi tạo Kho ứng dụng mở rộng sau khi cài đặt.", "Could not initialize App Library after setup."), False

        # Register user-scoped Flathub remote without needing root
        subprocess.run(
            [fp, "remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPO_URL],
            capture_output=True,
            text=True,
            check=False,
        )

        if on_progress:
            on_progress(15, tx(f"Đang tải và cài đặt {app_id}...", f"Downloading and installing {app_id}..."), True)
        proc = subprocess.Popen(
            [fp, "install", "--user", "-y", "--noninteractive", "flathub", app_id],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        op.attach(proc, use_pgid=True)
        assert proc.stdout is not None
        last_lines: deque[str] = deque(maxlen=50)
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            last_lines.append(line)
            pct_match = FLATPAK_PCT_RE.search(line)
            pct = int(pct_match.group(1)) if pct_match else 50
            if on_progress:
                on_progress(min(98, max(15, pct)), line[:150], True)

        rc = proc.wait()
        if op.cancelled:
            return False, tx("Đã hủy tải ứng dụng.", "App download canceled."), False
        if rc == 0:
            if on_progress:
                on_progress(100, tx(f"Đã cài đặt xong {app_id}.", f"Installed {app_id}."), False)
            return True, tx(f"Đã cài đặt thành công {app_id}.", f"Installed {app_id}."), False
        return False, (" | ".join(list(last_lines)[-2:]) or tx(f"Không thể cài đặt ứng dụng (mã lỗi {rc})", f"App install failed (code {rc})")), False

    def refresh_apt_index(
        self,
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        op = handle or OperationHandle(label=tx("Kiểm tra bản cập nhật mới", "Check for Updates"))
        return self._run_mutating_helper(["refresh-apt"], op, on_progress=on_progress)

    def upgrade_scope(
        self,
        scope: str,
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        if scope not in ("nido", "ubuntu", "security"):
            return False, tx(f"Phạm vi cập nhật không hợp lệ: {scope!r}", f"Invalid update scope: {scope!r}"), False
        labels = {
            "nido": tx("Cập nhật NidoOS", "Update NidoOS"),
            "security": tx("Cập nhật bảo mật NidoOS", "Install NidoOS Security Updates"),
            "ubuntu": tx("Cập nhật bảo mật & nền tảng NidoOS", "Update NidoOS Security & Core"),
        }
        op = handle or OperationHandle(label=labels[scope])
        return self._run_mutating_helper(["upgrade-scope", scope], op, on_progress=on_progress)

    def upgrade_system(
        self,
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        op = handle or OperationHandle(label=tx("Cập nhật NidoOS", "NidoOS Update"))
        ok, msg, needs_rep = self._run_mutating_helper(["upgrade-apt"], op, on_progress=on_progress)
        if not ok:
            return False, msg, needs_rep

        fp = shutil.which("flatpak")
        if fp:
            if on_progress:
                on_progress(92, tx("Đang kiểm tra bản cập nhật cho các ứng dụng đã cài...", "Checking updates for installed apps..."), True)
            subprocess.run(
                [fp, "update", "--user", "-y", "--noninteractive"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.invalidate_caches()
        if on_progress:
            on_progress(100, tx("NidoOS đã được cập nhật mới nhất.", "Your NidoOS system is up to date."), False)
        return True, tx("Đã cập nhật xong hệ thống và toàn bộ ứng dụng NidoOS.", "Updated NidoOS and all installed apps."), False

    def probe_update_buckets(
        self,
        sim_output_override: str | None = None,
        reboot_flag_path: Path | None = None,
    ) -> dict[str, Any]:
        """Classify pending APT/Flatpak updates into NidoOS, Ubuntu security, Ubuntu base, and app buckets."""
        checked = False
        apt_updates: list[dict[str, str]] = []
        if sim_output_override is not None:
            checked = True
            apt_updates = parse_apt_upgradable_sim(sim_output_override)
        else:
            apt_get = shutil.which("apt-get")
            if apt_get:
                try:
                    res = subprocess.run(
                        [apt_get, "-s", "-o", "Debug::NoLocking=true", "upgrade", "--with-new-pkgs"],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=15,
                        env=_c_locale_env(),
                    )
                    if res.returncode == 0:
                        checked = True
                        apt_updates = parse_apt_upgradable_sim(res.stdout)
                except Exception:
                    checked = False
        flatpak_updates = set() if sim_output_override is not None else self.probe_flatpak_updates()
        reboot_flag = (reboot_flag_path or Path("/var/run/reboot-required")).is_file()
        return summarize_update_buckets(
            apt_updates,
            flatpak_updates=flatpak_updates,
            reboot_required=reboot_flag,
            checked=checked,
        )

    def repair_apt(
        self,
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        op = handle or OperationHandle(label=tx("Sửa lỗi cài đặt", "Repair Installations"))
        return self._run_streaming_helper(["repair-apt"], op, on_progress=on_progress)

    def inspect_local_deb(self, deb_path: Path) -> dict[str, Any]:
        """Read Debian package metadata without root privileges."""
        resolved = deb_path.expanduser().resolve()
        if not resolved.is_file() or resolved.suffix.lower() != ".deb":
            raise ValueError(tx(f"Không tìm thấy tệp cài đặt hợp lệ: {resolved.name}", f"Valid installer file not found: {resolved.name}"))
        dpkg_deb = shutil.which("dpkg-deb")
        if not dpkg_deb:
            return {
                "path": str(resolved),
                "package": resolved.stem,
                "version": "",
                "arch": "",
                "summary": resolved.name,
            }
        res = subprocess.run(
            [dpkg_deb, "-f", str(resolved), "Package", "Version", "Architecture", "Description"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise ValueError(tx(f"Tệp cài đặt bị hỏng hoặc không hợp lệ: {resolved.name}", f"Corrupted or invalid installer file: {resolved.name}"))
        fields: dict[str, str] = {}
        for line in res.stdout.splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                fields[k.strip().lower()] = v.strip()
        return {
            "path": str(resolved),
            "package": fields.get("package", resolved.stem),
            "version": fields.get("version", ""),
            "arch": fields.get("architecture", ""),
            "summary": fields.get("description", resolved.name),
        }

    def install_local_deb(
        self,
        deb_path: Path,
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        resolved = deb_path.expanduser().resolve()
        if not resolved.is_file() or resolved.suffix.lower() != ".deb":
            return False, tx(f"Tệp cài đặt không hợp lệ: {resolved.name}", f"Invalid installer file: {resolved.name}"), False
        op = handle or OperationHandle(label=tx(f"Cài đặt {resolved.name}", f"Install {resolved.name}"))
        return self._run_mutating_helper(
            ["install-local-deb", str(resolved)], op, on_progress=on_progress
        )

    def install_flatpakref(
        self,
        ref_path: Path,
        handle: OperationHandle | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[bool, str, bool]:
        resolved = ref_path.expanduser().resolve()
        if not resolved.is_file():
            return False, tx(f"Không tìm thấy tệp cài đặt: {resolved.name}", f"Installer file not found: {resolved.name}"), False
        op = handle or OperationHandle(label=tx(f"Cài đặt {resolved.name}", f"Install {resolved.name}"))
        fp = shutil.which("flatpak")
        if not fp:
            ok_fp, msg_fp, needs_rep = self._run_streaming_helper(
                ["ensure-flathub"], op, on_progress=on_progress
            )
            if not ok_fp:
                return False, msg_fp, needs_rep
            fp = shutil.which("flatpak")
            if not fp:
                return False, tx("Không thể khởi tạo Kho ứng dụng mở rộng sau khi cài đặt.", "Could not initialize App Library after setup."), False
        if on_progress:
            on_progress(20, tx(f"Đang cài đặt {resolved.name}...", f"Installing {resolved.name}..."), True)
        proc = subprocess.Popen(
            [fp, "install", "--user", "-y", "--noninteractive", "--from", str(resolved)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        op.attach(proc)
        assert proc.stdout is not None
        last_lines: list[str] = []
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            last_lines.append(line)
            pct_match = FLATPAK_PCT_RE.search(line)
            pct = int(pct_match.group(1)) if pct_match else 55
            if on_progress:
                on_progress(min(98, max(20, pct)), line[:150], True)
        rc = proc.wait()
        if op.cancelled:
            return False, tx("Đã hủy cài đặt ứng dụng.", "App installation canceled."), False
        if rc == 0:
            if on_progress:
                on_progress(100, tx(f"Đã cài đặt xong {resolved.name}.", f"Installed {resolved.name}."), False)
            return True, tx(f"Đã cài đặt thành công {resolved.name}.", f"Installed {resolved.name}."), False
        return False, (" | ".join(last_lines[-2:]) or tx(f"Không thể cài đặt ứng dụng (mã lỗi {rc})", f"App install failed (code {rc})")), False

    def probe_system_maintenance_status(self) -> dict[str, Any]:
        """Inspect upstream Ubuntu security updates & fwupd firmware independently of NidoHub."""
        unattended_pkg = self.is_deb_installed("unattended-upgrades")
        auto_cfg = Path("/etc/apt/apt.conf.d/20auto-upgrades")
        auto_enabled = False
        if auto_cfg.is_file():
            txt = auto_cfg.read_text(encoding="utf-8", errors="replace")
            auto_enabled = 'Unattended-Upgrade "1"' in txt

        fwupd_pkg = self.is_deb_installed("fwupd") or shutil.which("fwupdmgr") is not None
        flatpak_ready = shutil.which("flatpak") is not None
        snap_store_present = Path("/snap/bin/snap-store").exists() or Path(
            "/var/lib/snapd/desktop/applications/snap-store_snap-store.desktop"
        ).exists()

        return {
            "hostArch": self.host_arch,
            "flatpakArch": self.flatpak_arch,
            "codename": self.codename,
            "securityUpdatesInstalled": unattended_pkg,
            "securityUpdatesAuto": unattended_pkg and auto_enabled,
            "fwupdAvailable": fwupd_pkg,
            "flatpakReady": flatpak_ready,
            "snapStoreRemoved": not snap_store_present,
        }
