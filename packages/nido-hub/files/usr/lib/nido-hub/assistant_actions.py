#!/usr/bin/env python3
"""Safe system controls, NidoBox/Himalaya/File/Clipboard wrappers, and 1-click confirmations."""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

PENDING_TTL_SECONDS = 900.0
MAX_PENDING_ACTIONS = 20
MAX_UNDO_MANIFESTS = 10
MAX_CLIPBOARD_CHARS = 12_000
MAX_FILE_PREVIEW_CHARS = 8_000

KNOWN_APPS: dict[str, tuple[str, list[str]]] = {
    "nidooffice": ("NidoOffice", ["nidooffice-desktop"]),
    "office": ("NidoOffice", ["nidooffice-desktop"]),
    "word": ("NidoOffice", ["nidooffice-desktop"]),
    "excel": ("NidoOffice", ["nidooffice-desktop"]),
    "geary": ("Geary Email", ["geary"]),
    "email": ("Geary Email", ["geary"]),
    "mail": ("Geary Email", ["geary"]),
    "calendar": ("Lịch GNOME", ["gnome-calendar"]),
    "lich": ("Lịch GNOME", ["gnome-calendar"]),
    "lịch": ("Lịch GNOME", ["gnome-calendar"]),
    "files": ("Tệp (Nautilus)", ["nautilus"]),
    "nautilus": ("Tệp (Nautilus)", ["nautilus"]),
    "tep": ("Tệp (Nautilus)", ["nautilus"]),
    "tệp": ("Tệp (Nautilus)", ["nautilus"]),
    "terminal": ("Terminal", ["ptyxis", "gnome-terminal"]),
    "ptyxis": ("Terminal", ["ptyxis", "gnome-terminal"]),
    "nidobox": ("NidoBox", ["nidobox"]),
    "calculator": ("Máy tính", ["gnome-calculator"]),
    "maytinh": ("Máy tính", ["gnome-calculator"]),
    "máy tính": ("Máy tính", ["gnome-calculator"]),
    "browser": ("Trình duyệt", ["firefox", "brave-browser", "google-chrome"]),
    "trinhduyet": ("Trình duyệt", ["firefox", "brave-browser", "google-chrome"]),
    "trình duyệt": ("Trình duyệt", ["firefox", "brave-browser", "google-chrome"]),
    "firefox": ("Firefox", ["firefox"]),
}

SETTINGS_PANELS: dict[str, tuple[str, str]] = {
    "wifi": ("Wi-Fi", "wifi"),
    "wi-fi": ("Wi-Fi", "wifi"),
    "network": ("Mạng", "network"),
    "mang": ("Mạng", "network"),
    "mạng": ("Mạng", "network"),
    "bluetooth": ("Bluetooth", "bluetooth"),
    "sound": ("Âm thanh", "sound"),
    "amthanh": ("Âm thanh", "sound"),
    "âm thanh": ("Âm thanh", "sound"),
    "display": ("Màn hình", "display"),
    "manhinh": ("Màn hình", "display"),
    "màn hình": ("Màn hình", "display"),
    "power": ("Nguồn & Pin", "power"),
    "pin": ("Nguồn & Pin", "power"),
    "printers": ("Máy in", "printers"),
    "mayin": ("Máy in", "printers"),
    "máy in": ("Máy in", "printers"),
    "online-accounts": ("Tài khoản trực tuyến", "online-accounts"),
    "users": ("Người dùng", "users"),
    "system": ("Hệ thống", "system"),
    "about": ("Giới thiệu", "about"),
}

ALLOWED_ORGANIZE_FOLDERS: dict[str, str] = {
    "download": "downloads",
    "downloads": "downloads",
    "bản tải về": "downloads",
    "ban tai ve": "downloads",
    "tải về": "downloads",
    "tai ve": "downloads",
    "desktop": "desktop",
    "màn hình nền": "desktop",
    "man hinh nen": "desktop",
    "document": "documents",
    "documents": "documents",
    "tài liệu": "documents",
    "tai lieu": "documents",
}

_XDG_DIR_SPECS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "downloads": ("XDG_DOWNLOAD_DIR", ("Bản tải về", "Tải về", "Downloads"), "Downloads"),
    "documents": ("XDG_DOCUMENTS_DIR", ("Tài liệu", "Documents"), "Documents"),
    "desktop": ("XDG_DESKTOP_DIR", ("Màn hình nền", "Desktop"), "Desktop"),
    "pictures": ("XDG_PICTURES_DIR", ("Ảnh", "Hình ảnh", "Pictures"), "Pictures"),
}

_XDG_KIND_ALIASES: dict[str, str] = {
    **ALLOWED_ORGANIZE_FOLDERS,
    "picture": "pictures",
    "pictures": "pictures",
    "ảnh": "pictures",
    "anh": "pictures",
    "hình ảnh": "pictures",
    "hinh anh": "pictures",
}

_ORGANIZE_CATEGORIES: tuple[tuple[str, frozenset[str]], ...] = (
    ("Hình ảnh", frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".heic", ".tiff"})),
    ("Tài liệu", frozenset({".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp", ".txt", ".md", ".csv", ".rtf"})),
    ("Video & Âm thanh", frozenset({".mp4", ".mkv", ".mov", ".avi", ".webm", ".mp3", ".wav", ".flac", ".m4a", ".ogg"})),
    ("Tệp nén", frozenset({".zip", ".7z", ".tar", ".gz", ".xz", ".bz2", ".rar", ".zst"})),
    ("Gói cài đặt", frozenset({".deb", ".appimage", ".flatpakref", ".iso", ".sh"})),
)

_ACTIVE_TEMP_EXTS = frozenset({".part", ".crdownload", ".tmp", ".download"})
_EMAIL_ADDR_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
_MSG_ID_RE = re.compile(r"^[a-zA-Z0-9._\-]{1,64}$")


@dataclass
class ActionExecResult:
    returncode: int
    stdout: str
    stderr: str


def _default_runner(cmd: list[str], stdin_text: str | None = None, timeout: float = 12.0) -> ActionExecResult:
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return ActionExecResult(proc.returncode, proc.stdout or "", proc.stderr or "")
    except FileNotFoundError:
        return ActionExecResult(127, "", f"Không tìm thấy lệnh: {cmd[0]}")
    except subprocess.TimeoutExpired:
        return ActionExecResult(124, "", f"Lệnh vượt quá thời gian chờ ({int(timeout)} giây).")
    except OSError as exc:
        return ActionExecResult(1, "", str(exc))


def _atomic_write_json(path: Path, payload: Any, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
        os.chmod(path, mode)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _spawn_detached(argv: list[str]) -> bool:
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False

    def _reap() -> None:
        try:
            proc.wait()
        except Exception:
            pass

    threading.Thread(target=_reap, daemon=True).start()
    return True


def _fold_vi(text: str) -> str:
    s = (text or "").replace("đ", "d").replace("Đ", "D")
    norm = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()


def _sanitize_header_value(raw: str, max_len: int = 200) -> str:
    return re.sub(r"[\r\n\x00-\x1f]+", " ", (raw or "").strip())[:max_len].strip()


def resolve_path_within_home(raw_path: str | Path, home_dir: Path | None = None) -> tuple[bool, Path | None, str]:
    """Resolve user path (expanding ~ and symlinks) and enforce strict $HOME confinement."""
    home = (home_dir or Path.home()).resolve()
    raw_str = str(raw_path or "").strip()
    if not raw_str:
        return False, None, "Đường dẫn trống."
    if raw_str.startswith("~/"):
        cand = home / raw_str[2:]
    elif raw_str == "~":
        cand = home
    else:
        p = Path(raw_str)
        cand = p if p.is_absolute() else (home / p)
    try:
        resolved = cand.resolve()
    except OSError as exc:
        return False, None, f"Không kiểm tra được đường dẫn: {exc}"
    if not resolved.is_relative_to(home):
        return False, None, f"Từ chối truy cập đường dẫn ngoài thư mục cá nhân ($HOME): {raw_str}"
    return True, resolved, ""


def format_home_rel(path: str | Path, home_dir: Path | None = None) -> str:
    """Format path inside $HOME as `~/...` for clear Vietnamese UI/chat output."""
    home = (home_dir or Path.home()).resolve()
    try:
        rel = Path(path).resolve().relative_to(home)
        return "~" if str(rel) == "." else f"~/{rel.as_posix()}"
    except (OSError, ValueError):
        return str(path)


def _parse_user_dirs_config(home_dir: Path | None = None) -> dict[str, Path]:
    """Read ~/.config/user-dirs.dirs safely, strictly confining targets to subdirectories inside $HOME."""
    home = (home_dir or Path.home()).resolve()
    cfg = home / ".config" / "user-dirs.dirs"
    if not cfg.is_file():
        return {}
    try:
        raw_lines = cfg.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}

    result: dict[str, Path] = {}
    for line in raw_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r'^(XDG_[A-Z0-9_]+_DIR)\s*=\s*(.+)$', stripped)
        if not m:
            continue
        xdg_key = m.group(1)
        val = m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1].strip()
        if not val or val in {"$HOME", "${HOME}", "$HOME/", "${HOME}/"}:
            continue
        if val.startswith("$HOME/"):
            cand = home / val[6:]
        elif val.startswith("${HOME}/"):
            cand = home / val[8:]
        elif val.startswith("~/"):
            cand = home / val[2:]
        else:
            p = Path(val)
            cand = p if p.is_absolute() else (home / p)
        if cand.is_symlink():
            continue
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved == home or not resolved.is_relative_to(home):
            continue
        result[xdg_key] = resolved
    return result


def resolve_xdg_user_dir(home_dir: Path | None = None, kind: str = "documents") -> tuple[Path, str]:
    """Resolve localized/English XDG user directory inside $HOME (`Tải về`/`Downloads`, `Tài liệu`/`Documents`, ...)."""
    home = (home_dir or Path.home()).resolve()
    key = re.sub(r"\s+", " ", (kind or "documents").strip().lower())
    canon = _XDG_KIND_ALIASES.get(key)
    if canon is None:
        canon = "documents"
    xdg_key, candidates, default_rel = _XDG_DIR_SPECS[canon]
    configured = _parse_user_dirs_config(home).get(xdg_key)

    def _safe_dir(p: Path | None) -> Path | None:
        if p is None or p.is_symlink() or not p.is_dir():
            return None
        try:
            rp = p.resolve()
        except OSError:
            return None
        if rp == home or not rp.is_relative_to(home):
            return None
        return rp

    picked = _safe_dir(configured)
    if picked is None:
        for rel_cand in candidates:
            picked = _safe_dir(home / rel_cand)
            if picked is not None:
                break
    if picked is None:
        picked = configured if configured is not None else (home / default_rel)

    try:
        rel_display = picked.relative_to(home).as_posix()
    except ValueError:
        rel_display = default_rel
    return picked, rel_display


def resolve_all_user_scan_dirs(home_dir: Path | None = None, roots: list[str] | None = None) -> list[Path]:
    """Collect existing localized and English user directories under $HOME for local search."""
    home = (home_dir or Path.home()).resolve()
    configured_map = _parse_user_dirs_config(home)
    if roots:
        kinds: list[str] = []
        for r in roots:
            ck = _XDG_KIND_ALIASES.get(re.sub(r"\s+", " ", (r or "").strip().lower()))
            if ck and ck not in kinds:
                kinds.append(ck)
    else:
        kinds = ["documents", "downloads", "desktop", "pictures"]

    scan_dirs: list[Path] = []
    seen: set[Path] = set()

    def _add_if_valid(p: Path | None) -> None:
        if p is None or p.is_symlink() or not p.is_dir():
            return
        try:
            rp = p.resolve()
        except OSError:
            return
        if rp == home or not rp.is_relative_to(home) or rp in seen:
            return
        seen.add(rp)
        scan_dirs.append(rp)

    for k in kinds:
        xdg_key, candidates, _ = _XDG_DIR_SPECS[k]
        _add_if_valid(configured_map.get(xdg_key))
        for rel_cand in candidates:
            _add_if_valid(home / rel_cand)
    return scan_dirs


def _unique_dest_path(target: Path) -> Path:
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    idx = 2
    while True:
        cand = target.with_name(f"{stem}-{idx}{suffix}")
        if not cand.exists():
            return cand
        idx += 1


# =====================================================================
# PACKAGE 1: INSTANT SYSTEM CONTROLS & DIAGNOSTICS (< 50ms, 0 AI RAM)
# =====================================================================

def set_color_scheme(mode: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    gset = shutil.which("gsettings") if runner is None else "gsettings"
    if not gset:
        return {"ok": False, "reply": "Không tìm thấy `gsettings` để đổi giao diện GNOME."}
    is_dark = (mode or "").strip().lower() in {"dark", "toi", "tối"}
    scheme = "prefer-dark" if is_dark else "default"
    theme = "Yaru-prussiangreen-dark" if is_dark else "Yaru-prussiangreen"
    cmds = [
        [gset, "set", "org.gnome.desktop.interface", "color-scheme", scheme],
        [gset, "set", "org.gnome.desktop.interface", "gtk-theme", theme],
        [gset, "set", "org.gnome.desktop.interface", "icon-theme", theme],
    ]
    for cmd in cmds:
        res = run(cmd, None, 4.0)
        if res.returncode != 0:
            return {"ok": False, "reply": f"Không đổi được giao diện: {res.stderr.strip() or res.stdout.strip()}"}
    label = "Tối (Dark)" if is_dark else "Sáng (Light)"
    return {"ok": True, "reply": f"Đã chuyển giao diện NidoOS sang chế độ **{label}**.", "actions": []}


def set_night_light(enabled: bool, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    gset = shutil.which("gsettings") if runner is None else "gsettings"
    if not gset:
        return {"ok": False, "reply": "Không tìm thấy `gsettings` để bật/tắt lọc ánh sáng xanh."}
    val = "true" if enabled else "false"
    res = run([gset, "set", "org.gnome.settings-daemon.plugins.color", "night-light-enabled", val], None, 4.0)
    if res.returncode != 0:
        return {"ok": False, "reply": f"Không chỉnh được Lọc ánh sáng xanh: {res.stderr.strip()}"}
    return {
        "ok": True,
        "reply": f"Đã **{'bật' if enabled else 'tắt'}** chế độ **Lọc ánh sáng xanh (Night Light)**.",
        "actions": [],
    }


def set_dnd(enabled: bool, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    gset = shutil.which("gsettings") if runner is None else "gsettings"
    if not gset:
        return {"ok": False, "reply": "Không tìm thấy `gsettings` để chỉnh Không làm phiền."}
    show_banners = "false" if enabled else "true"
    res = run([gset, "set", "org.gnome.desktop.notifications", "show-banners", show_banners], None, 4.0)
    if res.returncode != 0:
        return {"ok": False, "reply": f"Không chỉnh được Không làm phiền: {res.stderr.strip()}"}
    return {
        "ok": True,
        "reply": (
            "Đã **bật Không làm phiền** (tạm ẩn thông báo nổi)."
            if enabled
            else "Đã **tắt Không làm phiền** (hiển thị lại thông báo)."
        ),
        "actions": [],
    }


def control_audio(
    action: str,
    value: int | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    act = (action or "status").strip().lower()
    wpctl = shutil.which("wpctl") if runner is None else "wpctl"
    pactl = shutil.which("pactl") if runner is None else "pactl"

    if wpctl:
        if act == "mute":
            res = run([wpctl, "set-mute", "@DEFAULT_AUDIO_SINK@", "1"], None, 4.0)
            msg = "Đã **tắt tiếng** loa mặc định."
        elif act == "unmute":
            res = run([wpctl, "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], None, 4.0)
            msg = "Đã **bật lại âm thanh**."
        elif act == "set" and value is not None:
            pct = max(0, min(100, int(value)))
            res = run([wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"], None, 4.0)
            msg = f"Đã đặt âm lượng ở mức **{pct}%**."
        elif act == "up":
            step = max(1, min(50, int(value or 10)))
            res = run([wpctl, "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{step}%+"], None, 4.0)
            msg = f"Đã tăng âm lượng thêm **{step}%**."
        elif act == "down":
            step = max(1, min(50, int(value or 10)))
            res = run([wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{step}%-"], None, 4.0)
            msg = f"Đã giảm âm lượng đi **{step}%**."
        else:
            res = run([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"], None, 4.0)
            msg = f"**Trạng thái âm lượng:** `{res.stdout.strip()}`"
        if res.returncode == 0:
            return {"ok": True, "reply": msg, "actions": []}

    if pactl:
        if act == "mute":
            res = run([pactl, "set-sink-mute", "@DEFAULT_SINK@", "1"], None, 4.0)
            msg = "Đã **tắt tiếng** loa mặc định."
        elif act == "unmute":
            res = run([pactl, "set-sink-mute", "@DEFAULT_SINK@", "0"], None, 4.0)
            msg = "Đã **bật lại âm thanh**."
        elif act == "set" and value is not None:
            pct = max(0, min(100, int(value)))
            res = run([pactl, "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"], None, 4.0)
            msg = f"Đã đặt âm lượng ở mức **{pct}%**."
        elif act == "up":
            step = max(1, min(50, int(value or 10)))
            res = run([pactl, "set-sink-volume", "@DEFAULT_SINK@", f"+{step}%"], None, 4.0)
            msg = f"Đã tăng âm lượng thêm **{step}%**."
        elif act == "down":
            step = max(1, min(50, int(value or 10)))
            res = run([pactl, "set-sink-volume", "@DEFAULT_SINK@", f"-{step}%"], None, 4.0)
            msg = f"Đã giảm âm lượng đi **{step}%**."
        else:
            res = run([pactl, "get-sink-volume", "@DEFAULT_SINK@"], None, 4.0)
            msg = f"**Trạng thái âm lượng:** `{res.stdout.strip().splitlines()[0] if res.stdout.strip() else 'Không rõ'}`"
        if res.returncode == 0:
            return {"ok": True, "reply": msg, "actions": []}

    return {"ok": False, "reply": "Không điều chỉnh được âm lượng (chưa tìm thấy `wpctl` hoặc `pactl` khả dụng)."}


def control_brightness(
    action: str,
    value: int | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    bctl = shutil.which("brightnessctl") if runner is None else "brightnessctl"
    if not bctl:
        return {
            "ok": False,
            "reply": "Không điều chỉnh được độ sáng qua phần mềm (máy không có thiết bị đèn nền hoặc thiếu `brightnessctl`).",
            "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Màn hình", "panel": "display"}],
        }
    act = (action or "status").strip().lower()
    if act == "set" and value is not None:
        pct = max(5, min(100, int(value)))
        res = run([bctl, "set", f"{pct}%"], None, 4.0)
        msg = f"Đã đặt độ sáng màn hình ở mức **{pct}%**."
    elif act == "up":
        step = max(5, min(50, int(value or 10)))
        res = run([bctl, "set", f"+{step}%"], None, 4.0)
        msg = f"Đã tăng độ sáng thêm **{step}%**."
    elif act == "down":
        step = max(5, min(50, int(value or 10)))
        res = run([bctl, "set", f"{step}%-"], None, 4.0)
        msg = f"Đã giảm độ sáng đi **{step}%**."
    else:
        res = run([bctl, "info"], None, 4.0)
        msg = f"**Độ sáng hiện tại:**\n```\n{res.stdout.strip()}\n```"
    if res.returncode != 0:
        return {
            "ok": False,
            "reply": f"Không chỉnh được độ sáng trên màn hình hiện tại: {res.stderr.strip() or res.stdout.strip()}",
            "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Màn hình", "panel": "display"}],
        }
    return {"ok": True, "reply": msg, "actions": []}


def control_power_profile(
    profile: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    pctl = shutil.which("powerprofilesctl") if runner is None else "powerprofilesctl"
    labels = {
        "power-saver": "Tiết kiệm pin (Power Saver)",
        "balanced": "Cân bằng (Balanced)",
        "performance": "Hiệu năng cao (Performance)",
    }
    bat_info = ""
    if runner is None:
        for bat_dir in sorted(Path("/sys/class/power_supply").glob("BAT*")) if Path("/sys/class/power_supply").is_dir() else []:
            cap_file = bat_dir / "capacity"
            st_file = bat_dir / "status"
            if cap_file.is_file():
                try:
                    cap = cap_file.read_text(encoding="utf-8").strip()
                    st = st_file.read_text(encoding="utf-8").strip() if st_file.is_file() else ""
                    bat_info = f" · Pin: **{cap}%** ({st})"
                    break
                except OSError:
                    pass
    if not pctl:
        return {"ok": False, "reply": "Chưa tìm thấy `powerprofilesctl` trên hệ thống." + bat_info}
    if profile and profile in labels:
        res = run([pctl, "set", profile], None, 4.0)
        if res.returncode != 0:
            return {"ok": False, "reply": f"Không chuyển được chế độ nguồn `{profile}`: {res.stderr.strip()}"}
        return {"ok": True, "reply": f"Đã chuyển sang chế độ **{labels[profile]}**.{bat_info}", "actions": []}
    res = run([pctl, "get"], None, 4.0)
    cur = res.stdout.strip() if res.returncode == 0 else "không rõ"
    return {"ok": True, "reply": f"**Chế độ nguồn hiện tại:** {labels.get(cur, cur)}{bat_info}", "actions": []}


def control_wifi(action: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    nmcli = shutil.which("nmcli") if runner is None else "nmcli"
    if not nmcli:
        return {
            "ok": False,
            "reply": "Chưa tìm thấy `nmcli` để điều khiển Wi-Fi.",
            "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Wi-Fi", "panel": "wifi"}],
        }
    act = (action or "status").strip().lower()
    if act in {"on", "off"}:
        res = run([nmcli, "radio", "wifi", act], None, 6.0)
        if res.returncode != 0:
            return {"ok": False, "reply": f"Không {('bật' if act == 'on' else 'tắt')} được Wi-Fi: {res.stderr.strip()}"}
        return {
            "ok": True,
            "reply": f"Đã **{'bật' if act == 'on' else 'tắt'} Wi-Fi**.",
            "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Wi-Fi", "panel": "wifi"}],
        }
    st_res = run([nmcli, "radio", "wifi"], None, 5.0)
    state = (st_res.stdout or "").strip() or "unknown"
    net_res = run([nmcli, "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi"], None, 6.0)
    active_ssid = ""
    for line in (net_res.stdout or "").splitlines():
        if line.startswith("yes:"):
            parts = line.split(":", 2)
            if len(parts) >= 2 and parts[1]:
                sig = f" ({parts[2]}%)" if len(parts) >= 3 and parts[2] else ""
                active_ssid = f"{parts[1]}{sig}"
                break
    return {
        "ok": st_res.returncode == 0,
        "reply": f"**Wi-Fi:** `{state}`" + (f" · Đang kết nối: **{active_ssid}**" if active_ssid else ""),
        "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Wi-Fi", "panel": "wifi"}],
    }


def control_bluetooth(action: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    btctl = shutil.which("bluetoothctl") if runner is None else "bluetoothctl"
    act = (action or "status").strip().lower()
    if btctl:
        if act in {"on", "off"}:
            res = run([btctl, "power", act], None, 6.0)
            if res.returncode == 0:
                return {
                    "ok": True,
                    "reply": f"Đã **{'bật' if act == 'on' else 'tắt'} Bluetooth**.",
                    "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Bluetooth", "panel": "bluetooth"}],
                }
        elif act == "status":
            res = run([btctl, "show"], None, 5.0)
            if res.returncode == 0:
                powered = "yes" in res.stdout.lower() and "powered: yes" in res.stdout.lower()
                return {
                    "ok": True,
                    "reply": f"**Bluetooth:** {'Đang bật' if powered else 'Đang tắt / Chưa có bộ thu'}",
                    "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Bluetooth", "panel": "bluetooth"}],
                }
    return {
        "ok": False,
        "reply": "Không tìm thấy bộ điều khiển Bluetooth hoạt động trên máy.",
        "actions": [{"kind": "open_settings_panel", "label": "Mở Cài đặt Bluetooth", "panel": "bluetooth"}],
    }


def inspect_external_drives(
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "reply": "Chưa cài đặt `nidobox` để kiểm tra ổ đĩa ngoài."}
    res = run([nb, "drives", "--json"], None, 8.0)
    if res.returncode != 0:
        return {"ok": False, "reply": f"Không kiểm tra được ổ đĩa: {res.stderr.strip() or res.stdout.strip()}"}
    try:
        data = json.loads(res.stdout or "{}")
    except ValueError:
        return {"ok": True, "reply": res.stdout.strip() or "Đã kiểm tra ổ đĩa."}
    drives = data.get("drives") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not drives:
        return {"ok": True, "reply": "**Ổ đĩa ngoài / USB / NTFS:** Hiện chưa phát hiện thiết bị gắn ngoài nào."}
    lines = [f"**Phát hiện {len(drives)} phân vùng / ổ đĩa ngoài:**"]
    for d in drives[:12]:
        if isinstance(d, dict):
            name = d.get("name") or d.get("device") or "disk"
            label = d.get("label") or ""
            fs = d.get("fstype") or d.get("fs") or ""
            size = d.get("size") or d.get("sizeHuman") or ""
            mp = d.get("mountpoint") or "Chưa gắn (unmounted)"
            lines.append(f"- `{name}` {label} ({fs} {size}) — {mp}".strip())
    return {"ok": True, "reply": "\n".join(lines), "actions": []}


def inspect_system_resources(
    home_dir: Path | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
    ollama_ps_fn: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Summarize RAM, swap, disk space, top RSS processes, and Ollama weights (0 idle RAM)."""
    home = home_dir or Path.home()
    run = runner or _default_runner

    total_mib = avail_mib = swap_total_mib = swap_free_mib = 0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            key = parts[0].rstrip(":")
            val_kib = int(parts[1]) if parts[1].isdigit() else 0
            if key == "MemTotal":
                total_mib = val_kib // 1024
            elif key == "MemAvailable":
                avail_mib = val_kib // 1024
            elif key == "SwapTotal":
                swap_total_mib = val_kib // 1024
            elif key == "SwapFree":
                swap_free_mib = val_kib // 1024

    try:
        du = shutil.disk_usage(home if home.exists() else Path("/"))
        disk_total_gb = du.total / (1024**3)
        disk_free_gb = du.free / (1024**3)
    except OSError:
        disk_total_gb = disk_free_gb = 0.0

    top_procs: list[tuple[str, float]] = []
    ps_bin = shutil.which("ps") if runner is None else "ps"
    if ps_bin:
        ps_res = run([ps_bin, "-eo", "comm=,rss=", "--sort=-rss"], None, 4.0)
        if ps_res.returncode == 0:
            for ln in ps_res.stdout.splitlines()[:8]:
                tokens = ln.strip().rsplit(None, 1)
                if len(tokens) == 2 and tokens[1].isdigit():
                    rss_mib = int(tokens[1]) / 1024.0
                    if rss_mib >= 10.0:
                        top_procs.append((tokens[0], rss_mib))

    loaded_ollama: list[str] = []
    try:
        if ollama_ps_fn is not None:
            ol_info = ollama_ps_fn()
        else:
            import ai_discovery  # lazy import

            ol_info = ai_discovery.probe_local_ai_runtimes(home)
        ol_sub = ol_info.get("ollama") if isinstance(ol_info, dict) else {}
        loaded_ollama = [str(m) for m in (ol_sub.get("loadedModels") or ol_info.get("loadedModels") or []) if m]
    except Exception:
        loaded_ollama = []

    used_mib = max(0, total_mib - avail_mib)
    lines = ["**Tình trạng tài nguyên hệ thống:**"]
    if total_mib > 0:
        pct = int(round((used_mib * 100.0) / total_mib))
        lines.append(
            f"- **RAM:** Đang dùng {used_mib:,} / {total_mib:,} MiB ({pct}% · còn trống **{avail_mib:,} MiB**)"
        )
    if swap_total_mib > 0:
        swap_used = max(0, swap_total_mib - swap_free_mib)
        lines.append(f"- **ZRAM / Swap:** {swap_used:,} / {swap_total_mib:,} MiB")
    if disk_total_gb > 0:
        lines.append(f"- **Ổ đĩa (`~`):** Còn trống **{disk_free_gb:.1f} GiB** / {disk_total_gb:.1f} GiB")

    if top_procs:
        lines.append("\n**Tiến trình dùng nhiều RAM nhất:**")
        for name, mib in top_procs[:5]:
            lines.append(f"- `{name}` — **{mib:.0f} MiB**")

    actions: list[dict[str, Any]] = []
    if loaded_ollama:
        lines.append(f"\n**Ollama đang giữ trong RAM:** {', '.join(loaded_ollama)}")
        actions.append({"kind": "unload_ollama", "label": "Giải phóng RAM Ollama", "path": ""})
    return {"ok": True, "reply": "\n".join(lines), "actions": actions}


def unload_ollama_now(unload_fn: Callable[[], tuple[bool, list[str], str]] | None = None) -> dict[str, Any]:
    try:
        if unload_fn is not None:
            ok_u, unloaded, msg_u = unload_fn()
        else:
            import ai_discovery

            ok_u, unloaded, msg_u = ai_discovery.unload_ollama_models()
        return {"ok": bool(ok_u), "unloaded": list(unloaded), "reply": msg_u, "actions": []}
    except Exception as exc:
        return {"ok": False, "unloaded": [], "reply": f"Không giải phóng được RAM Ollama: {exc}", "actions": []}


def run_nido_doctor_audit(runner: Callable[..., ActionExecResult] | None = None, hw_only: bool = False) -> dict[str, Any]:
    run = runner or _default_runner
    doc_bin = shutil.which("nido-doctor") if runner is None else "nido-doctor"
    if not doc_bin:
        return {"ok": False, "reply": "Chưa tìm thấy công cụ `nido-doctor` trên máy."}
    cmd = [doc_bin, "--hw-audit"] if hw_only else [doc_bin]
    res = run(cmd, None, 20.0)
    raw_out = (res.stdout or res.stderr or "").strip()
    out = re.sub(r"\x1b\[[0-9;]*m", "", raw_out)
    if not out:
        return {"ok": res.returncode == 0, "reply": "Đã chạy kiểm tra sức khỏe hệ thống."}
    title = "Kiểm tra phần cứng (`nido-doctor --hw-audit`)" if hw_only else "Kết quả kiểm tra sức khỏe NidoOS (`nido-doctor`)"
    return {"ok": res.returncode == 0, "reply": f"**{title}:**\n```\n{out[:3500]}\n```", "actions": []}


def open_known_app(target: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    key = re.sub(r"\s+", " ", (target or "").strip().lower())
    # Clean prefixes like "ứng dụng", "phần mềm", "app", "cài đặt"
    key = re.sub(r"^(?:ứng\s+dụng|phần\s+mềm|app)\s+", "", key).strip()
    panel_match = SETTINGS_PANELS.get(key)
    if key.startswith(("cài đặt ", "cai dat ", "settings ")):
        sub = key.split(" ", 1)[-1].strip()
        if sub.startswith("đặt "):
            sub = sub[4:].strip()
        panel_match = SETTINGS_PANELS.get(sub)
    if panel_match is not None:
        title, panel_id = panel_match
        gcc = shutil.which("gnome-control-center")
        if gcc:
            _spawn_detached([gcc, panel_id])
        return {
            "ok": True,
            "reply": f"Đã mở Cài đặt **{title}**.",
            "actions": [{"kind": "open_settings_panel", "label": f"Mở {title}", "panel": panel_id}],
        }

    app_match = KNOWN_APPS.get(key)
    if app_match is not None:
        title, candidates = app_match
        if runner is not None:
            return {"ok": True, "reply": f"Đã mở **{title}**.", "actions": [{"kind": "open_app", "label": f"Mở lại {title}", "command": candidates[0]}]}
        for cmd_name in candidates:
            found = shutil.which(cmd_name)
            if found and _spawn_detached([found]):
                return {"ok": True, "reply": f"Đã mở **{title}**.", "actions": [{"kind": "open_app", "label": f"Mở lại {title}", "command": cmd_name}]}
        return {"ok": False, "reply": f"Chưa tìm thấy **{title}** được cài đặt trên máy."}

    return {"ok": False, "reply": ""}


def lock_screen(runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    loginctl = shutil.which("loginctl") if runner is None else "loginctl"
    if not loginctl:
        return {"ok": False, "reply": "Không tìm thấy `loginctl` để khóa màn hình."}
    res = run([loginctl, "lock-session"], None, 4.0)
    return {
        "ok": res.returncode == 0,
        "reply": "Đã **khóa màn hình**." if res.returncode == 0 else f"Không khóa được màn hình: {res.stderr.strip()}",
        "actions": [],
    }


# =====================================================================
# PACKAGE 2: NIDOBOX, HIMALAYA DRAFTS, LOCAL FILE SEARCH & CLIPBOARD
# =====================================================================

def nidobox_ocr_to_office(
    home_dir: Path | None,
    src_path: str | Path,
    doc_type: str = "docx",
    mode: str = "auto",
    open_app: bool = True,
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    home = home_dir or Path.home()
    ok_p, safe_src, err_p = resolve_path_within_home(src_path, home)
    if not ok_p or safe_src is None or not safe_src.is_file():
        return {"ok": False, "path": "", "reply": err_p or f"Không tìm thấy tệp nguồn: {src_path}"}
    fmt = (doc_type or "docx").strip().lower().lstrip(".")
    if fmt not in {"docx", "xlsx"}:
        fmt = "docx"
    ocr_mode = mode if mode in {"auto", "system", "agent"} else "auto"
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "path": "", "reply": "Chưa tìm thấy `nidobox` để OCR sang Office."}

    docs_dir, _ = resolve_xdg_user_dir(home, "documents")
    docs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = _unique_dest_path(docs_dir / f"OCR-{safe_src.stem[:36]}-{stamp}.{fmt}")

    run = runner or _default_runner
    res = run([nb, "ocr-to-office", str(safe_src), "--type", fmt, "--mode", ocr_mode, "--out", str(out_path), "--json"], None, 45.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        return {"ok": False, "path": "", "reply": f"OCR sang .{fmt} thất bại: {err[:220]}"}
    final_path = str(out_path)
    try:
        parsed = json.loads(res.stdout or "{}")
        if isinstance(parsed, dict) and parsed.get("out"):
            final_path = str(parsed["out"])
    except ValueError:
        pass
    if open_app and Path(final_path).is_file():
        app_bin = shutil.which("nidooffice-desktop") or shutil.which("xdg-open")
        if app_bin:
            _spawn_detached([app_bin, final_path])
    return {
        "ok": True,
        "path": final_path,
        "type": fmt,
        "filename": Path(final_path).name,
        "reply": f"**Đã OCR và xuất tệp .{fmt.upper()}:** `{Path(final_path).name}`",
        "actions": [{"kind": "office_doc", "label": "Mở NidoOffice", "path": final_path, "type": fmt}],
    }


def nidobox_ocr_text(
    home_dir: Path | None,
    src_path: str | Path,
    mode: str = "auto",
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    home = home_dir or Path.home()
    ok_p, safe_src, err_p = resolve_path_within_home(src_path, home)
    if not ok_p or safe_src is None or not safe_src.is_file():
        return {"ok": False, "text": "", "reply": err_p or f"Không tìm thấy ảnh: {src_path}"}
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "text": "", "reply": "Chưa tìm thấy `nidobox`."}
    ocr_mode = mode if mode in {"auto", "system", "agent"} else "auto"
    run = runner or _default_runner
    res = run([nb, "ocr", str(safe_src), "--mode", ocr_mode, "--json"], None, 35.0)
    if res.returncode != 0:
        return {"ok": False, "text": "", "reply": f"OCR thất bại: {(res.stderr or res.stdout).strip()[:220]}"}
    txt = res.stdout.strip()
    try:
        parsed = json.loads(res.stdout or "{}")
        if isinstance(parsed, dict):
            txt = str(parsed.get("text") or parsed.get("content") or txt)
    except ValueError:
        pass
    return {"ok": True, "text": txt, "reply": f"**Nội dung đọc được từ `{safe_src.name}`:**\n\n{txt}"}


def nidobox_convert_images(
    home_dir: Path | None,
    paths: list[str],
    fmt: str = "webp",
    quality: int = 85,
    max_dim: int = 1600,
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    home = home_dir or Path.home()
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "reply": "Chưa cài đặt `nidobox`."}
    clean_fmt = (fmt or "webp").strip().lower().lstrip(".")
    if clean_fmt == "jpeg":
        clean_fmt = "jpg"
    if clean_fmt not in {"webp", "jpg", "png", "bmp"}:
        return {"ok": False, "reply": f"Định dạng ảnh không hỗ trợ: {fmt}"}
    q = max(20, min(100, int(quality)))
    dim = max(0, min(8000, int(max_dim)))

    img_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    safe_files: list[str] = []
    for raw in paths:
        ok_p, resolved, err_p = resolve_path_within_home(raw, home)
        if not ok_p or resolved is None:
            return {"ok": False, "reply": err_p}
        if resolved.is_dir():
            for child in sorted(resolved.iterdir()):
                if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in img_exts:
                    safe_files.append(str(child))
                    if len(safe_files) >= 40:
                        break
        elif resolved.is_file():
            safe_files.append(str(resolved))
    if not safe_files:
        return {"ok": False, "reply": "Không có tệp ảnh hợp lệ để chuyển đổi."}

    run = runner or _default_runner
    cmd = [nb, "image", "convert", "--format", clean_fmt, "--quality", str(q), "--max-dim", str(dim), "--json", *safe_files]
    res = run(cmd, None, 45.0)
    if res.returncode != 0:
        return {"ok": False, "reply": f"Chuyển đổi ảnh thất bại: {(res.stderr or res.stdout).strip()[:220]}"}
    parent_dir = str(Path(safe_files[0]).parent)
    return {
        "ok": True,
        "count": len(safe_files),
        "reply": f"Đã chuyển đổi **{len(safe_files)} ảnh** sang định dạng **{clean_fmt.upper()}** (cạnh tối đa {dim or 'gốc'}px).",
        "actions": [{"kind": "open_folder", "label": "Mở thư mục ảnh", "path": parent_dir}],
    }


def nidobox_archive_action(
    home_dir: Path | None,
    action: str,
    paths: list[str],
    fmt: str = "zip",
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    home = home_dir or Path.home()
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "reply": "Chưa cài đặt `nidobox`."}
    act = (action or "").strip().lower()
    if act not in {"inspect", "extract", "create"}:
        return {"ok": False, "reply": f"Thao tác lưu trữ không hỗ trợ: {action}"}

    safe_paths: list[Path] = []
    for raw in paths:
        ok_p, res_p, err_p = resolve_path_within_home(raw, home)
        if not ok_p or res_p is None:
            return {"ok": False, "reply": err_p}
        if not res_p.exists():
            return {"ok": False, "reply": f"Không tìm thấy: {raw}"}
        safe_paths.append(res_p)
    if not safe_paths:
        return {"ok": False, "reply": "Thiếu đường dẫn tệp/thư mục."}

    run = runner or _default_runner
    if act == "inspect":
        res = run([nb, "archive", "inspect", str(safe_paths[0]), "--json"], None, 20.0)
        if res.returncode != 0:
            return {"ok": False, "reply": f"Không xem được tệp nén: {(res.stderr or res.stdout).strip()[:200]}"}
        try:
            data = json.loads(res.stdout or "{}")
            entries = data.get("entries") or data.get("files") or []
            if isinstance(entries, list) and entries:
                preview = "\n".join(f"- `{e.get('name', e) if isinstance(e, dict) else e}`" for e in entries[:15])
                more = f"\n*(và {len(entries) - 15} mục khác)*" if len(entries) > 15 else ""
                return {"ok": True, "reply": f"**Bên trong `{safe_paths[0].name}` ({len(entries)} mục):**\n{preview}{more}", "actions": []}
        except ValueError:
            pass
        return {"ok": True, "reply": f"**Nội dung `{safe_paths[0].name}`:**\n```\n{res.stdout.strip()[:1800]}\n```", "actions": []}

    if act == "extract":
        src = safe_paths[0]
        dest_dir = _unique_dest_path(src.parent / f"{src.stem}-extracted")
        dest_dir.mkdir(parents=True, exist_ok=True)
        res = run([nb, "archive", "extract", "--dest", str(dest_dir), "--json", str(src)], None, 45.0)
        if res.returncode != 0:
            return {"ok": False, "reply": f"Giải nén thất bại: {(res.stderr or res.stdout).strip()[:200]}"}
        return {
            "ok": True,
            "path": str(dest_dir),
            "reply": f"Đã giải nén `{src.name}` vào thư mục **`{dest_dir.name}`**.",
            "actions": [{"kind": "open_folder", "label": "Mở thư mục giải nén", "path": str(dest_dir)}],
        }

    clean_fmt = "7z" if (fmt or "").strip().lower() == "7z" else "zip"
    first = safe_paths[0]
    out_arc = _unique_dest_path(first.parent / f"{first.stem}.{clean_fmt}")
    res = run([nb, "archive", "create", "--out", str(out_arc), "--format", clean_fmt, "--json", *(str(p) for p in safe_paths)], None, 45.0)
    if res.returncode != 0:
        return {"ok": False, "reply": f"Nén tệp thất bại: {(res.stderr or res.stdout).strip()[:200]}"}
    return {
        "ok": True,
        "path": str(out_arc),
        "reply": f"Đã tạo tệp nén **`{out_arc.name}`**.",
        "actions": [{"kind": "open_folder", "label": "Mở thư mục", "path": str(out_arc)}],
    }


def nidobox_drop_share(
    home_dir: Path | None,
    files: list[str] | None = None,
    status_only: bool = False,
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    home = home_dir or Path.home()
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "reply": "Chưa cài đặt `nidobox`."}
    if status_only or not files:
        run = runner or _default_runner
        res = run([nb, "drop", "status", "--json"], None, 5.0)
        return {"ok": res.returncode == 0, "reply": f"**Trạng thái NidoDrop LAN:** `{res.stdout.strip() or res.stderr.strip()}`", "actions": []}
    safe_files: list[str] = []
    for raw in files:
        ok_p, res_p, err_p = resolve_path_within_home(raw, home)
        if not ok_p or res_p is None:
            return {"ok": False, "reply": err_p}
        safe_files.append(str(res_p))
    if runner is None:
        _spawn_detached([nb, "--drop", *safe_files])
    return {
        "ok": True,
        "reply": f"Đã mở **NidoDrop (QR LAN)** để chia sẻ {len(safe_files)} tệp.",
        "actions": [{"kind": "open_app", "label": "Mở NidoBox", "command": "nidobox"}],
    }


def search_emails(
    query: str = "",
    limit: int = 10,
    himalaya_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return {"ok": False, "emails": [], "reply": "Chưa tìm thấy công cụ `himalaya` trên máy."}
    cmd = [him, "envelope", "list", "--folder", "INBOX", "--page-size", str(max(1, min(int(limit), 20))), "--output", "json"]
    q = _sanitize_header_value(query, 120)
    if q:
        cmd.append(q)
    res = run(cmd, None, 10.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        return {"ok": False, "emails": [], "reply": f"Không đọc được hộp thư: {err[:200]}"}
    try:
        parsed = json.loads(res.stdout or "[]")
    except ValueError:
        parsed = []
    if not isinstance(parsed, list):
        parsed = []
    emails: list[dict[str, str]] = []
    for item in parsed[:limit]:
        if not isinstance(item, dict):
            continue
        sender = item.get("from")
        sender_str = str(sender.get("name") or sender.get("addr") or "") if isinstance(sender, dict) else str(sender or "")
        emails.append(
            {
                "id": str(item.get("id") or ""),
                "subject": str(item.get("subject") or "(Không tiêu đề)"),
                "from": sender_str,
                "date": str(item.get("date") or ""),
            }
        )
    if not emails:
        return {"ok": True, "emails": [], "reply": "Không tìm thấy thư phù hợp." if q else "**Hộp thư đến:** Trống."}
    lines = [f"**Tìm thấy {len(emails)} thư (chỉ đọc):**"]
    for em in emails:
        lines.append(f"- `[#{em['id']}]` **{em['subject']}** — _{em['from'] or 'Ẩn'}_ ({em['date'][:16]})")
    return {"ok": True, "emails": emails, "reply": "\n".join(lines), "actions": []}


def read_email_message(
    msg_id: str,
    himalaya_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    clean_id = (msg_id or "").strip().lstrip("#")
    if not _MSG_ID_RE.fullmatch(clean_id):
        return {"ok": False, "text": "", "reply": "Mã ID thư không hợp lệ."}
    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return {"ok": False, "text": "", "reply": "Chưa tìm thấy công cụ `himalaya`."}
    run = runner or _default_runner
    res = run([him, "message", "read", clean_id, "--output", "plain"], None, 10.0)
    if res.returncode != 0:
        return {"ok": False, "text": "", "reply": f"Không đọc được thư #{clean_id}: {(res.stderr or res.stdout).strip()[:180]}"}
    body = (res.stdout or "")[:8000].strip()
    return {"ok": True, "text": body, "reply": f"**Nội dung thư #{clean_id}:**\n\n{body}"}


def _build_rfc5322_message(to: str, subject: str, body: str) -> tuple[bool, str, str]:
    clean_to = _sanitize_header_value(to, 180)
    clean_subj = _sanitize_header_value(subject, 200) or "(Không tiêu đề)"
    if not _EMAIL_ADDR_RE.fullmatch(clean_to):
        return False, "", f"Địa chỉ email người nhận không hợp lệ: {clean_to}"
    clean_body = (body or "").strip() or "(Nội dung trống)"
    raw = (
        f"To: {clean_to}\r\n"
        f"Subject: {clean_subj}\r\n"
        "Content-Type: text/plain; charset=UTF-8\r\n"
        "\r\n"
        f"{clean_body}\r\n"
    )
    return True, raw, ""


def save_email_draft(
    to: str,
    subject: str,
    body: str,
    himalaya_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Safely save a composed email into Drafts via Himalaya (never auto-sends)."""
    ok_msg, rfc_msg, err_msg = _build_rfc5322_message(to, subject, body)
    if not ok_msg:
        return {"ok": False, "reply": err_msg, "actions": []}
    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return {"ok": False, "reply": "Chưa tìm thấy `himalaya` để lưu vào thư mục Nháp (Drafts).", "actions": []}
    run = runner or _default_runner
    res = run([him, "message", "save", "--folder", "Drafts"], rfc_msg, 12.0)
    if res.returncode != 0:
        return {"ok": False, "reply": f"Không lưu được thư nháp (Drafts): {(res.stderr or res.stdout).strip()[:200]}", "actions": []}
    return {
        "ok": True,
        "reply": f"**Đã lưu thư nháp (Drafts)** gửi tới `{_sanitize_header_value(to)}` (tiêu đề: _{_sanitize_header_value(subject)}_). Bạn có thể mở **Geary** để kiểm tra trước khi gửi.",
        "actions": [{"kind": "open_app", "label": "Mở Geary", "command": "geary"}],
    }


def search_local_files(
    home_dir: Path | None,
    query: str = "",
    roots: list[str] | None = None,
    extensions: set[str] | None = None,
    days: int | None = None,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Fast on-demand local file search across user folders (0 MB idle indexer RAM)."""
    home = (home_dir or Path.home()).resolve()
    scan_dirs = resolve_all_user_scan_dirs(home, roots)

    folded_q = _fold_vi(query.strip())
    tokens = [t for t in folded_q.split() if len(t) >= 2] if folded_q else []
    min_mtime = (time.time() - days * 86400.0) if days else 0.0
    hits: list[dict[str, Any]] = []

    for root_dir in scan_dirs:
        base_depth = len(root_dir.parts)
        for cur_root, dirs, files in os.walk(root_dir, followlinks=False):
            cur_p = Path(cur_root)
            depth = len(cur_p.parts) - base_depth
            dirs[:] = [
                d
                for d in dirs
                if not d.startswith(".") and d not in {"node_modules", "__pycache__", ".git", ".venv"} and not (cur_p / d).is_symlink()
            ]
            if depth >= 4:
                dirs[:] = []
            for fname in files:
                if fname.startswith("."):
                    continue
                fp = cur_p / fname
                if fp.is_symlink():
                    continue
                if extensions and fp.suffix.lower() not in extensions:
                    continue
                try:
                    st = fp.stat()
                except OSError:
                    continue
                if min_mtime and st.st_mtime < min_mtime:
                    continue
                rel_folded = _fold_vi(str(fp.relative_to(home)))
                if tokens and not all(tok in rel_folded for tok in tokens):
                    continue
                hits.append(
                    {
                        "path": str(fp),
                        "name": fname,
                        "rel": str(fp.relative_to(home)),
                        "size": int(st.st_size),
                        "mtime": float(st.st_mtime),
                    }
                )
    hits.sort(key=lambda h: h["mtime"], reverse=True)
    return hits[: max(1, min(limit, 30))]


def extract_local_file_preview(
    home_dir: Path | None,
    file_path: str | Path,
    max_chars: int = MAX_FILE_PREVIEW_CHARS,
    nidooffice_bin: str | None = None,
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Read text content of a confined $HOME file safely on demand."""
    home = home_dir or Path.home()
    ok_p, safe_p, err_p = resolve_path_within_home(file_path, home)
    if not ok_p or safe_p is None or not safe_p.is_file():
        return {"ok": False, "path": str(file_path), "text": "", "error": err_p or "Không tìm thấy tệp."}
    ext = safe_p.suffix.lower()
    run = runner or _default_runner

    if ext in {".md", ".txt", ".csv", ".json", ".log", ".yaml", ".yml"}:
        try:
            txt = safe_p.read_text(encoding="utf-8", errors="replace")[:max_chars]
            return {"ok": True, "path": str(safe_p), "text": txt, "error": ""}
        except OSError as exc:
            return {"ok": False, "path": str(safe_p), "text": "", "error": str(exc)}

    if ext in {".docx", ".xlsx", ".pptx"}:
        office_bin = nidooffice_bin or os.environ.get("NIDOOFFICE_BIN") or shutil.which("nidooffice") or ("nidooffice" if runner is not None else "")
        if office_bin:
            res = run([office_bin, "read", str(safe_p), "--json"], None, 20.0)
            if res.returncode == 0:
                try:
                    data = json.loads(res.stdout or "{}")
                    detail = data.get("detail") if isinstance(data.get("detail"), dict) else {}
                    txt_out = str(data.get("text") or detail.get("text") or "")
                    return {"ok": True, "path": str(safe_p), "text": txt_out[:max_chars], "error": ""}
                except ValueError:
                    return {"ok": True, "path": str(safe_p), "text": res.stdout[:max_chars], "error": ""}

    if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        ocr_res = nidobox_ocr_text(home, safe_p, mode="auto", nidobox_bin=nidobox_bin, runner=runner)
        if ocr_res.get("ok"):
            return {"ok": True, "path": str(safe_p), "text": str(ocr_res.get("text") or "")[:max_chars], "error": ""}

    return {"ok": False, "path": str(safe_p), "text": "", "error": f"Không hỗ trợ trích xuất nhanh định dạng {ext}."}


def read_clipboard_text(runner: Callable[..., ActionExecResult] | None = None) -> tuple[bool, str]:
    """Read clipboard text once on-demand (Wayland wl-paste -> X11 xclip), never polls."""
    run = runner or _default_runner
    if os.environ.get("WAYLAND_DISPLAY") or runner is not None:
        wl_paste = shutil.which("wl-paste") if runner is None else "wl-paste"
        if wl_paste:
            res = run([wl_paste, "--no-newline"], None, 2.0)
            if res.returncode == 0 and res.stdout:
                return True, res.stdout[:MAX_CLIPBOARD_CHARS]
    xclip = shutil.which("xclip") if runner is None else "xclip"
    if xclip:
        res = run([xclip, "-o", "-selection", "clipboard"], None, 2.0)
        if res.returncode == 0 and res.stdout:
            return True, res.stdout[:MAX_CLIPBOARD_CHARS]
    return False, ""


def write_clipboard_text(text: str, runner: Callable[..., ActionExecResult] | None = None) -> bool:
    run = runner or _default_runner
    if os.environ.get("WAYLAND_DISPLAY") or runner is not None:
        wl_copy = shutil.which("wl-copy") if runner is None else "wl-copy"
        if wl_copy:
            res = run([wl_copy], text, 2.0)
            if res.returncode == 0:
                return True
    xclip = shutil.which("xclip") if runner is None else "xclip"
    if xclip:
        res = run([xclip, "-i", "-selection", "clipboard"], text, 2.0)
        return res.returncode == 0
    return False


# =====================================================================
# PACKAGE 3: 1-CLICK SAFE CONFIRMATION & UNDO ENGINE
# =====================================================================

def _pending_actions_file(home_dir: Path | None = None) -> Path:
    return (home_dir or Path.home()) / ".local" / "state" / "nido-hub" / "pending-actions.json"


def _undo_manifests_file(home_dir: Path | None = None) -> Path:
    return (home_dir or Path.home()) / ".local" / "state" / "nido-hub" / "undo-manifests.json"


def _categorize_filename(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for cat_name, exts in _ORGANIZE_CATEGORIES:
        if ext in exts:
            return cat_name
    return "Khác"


def plan_organize_folder(home_dir: Path | None, folder_name: str = "Downloads") -> dict[str, Any]:
    """Dry-run plan organizing top-level non-hidden regular files into typed subfolders."""
    home = (home_dir or Path.home()).resolve()
    key = re.sub(r"\s+", " ", (folder_name or "Downloads").strip().lower())
    canon_kind = ALLOWED_ORGANIZE_FOLDERS.get(key)
    if canon_kind is None:
        return {"ok": False, "moves": [], "summary": "Chỉ hỗ trợ sắp xếp thư mục Tải về (Downloads), Màn hình nền (Desktop) hoặc Tài liệu (Documents)."}
    target_dir, rel_name = resolve_xdg_user_dir(home, canon_kind)
    target_dir = target_dir.resolve()
    if not target_dir.is_relative_to(home) or not target_dir.is_dir():
        return {"ok": False, "moves": [], "summary": f"Thư mục `~/{rel_name}` chưa tồn tại."}

    moves: list[dict[str, str]] = []
    counts_by_cat: dict[str, int] = {}
    planned_dests: set[Path] = set()

    for item in sorted(target_dir.iterdir(), key=lambda p: p.name.lower()):
        if item.name.startswith(".") or item.is_symlink() or not item.is_file():
            continue
        if item.suffix.lower() in _ACTIVE_TEMP_EXTS:
            continue
        cat = _categorize_filename(item.name)
        cat_dir = target_dir / cat
        dest = cat_dir / item.name
        while dest.exists() or dest in planned_dests:
            dest = cat_dir / f"{dest.stem}-2{dest.suffix}"
        planned_dests.add(dest)
        moves.append({"src": str(item), "dst": str(dest), "category": cat})
        counts_by_cat[cat] = counts_by_cat.get(cat, 0) + 1

    if not moves:
        return {"ok": True, "folder": rel_name, "targetDir": str(target_dir), "moves": [], "summary": f"Thư mục **`~/{rel_name}`** đã gọn gàng, không có tệp lẻ cần sắp xếp."}

    lines = [f"**Xem trước sắp xếp `~/{rel_name}` ({len(moves)} tệp, không xóa tệp):**"]
    for cat, cnt in sorted(counts_by_cat.items()):
        lines.append(f"- `{cat}/`: {cnt} tệp")
    return {
        "ok": True,
        "folder": rel_name,
        "targetDir": str(target_dir),
        "moves": moves,
        "summary": "\n".join(lines),
    }


def stage_pending_action(
    home_dir: Path | None,
    kind: str,
    title: str,
    summary: str,
    payload: dict[str, Any],
    destructive: bool = False,
    confirm_label: str = "Xác nhận thực hiện",
) -> dict[str, Any]:
    """Persist a single-use 15-minute confirmation token cleanly."""
    clean_kind = (kind or "").strip().lower()
    if clean_kind not in {"organize_folder", "send_email", "system_power", "system_update"}:
        raise ValueError(f"Unsupported pending action kind: {kind}")
    home = home_dir or Path.home()
    pfile = _pending_actions_file(home)
    now_ts = time.time()
    existing = _read_json(pfile, [])
    entries = [
        e
        for e in (existing if isinstance(existing, list) else [])
        if isinstance(e, dict) and e.get("status") == "pending" and (now_ts - float(e.get("createdTs") or 0)) <= PENDING_TTL_SECONDS
    ][-(MAX_PENDING_ACTIONS - 1) :]

    token = uuid.uuid4().hex[:12]
    record = {
        "token": token,
        "kind": clean_kind,
        "title": title.strip(),
        "summary": summary.strip(),
        "payload": dict(payload),
        "destructive": bool(destructive),
        "status": "pending",
        "createdTs": now_ts,
    }
    entries.append(record)
    _atomic_write_json(pfile, entries, mode=0o600)
    return {
        "kind": "pending_confirm",
        "token": token,
        "actionKind": clean_kind,
        "title": record["title"],
        "summary": record["summary"],
        "destructive": bool(destructive),
        "confirmLabel": confirm_label,
        "path": "",
    }


def confirm_pending_action(
    home_dir: Path | None,
    token: str,
    himalaya_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Verify single-use, non-expired confirmation token and execute allowlisted action safely."""
    home = (home_dir or Path.home()).resolve()
    pfile = _pending_actions_file(home)
    entries = _read_json(pfile, [])
    if not isinstance(entries, list):
        return {"ok": False, "message": "Không tìm thấy yêu cầu chờ xác nhận."}

    target_idx = next((i for i, e in enumerate(entries) if isinstance(e, dict) and e.get("token") == token), -1)
    if target_idx == -1:
        return {"ok": False, "message": "Yêu cầu xác nhận không tồn tại hoặc đã được dọn dẹp."}

    rec = dict(entries[target_idx])
    if rec.get("status") != "pending":
        return {"ok": False, "message": "Thao tác này đã được thực hiện hoặc đã hủy trước đó."}
    if (time.time() - float(rec.get("createdTs") or 0)) > PENDING_TTL_SECONDS:
        rec["status"] = "expired"
        entries[target_idx] = rec
        _atomic_write_json(pfile, entries, mode=0o600)
        return {"ok": False, "message": "Yêu cầu xác nhận đã hết hạn (quá 15 phút)."}

    # Consume token immediately before side effect to prevent double-click replay
    rec["status"] = "executed"
    entries[target_idx] = rec
    _atomic_write_json(pfile, entries, mode=0o600)

    kind = str(rec.get("kind") or "")
    payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}

    if kind == "organize_folder":
        moves = list(payload.get("moves") or [])
        executed: list[dict[str, str]] = []
        created_dirs: set[str] = set()
        for mv in moves:
            ok_s, src_p, _ = resolve_path_within_home(mv.get("src", ""), home)
            ok_d, dst_p, _ = resolve_path_within_home(mv.get("dst", ""), home)
            if not (ok_s and ok_d and src_p and dst_p) or not src_p.is_file():
                continue
            if not dst_p.parent.exists():
                dst_p.parent.mkdir(parents=True, exist_ok=True)
                created_dirs.add(str(dst_p.parent))
            final_dst = _unique_dest_path(dst_p)
            shutil.move(str(src_p), str(final_dst))
            executed.append({"src": str(src_p), "dst": str(final_dst)})
        undo_id = uuid.uuid4().hex[:10]
        ufile = _undo_manifests_file(home)
        u_list = _read_json(ufile, [])
        if not isinstance(u_list, list):
            u_list = []
        u_list.append({"undoId": undo_id, "createdTs": time.time(), "moves": executed, "createdDirs": sorted(created_dirs)})
        _atomic_write_json(ufile, u_list[-MAX_UNDO_MANIFESTS:], mode=0o600)
        return {
            "ok": True,
            "movedCount": len(executed),
            "undoId": undo_id if executed else "",
            "message": f"Đã sắp xếp **{len(executed)} tệp** gọn gàng (có thể Hoàn tác).",
        }

    if kind == "send_email":
        to = str(payload.get("to") or "")
        subject = str(payload.get("subject") or "")
        body = str(payload.get("body") or "")
        ok_msg, rfc_msg, err_msg = _build_rfc5322_message(to, subject, body)
        if not ok_msg:
            return {"ok": False, "message": err_msg}
        him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
        if not him:
            return {"ok": False, "message": "Chưa tìm thấy `himalaya` để gửi thư."}
        run = runner or _default_runner
        res = run([him, "message", "send"], rfc_msg, 15.0)
        if res.returncode != 0:
            return {"ok": False, "message": f"Gửi email thất bại: {(res.stderr or res.stdout).strip()[:200]}"}
        return {"ok": True, "message": f"Đã gửi email tới `{_sanitize_header_value(to)}`."}

    if kind == "system_power":
        verb = str(payload.get("verb") or "").strip().lower()
        if verb not in {"suspend", "reboot", "poweroff"}:
            return {"ok": False, "message": f"Lệnh nguồn không hợp lệ: {verb}"}
        run = runner or _default_runner
        systemctl = shutil.which("systemctl") if runner is None else "systemctl"
        if not systemctl:
            return {"ok": False, "message": "Không tìm thấy `systemctl`."}
        res = run([systemctl, verb], None, 6.0)
        if res.returncode != 0:
            return {"ok": False, "message": f"Không thực hiện được `{verb}`: {(res.stderr or res.stdout).strip()[:160]}"}
        return {"ok": True, "message": f"Đang thực hiện lệnh hệ thống (`{verb}`)..."}

    if kind == "system_update":
        return {"ok": True, "openTab": "apps", "message": "Đang chuyển sang tab **Ứng dụng** để cập nhật an toàn."}

    return {"ok": False, "message": "Loại thao tác không được hỗ trợ."}


def cancel_pending_action(home_dir: Path | None, token: str) -> bool:
    home = home_dir or Path.home()
    pfile = _pending_actions_file(home)
    entries = _read_json(pfile, [])
    if not isinstance(entries, list):
        return False
    changed = False
    for e in entries:
        if isinstance(e, dict) and e.get("token") == token and e.get("status") == "pending":
            e["status"] = "cancelled"
            changed = True
    if changed:
        _atomic_write_json(pfile, entries, mode=0o600)
    return changed


def undo_organize_folder(home_dir: Path | None, undo_id: str) -> dict[str, Any]:
    """Restore moved files from a saved organize-folder undo manifest without overwriting."""
    home = (home_dir or Path.home()).resolve()
    ufile = _undo_manifests_file(home)
    manifests = _read_json(ufile, [])
    if not isinstance(manifests, list):
        return {"ok": False, "message": "Không tìm thấy lịch sử hoàn tác."}
    idx = next((i for i, m in enumerate(manifests) if isinstance(m, dict) and m.get("undoId") == undo_id), -1)
    if idx == -1:
        return {"ok": False, "message": "Mã hoàn tác không tồn tại hoặc đã dùng."}
    man = manifests.pop(idx)
    restored = 0
    for mv in reversed(list(man.get("moves") or [])):
        ok_d, dst_p, _ = resolve_path_within_home(mv.get("dst", ""), home)
        ok_s, src_p, _ = resolve_path_within_home(mv.get("src", ""), home)
        if not (ok_d and ok_s and dst_p and src_p) or not dst_p.is_file():
            continue
        target = _unique_dest_path(src_p)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst_p), str(target))
        restored += 1
    for d_str in man.get("createdDirs") or []:
        ok_c, dir_p, _ = resolve_path_within_home(d_str, home)
        if ok_c and dir_p and dir_p.is_dir():
            try:
                dir_p.rmdir()
            except OSError:
                pass
    _atomic_write_json(ufile, manifests, mode=0o600)
    return {"ok": True, "restoredCount": restored, "message": f"Đã hoàn tác và khôi phục **{restored} tệp** về vị trí cũ."}


def check_system_updates_preview(runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    """Read-only APT upgrade simulation preview."""
    run = runner or _default_runner
    apt_bin = shutil.which("apt-get") if runner is None else "apt-get"
    if not apt_bin:
        return {"ok": False, "count": 0, "packages": [], "summary": "Chưa tìm thấy `apt-get`."}
    res = run([apt_bin, "-s", "-o", "Debug::NoLocking=true", "upgrade"], None, 12.0)
    pkgs: list[str] = []
    for line in (res.stdout or "").splitlines():
        s = line.strip()
        if s.startswith("Inst "):
            parts = s.split()
            if len(parts) >= 2:
                pkgs.append(parts[1])
    if not pkgs:
        return {"ok": True, "count": 0, "packages": [], "summary": "**Hệ thống đã cập nhật mới nhất** (0 gói cần nâng cấp)."}
    sample = ", ".join(pkgs[:8]) + (f" (+{len(pkgs) - 8} gói khác)" if len(pkgs) > 8 else "")
    return {
        "ok": True,
        "count": len(pkgs),
        "packages": pkgs,
        "summary": f"Phát hiện **{len(pkgs)} gói** có bản cập nhật mới: `{sample}`.",
    }
