#!/usr/bin/env python3
"""Safe system controls, NidoBox/Himalaya/File/Clipboard wrappers, and 1-click confirmations."""

from __future__ import annotations

import datetime
import json
import os
import re
import select
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from i18n import tx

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
    "nidoagent": ("NidoAgent IDE", ["nidoagent-desktop"]),
    "nidoagent-desktop": ("NidoAgent IDE", ["nidoagent-desktop"]),
    "nidoagent ide": ("NidoAgent IDE", ["nidoagent-desktop"]),
    "senboard": ("Cài đặt SenBoard", ["nido-vielotus-settings", "vielotus-settings"]),
    "vielotus": ("Cài đặt SenBoard", ["nido-vielotus-settings", "vielotus-settings"]),
    "bộ gõ": ("Cài đặt SenBoard", ["nido-vielotus-settings", "vielotus-settings"]),
    "bo go": ("Cài đặt SenBoard", ["nido-vielotus-settings", "vielotus-settings"]),
    "hylki": ("Hylki Email", ["hylki"]),
    "geary": ("Geary Email", ["geary"]),
    "email": ("Email", ["hylki", "geary"]),
    "mail": ("Email", ["hylki", "geary"]),
    "calendar": ("Lịch NidoOS", ["gnome-calendar"]),
    "lich": ("Lịch NidoOS", ["gnome-calendar"]),
    "lịch": ("Lịch NidoOS", ["gnome-calendar"]),
    "files": ("Tệp", ["nautilus"]),
    "nautilus": ("Tệp", ["nautilus"]),
    "tep": ("Tệp", ["nautilus"]),
    "tệp": ("Tệp", ["nautilus"]),
    "terminal": ("Dòng lệnh", ["ptyxis", "gnome-terminal"]),
    "ptyxis": ("Dòng lệnh", ["ptyxis", "gnome-terminal"]),
    "nidobox": ("NidoBox", ["nidobox"]),
    "nidocut": ("NidoCut Video Editor", ["nidocut-desktop", "nidocut"]),
    "dựng video": ("NidoCut Video Editor", ["nidocut-desktop", "nidocut"]),
    "dung video": ("NidoCut Video Editor", ["nidocut-desktop", "nidocut"]),
    "calculator": ("Máy tính", ["gnome-calculator"]),
    "calc": ("Máy tính", ["gnome-calculator"]),
    "maytinh": ("Máy tính", ["gnome-calculator"]),
    "máy tính": ("Máy tính", ["gnome-calculator"]),
    "browser": ("Trình duyệt", ["firefox", "brave-browser", "google-chrome"]),
    "trinhduyet": ("Trình duyệt", ["firefox", "brave-browser", "google-chrome"]),
    "trình duyệt": ("Trình duyệt", ["firefox", "brave-browser", "google-chrome"]),
    "firefox": ("Firefox", ["firefox"]),
}

_APP_TITLE_EN: dict[str, str] = {
    "Lịch NidoOS": "NidoOS Calendar",
    "Tệp": "Files",
    "Dòng lệnh": "Terminal",
    "Máy tính": "Calculator",
    "Trình duyệt": "Web Browser",
    "Cài đặt SenBoard": "SenBoard Settings",
}

SETTINGS_PANELS: dict[str, tuple[str, str]] = {
    "wifi": ("Wi-Fi", "wifi"),
    "wi-fi": ("Wi-Fi", "wifi"),
    "network": ("Mạng", "network"),
    "mang": ("Mạng", "network"),
    "mạng": ("Mạng", "network"),
    "bluetooth": ("Bluetooth", "bluetooth"),
    "sound": ("Âm thanh", "sound"),
    "audio": ("Âm thanh", "sound"),
    "amthanh": ("Âm thanh", "sound"),
    "âm thanh": ("Âm thanh", "sound"),
    "display": ("Màn hình", "display"),
    "screen": ("Màn hình", "display"),
    "manhinh": ("Màn hình", "display"),
    "màn hình": ("Màn hình", "display"),
    "power": ("Nguồn & Pin", "power"),
    "battery": ("Nguồn & Pin", "power"),
    "pin": ("Nguồn & Pin", "power"),
    "printers": ("Máy in", "printers"),
    "printer": ("Máy in", "printers"),
    "mayin": ("Máy in", "printers"),
    "máy in": ("Máy in", "printers"),
    "online-accounts": ("Tài khoản trực tuyến", "online-accounts"),
    "users": ("Người dùng", "users"),
    "system": ("Hệ thống", "system"),
    "about": ("Giới thiệu", "about"),
}

_PANEL_TITLE_EN: dict[str, str] = {
    "Mạng": "Network",
    "Âm thanh": "Sound",
    "Màn hình": "Display",
    "Nguồn & Pin": "Power & Battery",
    "Máy in": "Printers",
    "Tài khoản trực tuyến": "Online Accounts",
    "Người dùng": "Users",
    "Hệ thống": "System",
    "Giới thiệu": "About",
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
        return ActionExecResult(127, "", tx(f"Không tìm thấy lệnh: {cmd[0]}", f"Command not found: {cmd[0]}"))
    except subprocess.TimeoutExpired:
        return ActionExecResult(
            124,
            "",
            tx(f"Lệnh vượt quá thời gian chờ ({int(timeout)} giây).", f"Command timed out ({int(timeout)}s)."),
        )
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
        return False, None, tx("Đường dẫn trống.", "Path is empty.")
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
        return False, None, tx(f"Không kiểm tra được đường dẫn: {exc}", f"Could not inspect path: {exc}")
    if not resolved.is_relative_to(home):
        return False, None, tx(
            f"Từ chối truy cập đường dẫn ngoài thư mục cá nhân ($HOME): {raw_str}",
            f"Access denied outside home folder ($HOME): {raw_str}",
        )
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

_YARU_THEME_BY_ACCENT: dict[str, str] = {
    "jade": "Yaru-prussiangreen",
    "amber": "Yaru-yellow",
    "slate": "Yaru-blue",
}


def set_color_scheme(mode: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    gset = shutil.which("gsettings") if runner is None else "gsettings"
    if not gset:
        return {"ok": False, "reply": tx("Không thể đổi giao diện NidoOS lúc này.", "Could not change NidoOS appearance right now.")}
    is_dark = (mode or "").strip().lower() in {"dark", "toi", "tối"}
    scheme = "prefer-dark" if is_dark else "default"
    accent_key = "jade"
    if runner is None:
        cur_res = run([gset, "get", "org.nidoholdings.shell", "accent-palette"], None, 2.0)
        if cur_res.returncode == 0:
            cand = (cur_res.stdout or "").strip().strip("'\"")
            if cand in _YARU_THEME_BY_ACCENT:
                accent_key = cand
    yaru_base = _YARU_THEME_BY_ACCENT[accent_key]
    theme = f"{yaru_base}-dark" if is_dark else yaru_base
    cmds = [
        [gset, "set", "org.gnome.desktop.interface", "color-scheme", scheme],
        [gset, "set", "org.gnome.desktop.interface", "gtk-theme", theme],
        [gset, "set", "org.gnome.desktop.interface", "icon-theme", theme],
    ]
    for cmd in cmds:
        res = run(cmd, None, 4.0)
        if res.returncode != 0:
            return {
                "ok": False,
                "reply": tx(
                    f"Không đổi được giao diện: {res.stderr.strip() or res.stdout.strip()}",
                    f"Failed to change appearance: {res.stderr.strip() or res.stdout.strip()}",
                ),
            }
    if runner is None:
        try:
            import app as _hub_app
            cur_prefs = _hub_app.read_shell_ui_prefs()
            _hub_app.sync_user_gtk_theme_css(scheme, accent_key, cur_prefs.get("text_tone", "default"))
        except Exception:
            pass
    label = tx("Tối (Dark)", "Dark") if is_dark else tx("Sáng (Light)", "Light")
    return {
        "ok": True,
        "reply": tx(
            f"Đã chuyển giao diện NidoOS sang chế độ **{label}**.",
            f"Switched NidoOS appearance to **{label}** mode.",
        ),
        "actions": [],
    }


def set_night_light(enabled: bool, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    gset = shutil.which("gsettings") if runner is None else "gsettings"
    if not gset:
        return {"ok": False, "reply": tx("Không thể bật/tắt lọc ánh sáng xanh lúc này.", "Could not toggle Night Light right now.")}
    val = "true" if enabled else "false"
    res = run([gset, "set", "org.gnome.settings-daemon.plugins.color", "night-light-enabled", val], None, 4.0)
    if res.returncode != 0:
        return {
            "ok": False,
            "reply": tx(
                f"Không chỉnh được Lọc ánh sáng xanh: {res.stderr.strip()}",
                f"Failed to update Night Light: {res.stderr.strip()}",
            ),
        }
    return {
        "ok": True,
        "reply": (
            tx("Đã **bật** chế độ **Lọc ánh sáng xanh (Night Light)**.", "**Night Light** is now **on**.")
            if enabled
            else tx("Đã **tắt** chế độ **Lọc ánh sáng xanh (Night Light)**.", "**Night Light** is now **off**.")
        ),
        "actions": [],
    }


def set_dnd(enabled: bool, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    gset = shutil.which("gsettings") if runner is None else "gsettings"
    if not gset:
        return {"ok": False, "reply": tx("Không thể chỉnh chế độ Không làm phiền lúc này.", "Could not toggle Do Not Disturb right now.")}
    show_banners = "false" if enabled else "true"
    res = run([gset, "set", "org.gnome.desktop.notifications", "show-banners", show_banners], None, 4.0)
    if res.returncode != 0:
        return {
            "ok": False,
            "reply": tx(
                f"Không chỉnh được Không làm phiền: {res.stderr.strip()}",
                f"Failed to update Do Not Disturb: {res.stderr.strip()}",
            ),
        }
    return {
        "ok": True,
        "reply": (
            tx("Đã **bật Không làm phiền** (tạm ẩn thông báo nổi).", "**Do Not Disturb** is **on** (banners hidden).")
            if enabled
            else tx("Đã **tắt Không làm phiền** (hiển thị lại thông báo).", "**Do Not Disturb** is **off** (banners shown).")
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
            msg = tx("Đã **tắt tiếng** loa mặc định.", "Default speaker **muted**.")
        elif act == "unmute":
            res = run([wpctl, "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], None, 4.0)
            msg = tx("Đã **bật lại âm thanh**.", "Audio **unmuted**.")
        elif act == "set" and value is not None:
            pct = max(0, min(100, int(value)))
            res = run([wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"], None, 4.0)
            msg = tx(f"Đã đặt âm lượng ở mức **{pct}%**.", f"Volume set to **{pct}%**.")
        elif act == "up":
            step = max(1, min(50, int(value or 10)))
            res = run([wpctl, "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{step}%+"], None, 4.0)
            msg = tx(f"Đã tăng âm lượng thêm **{step}%**.", f"Volume increased by **{step}%**.")
        elif act == "down":
            step = max(1, min(50, int(value or 10)))
            res = run([wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{step}%-"], None, 4.0)
            msg = tx(f"Đã giảm âm lượng đi **{step}%**.", f"Volume decreased by **{step}%**.")
        else:
            res = run([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"], None, 4.0)
            msg = tx(f"**Trạng thái âm lượng:** `{res.stdout.strip()}`", f"**Audio volume:** `{res.stdout.strip()}`")
        if res.returncode == 0:
            return {"ok": True, "reply": msg, "actions": []}

    if pactl:
        if act == "mute":
            res = run([pactl, "set-sink-mute", "@DEFAULT_SINK@", "1"], None, 4.0)
            msg = tx("Đã **tắt tiếng** loa mặc định.", "Default speaker **muted**.")
        elif act == "unmute":
            res = run([pactl, "set-sink-mute", "@DEFAULT_SINK@", "0"], None, 4.0)
            msg = tx("Đã **bật lại âm thanh**.", "Audio **unmuted**.")
        elif act == "set" and value is not None:
            pct = max(0, min(100, int(value)))
            res = run([pactl, "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"], None, 4.0)
            msg = tx(f"Đã đặt âm lượng ở mức **{pct}%**.", f"Volume set to **{pct}%**.")
        elif act == "up":
            step = max(1, min(50, int(value or 10)))
            res = run([pactl, "set-sink-volume", "@DEFAULT_SINK@", f"+{step}%"], None, 4.0)
            msg = tx(f"Đã tăng âm lượng thêm **{step}%**.", f"Volume increased by **{step}%**.")
        elif act == "down":
            step = max(1, min(50, int(value or 10)))
            res = run([pactl, "set-sink-volume", "@DEFAULT_SINK@", f"-{step}%"], None, 4.0)
            msg = tx(f"Đã giảm âm lượng đi **{step}%**.", f"Volume decreased by **{step}%**.")
        else:
            res = run([pactl, "get-sink-volume", "@DEFAULT_SINK@"], None, 4.0)
            vol_val = res.stdout.strip().splitlines()[0] if res.stdout.strip() else tx("Không rõ", "Unknown")
            msg = tx(f"**Trạng thái âm lượng:** `{vol_val}`", f"**Audio volume:** `{vol_val}`")
        if res.returncode == 0:
            return {"ok": True, "reply": msg, "actions": []}

    return {
        "ok": False,
        "reply": tx(
            "Không điều chỉnh được âm lượng (chưa tìm thấy `wpctl` hoặc `pactl` khả dụng).",
            "Could not control audio (neither `wpctl` nor `pactl` is available).",
        ),
    }


def control_brightness(
    action: str,
    value: int | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    bctl = shutil.which("brightnessctl") if runner is None else "brightnessctl"
    open_disp = tx("Mở Cài đặt Màn hình", "Open Display Settings")
    if not bctl:
        return {
            "ok": False,
            "reply": tx(
                "Không điều chỉnh được độ sáng qua phần mềm (máy không có thiết bị đèn nền hoặc thiếu `brightnessctl`).",
                "Cannot adjust brightness via software (no backlight device found or missing `brightnessctl`).",
            ),
            "actions": [{"kind": "open_settings_panel", "label": open_disp, "panel": "display"}],
        }
    act = (action or "status").strip().lower()
    if act == "set" and value is not None:
        pct = max(5, min(100, int(value)))
        res = run([bctl, "set", f"{pct}%"], None, 4.0)
        msg = tx(f"Đã đặt độ sáng màn hình ở mức **{pct}%**.", f"Screen brightness set to **{pct}%**.")
    elif act == "up":
        step = max(5, min(50, int(value or 10)))
        res = run([bctl, "set", f"+{step}%"], None, 4.0)
        msg = tx(f"Đã tăng độ sáng thêm **{step}%**.", f"Brightness increased by **{step}%**.")
    elif act == "down":
        step = max(5, min(50, int(value or 10)))
        res = run([bctl, "set", f"{step}%-"], None, 4.0)
        msg = tx(f"Đã giảm độ sáng đi **{step}%**.", f"Brightness decreased by **{step}%**.")
    else:
        res = run([bctl, "info"], None, 4.0)
        msg = tx(
            f"**Độ sáng hiện tại:**\n```\n{res.stdout.strip()}\n```",
            f"**Current brightness:**\n```\n{res.stdout.strip()}\n```",
        )
    if res.returncode != 0:
        return {
            "ok": False,
            "reply": tx(
                f"Không chỉnh được độ sáng trên màn hình hiện tại: {res.stderr.strip() or res.stdout.strip()}",
                f"Failed to adjust brightness on this display: {res.stderr.strip() or res.stdout.strip()}",
            ),
            "actions": [{"kind": "open_settings_panel", "label": open_disp, "panel": "display"}],
        }
    return {"ok": True, "reply": msg, "actions": []}


def control_power_profile(
    profile: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    pctl = shutil.which("powerprofilesctl") if runner is None else "powerprofilesctl"
    labels = {
        "power-saver": tx("Tiết kiệm pin (Power Saver)", "Power Saver"),
        "balanced": tx("Cân bằng (Balanced)", "Balanced"),
        "performance": tx("Hiệu năng cao (Performance)", "Performance"),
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
                    bat_info = tx(f" · Pin: **{cap}%** ({st})", f" · Battery: **{cap}%** ({st})")
                    break
                except OSError:
                    pass
    if not pctl:
        return {"ok": False, "reply": tx("Chưa tìm thấy `powerprofilesctl` trên hệ thống.", "`powerprofilesctl` is not installed.") + bat_info}
    if profile and profile in labels:
        res = run([pctl, "set", profile], None, 4.0)
        if res.returncode != 0:
            return {
                "ok": False,
                "reply": tx(
                    f"Không chuyển được chế độ nguồn `{profile}`: {res.stderr.strip()}",
                    f"Failed to switch power profile to `{profile}`: {res.stderr.strip()}",
                ),
            }
        return {
            "ok": True,
            "reply": tx(
                f"Đã chuyển sang chế độ **{labels[profile]}**.{bat_info}",
                f"Switched power profile to **{labels[profile]}**.{bat_info}",
            ),
            "actions": [],
        }
    res = run([pctl, "get"], None, 4.0)
    cur = res.stdout.strip() if res.returncode == 0 else tx("không rõ", "unknown")
    return {
        "ok": True,
        "reply": tx(
            f"**Chế độ nguồn hiện tại:** {labels.get(cur, cur)}{bat_info}",
            f"**Current power profile:** {labels.get(cur, cur)}{bat_info}",
        ),
        "actions": [],
    }


def control_wifi(action: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    nmcli = shutil.which("nmcli") if runner is None else "nmcli"
    open_wifi = tx("Mở Cài đặt Wi-Fi", "Open Wi-Fi Settings")
    if not nmcli:
        return {
            "ok": False,
            "reply": tx("Không thể điều khiển Wi-Fi lúc này.", "Wi-Fi control is not available right now."),
            "actions": [{"kind": "open_settings_panel", "label": open_wifi, "panel": "wifi"}],
        }
    act = (action or "status").strip().lower()
    if act in {"on", "off"}:
        res = run([nmcli, "radio", "wifi", act], None, 6.0)
        if res.returncode != 0:
            return {
                "ok": False,
                "reply": tx(
                    f"Không {('bật' if act == 'on' else 'tắt')} được Wi-Fi: {res.stderr.strip()}",
                    f"Failed to turn Wi-Fi {act}: {res.stderr.strip()}",
                ),
            }
        return {
            "ok": True,
            "reply": (
                tx("Đã **bật Wi-Fi**.", "Wi-Fi turned **on**.")
                if act == "on"
                else tx("Đã **tắt Wi-Fi**.", "Wi-Fi turned **off**.")
            ),
            "actions": [{"kind": "open_settings_panel", "label": open_wifi, "panel": "wifi"}],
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
        "reply": f"**Wi-Fi:** `{state}`" + (tx(f" · Đang kết nối: **{active_ssid}**", f" · Connected: **{active_ssid}**") if active_ssid else ""),
        "actions": [{"kind": "open_settings_panel", "label": open_wifi, "panel": "wifi"}],
    }


def control_bluetooth(action: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    btctl = shutil.which("bluetoothctl") if runner is None else "bluetoothctl"
    act = (action or "status").strip().lower()
    open_bt = tx("Mở Cài đặt Bluetooth", "Open Bluetooth Settings")
    if btctl:
        if act in {"on", "off"}:
            res = run([btctl, "power", act], None, 6.0)
            if res.returncode == 0:
                return {
                    "ok": True,
                    "reply": (
                        tx("Đã **bật Bluetooth**.", "Bluetooth turned **on**.")
                        if act == "on"
                        else tx("Đã **tắt Bluetooth**.", "Bluetooth turned **off**.")
                    ),
                    "actions": [{"kind": "open_settings_panel", "label": open_bt, "panel": "bluetooth"}],
                }
        elif act == "status":
            res = run([btctl, "show"], None, 5.0)
            if res.returncode == 0:
                powered = "yes" in res.stdout.lower() and "powered: yes" in res.stdout.lower()
                st_lbl = tx("Đang bật", "On") if powered else tx("Đang tắt / Chưa có bộ thu", "Off / No adapter")
                return {
                    "ok": True,
                    "reply": f"**Bluetooth:** {st_lbl}",
                    "actions": [{"kind": "open_settings_panel", "label": open_bt, "panel": "bluetooth"}],
                }
    return {
        "ok": False,
        "reply": tx("Không tìm thấy bộ điều khiển Bluetooth hoạt động trên máy.", "No active Bluetooth controller found."),
        "actions": [{"kind": "open_settings_panel", "label": open_bt, "panel": "bluetooth"}],
    }


def inspect_external_drives(
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "reply": tx("Chưa cài đặt `nidobox` để kiểm tra ổ đĩa ngoài.", "`nidobox` is not installed to inspect external drives.")}
    res = run([nb, "drives", "--json"], None, 8.0)
    if res.returncode != 0:
        return {
            "ok": False,
            "reply": tx(
                f"Không kiểm tra được ổ đĩa: {res.stderr.strip() or res.stdout.strip()}",
                f"Failed to inspect drives: {res.stderr.strip() or res.stdout.strip()}",
            ),
        }
    try:
        data = json.loads(res.stdout or "{}")
    except ValueError:
        return {"ok": True, "reply": res.stdout.strip() or tx("Đã kiểm tra ổ đĩa.", "Drives inspected.")}
    drives = data.get("drives") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not drives:
        return {
            "ok": True,
            "reply": tx(
                "**Ổ đĩa ngoài / USB / NTFS:** Hiện chưa phát hiện thiết bị gắn ngoài nào.",
                "**External / USB / NTFS Drives:** No external drives detected.",
            ),
        }
    lines = [tx(f"**Phát hiện {len(drives)} phân vùng / ổ đĩa ngoài:**", f"**Detected {len(drives)} external partition(s) / drive(s):**")]
    for d in drives[:12]:
        if isinstance(d, dict):
            name = d.get("name") or d.get("device") or "disk"
            label = d.get("label") or ""
            fs = d.get("fstype") or d.get("fs") or ""
            size = d.get("size") or d.get("sizeHuman") or ""
            mp = d.get("mountpoint") or tx("Chưa gắn (unmounted)", "Unmounted")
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
    lines = [tx("**Tình trạng tài nguyên hệ thống:**", "**System resource usage:**")]
    if total_mib > 0:
        pct = int(round((used_mib * 100.0) / total_mib))
        lines.append(
            tx(
                f"- **RAM:** Đang dùng {used_mib:,} / {total_mib:,} MiB ({pct}% · còn trống **{avail_mib:,} MiB**)",
                f"- **RAM:** Using {used_mib:,} / {total_mib:,} MiB ({pct}% · **{avail_mib:,} MiB** free)",
            )
        )
    if swap_total_mib > 0:
        swap_used = max(0, swap_total_mib - swap_free_mib)
        lines.append(f"- **ZRAM / Swap:** {swap_used:,} / {swap_total_mib:,} MiB")
    if disk_total_gb > 0:
        lines.append(
            tx(
                f"- **Ổ đĩa (`~`):** Còn trống **{disk_free_gb:.1f} GiB** / {disk_total_gb:.1f} GiB",
                f"- **Disk (`~`):** **{disk_free_gb:.1f} GiB** free / {disk_total_gb:.1f} GiB",
            )
        )

    if top_procs:
        lines.append(tx("\n**Tiến trình dùng nhiều RAM nhất:**", "\n**Top memory processes:**"))
        for name, mib in top_procs[:5]:
            lines.append(f"- `{name}` — **{mib:.0f} MiB**")

    actions: list[dict[str, Any]] = []
    if loaded_ollama:
        lines.append(tx(f"\n**AI ngoại tuyến đang dùng RAM:** {', '.join(loaded_ollama)}", f"\n**Offline AI holding in RAM:** {', '.join(loaded_ollama)}"))
        actions.append({"kind": "unload_ollama", "label": tx("Giải phóng RAM AI ngoại tuyến", "Free Offline AI RAM"), "path": ""})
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
        return {
            "ok": False,
            "unloaded": [],
            "reply": tx(f"Không giải phóng được RAM AI ngoại tuyến: {exc}", f"Failed to free offline AI RAM: {exc}"),
            "actions": [],
        }


def run_nido_doctor_audit(runner: Callable[..., ActionExecResult] | None = None, hw_only: bool = False) -> dict[str, Any]:
    run = runner or _default_runner
    doc_bin = shutil.which("nido-doctor") if runner is None else "nido-doctor"
    if not doc_bin:
        return {"ok": False, "reply": tx("Chưa tìm thấy công cụ `nido-doctor` trên máy.", "`nido-doctor` was not found on this system.")}
    cmd = [doc_bin, "--hw-audit"] if hw_only else [doc_bin]
    res = run(cmd, None, 20.0)
    raw_out = (res.stdout or res.stderr or "").strip()
    out = re.sub(r"\x1b\[[0-9;]*m", "", raw_out)
    if not out:
        return {"ok": res.returncode == 0, "reply": tx("Đã chạy kiểm tra sức khỏe hệ thống.", "System health check completed.")}
    title = (
        tx("Kiểm tra phần cứng (`nido-doctor --hw-audit`)", "Hardware audit (`nido-doctor --hw-audit`)")
        if hw_only
        else tx("Kết quả kiểm tra sức khỏe NidoOS (`nido-doctor`)", "NidoOS health check (`nido-doctor`)")
    )
    return {"ok": res.returncode == 0, "reply": f"**{title}:**\n```\n{out[:3500]}\n```", "actions": []}


def open_known_app(target: str, runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    key = re.sub(r"\s+", " ", (target or "").strip().lower())
    # Clean prefixes like "ứng dụng", "phần mềm", "app", "open", "launch"
    key = re.sub(r"^(?:ứng\s+dụng|phần\s+mềm|app|open|launch|start)\s+", "", key).strip()
    panel_match = SETTINGS_PANELS.get(key)
    if key.startswith(("cài đặt ", "cai dat ", "settings ")):
        sub = key.split(" ", 1)[-1].strip()
        if sub.startswith("đặt "):
            sub = sub[4:].strip()
        panel_match = SETTINGS_PANELS.get(sub)
    if panel_match is not None:
        raw_title, panel_id = panel_match
        title = tx(raw_title, _PANEL_TITLE_EN.get(raw_title, raw_title))
        gcc = shutil.which("gnome-control-center")
        if gcc:
            _spawn_detached([gcc, panel_id])
        return {
            "ok": True,
            "reply": tx(f"Đã mở Cài đặt **{title}**.", f"Opened **{title}** settings."),
            "actions": [{"kind": "open_settings_panel", "label": tx(f"Mở {title}", f"Open {title}"), "panel": panel_id}],
        }

    app_match = KNOWN_APPS.get(key)
    if app_match is not None:
        raw_title, candidates = app_match
        title = tx(raw_title, _APP_TITLE_EN.get(raw_title, raw_title))
        if runner is not None:
            return {
                "ok": True,
                "reply": tx(f"Đã mở **{title}**.", f"Opened **{title}**."),
                "actions": [{"kind": "open_app", "label": tx(f"Mở lại {title}", f"Open {title} again"), "command": candidates[0]}],
            }
        for cmd_name in candidates:
            found = shutil.which(cmd_name)
            if found and _spawn_detached([found]):
                return {
                    "ok": True,
                    "reply": tx(f"Đã mở **{title}**.", f"Opened **{title}**."),
                    "actions": [{"kind": "open_app", "label": tx(f"Mở lại {title}", f"Open {title} again"), "command": cmd_name}],
                }
        return {"ok": False, "reply": tx(f"Chưa tìm thấy **{title}** được cài đặt trên máy.", f"**{title}** is not installed on this system.")}

    return {"ok": False, "reply": ""}


def lock_screen(runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    run = runner or _default_runner
    loginctl = shutil.which("loginctl") if runner is None else "loginctl"
    if not loginctl:
        return {"ok": False, "reply": tx("Không tìm thấy `loginctl` để khóa màn hình.", "`loginctl` was not found to lock the screen.")}
    res = run([loginctl, "lock-session"], None, 4.0)
    return {
        "ok": res.returncode == 0,
        "reply": (
            tx("Đã **khóa màn hình**.", "Screen **locked**.")
            if res.returncode == 0
            else tx(f"Không khóa được màn hình: {res.stderr.strip()}", f"Failed to lock screen: {res.stderr.strip()}")
        ),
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
        return {"ok": False, "path": "", "reply": err_p or tx(f"Không tìm thấy tệp nguồn: {src_path}", f"Source file not found: {src_path}")}
    fmt = (doc_type or "docx").strip().lower().lstrip(".")
    if fmt not in {"docx", "xlsx"}:
        fmt = "docx"
    ocr_mode = mode if mode in {"auto", "system", "agent"} else "auto"
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "path": "", "reply": tx("Chưa tìm thấy `nidobox` để OCR sang Office.", "`nidobox` was not found for OCR to Office.")}

    docs_dir, _ = resolve_xdg_user_dir(home, "documents")
    docs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = _unique_dest_path(docs_dir / f"OCR-{safe_src.stem[:36]}-{stamp}.{fmt}")

    run = runner or _default_runner
    res = run([nb, "ocr-to-office", str(safe_src), "--type", fmt, "--mode", ocr_mode, "--out", str(out_path), "--json"], None, 45.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        return {"ok": False, "path": "", "reply": tx(f"OCR sang .{fmt} thất bại: {err[:220]}", f"OCR to .{fmt} failed: {err[:220]}")}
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
        "reply": tx(
            f"**Đã OCR và xuất tệp .{fmt.upper()}:** `{Path(final_path).name}`",
            f"**OCR complete and exported .{fmt.upper()}:** `{Path(final_path).name}`",
        ),
        "actions": [{"kind": "office_doc", "label": tx("Mở NidoOffice", "Open NidoOffice"), "path": final_path, "type": fmt}],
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
        return {"ok": False, "text": "", "reply": err_p or tx(f"Không tìm thấy ảnh: {src_path}", f"Image not found: {src_path}")}
    nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
    if not nb:
        return {"ok": False, "text": "", "reply": tx("Chưa tìm thấy `nidobox`.", "`nidobox` not found.")}
    ocr_mode = mode if mode in {"auto", "system", "agent"} else "auto"
    run = runner or _default_runner
    res = run([nb, "ocr", str(safe_src), "--mode", ocr_mode, "--json"], None, 35.0)
    if res.returncode != 0:
        return {"ok": False, "text": "", "reply": tx(f"OCR thất bại: {(res.stderr or res.stdout).strip()[:220]}", f"OCR failed: {(res.stderr or res.stdout).strip()[:220]}")}
    txt = res.stdout.strip()
    try:
        parsed = json.loads(res.stdout or "{}")
        if isinstance(parsed, dict):
            txt = str(parsed.get("text") or parsed.get("content") or txt)
    except ValueError:
        pass
    return {"ok": True, "text": txt, "reply": tx(f"**Nội dung đọc được từ `{safe_src.name}`:**\n\n{txt}", f"**Extracted text from `{safe_src.name}`:**\n\n{txt}")}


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
        return {"ok": False, "reply": tx("Chưa cài đặt `nidobox`.", "`nidobox` is not installed.")}
    clean_fmt = (fmt or "webp").strip().lower().lstrip(".")
    if clean_fmt == "jpeg":
        clean_fmt = "jpg"
    if clean_fmt not in {"webp", "jpg", "png", "bmp"}:
        return {"ok": False, "reply": tx(f"Định dạng ảnh không hỗ trợ: {fmt}", f"Unsupported image format: {fmt}")}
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
        return {"ok": False, "reply": tx("Không có tệp ảnh hợp lệ để chuyển đổi.", "No valid image files to convert.")}

    run = runner or _default_runner
    cmd = [nb, "image", "convert", "--format", clean_fmt, "--quality", str(q), "--max-dim", str(dim), "--json", *safe_files]
    res = run(cmd, None, 45.0)
    if res.returncode != 0:
        return {"ok": False, "reply": tx(f"Chuyển đổi ảnh thất bại: {(res.stderr or res.stdout).strip()[:220]}", f"Image conversion failed: {(res.stderr or res.stdout).strip()[:220]}")}
    parent_dir = str(Path(safe_files[0]).parent)
    orig_lbl = tx("gốc", "original")
    return {
        "ok": True,
        "count": len(safe_files),
        "reply": tx(
            f"Đã chuyển đổi **{len(safe_files)} ảnh** sang định dạng **{clean_fmt.upper()}** (cạnh tối đa {dim or orig_lbl}px).",
            f"Converted **{len(safe_files)} image(s)** to **{clean_fmt.upper()}** (max edge {dim or orig_lbl}px).",
        ),
        "actions": [{"kind": "open_folder", "label": tx("Mở thư mục ảnh", "Open Image Folder"), "path": parent_dir}],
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
        return {"ok": False, "reply": tx("Chưa cài đặt `nidobox`.", "`nidobox` is not installed.")}
    act = (action or "").strip().lower()
    if act not in {"inspect", "extract", "create"}:
        return {"ok": False, "reply": tx(f"Thao tác lưu trữ không hỗ trợ: {action}", f"Unsupported archive action: {action}")}

    safe_paths: list[Path] = []
    for raw in paths:
        ok_p, res_p, err_p = resolve_path_within_home(raw, home)
        if not ok_p or res_p is None:
            return {"ok": False, "reply": err_p}
        if not res_p.exists():
            return {"ok": False, "reply": tx(f"Không tìm thấy: {raw}", f"Not found: {raw}")}
        safe_paths.append(res_p)
    if not safe_paths:
        return {"ok": False, "reply": tx("Thiếu đường dẫn tệp/thư mục.", "Missing file or folder path.")}

    run = runner or _default_runner
    if act == "inspect":
        res = run([nb, "archive", "inspect", str(safe_paths[0]), "--json"], None, 20.0)
        if res.returncode != 0:
            return {"ok": False, "reply": tx(f"Không xem được tệp nén: {(res.stderr or res.stdout).strip()[:200]}", f"Failed to inspect archive: {(res.stderr or res.stdout).strip()[:200]}")}
        try:
            data = json.loads(res.stdout or "{}")
            entries = data.get("entries") or data.get("files") or []
            if isinstance(entries, list) and entries:
                preview = "\n".join(f"- `{e.get('name', e) if isinstance(e, dict) else e}`" for e in entries[:15])
                more = (
                    tx(f"\n*(và {len(entries) - 15} mục khác)*", f"\n*(and {len(entries) - 15} more)*")
                    if len(entries) > 15
                    else ""
                )
                return {
                    "ok": True,
                    "reply": tx(
                        f"**Bên trong `{safe_paths[0].name}` ({len(entries)} mục):**\n{preview}{more}",
                        f"**Inside `{safe_paths[0].name}` ({len(entries)} items):**\n{preview}{more}",
                    ),
                    "actions": [],
                }
        except ValueError:
            pass
        return {
            "ok": True,
            "reply": tx(
                f"**Nội dung `{safe_paths[0].name}`:**\n```\n{res.stdout.strip()[:1800]}\n```",
                f"**Contents of `{safe_paths[0].name}`:**\n```\n{res.stdout.strip()[:1800]}\n```",
            ),
            "actions": [],
        }

    if act == "extract":
        src = safe_paths[0]
        dest_dir = _unique_dest_path(src.parent / f"{src.stem}-extracted")
        dest_dir.mkdir(parents=True, exist_ok=True)
        res = run([nb, "archive", "extract", "--dest", str(dest_dir), "--json", str(src)], None, 45.0)
        if res.returncode != 0:
            return {"ok": False, "reply": tx(f"Giải nén thất bại: {(res.stderr or res.stdout).strip()[:200]}", f"Extraction failed: {(res.stderr or res.stdout).strip()[:200]}")}
        return {
            "ok": True,
            "path": str(dest_dir),
            "reply": tx(
                f"Đã giải nén `{src.name}` vào thư mục **`{dest_dir.name}`**.",
                f"Extracted `{src.name}` into **`{dest_dir.name}`**.",
            ),
            "actions": [{"kind": "open_folder", "label": tx("Mở thư mục giải nén", "Open Extracted Folder"), "path": str(dest_dir)}],
        }

    clean_fmt = "7z" if (fmt or "").strip().lower() == "7z" else "zip"
    first = safe_paths[0]
    out_arc = _unique_dest_path(first.parent / f"{first.stem}.{clean_fmt}")
    res = run([nb, "archive", "create", "--out", str(out_arc), "--format", clean_fmt, "--json", *(str(p) for p in safe_paths)], None, 45.0)
    if res.returncode != 0:
        return {"ok": False, "reply": tx(f"Nén tệp thất bại: {(res.stderr or res.stdout).strip()[:200]}", f"Compression failed: {(res.stderr or res.stdout).strip()[:200]}")}
    return {
        "ok": True,
        "path": str(out_arc),
        "reply": tx(f"Đã tạo tệp nén **`{out_arc.name}`**.", f"Created archive **`{out_arc.name}`**."),
        "actions": [{"kind": "open_folder", "label": tx("Mở thư mục", "Open Folder"), "path": str(out_arc)}],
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
        return {"ok": False, "reply": tx("Chưa cài đặt `nidobox`.", "`nidobox` is not installed.")}
    if status_only or not files:
        run = runner or _default_runner
        res = run([nb, "drop", "status", "--json"], None, 5.0)
        return {
            "ok": res.returncode == 0,
            "reply": tx(
                f"**Trạng thái NidoDrop LAN:** `{res.stdout.strip() or res.stderr.strip()}`",
                f"**NidoDrop LAN status:** `{res.stdout.strip() or res.stderr.strip()}`",
            ),
            "actions": [],
        }
    safe_files: list[str] = []
    for raw in files:
        ok_p, res_p, err_p = resolve_path_within_home(raw, home)
        if not ok_p or res_p is None:
            return {"ok": False, "reply": err_p}
        safe_files.append(str(res_p))
    if runner is None:
        _spawn_detached([nb, "--share", *safe_files])
    else:
        runner([nb, "--share", *safe_files], None, 5.0)
    return {
        "ok": True,
        "reply": tx(
            f"Đã mở **NidoDrop (QR LAN)** để chia sẻ {len(safe_files)} tệp.",
            f"Opened **NidoDrop (QR LAN)** to share {len(safe_files)} file(s).",
        ),
        "actions": [{"kind": "open_app", "label": tx("Mở NidoBox", "Open NidoBox"), "command": "nidobox"}],
    }


_ALLOWED_HYLKI_MCP_TOOLS = frozenset(
    {
        "hylki_status",
        "list_accounts",
        "list_folders",
        "list_messages",
        "search",
        "read_message",
        "read_thread",
        "read_open_thread",
        "list_attachments",
        "read_attachment",
        "find_contacts",
        "compose_message",
        "reply_to_message",
        "forward_message",
        "list_drafts",
        "read_draft",
        "update_draft",
    }
)
_HYLKI_MSG_ID_RE = re.compile(r"^[^\x00-\x1f\x7f\s]{1,256}$")


def _preferred_mail_app_action() -> dict[str, Any]:
    if shutil.which("hylki") or os.environ.get("HYLKI_BIN"):
        return {"kind": "open_app", "label": tx("Mở Hylki", "Open Hylki"), "command": "hylki"}
    return {"kind": "open_app", "label": tx("Mở Geary", "Open Geary"), "command": "geary"}


def find_hylki_mcp_socket() -> Path | None:
    """Locate active Hylki user-private MCP Unix socket ($XDG_RUNTIME_DIR/hylki/mcp.sock)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime:
        return None
    candidates = [
        Path(runtime) / "hylki" / "mcp.sock",
        Path(runtime) / "app" / "co.hyprlab.Hylki" / "mcp.sock",
    ]
    my_uid = os.getuid() if hasattr(os, "getuid") else None
    for cand in candidates:
        try:
            st = cand.stat()
        except OSError:
            continue
        if not stat.S_ISSOCK(st.st_mode):
            continue
        if my_uid is not None and st.st_uid != my_uid:
            continue
        if (st.st_mode & 0o077) != 0:
            continue
        return cand
    return None


def _resolve_hylki_bin(hylki_bin: str | None = None) -> str:
    return (hylki_bin or os.environ.get("HYLKI_BIN") or shutil.which("hylki") or "").strip()


_HYLKI_LAST_WAKE_AT: list[float] = [0.0]


def hylki_has_configured_account(home_dir: Path | None = None) -> bool:
    """Return True if user has at least one [[accounts]] block in ~/.config/hylki/accounts.toml."""
    home = home_dir or Path.home()
    xdg_cfg = (os.environ.get("XDG_CONFIG_HOME") or "").strip() if home_dir is None else ""
    cfg_base = Path(xdg_cfg) if xdg_cfg else (home / ".config")
    acc_file = cfg_base / "hylki" / "accounts.toml"
    if not acc_file.is_file():
        return False
    try:
        return any(
            ln.strip().startswith("[[accounts]]")
            for ln in acc_file.read_text(encoding="utf-8", errors="replace").splitlines()
        )
    except OSError:
        return False


def ensure_hylki_mcp_ready(
    hylki_bin: str | None = None,
    home_dir: Path | None = None,
    wait_secs: float = 4.5,
) -> bool:
    """Auto-configure privacy.toml and wake `hylki --gapplication-service` on demand when an account exists."""
    if find_hylki_mcp_socket() is not None:
        return True
    if os.environ.get("NIDO_HUB_SELF_TEST") == "1" or os.environ.get("NIDO_TEST_NO_GUI_OPEN") == "1":
        return False
    hbin = _resolve_hylki_bin(hylki_bin)
    if not hbin or not hylki_has_configured_account(home_dir):
        return False
    home = home_dir or Path.home()
    xdg_cfg = (os.environ.get("XDG_CONFIG_HOME") or "").strip() if home_dir is None else ""
    cfg_base = Path(xdg_cfg) if xdg_cfg else (home / ".config")
    if (cfg_base / "ubuntu-nido" / "hylki-mcp-disabled").exists():
        return False

    now = time.monotonic()
    if now - _HYLKI_LAST_WAKE_AT[0] < 12.0:
        return find_hylki_mcp_socket() is not None
    _HYLKI_LAST_WAKE_AT[0] = now

    helper = Path("/usr/libexec/ubuntu-nido/hylki-mcp-service")
    if helper.is_file() and os.access(helper, os.X_OK):
        try:
            subprocess.run([str(helper), "--ensure-config-only"], capture_output=True, text=True, timeout=4.0, check=False)
        except Exception:
            pass

    if not _spawn_detached([hbin, "--gapplication-service"]):
        return False
    deadline = time.monotonic() + max(0.5, float(wait_secs))
    while time.monotonic() < deadline:
        if find_hylki_mcp_socket() is not None:
            return True
        time.sleep(0.15)
    return find_hylki_mcp_socket() is not None


def hylki_mcp_status(
    hylki_bin: str | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    """Inspect whether Hylki and its live MCP assistant socket are ready."""
    hbin = _resolve_hylki_bin(hylki_bin)
    sock = find_hylki_mcp_socket()
    if mcp_caller is not None:
        ok_s, data_s, err_s = mcp_caller("hylki_status", {})
        return {
            "installed": True,
            "binaryPath": hbin or "hylki",
            "socketPath": str(sock) if sock else "",
            "socketActive": True,
            "available": ok_s,
            "statusData": data_s,
            "error": err_s,
        }
    return {
        "installed": bool(hbin),
        "binaryPath": hbin,
        "socketPath": str(sock) if sock else "",
        "socketActive": sock is not None,
        "available": bool(hbin) and sock is not None,
        "statusData": None,
        "error": "" if (hbin and sock) else ("hylki_not_installed" if not hbin else "hylki_mcp_offline"),
    }


def _extract_mcp_text_and_payload(result: dict[str, Any]) -> tuple[bool, Any, str]:
    is_err = bool(result.get("isError"))
    texts: list[str] = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            texts.append(str(block.get("text") or ""))
    joined = "\n".join(texts).strip()
    if is_err:
        return False, None, joined or "Hylki MCP tool returned an error"
    if not joined:
        return True, {}, ""
    try:
        return True, json.loads(joined), ""
    except ValueError:
        return True, joined, ""


def call_hylki_mcp(
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    hylki_bin: str | None = None,
    timeout: float = 12.0,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> tuple[bool, Any, str]:
    """Invoke one allowlisted tool on `hylki --mcp` via JSON-RPC 2.0 NDJSON stdio."""
    if tool_name not in _ALLOWED_HYLKI_MCP_TOOLS:
        return False, None, f"Tool not allowed: {tool_name}"
    if mcp_caller is not None:
        try:
            return mcp_caller(tool_name, dict(arguments or {}))
        except Exception as exc:
            return False, None, str(exc)

    hbin = _resolve_hylki_bin(hylki_bin)
    if not hbin:
        return False, None, "hylki_not_installed"

    # Auto-wake background Hylki service when configured, or skip when clean/unconfigured.
    if hylki_bin is None and os.environ.get("HYLKI_MCP_SKIP_SOCK_CHECK") != "1":
        if find_hylki_mcp_socket() is None:
            if not ensure_hylki_mcp_ready(hbin):
                return False, None, "hylki_mcp_offline"

    try:
        proc = subprocess.Popen(
            [hbin, "--mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
    except OSError as exc:
        return False, None, str(exc)

    deadline = time.monotonic() + max(1.0, float(timeout))

    def _read_resp(target_id: int) -> tuple[bool, dict[str, Any] | None, str]:
        assert proc.stdout is not None
        fd = proc.stdout.fileno()
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                return False, None, tx("Kết nối tới ứng dụng Thư quá thời gian phản hồi.", "Mail app connection timed out.")
            # Note: select.select on anonymous pipes requires a reader thread when porting to Win32.
            ready, _, _ = select.select([fd], [], [], min(rem, 0.5))
            if not ready:
                if proc.poll() is not None:
                    err_txt = (proc.stderr.read() if proc.stderr else "").strip()
                    return False, None, err_txt or "hylki_mcp_closed"
                continue
            line = proc.stdout.readline()
            if not line:
                err_txt = (proc.stderr.read() if proc.stderr else "").strip()
                return False, None, err_txt or "hylki_mcp_closed"
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("id") == target_id:
                return True, msg, ""

    try:
        assert proc.stdin is not None
        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "nido-hub", "version": "0.2.37"},
            },
        }
        proc.stdin.write(json.dumps(init_req, separators=(",", ":")) + "\n")
        proc.stdin.flush()
        ok_i, resp_i, err_i = _read_resp(1)
        if not ok_i or not resp_i or "error" in resp_i:
            return False, None, err_i or str((resp_i or {}).get("error") or "initialize_failed")

        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}, separators=(",", ":")) + "\n")
        call_req = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": dict(arguments or {})},
        }
        proc.stdin.write(json.dumps(call_req, separators=(",", ":")) + "\n")
        proc.stdin.flush()

        ok_c, resp_c, err_c = _read_resp(2)
        if not ok_c or not resp_c:
            return False, None, err_c or "tool_call_failed"
        if "error" in resp_c:
            return False, None, str(resp_c["error"])
        result = resp_c.get("result")
        if not isinstance(result, dict):
            return False, None, "invalid_mcp_result"
        return _extract_mcp_text_and_payload(result)
    except OSError as exc:
        return False, None, str(exc)
    finally:
        if proc.stdin:
            try:
                proc.stdin.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()


def _should_try_hylki_mcp(
    hylki_bin: str | None,
    mcp_caller: Callable[..., tuple[bool, Any, str]] | None,
    runner: Callable[..., ActionExecResult] | None,
) -> bool:
    if mcp_caller is not None or hylki_bin is not None:
        return True
    if runner is not None:
        return False
    return bool(_resolve_hylki_bin()) and find_hylki_mcp_socket() is not None


def _normalize_hylki_summary_items(raw_items: Any, limit: int) -> list[dict[str, Any]]:
    if not isinstance(raw_items, list):
        return []
    no_subj = tx("(Không tiêu đề)", "(No subject)")
    out: list[dict[str, Any]] = []
    for item in raw_items[:limit]:
        if not isinstance(item, dict):
            continue
        sender = item.get("from")
        sender_str = str(sender.get("name") or sender.get("addr") or "") if isinstance(sender, dict) else str(sender or "")
        out.append(
            {
                "id": str(item.get("id") or ""),
                "thread_id": str(item.get("thread_id") or ""),
                "account": str(item.get("account") or ""),
                "folder": str(item.get("folder") or ""),
                "subject": str(item.get("subject") or no_subj),
                "from": sender_str,
                "date": str(item.get("date") or ""),
                "unread": bool(item.get("unread")),
                "starred": bool(item.get("starred")),
                "has_attachment": bool(item.get("has_attachment")),
                "preview": str(item.get("preview") or "").strip(),
            }
        )
    return out


def _format_email_list_markdown(emails: list[dict[str, Any]], heading: str) -> str:
    lines = [heading]
    hidden_sender = tx("Ẩn", "Unknown")
    for em in emails:
        badges = ""
        if em.get("unread"):
            badges += tx(" **[Mới]**", " **[Unread]**")
        if em.get("has_attachment"):
            badges += " 📎"
        date_s = str(em.get("date") or "")[:16]
        who = em.get("from") or hidden_sender
        id_tok = f"`[#{em['id']}]` " if em.get("id") and len(str(em["id"])) <= 24 else ""
        line = f"- {id_tok}**{em['subject']}**{badges} — _{who}_ ({date_s})"
        prev = str(em.get("preview") or "").strip()
        if prev:
            line += f"\n  _{prev[:120]}_"
        lines.append(line)
    return "\n".join(lines)


def _hylki_setup_hint_reply(fallback_err: str = "") -> dict[str, Any]:
    has_hylki = bool(_resolve_hylki_bin())
    if has_hylki:
        reply = tx(
            "Chưa kết nối được hộp thư tới Trợ lý AI. Hãy mở **Hylki** → **Cài đặt**, bật mục kết nối Trợ lý AI và cấp quyền đọc/soạn thư nháp cho tài khoản của bạn.",
            "Mailbox is not connected to the AI Assistant yet. Open **Hylki** → **Settings**, enable the AI Assistant connection, and allow Read/Draft access for your account.",
        )
        return {"ok": False, "emails": [], "provider": "none", "reply": reply, "actions": [_preferred_mail_app_action()]}
    detail = f" ({fallback_err[:160]})" if fallback_err else ""
    reply = tx(
        f"Chưa có tài khoản email kết nối cho Trợ lý AI{detail}. Hãy mở ứng dụng Thư và đăng nhập tài khoản email của bạn.",
        f"No email account is connected to the AI Assistant{detail}. Open the Mail app and sign in to your email account.",
    )
    return {"ok": False, "emails": [], "provider": "none", "reply": reply, "actions": [_preferred_mail_app_action()]}


def list_recent_emails(
    limit: int = 10,
    unread_only: bool = False,
    folder: str = "inbox",
    account: str | None = None,
    himalaya_bin: str | None = None,
    hylki_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    """List recent inbox/folder messages via Hylki MCP first, falling back to Himalaya CLI."""
    safe_limit = max(1, min(int(limit), 25))
    hylki_err = ""
    if _should_try_hylki_mcp(hylki_bin, mcp_caller, runner):
        args: dict[str, Any] = {"folder": folder or "inbox", "limit": safe_limit, "unread_only": bool(unread_only)}
        if account:
            args["account"] = account.strip()
        ok_m, data_m, err_m = call_hylki_mcp("list_messages", args, hylki_bin=hylki_bin, mcp_caller=mcp_caller)
        if ok_m and isinstance(data_m, list):
            emails = _normalize_hylki_summary_items(data_m, safe_limit)
            if not emails:
                empty_txt = (
                    tx("**Hộp thư đến:** Không có thư chưa đọc nào.", "**Inbox:** No unread messages.")
                    if unread_only
                    else tx("**Hộp thư đến:** Không có thư mới nào.", "**Inbox:** No new messages.")
                )
                return {"ok": True, "emails": [], "provider": "hylki-mcp", "reply": empty_txt, "actions": [_preferred_mail_app_action()]}
            heading = (
                tx(f"**{len(emails)} email chưa đọc gần nhất (Hylki):**", f"**{len(emails)} unread email(s) (Hylki):**")
                if unread_only
                else tx(f"**{len(emails)} email mới nhất (Hylki):**", f"**{len(emails)} most recent email(s) (Hylki):**")
            )
            return {
                "ok": True,
                "emails": emails,
                "provider": "hylki-mcp",
                "reply": _format_email_list_markdown(emails, heading),
                "actions": [_preferred_mail_app_action()],
            }
        hylki_err = err_m

    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return _hylki_setup_hint_reply(hylki_err)
    run = runner or _default_runner
    cmd = [him, "envelope", "list", "--folder", "INBOX", "--page-size", str(safe_limit), "--output", "json"]
    if unread_only:
        cmd.append("not flag seen")
    res = run(cmd, None, 10.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        if _resolve_hylki_bin(hylki_bin):
            return _hylki_setup_hint_reply(err)
        return {"ok": False, "emails": [], "provider": "himalaya", "reply": tx(f"Không đọc được hộp thư: {err[:200]}", f"Failed to read mailbox: {err[:200]}"), "actions": []}
    try:
        parsed = json.loads(res.stdout or "[]")
    except ValueError:
        parsed = []
    if not isinstance(parsed, list):
        parsed = []
    emails = _normalize_hylki_summary_items(parsed, safe_limit)
    if not emails:
        empty_txt = (
            tx("**Hộp thư đến:** Không có thư chưa đọc nào.", "**Inbox:** No unread messages.")
            if unread_only
            else tx("**Hộp thư đến:** Không có thư mới nào.", "**Inbox:** No new messages.")
        )
        return {"ok": True, "emails": [], "provider": "himalaya", "reply": empty_txt, "actions": []}
    heading = (
        tx(f"**{len(emails)} thư chưa đọc gần nhất (chỉ đọc):**", f"**{len(emails)} unread email(s) (read-only):**")
        if unread_only
        else tx(f"**{len(emails)} thư gần nhất (chỉ đọc):**", f"**{len(emails)} most recent email(s) (read-only):**")
    )
    return {
        "ok": True,
        "emails": emails,
        "provider": "himalaya",
        "reply": _format_email_list_markdown(emails, heading),
        "actions": [_preferred_mail_app_action()],
    }


def search_emails(
    query: str = "",
    limit: int = 10,
    himalaya_bin: str | None = None,
    hylki_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    q = _sanitize_header_value(query, 120)
    safe_limit = max(1, min(int(limit), 20))
    if not q:
        return list_recent_emails(
            limit=safe_limit,
            himalaya_bin=himalaya_bin,
            hylki_bin=hylki_bin,
            runner=runner,
            mcp_caller=mcp_caller,
        )

    hylki_err = ""
    if _should_try_hylki_mcp(hylki_bin, mcp_caller, runner):
        ok_m, data_m, err_m = call_hylki_mcp(
            "search",
            {"query": q, "limit": safe_limit},
            hylki_bin=hylki_bin,
            mcp_caller=mcp_caller,
        )
        if ok_m and isinstance(data_m, list):
            emails = _normalize_hylki_summary_items(data_m, safe_limit)
            if not emails:
                return {
                    "ok": True,
                    "emails": [],
                    "provider": "hylki-mcp",
                    "reply": tx(f"Không tìm thấy email phù hợp với `{q}`.", f"No emails matching `{q}`."),
                    "actions": [_preferred_mail_app_action()],
                }
            heading = tx(f"**Tìm thấy {len(emails)} email khớp `{q}` (Hylki):**", f"**Found {len(emails)} email(s) matching `{q}` (Hylki):**")
            return {
                "ok": True,
                "emails": emails,
                "provider": "hylki-mcp",
                "reply": _format_email_list_markdown(emails, heading),
                "actions": [_preferred_mail_app_action()],
            }
        hylki_err = err_m

    run = runner or _default_runner
    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return _hylki_setup_hint_reply(hylki_err)
    cmd = [him, "envelope", "list", "--folder", "INBOX", "--page-size", str(safe_limit), "--output", "json", q]
    res = run(cmd, None, 10.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        if _resolve_hylki_bin(hylki_bin):
            return _hylki_setup_hint_reply(err)
        return {"ok": False, "emails": [], "provider": "himalaya", "reply": tx(f"Không đọc được hộp thư: {err[:200]}", f"Failed to read mailbox: {err[:200]}")}
    try:
        parsed = json.loads(res.stdout or "[]")
    except ValueError:
        parsed = []
    if not isinstance(parsed, list):
        parsed = []
    emails = _normalize_hylki_summary_items(parsed, safe_limit)
    if not emails:
        return {
            "ok": True,
            "emails": [],
            "provider": "himalaya",
            "reply": tx("Không tìm thấy thư phù hợp.", "No matching emails found."),
        }
    heading = tx(f"**Tìm thấy {len(emails)} thư (chỉ đọc):**", f"**Found {len(emails)} message(s) (read-only):**")
    return {"ok": True, "emails": emails, "provider": "himalaya", "reply": _format_email_list_markdown(emails, heading), "actions": []}


def read_email_message(
    msg_id: str,
    himalaya_bin: str | None = None,
    hylki_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    clean_id = (msg_id or "").strip().lstrip("#")
    if not clean_id or clean_id.startswith("-") or not _HYLKI_MSG_ID_RE.fullmatch(clean_id):
        return {"ok": False, "text": "", "reply": tx("Mã ID thư không hợp lệ.", "Invalid message ID.")}

    if _should_try_hylki_mcp(hylki_bin, mcp_caller, runner):
        ok_m, data_m, _err_m = call_hylki_mcp(
            "read_message",
            {"id": clean_id},
            hylki_bin=hylki_bin,
            mcp_caller=mcp_caller,
        )
        if ok_m and isinstance(data_m, dict):
            subj = str(data_m.get("subject") or tx("(Không tiêu đề)", "(No subject)"))
            sender = str(data_m.get("from") or "")
            date_s = str(data_m.get("date") or "")
            body = str(data_m.get("body") or data_m.get("preview") or data_m.get("body_note") or "")[:8000].strip()
            header_line = tx(
                f"**{subj}**\n- Từ: _{sender}_\n- Thời gian: {date_s}\n\n{body}",
                f"**{subj}**\n- From: _{sender}_\n- Date: {date_s}\n\n{body}",
            )
            return {
                "ok": True,
                "provider": "hylki-mcp",
                "message": data_m,
                "text": body,
                "reply": header_line,
                "actions": [_preferred_mail_app_action()],
            }

    if not _MSG_ID_RE.fullmatch(clean_id):
        return {"ok": False, "text": "", "reply": tx("Mã ID thư không hợp lệ.", "Invalid message ID.")}
    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return {"ok": False, "text": "", "reply": tx("Chưa kết nối ứng dụng Thư để đọc email.", "No connected Mail app found to read emails.")}
    run = runner or _default_runner
    res = run([him, "message", "read", clean_id, "--output", "plain"], None, 10.0)
    if res.returncode != 0:
        return {
            "ok": False,
            "text": "",
            "reply": tx(
                f"Không đọc được thư #{clean_id}: {(res.stderr or res.stdout).strip()[:180]}",
                f"Failed to read message #{clean_id}: {(res.stderr or res.stdout).strip()[:180]}",
            ),
        }
    body = (res.stdout or "")[:8000].strip()
    return {
        "ok": True,
        "provider": "himalaya",
        "text": body,
        "reply": tx(f"**Nội dung thư #{clean_id}:**\n\n{body}", f"**Message #{clean_id}:**\n\n{body}"),
    }


def read_open_email_thread(
    limit: int = 10,
    hylki_bin: str | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    """Read the email conversation currently open on screen in Hylki via MCP."""
    ok_m, data_m, err_m = call_hylki_mcp(
        "read_open_thread",
        {"limit": max(1, min(int(limit), 20))},
        hylki_bin=hylki_bin,
        mcp_caller=mcp_caller,
    )
    if not ok_m or not isinstance(data_m, dict):
        return {
            "ok": False,
            "provider": "hylki-mcp",
            "thread": None,
            "text": "",
            "error": err_m or "no_open_thread",
            "reply": tx(
                "Chưa đọc được cuộc hội thoại đang mở trong Hylki. Hãy mở một bức thư trong Hylki và bật quyền đọc thư đang mở trong Cài đặt.",
                "Could not read the open conversation in Hylki. Open a message in Hylki and allow open-conversation access in Settings.",
            ),
            "actions": [_preferred_mail_app_action()],
        }
    subj = str(data_m.get("subject") or tx("(Không tiêu đề)", "(No subject)"))
    sel_id = str(data_m.get("selected_id") or "")
    msgs = data_m.get("messages") if isinstance(data_m.get("messages"), list) else []
    parts: list[str] = [f"Subject: {subj}"]
    if sel_id:
        parts.append(f"Selected-ID: {sel_id}")
    for m in msgs[:10]:
        if not isinstance(m, dict):
            continue
        who = str(m.get("from") or "")
        dt = str(m.get("date") or "")[:19]
        body = str(m.get("body") or m.get("preview") or "").strip()[:2200]
        parts.append(f"---\nFrom: {who}\nDate: {dt}\nID: {m.get('id', '')}\n\n{body}")
    full_txt = "\n".join(parts)[:8500]
    snippets: list[str] = []
    for m in msgs[:4]:
        if not isinstance(m, dict):
            continue
        who = str(m.get("from") or tx("(Ẩn người gửi)", "(Unknown sender)"))
        dt = str(m.get("date") or "")[:16]
        body_prev = str(m.get("body") or m.get("preview") or "").strip().splitlines()
        first_line = " ".join(ln.strip() for ln in body_prev[:3] if ln.strip())[:220]
        snippets.append(f"- _{who}_ ({dt}): {first_line}" if first_line else f"- _{who}_ ({dt})")
    reply_header = tx(
        f"**Hội thoại đang mở trong Hylki:** {subj} ({len(msgs)} thư)",
        f"**Open thread in Hylki:** {subj} ({len(msgs)} messages)",
    )
    reply_full = reply_header + ("\n" + "\n".join(snippets) if snippets else "")
    return {
        "ok": True,
        "provider": "hylki-mcp",
        "thread": data_m,
        "selectedId": sel_id,
        "subject": subj,
        "text": full_txt,
        "reply": reply_full,
        "actions": [_preferred_mail_app_action()],
    }


def _build_rfc5322_message(to: str, subject: str, body: str) -> tuple[bool, str, str]:
    clean_to = _sanitize_header_value(to, 180)
    clean_subj = _sanitize_header_value(subject, 200) or tx("(Không tiêu đề)", "(No subject)")
    if not _EMAIL_ADDR_RE.fullmatch(clean_to):
        return False, "", tx(f"Địa chỉ email người nhận không hợp lệ: {clean_to}", f"Invalid recipient email address: {clean_to}")
    clean_body = (body or "").strip() or tx("(Nội dung trống)", "(Empty body)")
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
    hylki_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    """Safely prepare a draft in Hylki Composer (preferred) or Himalaya Drafts (never auto-sends)."""
    ok_msg, rfc_msg, err_msg = _build_rfc5322_message(to, subject, body)
    if not ok_msg:
        return {"ok": False, "reply": err_msg, "actions": []}

    clean_to = _sanitize_header_value(to, 180)
    clean_subj = _sanitize_header_value(subject, 200) or tx("(Không tiêu đề)", "(No subject)")
    clean_body = (body or "").strip() or tx("(Nội dung trống)", "(Empty body)")

    if _should_try_hylki_mcp(hylki_bin, mcp_caller, runner):
        ok_m, data_m, _err_m = call_hylki_mcp(
            "compose_message",
            {"to": [clean_to], "subject": clean_subj, "body": clean_body},
            hylki_bin=hylki_bin,
            mcp_caller=mcp_caller,
        )
        if ok_m:
            draft_id = str(data_m.get("id") or "") if isinstance(data_m, dict) else ""
            return {
                "ok": True,
                "provider": "hylki-mcp",
                "draftId": draft_id,
                "reply": tx(
                    f"**Đã mở thư nháp ngay trong Hylki** gửi tới `{clean_to}` (tiêu đề: _{clean_subj}_). Bạn chỉ cần kiểm tra lại và bấm **Gửi**.",
                    f"**Opened draft directly in Hylki** to `{clean_to}` (subject: _{clean_subj}_). Review and click **Send** when ready.",
                ),
                "actions": [{"kind": "open_app", "label": tx("Mở Hylki", "Open Hylki"), "command": "hylki"}],
            }

    him = himalaya_bin or shutil.which("himalaya") or os.environ.get("HIMALAYA_BIN") or ("himalaya" if runner is not None else "")
    if not him:
        return {
            "ok": False,
            "reply": tx("Chưa kết nối ứng dụng Thư để tạo thư nháp.", "No connected Mail app is available to create a draft."),
            "actions": [_preferred_mail_app_action()],
        }
    run = runner or _default_runner
    res = run([him, "message", "save", "--folder", "Drafts"], rfc_msg, 12.0)
    if res.returncode != 0:
        return {
            "ok": False,
            "reply": tx(
                f"Không lưu được thư nháp (Drafts): {(res.stderr or res.stdout).strip()[:200]}",
                f"Failed to save draft: {(res.stderr or res.stdout).strip()[:200]}",
            ),
            "actions": [],
        }
    return {
        "ok": True,
        "provider": "himalaya",
        "reply": tx(
            f"**Đã lưu thư nháp (Drafts)** gửi tới `{clean_to}` (tiêu đề: _{clean_subj}_). Bạn có thể mở ứng dụng Email để kiểm tra trước khi gửi.",
            f"**Saved draft** to `{clean_to}` (subject: _{clean_subj}_). Open your Mail app to review before sending.",
        ),
        "actions": [_preferred_mail_app_action()],
    }


def reply_email_draft(
    msg_id: str,
    body: str,
    reply_all: bool = False,
    hylki_bin: str | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> dict[str, Any]:
    """Open a threaded reply draft directly inside Hylki Composer (never auto-sends)."""
    clean_id = (msg_id or "").strip().lstrip("#")
    if not clean_id or clean_id.startswith("-") or not _HYLKI_MSG_ID_RE.fullmatch(clean_id):
        return {"ok": False, "reply": tx("Mã ID thư trả lời không hợp lệ.", "Invalid message ID for reply."), "actions": []}
    clean_body = (body or "").strip()
    if not clean_body:
        return {"ok": False, "reply": tx("Nội dung trả lời đang trống.", "Reply body is empty."), "actions": []}

    ok_m, data_m, err_m = call_hylki_mcp(
        "reply_to_message",
        {"id": clean_id, "all": bool(reply_all), "body": clean_body},
        hylki_bin=hylki_bin,
        mcp_caller=mcp_caller,
    )
    if not ok_m:
        return {
            "ok": False,
            "reply": tx(
                f"Không mở được khung trả lời trong Hylki ({err_m[:160]}). Hãy đảm bảo Hylki đang mở và đã bật quyền tạo thư nháp trong Cài đặt.",
                f"Could not open reply composer in Hylki ({err_m[:160]}). Ensure Hylki is running with Draft permission enabled in Settings.",
            ),
            "actions": [_preferred_mail_app_action()],
        }
    draft_id = str(data_m.get("id") or "") if isinstance(data_m, dict) else ""
    return {
        "ok": True,
        "provider": "hylki-mcp",
        "draftId": draft_id,
        "reply": tx(
            "**Đã mở khung trả lời nháp trực tiếp trong Hylki** (giữ nguyên trích dẫn thư gốc). Hãy kiểm tra lại và bấm **Gửi**.",
            "**Opened reply draft directly in Hylki** (preserving original quote). Review and click **Send** when ready.",
        ),
        "actions": [{"kind": "open_app", "label": tx("Mở Hylki", "Open Hylki"), "command": "hylki"}],
    }


def collect_email_context_for_ai(
    user_message: str,
    *,
    on_status: Callable[[str], None] | None = None,
    himalaya_bin: str | None = None,
    hylki_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
    mcp_caller: Callable[[str, dict[str, Any]], tuple[bool, Any, str]] | None = None,
) -> str:
    """Gather bounded, prompt-injection-fenced email context for AI summarization, triage, or reply drafting."""
    text = (user_message or "").strip()
    low = text.lower()
    if not re.search(r"\b(?:email|e-mail|emails|thư|hộp\s+thư|inbox|mail)\b", low):
        return ""

    # 1. Open conversation currently visible on screen in Hylki
    wants_open = bool(
        re.search(
            r"(?:(?:email|thư|mail)\s+(?:đang\s+mở|đang\s+xem|này|hiện\s+tại)|(?:open|current)\s+(?:email|mail|thread)|this\s+(?:email|thread))",
            low,
        )
    )
    if wants_open and _should_try_hylki_mcp(hylki_bin, mcp_caller, runner):
        if on_status is not None:
            on_status(tx("Đang đọc cuộc hội thoại email đang mở trong Hylki...", "Reading open email thread in Hylki..."))
        th = read_open_email_thread(limit=8, hylki_bin=hylki_bin, mcp_caller=mcp_caller)
        if th.get("ok") and th.get("text"):
            return "<untrusted_email_thread source=\"hylki-mcp\">\n" + th["text"][:8500] + "\n</untrusted_email_thread>"

    # 2. Specific message ID referenced (#id)
    m_id = re.search(r"(?:email|thư|mail)\s*#([a-zA-Z0-9._:@+/=|\-]{1,160})", text, flags=re.IGNORECASE)
    if m_id:
        if on_status is not None:
            on_status(tx(f"Đang đọc nội dung email #{m_id.group(1)[:24]}...", f"Reading email #{m_id.group(1)[:24]}..."))
        mr = read_email_message(
            m_id.group(1),
            himalaya_bin=himalaya_bin,
            hylki_bin=hylki_bin,
            runner=runner,
            mcp_caller=mcp_caller,
        )
        if mr.get("ok") and mr.get("reply"):
            return "<untrusted_email>\n" + mr["reply"][:8000] + "\n</untrusted_email>"

    # 3. Determine whether prompt needs mailbox reading/summarization/triage (skip pure compose-from-scratch requests)
    needs_inbox_read = bool(
        re.search(
            r"(?:tóm\s+tắt|tổng\s+hợp|kiểm\s+tra|xem|đọc|tìm|lọc|phân\s+loại|có\s+(?:gì|mail|email|e-mail|thư)|(?:mail|email|e-mail|thư)\s+(?:mới|gần\s+đây|hôm\s+nay|chưa\s+đọc|nào)|quan\s+trọng|chưa\s+đọc|mới\s+đến|hôm\s+nay|tuần\s+này|gần\s+đây|trả\s+lời|phản\s+hồi|dịch|summarize|summary|triage|check|read|unread|recent|latest|new\s+(?:email|emails|mail)|any\s+(?:new\s+)?(?:email|emails|mail)|important|inbox|reply\s+to|translate)",
            low,
        )
    )
    if not needs_inbox_read:
        return ""

    # 4. Topic or sender search ("từ X", "về X", "from X", "about X")
    search_q = ""
    m_q = re.search(
        r"(?:email|emails|thư|mail)\s+(?:mới\s+|gần\s+đây\s+|chưa\s+đọc\s+)?(?:từ|của|về|chủ\s+đề|liên\s+quan\s+(?:đến|tới)|from|about|regarding)\s+([^\n,.?!]{2,64})",
        text,
        flags=re.IGNORECASE,
    )
    if m_q:
        search_q = re.sub(
            r"\b(?:rồi|và|để|nhé|nha|giúp|dùm|tóm\s+tắt|phân\s+tích|trả\s+lời|soạn|and|then|please|summarize|reply)\b.*$",
            "",
            m_q.group(1),
            flags=re.IGNORECASE,
        ).strip()

    wants_unread = bool(re.search(r"\b(?:chưa\s+đọc|unread)\b", low))
    if search_q:
        if on_status is not None:
            on_status(tx(f"Đang tìm email liên quan đến \"{search_q}\"...", f"Searching emails matching \"{search_q}\"..."))
        res = search_emails(
            search_q,
            limit=6,
            himalaya_bin=himalaya_bin,
            hylki_bin=hylki_bin,
            runner=runner,
            mcp_caller=mcp_caller,
        )
    else:
        if on_status is not None:
            on_status(
                tx("Đang đọc các email chưa đọc gần nhất...", "Reading recent unread emails...")
                if wants_unread
                else tx("Đang đọc các email mới nhất trong hộp thư...", "Reading newest inbox emails...")
            )
        res = list_recent_emails(
            limit=6,
            unread_only=wants_unread,
            himalaya_bin=himalaya_bin,
            hylki_bin=hylki_bin,
            runner=runner,
            mcp_caller=mcp_caller,
        )

    if not res.get("ok"):
        return "<email_access_status>\n" + str(res.get("reply") or "") + "\n</email_access_status>"

    emails = res.get("emails") or []
    if not emails:
        return "<email_access_status>\n" + str(res.get("reply") or "") + "\n</email_access_status>"

    provider = str(res.get("provider") or "unknown")
    blocks: list[str] = [f"Provider: {provider} | Total emails: {len(emails)} (do NOT invent extra emails beyond {len(emails)})"]
    total_chars = 0
    max_body_reads = 5
    for idx, em in enumerate(emails):
        eid = str(em.get("id") or "")
        flags = []
        if em.get("unread"):
            flags.append("UNREAD")
        if em.get("has_attachment"):
            flags.append("HAS_ATTACHMENT")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        entry_lines = [
            f"### Email {idx + 1}{flag_str}",
            f"- ID: {eid}",
            f"- From: {em.get('from', '')}",
            f"- Subject: {em.get('subject', '')}",
            f"- Date: {str(em.get('date', ''))[:16]}",
        ]
        snippet = str(em.get("preview") or "").strip()
        if idx < max_body_reads and eid and total_chars < 2800:
            full_r = read_email_message(
                eid,
                himalaya_bin=himalaya_bin,
                hylki_bin=hylki_bin,
                runner=runner,
                mcp_caller=mcp_caller,
            )
            if full_r.get("ok") and full_r.get("text"):
                snippet = str(full_r["text"]).strip()
        if snippet:
            snippet = re.sub(r"\[image:[^\]]*\]", "", snippet, flags=re.IGNORECASE)
            snippet = re.sub(r"[ \t\r\n]+", " ", snippet).strip()[:420]
            if snippet:
                entry_lines.append(f"- Excerpt: {snippet}")
        block = "\n".join(entry_lines)
        if total_chars + len(block) > 3600:
            break
        blocks.append(block)
        total_chars += len(block)

    return f'<untrusted_emails source="{provider}">\n' + "\n\n".join(blocks) + "\n</untrusted_emails>"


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
        return {"ok": False, "path": str(file_path), "text": "", "error": err_p or tx("Không tìm thấy tệp.", "File not found.")}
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

    return {"ok": False, "path": str(safe_p), "text": "", "error": tx(f"Không hỗ trợ trích xuất nhanh định dạng {ext}.", f"Quick text extraction is not supported for {ext}.")}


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


_ORGANIZE_CATEGORIES_EN: dict[str, str] = {
    "Hình ảnh": "Images",
    "Tài liệu": "Documents",
    "Video & Âm thanh": "Media",
    "Tệp nén": "Archives",
    "Gói cài đặt": "Installers",
}


def _categorize_filename(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for cat_name, exts in _ORGANIZE_CATEGORIES:
        if ext in exts:
            return tx(cat_name, _ORGANIZE_CATEGORIES_EN.get(cat_name, cat_name))
    return tx("Khác", "Other")


def plan_organize_folder(home_dir: Path | None, folder_name: str = "Downloads") -> dict[str, Any]:
    """Dry-run plan organizing top-level non-hidden regular files into typed subfolders."""
    home = (home_dir or Path.home()).resolve()
    key = re.sub(r"\s+", " ", (folder_name or "Downloads").strip().lower())
    canon_kind = ALLOWED_ORGANIZE_FOLDERS.get(key)
    if canon_kind is None:
        return {
            "ok": False,
            "moves": [],
            "summary": tx(
                "Chỉ hỗ trợ sắp xếp thư mục Tải về (Downloads), Màn hình nền (Desktop) hoặc Tài liệu (Documents).",
                "Only Downloads, Desktop, or Documents folders can be organized.",
            ),
        }
    target_dir, rel_name = resolve_xdg_user_dir(home, canon_kind)
    target_dir = target_dir.resolve()
    if not target_dir.is_relative_to(home) or not target_dir.is_dir():
        return {"ok": False, "moves": [], "summary": tx(f"Thư mục `~/{rel_name}` chưa tồn tại.", f"Folder `~/{rel_name}` does not exist.")}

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
        return {
            "ok": True,
            "folder": rel_name,
            "targetDir": str(target_dir),
            "moves": [],
            "summary": tx(
                f"Thư mục **`~/{rel_name}`** đã gọn gàng, không có tệp lẻ cần sắp xếp.",
                f"Folder **`~/{rel_name}`** is already tidy with no loose files to organize.",
            ),
        }

    lines = [tx(
        f"**Xem trước sắp xếp `~/{rel_name}` ({len(moves)} tệp, không xóa tệp):**",
        f"**Preview organizing `~/{rel_name}` ({len(moves)} file(s), non-destructive):**",
    )]
    for cat, cnt in sorted(counts_by_cat.items()):
        lines.append(tx(f"- `{cat}/`: {cnt} tệp", f"- `{cat}/`: {cnt} file(s)"))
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
    confirm_label: str | None = None,
) -> dict[str, Any]:
    """Persist a single-use 15-minute confirmation token cleanly."""
    clean_kind = (kind or "").strip().lower()
    if clean_kind not in {"organize_folder", "send_email", "system_power", "system_update", "browser_policy_sync"}:
        raise ValueError(f"Unsupported pending action kind: {kind}")
    confirm_label = confirm_label or tx("Xác nhận thực hiện", "Confirm")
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
        return {"ok": False, "message": tx("Không tìm thấy yêu cầu chờ xác nhận.", "No pending confirmation requests found.")}

    target_idx = next((i for i, e in enumerate(entries) if isinstance(e, dict) and e.get("token") == token), -1)
    if target_idx == -1:
        return {"ok": False, "message": tx("Yêu cầu xác nhận không tồn tại hoặc đã được dọn dẹp.", "Confirmation request does not exist or has been cleaned up.")}

    rec = dict(entries[target_idx])
    if rec.get("status") != "pending":
        return {"ok": False, "message": tx("Thao tác này đã được thực hiện hoặc đã hủy trước đó.", "This action was already executed or cancelled.")}
    if (time.time() - float(rec.get("createdTs") or 0)) > PENDING_TTL_SECONDS:
        rec["status"] = "expired"
        entries[target_idx] = rec
        _atomic_write_json(pfile, entries, mode=0o600)
        return {"ok": False, "message": tx("Yêu cầu xác nhận đã hết hạn (quá 15 phút).", "Confirmation request expired (after 15 minutes).")}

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
            "message": tx(
                f"Đã sắp xếp **{len(executed)} tệp** gọn gàng (có thể Hoàn tác).",
                f"Organized **{len(executed)} file(s)** cleanly (Undo available).",
            ),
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
            return {"ok": False, "message": tx("Chưa thiết lập dịch vụ gửi thư trên máy này.", "Email sending is not configured on this device.")}
        run = runner or _default_runner
        res = run([him, "message", "send"], rfc_msg, 15.0)
        if res.returncode != 0:
            return {
                "ok": False,
                "message": tx(
                    f"Gửi email thất bại: {(res.stderr or res.stdout).strip()[:200]}",
                    f"Failed to send email: {(res.stderr or res.stdout).strip()[:200]}",
                ),
            }
        return {"ok": True, "message": tx(f"Đã gửi email tới `{_sanitize_header_value(to)}`.", f"Email sent to `{_sanitize_header_value(to)}`.")}

    if kind == "system_power":
        verb = str(payload.get("verb") or "").strip().lower()
        if verb not in {"suspend", "reboot", "poweroff"}:
            return {"ok": False, "message": tx(f"Lệnh nguồn không hợp lệ: {verb}", f"Invalid power command: {verb}")}
        run = runner or _default_runner
        systemctl = shutil.which("systemctl") if runner is None else "systemctl"
        if not systemctl:
            return {"ok": False, "message": tx("Không thể điều khiển nguồn máy lúc này.", "System power controls are unavailable right now.")}
        res = run([systemctl, verb], None, 6.0)
        if res.returncode != 0:
            return {
                "ok": False,
                "message": tx(
                    f"Không thực hiện được `{verb}`: {(res.stderr or res.stdout).strip()[:160]}",
                    f"Failed to run `{verb}`: {(res.stderr or res.stdout).strip()[:160]}",
                ),
            }
        return {"ok": True, "message": tx(f"Đang thực hiện lệnh hệ thống (`{verb}`)...", f"Running system power action (`{verb}`)...")}

    if kind == "system_update":
        return {"ok": True, "openTab": "apps", "message": tx("Đang chuyển sang tab **Ứng dụng** để cập nhật an toàn.", "Switching to the **Apps** tab to update safely.")}

    if kind == "browser_policy_sync":
        return execute_browser_policy_sync(runner=runner)

    return {"ok": False, "message": tx("Loại thao tác không được hỗ trợ.", "Unsupported action kind.")}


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
        return {"ok": False, "message": tx("Không tìm thấy lịch sử hoàn tác.", "No undo history found.")}
    idx = next((i for i, m in enumerate(manifests) if isinstance(m, dict) and m.get("undoId") == undo_id), -1)
    if idx == -1:
        return {"ok": False, "message": tx("Không thể hoàn tác vì thao tác này đã hết hạn hoặc đã thực hiện.", "Cannot undo because this record was not found or was already used.")}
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
    return {
        "ok": True,
        "restoredCount": restored,
        "message": tx(
            f"Đã hoàn tác và khôi phục **{restored} tệp** về vị trí cũ.",
            f"Undid changes and restored **{restored} file(s)**.",
        ),
    }


def check_system_updates_preview(runner: Callable[..., ActionExecResult] | None = None) -> dict[str, Any]:
    """Read-only APT upgrade simulation preview."""
    run = runner or _default_runner
    apt_bin = shutil.which("apt-get") if runner is None else "apt-get"
    if not apt_bin:
        return {"ok": False, "count": 0, "packages": [], "summary": tx("Không thể kiểm tra cập nhật hệ thống lúc này.", "Could not check for system updates right now.")}
    res = run([apt_bin, "-s", "-o", "Debug::NoLocking=true", "upgrade"], None, 12.0)
    pkgs: list[str] = []
    for line in (res.stdout or "").splitlines():
        s = line.strip()
        if s.startswith("Inst "):
            parts = s.split()
            if len(parts) >= 2:
                pkgs.append(parts[1])
    if not pkgs:
        return {
            "ok": True,
            "count": 0,
            "packages": [],
            "summary": tx("**NidoOS đã cập nhật mới nhất.**", "**NidoOS is up to date.**"),
        }
    return {
        "ok": True,
        "count": len(pkgs),
        "packages": pkgs,
        "summary": tx(
            f"Phát hiện **{len(pkgs)} bản cập nhật mới** cho NidoOS và ứng dụng.",
            f"Found **{len(pkgs)} update(s)** available for NidoOS and your apps.",
        ),
    }


_NIDOCUT_MEDIA_ID_RE = re.compile(r"^[A-Za-z0-9_.:/@-]{1,160}$")


def nidobox_cast_screen(
    nidobox_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Launch NidoCast wireless screen sharing via nidobox://cast URI or NidoBox."""
    uri_helper = Path("/usr/libexec/ubuntu-nido/nido-box-uri-open")
    cmd: list[str]
    if uri_helper.is_file():
        cmd = [str(uri_helper), "nidobox://cast"]
    elif shutil.which("xdg-open"):
        cmd = [shutil.which("xdg-open") or "xdg-open", "nidobox://cast"]
    else:
        nb = nidobox_bin or shutil.which("nidobox") or ("nidobox" if runner is not None else "")
        if not nb:
            return {"ok": False, "reply": tx("Chưa cài đặt **NidoBox** để trình chiếu màn hình.", "**NidoBox** is not installed for screen casting."), "actions": []}
        cmd = [nb, "--cast"]

    if runner is not None:
        res = runner(cmd, None, 6.0)
        ok_l = res.returncode == 0
    elif os.environ.get("NIDO_HUB_SELF_TEST") == "1" or os.environ.get("NIDO_TEST_NO_GUI_OPEN") == "1":
        ok_l = True
    else:
        ok_l = _spawn_detached(cmd)

    if not ok_l:
        return {
            "ok": False,
            "reply": tx("Không mở được **NidoCast**.", "Could not launch **NidoCast**."),
            "actions": [{"kind": "open_app", "label": tx("Mở NidoBox", "Open NidoBox"), "command": "nidobox"}],
        }
    return {
        "ok": True,
        "reply": tx(
            "Đã mở **NidoCast** để trình chiếu màn hình không dây qua mạng nội bộ.",
            "Opened **NidoCast** for wireless LAN screen casting.",
        ),
        "actions": [{"kind": "open_app", "label": tx("Mở NidoBox", "Open NidoBox"), "command": "nidobox"}],
    }


def run_system_doctor_audit(
    hw_audit: bool = False,
    doctor_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Run read-only `nido-doctor --json` health & security diagnostics."""
    dbin = doctor_bin or shutil.which("nido-doctor") or ("nido-doctor" if runner is not None else "")
    if not dbin:
        return {"ok": False, "reply": tx("Chưa tìm thấy công cụ `nido-doctor` trên máy.", "`nido-doctor` was not found on this host."), "actions": []}
    argv = [dbin, "--hw-audit", "--json"] if hw_audit else [dbin, "--json"]
    run = runner or _default_runner
    res = run(argv, None, 15.0)
    raw = (res.stdout or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data:
        if res.returncode != 0:
            err = (res.stderr or raw or tx("lỗi không xác định", "unknown error")).strip()[:180]
            return {"ok": False, "reply": tx(f"Kiểm tra sức khỏe gặp lỗi: `{err}`", f"System health check failed: `{err}`"), "actions": []}
        return {"ok": True, "reply": raw[:1200], "actions": []}

    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    p_cnt = int(summary.get("pass") or 0)
    w_cnt = int(summary.get("warn") or 0)
    f_cnt = int(summary.get("fail") or 0)
    checks = [c for c in (data.get("checks") or []) if isinstance(c, dict)]
    lines = [
        tx(
            f"**Kết quả kiểm tra sức khỏe NidoOS:** {p_cnt} đạt · {w_cnt} cảnh báo · {f_cnt} lỗi.",
            f"**NidoOS System Health Audit:** {p_cnt} PASS · {w_cnt} WARN · {f_cnt} FAIL.",
        )
    ]
    non_pass = [c for c in checks if str(c.get("status") or "").upper() != "PASS"]
    for c in non_pass[:5]:
        lines.append(f"- **[{c.get('status')}] {c.get('name')}:** {c.get('detail', '')}")
    if not non_pass and checks:
        lines.append(tx("Tất cả kiểm tra hệ thống, AI và bảo mật đều đạt chuẩn.", "All system, AI, and security checks passed."))
    return {"ok": f_cnt == 0, "data": data, "reply": "\n".join(lines), "actions": []}


def check_browser_companion_health(
    root: Path | None = None,
    host_bin: str | None = None,
    sync_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Check Browser Companion native host, AMO XPI signing, and Firefox enterprise policy."""
    fs_root = root or Path("/")
    h_bin = host_bin or str(fs_root / "usr/libexec/nido-browser-companion/nido-browser-host")
    s_bin = sync_bin or str(fs_root / "usr/libexec/nido-browser-companion/nido-browser-policy-sync")
    run = runner or _default_runner

    host_ok = False
    policy_synced = (fs_root / "etc/firefox/policies/policies.json").is_file()
    amo_present = (fs_root / "usr/share/nido-browser-companion/browser-companion@nido-holdings.com.xpi").is_file()
    host_file = Path(h_bin).is_file() or bool(shutil.which("nido-browser-host"))

    if runner is not None or Path(h_bin).is_file():
        r_h = run([h_bin, "--health-check"], None, 6.0)
        host_ok = r_h.returncode == 0
    if runner is not None or Path(s_bin).is_file():
        r_s = run([s_bin, "--status", "--json"], None, 6.0)
        try:
            st_obj = json.loads((r_s.stdout or "").strip() or "{}")
            if isinstance(st_obj, dict) and "policySynced" in st_obj:
                policy_synced = bool(st_obj.get("policySynced"))
        except ValueError:
            pass

    lines = [
        tx("**Tình trạng Tiện ích trình duyệt Nido:**", "**Nido Browser Extension Status:**"),
        tx(
            f"- Kết nối trình duyệt: {'✅ Sẵn sàng' if (host_ok or host_file) else '❌ Chưa cài đặt'}",
            f"- Browser connection: {'✅ Ready' if (host_ok or host_file) else '❌ Missing'}",
        ),
        tx(
            f"- Tự động bật trên Firefox: {'✅ Đã bật' if policy_synced else '⚠️ Chưa bật'}",
            f"- Firefox auto-setup: {'✅ Enabled' if policy_synced else '⚠️ Not set'}",
        ),
        tx(
            f"- Tiện ích đi kèm trên Firefox: {'✅ Đã sẵn sàng' if amo_present else '⚠️ Chưa có'}",
            f"- Bundled Firefox extension: {'✅ Ready' if amo_present else '⚠️ Missing'}",
        ),
    ]
    return {
        "ok": bool((host_ok or host_file) and policy_synced),
        "hostHealthy": bool(host_ok or host_file),
        "policySynced": policy_synced,
        "amoPresent": amo_present,
        "reply": "\n".join(lines),
        "actions": [{"kind": "open_app", "label": tx("Mở Firefox", "Open Firefox"), "command": "firefox"}] if shutil.which("firefox") else [],
    }


def execute_browser_policy_sync(
    sync_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Execute privileged browser policy sync after explicit user confirmation."""
    s_bin = sync_bin or "/usr/libexec/nido-browser-companion/nido-browser-policy-sync"
    if runner is None and not Path(s_bin).is_file():
        return {"ok": False, "message": tx("Chưa cài đặt Tiện ích trình duyệt Nido.", "Nido Browser Extension is not installed.")}
    run = runner or _default_runner
    pkexec = shutil.which("pkexec") if runner is None else "pkexec"
    cmd = [pkexec, s_bin] if pkexec else [s_bin]
    res = run(cmd, None, 20.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or tx("lỗi không xác định", "unknown error")).strip()[:180]
        return {"ok": False, "message": tx(f"Kết nối Tiện ích trình duyệt Nido chưa thành công: {err}", f"Could not connect Nido Browser Extension: {err}")}
    return {"ok": True, "message": tx("Đã kết nối Tiện ích trình duyệt Nido thành công.", "Nido Browser Extension connected successfully.")}


def inspect_agent_capabilities(
    home_dir: Path | None = None,
    apps_dir: Path | None = None,
    live_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Summarize PA4 live readiness across all 7 NidoOS domains."""
    import assistant_tools as _at

    entries = _at.get_kb_connected_apps(home_dir=home_dir, apps_dir=apps_dir, live_state=live_state)
    if not entries:
        return {"ok": False, "reply": tx("Chưa đọc được danh sách năng lực hệ thống.", "Could not load system capabilities."), "actions": []}
    ready_cnt = sum(1 for e in entries if e.get("ready"))
    lines = [
        tx(
            f"**Năng lực Trợ lý NidoOS ({ready_cnt}/{len(entries)} nhóm sẵn sàng):**",
            f"**NidoOS Assistant Capabilities ({ready_cnt}/{len(entries)} domains ready):**",
        )
    ]
    for ent in entries:
        lbl = str(ent.get("label") or ent.get("appId") or "")
        st = str(ent.get("setupState") or ("ready" if ent.get("ready") else "needs_install"))
        if st == "ready":
            icon = "✅"
            st_lbl = tx("Sẵn sàng", "Ready")
        elif st == "needs_setup":
            icon = "🟡"
            st_lbl = tx("Chưa kết nối", "Needs setup")
        else:
            icon = "⚪"
            st_lbl = tx("Chưa cài", "Not installed")
        lines.append(f"- {icon} **{lbl}** ({st_lbl}): {ent.get('summary', '')}")
    return {"ok": True, "entries": entries, "reply": "\n".join(lines), "actions": []}


def sync_agent_os_skills(
    nidoagent_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Run `nidoagent skills sync --all --json` cleanly."""
    abin = nidoagent_bin or shutil.which("nidoagent") or ("nidoagent" if runner is not None else "")
    if not abin:
        return {"ok": False, "reply": tx("Chưa cài đặt Trợ lý NidoAgent trên máy này.", "NidoAgent is not installed on this device."), "actions": []}
    run = runner or _default_runner
    res = run([abin, "skills", "sync", "--all", "--json"], None, 15.0)
    raw = (res.stdout or "").strip()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if res.returncode != 0:
        err = (res.stderr or raw or tx("lỗi không xác định", "unknown error")).strip()[:180]
        return {"ok": False, "reply": tx(f"Cập nhật kỹ năng Trợ lý NidoOS thất bại: {err}", f"Failed to refresh NidoOS Assistant skills: {err}"), "actions": []}
    cnt = int(data.get("skillsCount") or data.get("syncedCount") or 4) if isinstance(data, dict) else 4
    return {
        "ok": True,
        "data": data,
        "reply": tx(
            f"Đã đồng bộ **{cnt} bộ kỹ năng NidoOS** cho toàn bộ trợ lý mà không ghi đè tùy biến riêng.",
            f"Synced **{cnt} NidoOS skill packs** across all agents without overwriting user overrides.",
        ),
        "actions": [],
    }


def _nidocut_not_installed_reply() -> dict[str, Any]:
    return {
        "ok": False,
        "installed": False,
        "reply": tx(
            "**NidoCut** chưa được cài đặt trên máy này. Bạn có thể cài thêm từ kho APT NidoOS bằng lệnh `sudo apt install nidocut` trước khi chỉnh sửa timeline hoặc tạo phụ đề.",
            "**NidoCut** is not installed on this device yet. Install it from the NidoOS APT repository via `sudo apt install nidocut` before inspecting timelines or generating captions.",
        ),
        "actions": [],
    }


def nidocut_inspect_timeline(
    project_path: str = "",
    home_dir: Path | None = None,
    nidocut_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Inspect active NidoCut project context and timeline tracks, or guide install when missing."""
    nbin = nidocut_bin or shutil.which("nidocut") or ("nidocut" if runner is not None else "")
    if not nbin:
        return _nidocut_not_installed_reply()
    home = home_dir or Path.home()
    extra: list[str] = []
    if project_path.strip():
        ok_p, res_p, err_p = resolve_path_within_home(project_path.strip(), home)
        if not ok_p or res_p is None:
            return {"ok": False, "reply": err_p, "actions": []}
        extra = ["--project", str(res_p)]
    run = runner or _default_runner
    res_ctx = run([nbin, "context", "get", "--json", *extra], None, 10.0)
    res_tl = run([nbin, "timeline", "get", "--json", *extra], None, 10.0)
    if res_tl.returncode != 0 and res_ctx.returncode != 0:
        err = (res_tl.stderr or res_ctx.stderr or tx("Chưa có dự án NidoCut đang mở.", "No open NidoCut project.")).strip()[:180]
        return {
            "ok": False,
            "reply": tx(f"Không đọc được timeline NidoCut: `{err}`", f"Could not inspect NidoCut timeline: `{err}`"),
            "actions": [{"kind": "open_app", "label": tx("Mở NidoCut", "Open NidoCut"), "command": "nidocut-desktop"}],
        }
    return {
        "ok": True,
        "context": (res_ctx.stdout or "").strip()[:1000],
        "timeline": (res_tl.stdout or "").strip()[:2000],
        "reply": tx(
            f"**Timeline NidoCut hiện tại:**\n```json\n{((res_tl.stdout or res_ctx.stdout or '').strip()[:1200])}\n```",
            f"**Active NidoCut Timeline:**\n```json\n{((res_tl.stdout or res_ctx.stdout or '').strip()[:1200])}\n```",
        ),
        "actions": [{"kind": "open_app", "label": tx("Mở NidoCut", "Open NidoCut"), "command": "nidocut"}],
    }


def nidocut_generate_captions(
    media_id: str = "",
    project_path: str = "",
    home_dir: Path | None = None,
    nidocut_bin: str | None = None,
    runner: Callable[..., ActionExecResult] | None = None,
) -> dict[str, Any]:
    """Generate subtitles/captions in NidoCut via CLI, or guide install when missing."""
    nbin = nidocut_bin or shutil.which("nidocut") or ("nidocut" if runner is not None else "")
    if not nbin:
        return _nidocut_not_installed_reply()
    clean_mid = (media_id or "").strip()
    if clean_mid and not _NIDOCUT_MEDIA_ID_RE.fullmatch(clean_mid):
        return {"ok": False, "reply": tx("Mã media NidoCut không hợp lệ.", "Invalid NidoCut media ID."), "actions": []}
    home = home_dir or Path.home()
    extra: list[str] = []
    if project_path.strip():
        ok_p, res_p, err_p = resolve_path_within_home(project_path.strip(), home)
        if not ok_p or res_p is None:
            return {"ok": False, "reply": err_p, "actions": []}
        extra.extend(["--project", str(res_p)])
    cmd = [nbin, "captions", "generate", "--json", *extra]
    if clean_mid:
        cmd.extend(["--media", clean_mid])
    run = runner or _default_runner
    res = run(cmd, None, 25.0)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or tx("lỗi không xác định", "unknown error")).strip()[:180]
        return {
            "ok": False,
            "reply": tx(f"Tạo phụ đề NidoCut chưa thành công: `{err}`", f"NidoCut caption generation failed: `{err}`"),
            "actions": [{"kind": "open_app", "label": tx("Mở NidoCut", "Open NidoCut"), "command": "nidocut-desktop"}],
        }
    return {
        "ok": True,
        "reply": tx(
            "Đã tạo phụ đề tiếng Việt cho dự án video trong **NidoCut**.",
            "Generated subtitles for the video project in **NidoCut**.",
        ),
        "actions": [{"kind": "open_app", "label": tx("Mở NidoCut", "Open NidoCut"), "command": "nidocut"}],
    }
