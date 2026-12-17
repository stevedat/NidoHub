#!/usr/bin/env python3
"""NidoHub Desktop — Native GTK4 / Libadwaita Welcome, App Manager & Agent UI."""

from __future__ import annotations

import argparse
import ast
import datetime
import html
import importlib
import json
import os
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

NIDO_HUB_VERSION = "0.3.22"

# Ensure sibling helper modules resolve both installed and in sandbox tests.
_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from core_engine import NidoCoreEngine  # noqa: E402
from i18n import get_lang, get_lang_preference, is_en, set_lang_preference, tr, tx  # noqa: E402

# Lazy-load the 6 core helper modules on first use so cold start, `--first-login`,
# and single-tab launches avoid importing unused Cython .so / hardened .py modules.
_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    # agent_accounts
    "MANAGED_AGENT_SPECS": ("agent_accounts", "MANAGED_AGENT_SPECS"),
    "PROVIDER_API_SECRET_KEYS": ("agent_accounts", "PROVIDER_API_SECRET_KEYS"),
    "CommandResult": ("agent_accounts", "CommandResult"),
    "NidoSecretStore": ("agent_accounts", "NidoSecretStore"),
    "cleanup_active_login_processes": ("agent_accounts", "cleanup_active_login_processes"),
    "connect_agent_provider": ("agent_accounts", "connect_agent_provider"),
    "default_command_runner": ("agent_accounts", "default_command_runner"),
    "disconnect_agent_provider": ("agent_accounts", "disconnect_agent_provider"),
    "plan_managed_install_command": ("agent_accounts", "plan_managed_install_command"),
    "plan_sign_in_command": ("agent_accounts", "plan_sign_in_command"),
    "probe_all_agents": ("agent_accounts", "probe_all_agents"),
    "probe_provider_status": ("agent_accounts", "probe_provider_status"),
    "read_agents_status": ("agent_accounts", "read_agents_status"),
    "resolve_antigravity_platform": ("agent_accounts", "resolve_antigravity_platform"),
    "verify_sha512_hex": ("agent_accounts", "verify_sha512_hex"),
    "write_agents_status": ("agent_accounts", "write_agents_status"),
    # ai_discovery
    "HardwareProfile": ("ai_discovery", "HardwareProfile"),
    "OLLAMA_DEFAULT_BASE_URL": ("ai_discovery", "OLLAMA_DEFAULT_BASE_URL"),
    "build_ai_readiness_report": ("ai_discovery", "build_ai_readiness_report"),
    "compute_capability_matrix": ("ai_discovery", "compute_capability_matrix"),
    "describe_ai_routing_state": ("ai_discovery", "describe_ai_routing_state"),
    "detect_hardware": ("ai_discovery", "detect_hardware"),
    "detect_hardware_fast": ("ai_discovery", "detect_hardware_fast"),
    "ensure_ollama_running": ("ai_discovery", "ensure_ollama_running"),
    "install_ollama_user": ("ai_discovery", "install_ollama_user"),
    "is_ollama_endpoint_active": ("ai_discovery", "is_ollama_endpoint_active"),
    "is_vision_model": ("ai_discovery", "is_vision_model"),
    "list_custom_ollama_models": ("ai_discovery", "list_custom_ollama_models"),
    "live_verify_backend": ("ai_discovery", "live_verify_backend"),
    "parse_ollama_sha256sum": ("ai_discovery", "parse_ollama_sha256sum"),
    "probe_local_ai_runtimes": ("ai_discovery", "probe_local_ai_runtimes"),
    "pull_ollama_model": ("ai_discovery", "pull_ollama_model"),
    "recommend_local_models": ("ai_discovery", "recommend_local_models"),
    "resolve_ollama_binary": ("ai_discovery", "resolve_ollama_binary"),
    "unload_ollama_models": ("ai_discovery", "unload_ollama_models"),
    # app_store
    "CATEGORY_LABELS": ("app_store", "CATEGORY_LABELS"),
    "SOURCE_LABELS": ("app_store", "SOURCE_LABELS"),
    "get_category_label": ("app_store", "get_category_label"),
    "get_source_label": ("app_store", "get_source_label"),
    "NidoAppStore": ("app_store", "NidoAppStore"),
    "OperationHandle": ("app_store", "OperationHandle"),
    "did_package_version_change": ("app_store", "did_package_version_change"),
    "normalize_arch_name": ("app_store", "normalize_arch_name"),
    "split_system_and_store_items": ("app_store", "split_system_and_store_items"),
    "build_system_app_update_statuses": ("app_store", "build_system_app_update_statuses"),
    "write_update_status_cache": ("app_store", "write_update_status_cache"),
    # markdown_render
    "parse_inline_spans": ("markdown_render", "parse_inline_spans"),
    "parse_markdown_blocks": ("markdown_render", "parse_markdown_blocks"),
    "render_markdown_to_gtk_buffer": ("markdown_render", "render_markdown_to_gtk_buffer"),
    "render_markdown_to_plain": ("markdown_render", "render_markdown_to_plain"),
    # nido_account
    "NidoAccountManager": ("nido_account", "NidoAccountManager"),
    # printer_probe
    "UNIVERSAL_ADAPTER_MODELS": ("printer_probe", "UNIVERSAL_ADAPTER_MODELS"),
    "get_universal_adapter_models": ("printer_probe", "get_universal_adapter_models"),
    "build_network_printer_spec": ("printer_probe", "build_network_printer_spec"),
    "probe_printers": ("printer_probe", "probe_printers"),
    # office_formatter
    "extract_topic_from_user_prompt": ("office_formatter", "extract_topic_from_user_prompt"),
    # assistant_tools
    "sanitize_assistant_display_text": ("assistant_tools", "sanitize_assistant_display_text"),
    "DEFAULT_VISIBLE_CHAT_MESSAGES": ("assistant_tools", "DEFAULT_VISIBLE_CHAT_MESSAGES"),
    "append_chat_message": ("assistant_tools", "append_chat_message"),
    "build_assistant_turn_prompt": ("assistant_tools", "build_assistant_turn_prompt"),
    "cancel_reminder": ("assistant_tools", "cancel_reminder"),
    "clear_all_chat_sessions": ("assistant_tools", "clear_all_chat_sessions"),
    "clear_chat_session": ("assistant_tools", "clear_chat_session"),
    "create_chat_session": ("assistant_tools", "create_chat_session"),
    "create_office_document": ("assistant_tools", "create_office_document"),
    "default_ocr_watch_path": ("assistant_tools", "default_ocr_watch_path"),
    "delete_automation": ("assistant_tools", "delete_automation"),
    "delete_chat_session": ("assistant_tools", "delete_chat_session"),
    "slice_visible_chat_messages": ("assistant_tools", "slice_visible_chat_messages"),
    "evaluate_math_expression": ("assistant_tools", "evaluate_math_expression"),
    "extract_urls_from_text": ("assistant_tools", "extract_urls_from_text"),
    "fetch_public_webpage_text": ("assistant_tools", "fetch_public_webpage_text"),
    "fire_reminder_by_id": ("assistant_tools", "fire_reminder_by_id"),
    "list_automations": ("assistant_tools", "list_automations"),
    "list_reminders": ("assistant_tools", "list_reminders"),
    "load_automation_logs": ("assistant_tools", "load_automation_logs"),
    "load_chat_sessions": ("assistant_tools", "load_chat_sessions"),
    "open_in_nidooffice": ("assistant_tools", "open_in_nidooffice"),
    "open_path_in_files": ("assistant_tools", "open_path_in_files"),
    "open_web_url": ("assistant_tools", "open_web_url"),
    "parse_and_execute_ai_actions": ("assistant_tools", "parse_and_execute_ai_actions"),
    "parse_reminder_datetime": ("assistant_tools", "parse_reminder_datetime"),
    "pause_all_automations": ("assistant_tools", "pause_all_automations"),
    "prepare_assistant_context": ("assistant_tools", "prepare_assistant_context"),
    "query_app_knowledge": ("assistant_tools", "query_app_knowledge"),
    "get_kb_connected_apps": ("assistant_tools", "get_kb_connected_apps"),
    "list_kb_user_memory": ("assistant_tools", "list_kb_user_memory"),
    "set_kb_user_memory": ("assistant_tools", "set_kb_user_memory"),
    "delete_kb_user_memory": ("assistant_tools", "delete_kb_user_memory"),
    "query_calendar_events": ("assistant_tools", "query_calendar_events"),
    "validate_hub_action_via_kb": ("assistant_tools", "validate_hub_action_via_kb"),
    "resume_enabled_automations": ("assistant_tools", "resume_enabled_automations"),
    "run_automation_by_id": ("assistant_tools", "run_automation_by_id"),
    "save_automation": ("assistant_tools", "save_automation"),
    "save_chat_sessions": ("assistant_tools", "save_chat_sessions"),
    "schedule_reminder": ("assistant_tools", "schedule_reminder"),
    "should_fetch_url_content": ("assistant_tools", "should_fetch_url_content"),
    "toggle_automation": ("assistant_tools", "toggle_automation"),
    "try_instant_local_command": ("assistant_tools", "try_instant_local_command"),
    # assistant_actions
    "cancel_pending_action": ("assistant_actions", "cancel_pending_action"),
    "confirm_pending_action": ("assistant_actions", "confirm_pending_action"),
    "read_clipboard_text": ("assistant_actions", "read_clipboard_text"),
    "resolve_xdg_user_dir": ("assistant_actions", "resolve_xdg_user_dir"),
    "undo_organize_folder": ("assistant_actions", "undo_organize_folder"),
    # managed_policy
    "effective_ai_state": ("managed_policy", "effective_ai_state"),
    "effective_hub_locks": ("managed_policy", "effective_hub_locks"),
    "evaluate_ai_policy_state": ("managed_policy", "evaluate_ai_policy_state"),
    "format_fleet_timestamp": ("managed_policy", "format_fleet_timestamp"),
    "is_exam_mode_active": ("managed_policy", "is_exam_mode_active"),
    "is_telemetry_locked_off": ("managed_policy", "is_telemetry_locked_off"),
    "load_fleet_ui_status": ("managed_policy", "load_fleet_ui_status"),
    "load_managed_policy": ("managed_policy", "load_managed_policy"),
    "parse_fleet_quick_config": ("managed_policy", "parse_fleet_quick_config"),
    "probe_fleet_server": ("managed_policy", "probe_fleet_server"),
    "read_fleet_sync_logs": ("managed_policy", "read_fleet_sync_logs"),
    # recovery_manager
    "load_recovery_history": ("recovery_manager", "load_recovery_history"),
    "preview_repair_plan": ("recovery_manager", "preview_repair_plan"),
    "record_recovery_event": ("recovery_manager", "record_recovery_event"),
    "run_machine_diagnose": ("recovery_manager", "run_machine_diagnose"),
    "run_user_backup": ("recovery_manager", "run_user_backup"),
    "test_restore_backup": ("recovery_manager", "test_restore_backup"),
    "verify_user_backup": ("recovery_manager", "verify_user_backup"),
    # platform_adapter
    "PlatformAdapter": ("platform_adapter", "PlatformAdapter"),
    "PlatformPaths": ("platform_adapter", "PlatformPaths"),
    "NoopServiceAdapter": ("platform_adapter", "NoopServiceAdapter"),
    "build_host_contract_descriptor": ("platform_adapter", "build_host_contract_descriptor"),
    "create_platform_adapter": ("platform_adapter", "create_platform_adapter"),
    "resolve_platform_paths": ("platform_adapter", "resolve_platform_paths"),
    # core_engine / core_api
    "NidoCoreEngine": ("core_engine", "NidoCoreEngine"),
    "dispatch_core_command": ("core_api", "dispatch_core_command"),
    "redact_secrets": ("core_api", "redact_secrets"),
    "run_core_cli": ("core_api", "run_core_cli"),
}


def _lazy_attr(name: str) -> Any:
    g = globals()
    if name in g:
        return g[name]
    spec = _LAZY_EXPORTS.get(name)
    if spec is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod = importlib.import_module(spec[0])
    val = getattr(mod, spec[1])
    g[name] = val
    return val


def __getattr__(name: str) -> Any:
    return _lazy_attr(name)

PROVIDERS = [
    ("nido", "Tài khoản Nido (Nido AI)"),
    ("gemini", "Google Gemini (Khóa kết nối)"),
    ("openai", "OpenAI (Khóa kết nối)"),
    ("anthropic", "Anthropic Claude (Khóa kết nối)"),
    ("local", "AI ngoại tuyến trên máy"),
]

NAV_TABS: tuple[tuple[str, str, str, str], ...] = (
    ("assistant", "Trợ lý", "user-available-symbolic", "Đang tải Trợ lý..."),
    ("apps", "Ứng dụng", "system-software-install-symbolic", "Đang tải Ứng dụng..."),
    ("settings", "Cài đặt", "preferences-system-symbolic", "Đang tải Cài đặt..."),
)


def get_providers() -> list[tuple[str, str]]:
    """Return (id, localized_label) pairs for AI backend selectors."""
    return [(pid, tr(lbl)) for pid, lbl in PROVIDERS]


def get_nav_tabs() -> tuple[tuple[str, str, str, str], ...]:
    """Return (page_id, localized_title, icon_name, localized_loading) tuples."""
    return tuple((pid, tr(title), icon, tr(loading)) for pid, title, icon, loading in NAV_TABS)

PAGE_ALIASES: dict[str, str] = {
    "assistant": "assistant",
    "agent": "assistant",
    "apps": "apps",
    "updates": "apps",
    "printers": "apps",
    "settings": "settings",
    "appearance": "settings",
    "theme": "settings",
    "fleet": "settings",
    "recovery": "settings",
    "welcome": "settings",
}


def resolve_page_name(raw: str | None) -> str:
    """Resolve canonical or legacy --page identifiers to the 3-tab NidoHub layout."""
    return PAGE_ALIASES.get(str(raw or "").strip().lower(), "assistant")


def wants_fleet_focus(raw: str | None) -> bool:
    """Return True when CLI requested focusing/expanding the Fleet management section."""
    return str(raw or "").strip().lower() == "fleet"


def wants_updates_focus(raw: str | None) -> bool:
    """Return True when CLI requested focusing/expanding the NidoOS System Updates section."""
    return str(raw or "").strip().lower() == "updates"


def wants_recovery_focus(raw: str | None) -> bool:
    """Return True when CLI requested focusing the Diagnostics & Recovery section."""
    return str(raw or "").strip().lower() == "recovery"


def wants_appearance_focus(raw: str | None) -> bool:
    """Return True when CLI requested focusing the Appearance & Top Bar section."""
    return str(raw or "").strip().lower() in {"appearance", "theme"}


def parse_nido_uri(raw: str | None) -> dict[str, Any] | None:
    """Parse nidohub:// or nidofleet:// OS deep links; return None for file paths or other schemes."""
    text = str(raw or "").strip()
    if "://" not in text:
        return None
    parsed = urllib.parse.urlparse(text)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"nidohub", "nidofleet"}:
        return None
    target = (parsed.netloc or parsed.path.lstrip("/") or "").strip().lower()
    if not target and parsed.path:
        target = parsed.path.strip("/").split("/", 1)[0].lower()
    qs = urllib.parse.parse_qs(parsed.query or "")
    focus_update_app = str((qs.get("app") or [""])[0]).strip().lower()
    if scheme == "nidofleet":
        return {"page": "settings", "focus_fleet": True, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_update_app": ""}
    if target in {"ai", "assistant", ""}:
        return {"page": "assistant", "focus_fleet": False, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_update_app": ""}
    if target in {"updates", "update", "system-updates"}:
        return {"page": "apps", "focus_fleet": False, "onboarding": False, "focus_browser": False, "focus_updates": True, "focus_update_app": focus_update_app}
    if target in {"apps", "printers", "store"}:
        return {"page": "apps", "focus_fleet": False, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_update_app": ""}
    if target == "browser":
        return {"page": "settings", "focus_fleet": False, "onboarding": False, "focus_browser": True, "focus_updates": False, "focus_update_app": ""}
    if target == "onboarding":
        return {"page": "settings", "focus_fleet": False, "onboarding": True, "focus_browser": False, "focus_updates": False, "focus_update_app": ""}
    if target == "fleet":
        return {"page": "settings", "focus_fleet": True, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_update_app": ""}
    if target == "recovery":
        return {"page": "settings", "focus_fleet": False, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_recovery": True, "focus_update_app": ""}
    if target in {"appearance", "theme"}:
        return {"page": "settings", "focus_fleet": False, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_appearance": True, "focus_update_app": ""}
    return {"page": "settings", "focus_fleet": False, "onboarding": False, "focus_browser": False, "focus_updates": False, "focus_update_app": ""}


NIDO_SHELL_UUID = "nido-shell@nidoholdings.com"
NIDO_SHELL_SCHEMA = "org.nidoholdings.shell"
_SHELL_BOOL_KEYS = (
    "enable-blur",
    "show-workspace-dots",
    "show-quick-bar-button",
    "show-quick-create",
    "show-nidobox-pill",
    "show-senboard-chip",
    "show-ai-quick-toggle",
    "compact-dock",
)


def parse_gsettings_str_list(raw: str) -> list[str]:
    """Parse GSettings string-array output (`@as [...]` or `[...]`) safely."""
    text = (raw or "").strip()
    if text.startswith("@as "):
        text = text[4:].strip()
    if not text:
        return []
    try:
        parsed = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return []
    if not isinstance(parsed, (list, tuple)):
        return []
    return [str(x).strip() for x in parsed if isinstance(x, str) and str(x).strip()]


def _format_gsettings_str_list(items: list[str]) -> str:
    return "[" + ", ".join(repr(str(x)) for x in items) + "]"


def _parse_gsettings_input_sources(raw: str) -> list[tuple[str, str]]:
    text = (raw or "").strip()
    if text.startswith("@a(ss) "):
        text = text[len("@a(ss) ") :].strip()
    if not text:
        return []
    try:
        parsed = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return []
    if not isinstance(parsed, (list, tuple)):
        return []
    out: list[tuple[str, str]] = []
    for item in parsed:
        if (
            isinstance(item, (list, tuple))
            and len(item) == 2
            and isinstance(item[0], str)
            and isinstance(item[1], str)
        ):
            out.append((item[0], item[1]))
    return out


def _format_gsettings_input_sources(items: list[tuple[str, str]]) -> str:
    return "[" + ", ".join(f"('{kind}', '{ident}')" for kind, ident in items) + "]"


def _gsettings_run(cmd: list[str], runner: Any = None) -> tuple[int, str]:
    try:
        if runner is not None:
            rc, out = runner(cmd)
            return int(rc), str(out or "").strip()
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=2.5, check=False)
        return res.returncode, res.stdout.strip()
    except Exception:
        return 1, ""


def _gio_settings_if_available(schema: str) -> Any:
    """Return a ``Gio.Settings`` instance when GI Gio is available and schema exists, else ``None``."""
    try:
        from gi.repository import Gio as _Gio  # type: ignore

        src = _Gio.SettingsSchemaSource.get_default()
        if src is None or src.lookup(schema, True) is None:
            return None
        return _Gio.Settings.new(schema)
    except Exception:
        return None


def read_nido_shell_enabled(runner: Any = None) -> bool:
    """Return True only when nido-shell@nidoholdings.com is enabled and not disabled in GNOME Shell."""
    if runner is None:
        s_shell = _gio_settings_if_available("org.gnome.shell")
        if s_shell is not None:
            try:
                enabled_list = list(s_shell.get_strv("enabled-extensions") or [])
                disabled_list = list(s_shell.get_strv("disabled-extensions") or [])
                return NIDO_SHELL_UUID in enabled_list and NIDO_SHELL_UUID not in disabled_list
            except Exception:
                pass
    gs = shutil.which("gsettings") if runner is None else "gsettings"
    if not gs:
        return False
    rc_en, out_en = _gsettings_run([gs, "get", "org.gnome.shell", "enabled-extensions"], runner=runner)
    rc_dis, out_dis = _gsettings_run([gs, "get", "org.gnome.shell", "disabled-extensions"], runner=runner)
    enabled_list = parse_gsettings_str_list(out_en) if rc_en == 0 else []
    disabled_list = parse_gsettings_str_list(out_dis) if rc_dis == 0 else []
    return NIDO_SHELL_UUID in enabled_list and NIDO_SHELL_UUID not in disabled_list


def set_nido_shell_enabled(enabled: bool, runner: Any = None) -> bool:
    """Enable or disable nido-shell@nidoholdings.com while preserving all user extensions."""
    gs = shutil.which("gsettings") if runner is None else "gsettings"
    if not gs:
        return False

    if runner is None:
        ge = shutil.which("gnome-extensions")
        if ge:
            subprocess.run(
                [ge, "enable" if enabled else "disable", NIDO_SHELL_UUID],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )

    rc_en, out_en = _gsettings_run([gs, "get", "org.gnome.shell", "enabled-extensions"], runner=runner)
    enabled_list = parse_gsettings_str_list(out_en) if rc_en == 0 else []
    rc_dis, out_dis = _gsettings_run([gs, "get", "org.gnome.shell", "disabled-extensions"], runner=runner)
    disabled_list = parse_gsettings_str_list(out_dis) if rc_dis == 0 else []

    if enabled:
        new_enabled = list(enabled_list)
        if NIDO_SHELL_UUID not in new_enabled:
            new_enabled.append(NIDO_SHELL_UUID)
        new_disabled = [x for x in disabled_list if x != NIDO_SHELL_UUID]
    else:
        new_enabled = [x for x in enabled_list if x != NIDO_SHELL_UUID]
        new_disabled = disabled_list

    rc1, _ = _gsettings_run(
        [gs, "set", "org.gnome.shell", "enabled-extensions", _format_gsettings_str_list(new_enabled)],
        runner=runner,
    )
    rc2 = 0
    if NIDO_SHELL_UUID in disabled_list or (enabled and rc_dis == 0):
        rc2, _ = _gsettings_run(
            [gs, "set", "org.gnome.shell", "disabled-extensions", _format_gsettings_str_list(new_disabled)],
            runner=runner,
        )
    return rc1 == 0 and rc2 == 0


SENBOARD_LANG_OPTIONS: tuple[tuple[str, str], ...] = (
    ("vi", "Tiếng Việt"),
    ("en", "English"),
    ("es", "Español"),
    ("pt", "Português"),
    ("fr", "Français"),
    ("de", "Deutsch"),
    ("id", "Bahasa Indonesia"),
    ("it", "Italiano"),
)
_SENBOARD_LANG_CODES = frozenset(code for code, _ in SENBOARD_LANG_OPTIONS)


def _default_vielotus_config_path() -> Path:
    cfg_root = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return cfg_root / "vielotus" / "config.env"


def _extract_senboard_locale_code(raw: str | None) -> str | None:
    text = (raw or "").strip().strip("'\"")
    if not text:
        return None
    for part in text.split(":"):
        tok = part.strip().strip("'\"").split("@", 1)[0].split(".", 1)[0].strip()
        if not tok:
            continue
        base = re.split(r"[_-]", tok, maxsplit=1)[0].lower()
        if not base or base in {"c", "posix"}:
            continue
        return base
    return None


def _default_senboard_lang_from_locale(
    env: dict[str, str] | None = None,
    locale_file: Path = Path("/etc/default/locale"),
) -> str:
    check_env = os.environ if env is None else env
    for key in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        code = _extract_senboard_locale_code(check_env.get(key))
        if code is not None:
            return code if code in _SENBOARD_LANG_CODES else "en"
    try:
        content = locale_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        content = ""
    sys_loc: dict[str, str] = {}
    for raw_ln in content.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith("export "):
            ln = ln[7:].strip()
        if "=" in ln:
            k, v = ln.split("=", 1)
            sys_loc[k.strip()] = v.strip().strip("'\"")
    for key in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        code = _extract_senboard_locale_code(sys_loc.get(key))
        if code is not None:
            return code if code in _SENBOARD_LANG_CODES else "en"
    return "en"


def _read_vielotus_config_env(cfg_path: Path | None = None) -> dict[str, str]:
    target = cfg_path or _default_vielotus_config_path()
    out: dict[str, str] = {}
    try:
        raw = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        out[k.strip()] = v.strip().strip("'\"")
    return out


def _update_vielotus_config_env(updates: dict[str, str], cfg_path: Path | None = None) -> bool:
    """Atomically update or append KEY="value" entries in ~/.config/vielotus/config.env."""
    target = cfg_path or _default_vielotus_config_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines() if target.is_file() else []
        out_lines: list[str] = []
        written: set[str] = set()
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in line:
                k = line.split("=", 1)[0].strip()
                if k in updates:
                    if k not in written:
                        safe_v = str(updates[k]).replace('"', "").replace("\n", "").replace("\r", "")
                        out_lines.append(f'{k}="{safe_v}"')
                        written.add(k)
                    continue
            out_lines.append(line)
        for k, v in updates.items():
            if k not in written:
                safe_v = str(v).replace('"', "").replace("\n", "").replace("\r", "")
                out_lines.append(f'{k}="{safe_v}"')
        tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, ("\n".join(out_lines) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, target)
        return True
    except OSError:
        return False


THEME_ACCENT_PALETTES: dict[str, dict[str, str]] = {
    "jade": {
        "label_vi": "Ngọc bích",
        "label_en": "Jade",
        "gnome_accent": "teal",
        "yaru_base": "Yaru-prussiangreen",
        "accent_bg_dark": "#0D9488",
        "accent_bg_light": "#0D9488",
        "accent_fg_dark": "#FFFFFF",
        "accent_fg_light": "#FFFFFF",
        "accent_text_dark": "#2DD4BF",
        "accent_text_light": "#0F766E",
        "swatch": "#14B8A6",
    },
    "amber": {
        "label_vi": "Hổ phách",
        "label_en": "Amber",
        "gnome_accent": "yellow",
        "yaru_base": "Yaru-yellow",
        "accent_bg_dark": "#D97706",
        "accent_bg_light": "#B45309",
        "accent_fg_dark": "#FFFFFF",
        "accent_fg_light": "#FFFFFF",
        "accent_text_dark": "#FBBF24",
        "accent_text_light": "#92400E",
        "swatch": "#F59E0B",
    },
    "slate": {
        "label_vi": "Khói bạc",
        "label_en": "Slate",
        "gnome_accent": "slate",
        "yaru_base": "Yaru-blue",
        "accent_bg_dark": "#475569",
        "accent_bg_light": "#334155",
        "accent_fg_dark": "#F8FAFC",
        "accent_fg_light": "#FFFFFF",
        "accent_text_dark": "#CBD5E1",
        "accent_text_light": "#334155",
        "swatch": "#94A3B8",
    },
}

THEME_TEXT_TONES: dict[str, dict[str, str]] = {
    "default": {
        "label_vi": "Dịu mắt",
        "label_en": "Calm",
        "fg_dark": "",
        "fg_light": "",
    },
    "crisp": {
        "label_vi": "Sắc nét",
        "label_en": "Crisp",
        "fg_dark": "#FFFFFF",
        "fg_light": "#020617",
    },
    "warm": {
        "label_vi": "Ấm áp",
        "label_en": "Warm",
        "fg_dark": "#F5EFE4",
        "fg_light": "#292218",
    },
    "tinted": {
        "label_vi": "Theo màu nhấn",
        "label_en": "Accent tint",
        "fg_dark": "",
        "fg_light": "",
    },
}

_TINTED_TEXT_BY_ACCENT: dict[str, tuple[str, str]] = {
    "jade": ("#D6F5F0", "#0B3330"),
    "amber": ("#FDECC8", "#3B2308"),
    "slate": ("#E2E8F0", "#1E293B"),
}

_NIDO_GTK_IMPORT_LINE = '@import url("nido-theme.css");'


def normalize_accent_palette(raw: Any) -> str:
    val = str(raw or "").strip().strip("'\"").lower()
    return val if val in THEME_ACCENT_PALETTES else "jade"


def normalize_text_tone(raw: Any) -> str:
    val = str(raw or "").strip().strip("'\"").lower()
    return val if val in THEME_TEXT_TONES else "default"


def resolve_theme_colors(color_scheme: str, accent_palette: str, text_tone: str) -> dict[str, str]:
    """Return resolved WCAG-checked accent and foreground hex tokens for Dark or Light mode."""
    is_dark = str(color_scheme or "prefer-dark").strip().strip("'\"") == "prefer-dark"
    acc_key = normalize_accent_palette(accent_palette)
    tone_key = normalize_text_tone(text_tone)
    pal = THEME_ACCENT_PALETTES[acc_key]
    if tone_key == "tinted":
        fg_dark, fg_light = _TINTED_TEXT_BY_ACCENT[acc_key]
        fg = fg_dark if is_dark else fg_light
    else:
        tinfo = THEME_TEXT_TONES[tone_key]
        fg = tinfo["fg_dark"] if is_dark else tinfo["fg_light"]
    return {
        "mode": "dark" if is_dark else "light",
        "accent": acc_key,
        "text_tone": tone_key,
        "gnome_accent": pal["gnome_accent"],
        "yaru_theme": f"{pal['yaru_base']}-dark" if is_dark else pal["yaru_base"],
        "accent_bg": pal["accent_bg_dark"] if is_dark else pal["accent_bg_light"],
        "accent_fg": pal["accent_fg_dark"] if is_dark else pal["accent_fg_light"],
        "accent_color": pal["accent_text_dark"] if is_dark else pal["accent_text_light"],
        "fg_color": fg,
    }


def build_user_theme_css(color_scheme: str, accent_palette: str, text_tone: str) -> str:
    """Generate dynamic GTK3/GTK4 `@define-color` CSS snippet for NidoOS accent & text tone."""
    tok = resolve_theme_colors(color_scheme, accent_palette, text_tone)
    lines = [
        "/* Managed by NidoHub Appearance — safe to regenerate */",
        f"@define-color accent_bg_color {tok['accent_bg']};",
        f"@define-color accent_fg_color {tok['accent_fg']};",
        f"@define-color accent_color {tok['accent_color']};",
    ]
    if tok["fg_color"]:
        fg = tok["fg_color"]
        for var in (
            "window_fg_color",
            "view_fg_color",
            "headerbar_fg_color",
            "card_fg_color",
            "popover_fg_color",
            "dialog_fg_color",
            "sidebar_fg_color",
            "theme_fg_color",
            "theme_text_color",
        ):
            lines.append(f"@define-color {var} {fg};")
    return "\n".join(lines) + "\n"


def sync_user_gtk_theme_css(
    color_scheme: str,
    accent_palette: str,
    text_tone: str,
    config_dir: Path | None = None,
) -> bool:
    """Atomically write user GTK3/GTK4 nido-theme.css and ensure idempotent @import."""
    base_cfg = config_dir
    if base_cfg is None:
        xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
        base_cfg = Path(xdg) if xdg else (Path.home() / ".config")
    css_body = build_user_theme_css(color_scheme, accent_palette, text_tone)
    ok_all = True
    for subdir in ("gtk-4.0", "gtk-3.0"):
        gdir = base_cfg / subdir
        try:
            gdir.mkdir(parents=True, exist_ok=True)
            theme_file = gdir / "nido-theme.css"
            tmp_file = gdir / f".nido-theme.css.tmp.{os.getpid()}"
            tmp_file.write_text(css_body, encoding="utf-8")
            os.replace(tmp_file, theme_file)

            gtk_css = gdir / "gtk.css"
            existing = gtk_css.read_text(encoding="utf-8", errors="replace") if gtk_css.is_file() else ""
            if _NIDO_GTK_IMPORT_LINE not in existing:
                merged = f"{_NIDO_GTK_IMPORT_LINE}\n{existing}" if existing else f"{_NIDO_GTK_IMPORT_LINE}\n"
                tmp_main = gdir / f".gtk.css.tmp.{os.getpid()}"
                tmp_main.write_text(merged, encoding="utf-8")
                os.replace(tmp_main, gtk_css)
        except OSError:
            ok_all = False
    return ok_all


def read_shell_ui_prefs(runner: Any = None, vielotus_cfg: Path | None = None) -> dict[str, Any]:
    """Read current Nido Shell & desktop appearance preferences safely (cross-platform defaults)."""
    vl_cfg = _read_vielotus_config_env(vielotus_cfg) if (vielotus_cfg is not None or runner is None) else {}
    raw_lang = (vl_cfg.get("TYPING_LANGUAGE") or "").strip().lower()
    default_lang = raw_lang if raw_lang in _SENBOARD_LANG_CODES else _default_senboard_lang_from_locale()
    raw_im = (vl_cfg.get("INPUT_METHOD") or "").strip().lower()
    prefs: dict[str, Any] = {
        "nido_shell_enabled": True,
        "color_scheme": "prefer-dark",
        "accent_palette": "jade",
        "text_tone": "default",
        "bar_style": "floating-pills",
        "bottom_bar_style": "stage-capsule",
        "enable-blur": False,
        "show-workspace-dots": True,
        "show-quick-bar-button": True,
        "show-quick-create": False,
        "show-nidobox-pill": True,
        "show-senboard-chip": False,
        "show-ai-quick-toggle": True,
        "compact-dock": True,
        "senboard_mode": "vni" if raw_im == "vni" else "telex",
        "senboard_lang": default_lang,
    }
    if runner is None:
        s_iface = _gio_settings_if_available("org.gnome.desktop.interface")
        if s_iface is not None:
            try:
                prefs["nido_shell_enabled"] = read_nido_shell_enabled(runner=None)
                cs = str(s_iface.get_string("color-scheme") or "").strip("'\"")
                if cs in {"prefer-dark", "default", "prefer-light"}:
                    prefs["color_scheme"] = cs
                s_nido = _gio_settings_if_available(NIDO_SHELL_SCHEMA)
                if s_nido is not None:
                    schema_obj = s_nido.get_property("settings-schema") if hasattr(s_nido, "get_property") else None
                    has_key = (lambda kn: schema_obj is None or schema_obj.has_key(kn))
                    if has_key("accent-palette"):
                        prefs["accent_palette"] = normalize_accent_palette(s_nido.get_string("accent-palette"))
                    if has_key("text-tone"):
                        prefs["text_tone"] = normalize_text_tone(s_nido.get_string("text-tone"))
                    bs = str(s_nido.get_string("bar-style") or "").strip("'\"")
                    if bs in {"floating-pills", "solid"}:
                        prefs["bar_style"] = bs
                    bbs = str(s_nido.get_string("bottom-bar-style") or "").strip("'\"")
                    if bbs in {"stage-capsule", "focus-rail", "classic-dock"}:
                        prefs["bottom_bar_style"] = bbs
                    for k in _SHELL_BOOL_KEYS:
                        prefs[k] = bool(s_nido.get_boolean(k))
                s_inp = _gio_settings_if_available("org.gnome.desktop.input-sources")
                if s_inp is not None:
                    mru_raw = s_inp.get_value("mru-sources").unpack() or s_inp.get_value("sources").unpack() or []
                    for item in mru_raw:
                        if isinstance(item, (list, tuple)) and len(item) == 2:
                            low_id = str(item[1]).lower()
                            if "vielotus" in low_id:
                                prefs["senboard_mode"] = "vni" if "vni" in low_id else "telex"
                                break
                return prefs
            except Exception:
                pass

    gs = shutil.which("gsettings") if runner is None else "gsettings"
    if not gs:
        return prefs

    def _get(schema: str, key: str) -> str:
        rc, out = _gsettings_run([gs, "get", schema, key], runner=runner)
        return out if rc == 0 else ""

    prefs["nido_shell_enabled"] = read_nido_shell_enabled(runner=runner)

    cs = _get("org.gnome.desktop.interface", "color-scheme").strip("'\"")
    if cs in {"prefer-dark", "default", "prefer-light"}:
        prefs["color_scheme"] = cs
    ap = _get(NIDO_SHELL_SCHEMA, "accent-palette").strip("'\"")
    if ap in THEME_ACCENT_PALETTES:
        prefs["accent_palette"] = ap
    tt = _get(NIDO_SHELL_SCHEMA, "text-tone").strip("'\"")
    if tt in THEME_TEXT_TONES:
        prefs["text_tone"] = tt
    bs = _get(NIDO_SHELL_SCHEMA, "bar-style").strip("'\"")
    if bs in {"floating-pills", "solid"}:
        prefs["bar_style"] = bs
    bbs = _get(NIDO_SHELL_SCHEMA, "bottom-bar-style").strip("'\"")
    if bbs in {"stage-capsule", "focus-rail", "classic-dock"}:
        prefs["bottom_bar_style"] = bbs
    for k in _SHELL_BOOL_KEYS:
        val = _get(NIDO_SHELL_SCHEMA, k).lower()
        if val in {"true", "false"}:
            prefs[k] = val == "true"

    mru_sources = _parse_gsettings_input_sources(_get("org.gnome.desktop.input-sources", "mru-sources"))
    if not mru_sources:
        mru_sources = _parse_gsettings_input_sources(_get("org.gnome.desktop.input-sources", "sources"))
    for _kind, ident in mru_sources:
        low_id = ident.lower()
        if "vielotus" in low_id:
            prefs["senboard_mode"] = "vni" if "vni" in low_id else "telex"
            break
    return prefs


def apply_shell_ui_pref(
    key: str,
    value: Any,
    runner: Any = None,
    vielotus_cfg: Path | None = None,
    config_dir: Path | None = None,
) -> bool:
    """Persist a single Nido Shell, color-scheme, accent, text-tone, or SenBoard preference."""
    if key == "nido_shell_enabled":
        return set_nido_shell_enabled(bool(value), runner=runner)
    if key == "senboard_lang":
        raw_lang = str(value).strip().lower()
        lang = raw_lang if raw_lang in _SENBOARD_LANG_CODES else "en"
        existing = _read_vielotus_config_env(vielotus_cfg)
        enabled_raw = [
            tok.strip().lower()
            for tok in (existing.get("ENABLED_LANGUAGES") or "").split(",")
            if tok.strip().lower() in _SENBOARD_LANG_CODES
        ]
        ordered_langs: list[str] = [lang]
        for code in (*enabled_raw, "en", "vi"):
            if code not in ordered_langs:
                ordered_langs.append(code)
        patch: dict[str, str] = {
            "TYPING_LANGUAGE": lang,
            "ENABLED_LANGUAGES": ",".join(ordered_langs),
        }
        if "UI_LANGUAGE" not in existing:
            patch["UI_LANGUAGE"] = "auto"
        if "LATIN_AUTO_ACCENT" not in existing:
            patch["LATIN_AUTO_ACCENT"] = "true"
        if vielotus_cfg is not None or runner is None:
            return _update_vielotus_config_env(patch, cfg_path=vielotus_cfg)
        return True
    gs = shutil.which("gsettings") if runner is None else "gsettings"
    if not gs:
        return False
    cmd: list[str]
    if key == "color_scheme":
        scheme = "prefer-dark" if str(value) == "prefer-dark" else "default"
        rc_ap, out_ap = _gsettings_run([gs, "get", NIDO_SHELL_SCHEMA, "accent-palette"], runner=runner)
        accent_key = normalize_accent_palette(out_ap if rc_ap == 0 else "jade")
        rc_tt, out_tt = _gsettings_run([gs, "get", NIDO_SHELL_SCHEMA, "text-tone"], runner=runner)
        tone_key = normalize_text_tone(out_tt if rc_tt == 0 else "default")
        tok = resolve_theme_colors(scheme, accent_key, tone_key)
        rc_cs, _ = _gsettings_run([gs, "set", "org.gnome.desktop.interface", "color-scheme", scheme], runner=runner)
        _gsettings_run([gs, "set", "org.gnome.desktop.interface", "gtk-theme", tok["yaru_theme"]], runner=runner)
        _gsettings_run([gs, "set", "org.gnome.desktop.interface", "icon-theme", tok["yaru_theme"]], runner=runner)
        if config_dir is not None or runner is None:
            sync_user_gtk_theme_css(scheme, accent_key, tone_key, config_dir=config_dir)
        return rc_cs == 0
    if key in {"accent-palette", "accent_palette"}:
        accent_key = normalize_accent_palette(value)
        rc_cs, out_cs = _gsettings_run([gs, "get", "org.gnome.desktop.interface", "color-scheme"], runner=runner)
        scheme_raw = (out_cs if rc_cs == 0 else "prefer-dark").strip("'\"")
        scheme = "prefer-dark" if scheme_raw == "prefer-dark" else "default"
        rc_tt, out_tt = _gsettings_run([gs, "get", NIDO_SHELL_SCHEMA, "text-tone"], runner=runner)
        tone_key = normalize_text_tone(out_tt if rc_tt == 0 else "default")
        tok = resolve_theme_colors(scheme, accent_key, tone_key)
        rc_ap, _ = _gsettings_run([gs, "set", NIDO_SHELL_SCHEMA, "accent-palette", accent_key], runner=runner)
        _gsettings_run([gs, "set", "org.gnome.desktop.interface", "accent-color", tok["gnome_accent"]], runner=runner)
        _gsettings_run([gs, "set", "org.gnome.desktop.interface", "gtk-theme", tok["yaru_theme"]], runner=runner)
        _gsettings_run([gs, "set", "org.gnome.desktop.interface", "icon-theme", tok["yaru_theme"]], runner=runner)
        if config_dir is not None or runner is None:
            sync_user_gtk_theme_css(scheme, accent_key, tone_key, config_dir=config_dir)
        return rc_ap == 0
    if key in {"text-tone", "text_tone"}:
        tone_key = normalize_text_tone(value)
        rc_cs, out_cs = _gsettings_run([gs, "get", "org.gnome.desktop.interface", "color-scheme"], runner=runner)
        scheme_raw = (out_cs if rc_cs == 0 else "prefer-dark").strip("'\"")
        scheme = "prefer-dark" if scheme_raw == "prefer-dark" else "default"
        rc_ap, out_ap = _gsettings_run([gs, "get", NIDO_SHELL_SCHEMA, "accent-palette"], runner=runner)
        accent_key = normalize_accent_palette(out_ap if rc_ap == 0 else "jade")
        rc_tt, _ = _gsettings_run([gs, "set", NIDO_SHELL_SCHEMA, "text-tone", tone_key], runner=runner)
        if config_dir is not None or runner is None:
            sync_user_gtk_theme_css(scheme, accent_key, tone_key, config_dir=config_dir)
        return rc_tt == 0
    elif key == "bar-style":
        style = "solid" if str(value) == "solid" else "floating-pills"
        cmd = [gs, "set", NIDO_SHELL_SCHEMA, "bar-style", style]
    elif key in {"bottom-bar-style", "bottom_bar_style"}:
        raw_bbs = str(value).strip()
        bstyle = raw_bbs if raw_bbs in {"stage-capsule", "focus-rail", "classic-dock"} else "stage-capsule"
        cmd = [gs, "set", NIDO_SHELL_SCHEMA, "bottom-bar-style", bstyle]
    elif key in _SHELL_BOOL_KEYS:
        cmd = [gs, "set", NIDO_SHELL_SCHEMA, key, "true" if bool(value) else "false"]
    elif key == "senboard_mode":
        mode = "vni" if str(value).strip().lower() == "vni" else "telex"
        target = ("ibus", "nido-vielotus-vni") if mode == "vni" else ("ibus", "nido-vielotus")
        default_sources = [("ibus", "nido-vielotus"), ("ibus", "nido-vielotus-vni"), ("xkb", "us")]

        rc_s, out_s = _gsettings_run([gs, "get", "org.gnome.desktop.input-sources", "sources"], runner=runner)
        cur_sources = _parse_gsettings_input_sources(out_s) if rc_s == 0 else []
        base_sources = cur_sources or default_sources
        ordered_sources = [target, *[src for src in base_sources if src != target]]
        _gsettings_run(
            [gs, "set", "org.gnome.desktop.input-sources", "sources", _format_gsettings_input_sources(ordered_sources)],
            runner=runner,
        )

        rc_m, out_m = _gsettings_run([gs, "get", "org.gnome.desktop.input-sources", "mru-sources"], runner=runner)
        cur_mru = _parse_gsettings_input_sources(out_m) if rc_m == 0 else []
        base_mru = cur_mru or ordered_sources
        ordered_mru = [target, *[src for src in base_mru if src != target]]
        rc_set_mru, _ = _gsettings_run(
            [gs, "set", "org.gnome.desktop.input-sources", "mru-sources", _format_gsettings_input_sources(ordered_mru)],
            runner=runner,
        )

        if vielotus_cfg is not None or runner is None:
            _update_vielotus_config_env({"INPUT_METHOD": mode}, cfg_path=vielotus_cfg)
        if runner is None:
            ibus_bin = shutil.which("ibus")
            if ibus_bin:
                _gsettings_run([ibus_bin, "engine", target[1]], runner=None)
        return rc_set_mru == 0
    else:
        return False
    rc, _ = _gsettings_run(cmd, runner=runner)
    return rc == 0


def probe_hardware_drivers(
    sys_pci_root: Path | None = None,
    runner: Any = None,
) -> dict[str, Any]:
    """Detect NVIDIA/Broadcom PCI hardware and optional ubuntu-drivers recommendations."""
    pci_dir = sys_pci_root or Path("/sys/bus/pci/devices")
    has_nvidia = False
    has_broadcom = False
    if pci_dir.is_dir():
        for vendor_file in pci_dir.glob("*/vendor"):
            try:
                vid = vendor_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
            except OSError:
                continue
            if vid == "0x10de":
                has_nvidia = True
            elif vid == "0x14e4":
                has_broadcom = True

    recommended: list[str] = []
    ud_bin = shutil.which("ubuntu-drivers")
    if ud_bin or runner is not None:
        cmd = [ud_bin or "ubuntu-drivers", "devices"]
        try:
            if runner is not None:
                res = runner(cmd, None, 4.0)
                rc = getattr(res, "returncode", 1)
                out = getattr(res, "stdout", "") or ""
            else:
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=4.0)
                rc = proc.returncode
                out = proc.stdout or ""
            if rc == 0:
                for line in out.splitlines():
                    low = line.lower()
                    if "driver" in low and "recommended" in low and ":" in line:
                        pkg = line.split(":", 1)[1].strip().split()[0]
                        if pkg and pkg not in recommended:
                            recommended.append(pkg)
        except Exception:
            pass

    needs_install = bool(recommended or has_nvidia or has_broadcom)
    if recommended:
        summary = tx(
            "Phát hiện trình điều khiển tối ưu mới cho phần cứng của máy.",
            "Recommended hardware driver update available for this device.",
        )
    elif has_nvidia:
        summary = tx(
            "Phát hiện card đồ họa NVIDIA — có thể cài trình điều khiển tối ưu ngay tại đây.",
            "NVIDIA graphics detected — you can install the recommended driver here.",
        )
    elif has_broadcom:
        summary = tx(
            "Phát hiện bộ thu Wi-Fi Broadcom — có thể cài trình điều khiển bổ sung nếu cần.",
            "Broadcom Wi-Fi adapter detected — an additional driver can be installed if needed.",
        )
    else:
        summary = tx(
            "Đang sử dụng trình điều khiển sẵn có của NidoOS (không cần cài thêm).",
            "Using built-in NidoOS drivers (no additional setup needed).",
        )

    return {
        "hasNvidia": has_nvidia,
        "hasBroadcom": has_broadcom,
        "recommended": recommended,
        "needsInstall": needs_install,
        "summary": summary,
    }


CORE_UNREPLACEABLE_LOCAL_PACKAGES = frozenset(
    {
        "apt",
        "base-files",
        "bash",
        "ca-certificates",
        "coreutils",
        "dbus",
        "dpkg",
        "init",
        "libc6",
        "nido-browser-companion",
        "nido-desktop",
        "nido-desktop-settings",
        "nido-hub",
        "nido-ime-bridge",
        "nidoagent-cli",
        "nidoai-gateway",
        "nidobox",
        "nidooffice-cli",
        "nidooffice-desktop",
        "polkitd",
        "sudo",
        "systemd",
        "systemd-sysv",
        "vielotus",
    }
)

PROTECTED_LOCAL_PACKAGES = frozenset(
    {
        "apt",
        "base-files",
        "bash",
        "ca-certificates",
        "coreutils",
        "dbus",
        "dpkg",
        "fwupd",
        "gdm3",
        "gnome-shell",
        "ibus",
        "init",
        "libc6",
        "linux-generic",
        "mutter",
        "nautilus",
        "network-manager",
        "nido-desktop",
        "nido-desktop-settings",
        "nido-hub",
        "nido-ime-bridge",
        "nidoagent-cli",
        "nidoai-gateway",
        "nidobox",
        "nidooffice-cli",
        "nidooffice-desktop",
        "pipewire",
        "polkitd",
        "snapd",
        "sudo",
        "systemd",
        "systemd-sysv",
        "ubuntu-desktop-minimal",
        "ubuntu-minimal",
        "ubuntu-standard",
        "unattended-upgrades",
        "vielotus",
    }
)


def parse_apt_sim_removals(sim_output: str) -> list[str]:
    """Extract package names scheduled for removal from `apt-get -s` output."""
    removed: set[str] = set()
    for line in (sim_output or "").splitlines():
        s = line.strip()
        if s.startswith(("Remv ", "Purg ")):
            parts = s.split()
            if len(parts) >= 2:
                pkg = parts[1].split(":", 1)[0].strip()
                if pkg:
                    removed.add(pkg)
    return sorted(removed)


def evaluate_local_deb_safety(
    deb_path: Path,
    pkg_name: str,
    deb_arch: str,
    host_arch: str,
    runner: Any = None,
) -> dict[str, Any]:
    """Run rootless arch, protected-package, and apt-get -s conflict checks for a local .deb."""
    clean_pkg = str(pkg_name or "").strip()
    norm_deb_arch = _lazy_attr("normalize_arch_name")(str(deb_arch or ""))
    norm_host_arch = _lazy_attr("normalize_arch_name")(str(host_arch or ""))
    is_core_override = clean_pkg in PROTECTED_LOCAL_PACKAGES

    if clean_pkg in CORE_UNREPLACEABLE_LOCAL_PACKAGES:
        return {
            "blocked": True,
            "reason": tx(
                f"Không thể cài đặt: tệp này định thay thế thành phần hệ thống NidoOS ({clean_pkg}).",
                f"Cannot install: this file attempts to replace a core NidoOS component ({clean_pkg}).",
            ),
            "blockedRemovals": [],
            "isCoreOverride": True,
            "notice": "",
        }
    if norm_deb_arch and norm_deb_arch != "all" and norm_deb_arch != norm_host_arch:
        return {
            "blocked": True,
            "reason": tx(
                "Tệp cài đặt này không tương thích với dòng máy NidoOS hiện tại.",
                "This installer is not compatible with this NidoOS device.",
            ),
            "blockedRemovals": [],
            "isCoreOverride": is_core_override,
            "notice": "",
        }

    sim_out = ""
    apt_bin = shutil.which("apt-get")
    if apt_bin or runner is not None:
        cmd = [apt_bin or "apt-get", "-s", "-o", "Debug::NoLocking=true", "install", "--", str(deb_path)]
        try:
            if runner is not None:
                res = runner(cmd, None, 12.0)
                sim_out = getattr(res, "stdout", "") or ""
            else:
                env = dict(os.environ, DEBIAN_FRONTEND="noninteractive", LC_ALL="C.UTF-8")
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, timeout=12.0)
                sim_out = proc.stdout or ""
        except Exception:
            sim_out = ""

    blocked_removals = [p for p in parse_apt_sim_removals(sim_out) if p in PROTECTED_LOCAL_PACKAGES]
    if blocked_removals:
        return {
            "blocked": True,
            "reason": tx(
                "Không thể cài đặt vì tệp này xung đột với thành phần quan trọng của NidoOS.",
                "Cannot install because this file conflicts with essential NidoOS components.",
            ),
            "blockedRemovals": blocked_removals,
            "isCoreOverride": is_core_override,
            "notice": "",
        }

    notice = (
        tx(
            "Cảnh báo: tệp cài đặt này trùng với thành phần cốt lõi của NidoOS — chỉ cài đặt nếu bạn tin cậy nhà phát hành.",
            "Warning: this installer matches a core NidoOS component — only install if you trust the publisher.",
        )
        if is_core_override
        else tx(
            "Tệp cài đặt ngoài kho ứng dụng chính thức NidoOS — chỉ cài từ nhà phát hành đáng tin cậy.",
            "Installer from outside the official NidoOS store — install only from a trusted publisher.",
        )
    )
    return {
        "blocked": False,
        "reason": "",
        "blockedRemovals": [],
        "isCoreOverride": is_core_override,
        "notice": notice,
    }

NIDO_HUB_CSS = """
.nido-status-tile {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.08);
    border-radius: 12px;
    padding: 12px 14px;
}
.nido-status-title {
    font-weight: 700;
    font-size: 0.96em;
}
.nido-status-badge {
    font-size: 0.82em;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
}
.nido-badge-ok {
    background-color: alpha(#14B8A6, 0.16);
    color: #34D399;
}
.nido-badge-warn {
    background-color: alpha(#F59E0B, 0.16);
    color: #FBBF24;
}
.nido-badge-muted {
    background-color: alpha(@window_fg_color, 0.08);
    color: alpha(@window_fg_color, 0.72);
}
.nido-result-frame {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.08);
    border-radius: 12px;
}
.nido-footer-bar {
    border-top: 1px solid alpha(@window_fg_color, 0.08);
    padding-top: 10px;
}
.nido-chat-user {
    background-color: alpha(@accent_bg_color, 0.16);
    border: 1px solid alpha(@accent_bg_color, 0.30);
    border-radius: 14px;
    padding: 10px 14px;
}
.nido-chat-ai {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.08);
    border-radius: 14px;
    padding: 12px 14px;
}
.nido-chat-tv {
    background-color: transparent;
}
.nido-action-card {
    background-color: alpha(@accent_bg_color, 0.09);
    border: 1px solid alpha(@accent_bg_color, 0.26);
    border-radius: 10px;
    padding: 8px 12px;
}
.nido-composer-box {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.12);
    border-radius: 14px;
    padding: 8px 10px;
}
.nido-starter-card {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.09);
    border-radius: 12px;
    padding: 6px 12px;
}
.nido-chip-btn {
    font-size: 0.88em;
    padding: 2px 10px;
    border-radius: 999px;
}
.nido-confirm-card {
    background-color: alpha(#F59E0B, 0.10);
    border: 1px solid alpha(#F59E0B, 0.34);
    border-radius: 12px;
    padding: 10px 12px;
}
.nido-slot-card {
    background-color: alpha(@accent_bg_color, 0.08);
    border: 1px solid alpha(@accent_bg_color, 0.28);
    border-radius: 12px;
    padding: 10px 12px;
}
.nido-pa4-pill {
    font-size: 0.82em;
    font-weight: 600;
    padding: 3px 10px;
    border-radius: 999px;
    border: 1px solid alpha(@window_fg_color, 0.12);
    background-color: @card_bg_color;
}
.nido-pa4-pill-ok {
    background-color: alpha(#10B981, 0.14);
    border-color: alpha(#10B981, 0.30);
    color: #34D399;
}
.nido-pa4-pill-warn {
    background-color: alpha(#F59E0B, 0.14);
    border-color: alpha(#F59E0B, 0.32);
    color: #FBBF24;
}
.nido-app-card {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.09);
    border-radius: 12px;
    padding: 14px 16px;
}
.nido-cat-pill {
    font-size: 0.86em;
    font-weight: 600;
    padding: 4px 12px;
    border-radius: 999px;
}
.nido-cat-pill-active {
    background-color: alpha(@accent_bg_color, 0.20);
    border: 1px solid alpha(@accent_color, 0.48);
    color: @accent_color;
}
.nido-step-pill {
    font-size: 0.84em;
    font-weight: 600;
    padding: 4px 12px;
    border-radius: 999px;
    background-color: alpha(@window_fg_color, 0.07);
    color: alpha(@window_fg_color, 0.72);
}
.nido-step-pill-active {
    background-color: alpha(@accent_bg_color, 0.20);
    border: 1px solid alpha(@accent_color, 0.45);
    color: @accent_color;
}
.nido-step-pill-done {
    background-color: alpha(#10B981, 0.16);
    color: #34D399;
}
.nido-sidebar-row {
    padding: 8px 10px;
    border-radius: 10px;
}
.nido-choice-tile {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.09);
    border-radius: 12px;
    padding: 8px 12px;
    font-weight: 600;
}
.nido-choice-tile:hover {
    border-color: alpha(@accent_color, 0.40);
}
.nido-choice-tile-active {
    background-color: alpha(@accent_bg_color, 0.20);
    border: 1px solid alpha(@accent_color, 0.58);
    color: @accent_color;
}
.nido-swatch-dot {
    min-width: 11px;
    min-height: 11px;
    border-radius: 999px;
    border: 1px solid alpha(@window_fg_color, 0.22);
}
.nido-swatch-jade { background-color: #14B8A6; }
.nido-swatch-amber { background-color: #F59E0B; }
.nido-swatch-slate { background-color: #94A3B8; }
.nido-eco-tile {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.09);
    border-radius: 14px;
    padding: 12px 14px;
}
.nido-eco-tile:hover {
    border-color: alpha(@accent_color, 0.45);
}
.nido-quick-pick-bar {
    background-color: @card_bg_color;
    border: 1px solid alpha(@window_fg_color, 0.09);
    border-radius: 14px;
    padding: 10px 14px;
}
"""

GEMINI_FREE_KEY_URL = "https://aistudio.google.com/apikey"

REQUIRED_AGENT_PROVIDER_IDS = ("nido", "agy", "codex", "claude")
REQUIRED_AGENT_LABELS = {
    "nido": "Tài khoản Nido",
    "agy": "Google / Gemini",
    "codex": "ChatGPT / OpenAI",
    "claude": "Claude / Anthropic",
}


def evaluate_ai_onboarding_gate(
    ai_enabled: bool,
    agent_states: list[dict[str, Any]],
    nido_account: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate whether mandatory first-run AI onboarding may complete.

    Policy:
    - AI OFF -> allowed to complete immediately without signing in.
    - AI ON  -> requires at least 1 signed-in AI account (Tài khoản Nido,
      Google/Gemini, ChatGPT, or Claude); API keys may be added optionally.
    """
    signed_ids: list[str] = []
    if isinstance(nido_account, dict) and bool(nido_account.get("signedIn")):
        signed_ids.append("nido")
    for entry in agent_states:
        pid = str(entry.get("id") or "")
        if pid in REQUIRED_AGENT_PROVIDER_IDS and bool(entry.get("signedIn")):
            if pid not in signed_ids:
                signed_ids.append(pid)
    signed_labels = [
        tr(REQUIRED_AGENT_LABELS.get(pid, pid)) if pid == "nido" else REQUIRED_AGENT_LABELS.get(pid, pid)
        for pid in signed_ids
    ]

    if not ai_enabled:
        return {
            "aiEnabled": False,
            "signedInProviders": signed_ids,
            "signedInLabels": signed_labels,
            "canComplete": True,
            "statusBadge": tx("AI đang tắt", "AI is off"),
            "reasonVi": tx(
                "Chế độ AI đang tắt — bấm 'Hoàn tất & Vào màn hình chính' để tiếp tục. "
                "Bạn có thể bật lại AI bất cứ lúc nào trong NidoHub.",
                "AI mode is off — click 'Finish & Continue' to enter the desktop. "
                "You can re-enable AI anytime in NidoHub.",
            ),
        }

    if signed_ids:
        joined = ", ".join(signed_labels)
        return {
            "aiEnabled": True,
            "signedInProviders": signed_ids,
            "signedInLabels": signed_labels,
            "canComplete": True,
            "statusBadge": tx(
                f"Đã kết nối {len(signed_ids)} tài khoản",
                f"{len(signed_ids)} account{'s' if len(signed_ids) > 1 else ''} connected",
            ),
            "reasonVi": tx(
                f"Sẵn sàng với {joined}. Bấm 'Hoàn tất & Bắt đầu dùng NidoOS' để tiếp tục.",
                f"Ready with {joined}. Click 'Finish & Start Using NidoOS' to continue.",
            ),
        }

    return {
        "aiEnabled": True,
        "signedInProviders": [],
        "signedInLabels": [],
        "canComplete": False,
        "statusBadge": tx("Chưa kết nối tài khoản", "Account sign-in needed"),
        "reasonVi": tx(
            "Khi bật Trợ lý AI: bắt buộc đăng nhập ít nhất 1 tài khoản bên dưới "
            "(hoặc tắt công tắc Trợ lý AI).",
            "When AI is enabled, sign in to at least 1 account below "
            "(or turn AI off).",
        ),
    }


def escape_markup(text: str) -> str:
    """Escape text for GTK/Libadwaita widgets whose labels parse Pango markup."""
    return html.escape(text, quote=False)


class NidoHubBackend(NidoCoreEngine):
    """Headless-testable state and process backend for NidoHub extending NidoCoreEngine."""

    def __init__(
        self,
        home_dir: Path | None = None,
        catalog_path: Path | None = None,
        secret_store: Any = None,
        managed_policy_path: Path | None = None,
        platform_adapter: Any = None,
    ) -> None:
        super().__init__(
            home_dir=home_dir,
            catalog_path=catalog_path,
            secret_store=secret_store,
            managed_policy_path=managed_policy_path,
            platform_adapter=platform_adapter,
        )
        self._app_store: Any = None

    @property
    def app_store(self) -> Any:
        if self._app_store is None:
            self._app_store = _lazy_attr("NidoAppStore")(
                catalog_path=self.catalog_path,
                home_dir=self.home_dir,
            )
        return self._app_store

    @app_store.setter
    def app_store(self, value: Any) -> None:
        self._app_store = value

    def _on_gateway_activated(self, restart_service: bool) -> None:
        if restart_service:
            try:
                _lazy_attr("resume_enabled_automations")(self.home_dir)
            except Exception:
                pass

    def _on_gateway_deactivated(self, restart_service: bool) -> None:
        if restart_service:
            try:
                _lazy_attr("pause_all_automations")(self.home_dir)
            except Exception:
                pass
            try:
                _lazy_attr("unload_ollama_models")()
            except Exception:
                pass

    def complete_ai_onboarding(
        self,
        ai_enabled: bool,
        primary_backend: str = "gemini",
        gemini_key: str = "",
        openai_key: str = "",
        anthropic_key: str = "",
        local_base_url: str = "",
        local_model: str = "",
        restart_service: bool = True,
        verify_live: bool = False,
        agent_states: list[dict[str, Any]] | None = None,
    ) -> tuple[bool, str]:
        if not ai_enabled:
            msg = self.set_ai_enabled(
                False,
                restart_service=restart_service,
                mark_completed=True,
                signed_in_providers=[],
            )
            return True, msg

        states = agent_states if agent_states is not None else self.probe_agent_accounts(persist=True)
        nido_status = self.get_nido_account_status(refresh_quota=False)
        gate = evaluate_ai_onboarding_gate(True, states, nido_account=nido_status)
        if not gate["canComplete"]:
            return False, gate["reasonVi"]

        has_any_api_key = any(
            k.strip() for k in (gemini_key, openai_key, anthropic_key, local_base_url)
        )
        chosen_backend = primary_backend
        if "nido" in gate["signedInProviders"] and not has_any_api_key and chosen_backend not in {"local"}:
            chosen_backend = "nido"
        should_verify = bool(verify_live and has_any_api_key)
        save_msg = self.save_ai_settings(
            primary_backend=chosen_backend,
            gemini_key=gemini_key,
            openai_key=openai_key,
            anthropic_key=anthropic_key,
            local_base_url=local_base_url,
            local_model=local_model,
            restart_service=restart_service,
            verify_live=should_verify,
        )
        # Ensure NIDOAI_ENABLED=1 & ai-policy.json reflect completed ON state
        env = self.load_env_file_only()
        env["NIDOAI_ENABLED"] = "1"
        self._write_env_file(env)
        self._write_ai_policy(True, True, gate["signedInProviders"])
        joined = ", ".join(gate["signedInLabels"])
        if has_any_api_key:
            return True, tx(f"Hoàn tất thiết lập AI ({joined}). {save_msg}", f"AI setup complete ({joined}). {save_msg}")
        return True, tx(f"Hoàn tất thiết lập AI với {joined}!", f"AI setup complete with {joined}!")

    def save_ai_settings(
        self,
        primary_backend: str,
        gemini_key: str = "",
        openai_key: str = "",
        anthropic_key: str = "",
        local_base_url: str = "",
        restart_service: bool = True,
        local_model: str = "",
        verify_live: bool = False,
    ) -> str:
        if primary_backend not in {"nido", "gemini", "openai", "anthropic", "local"}:
            raise ValueError(f"Invalid backend: {primary_backend}")
        if self.get_hub_locks().get("lockAiSettings"):
            return tr("Cấu hình AI đang được quản trị viên khóa theo chính sách tổ chức.")

        self.config_dir.mkdir(parents=True, exist_ok=True)

        env = self.load_env_file_only()
        if len(env.get("NIDOAI_CLIENT_TOKEN", "")) < 16:
            env["NIDOAI_CLIENT_TOKEN"] = f"nidoai_{secrets.token_hex(24)}"

        env["NIDOAI_PRIMARY_BACKEND"] = primary_backend

        keyring_active = self.secret_store.is_keyring_active
        stored_any_in_keyring = False
        for key_name, raw_val in (
            ("GEMINI_API_KEY", gemini_key),
            ("OPENAI_API_KEY", openai_key),
            ("ANTHROPIC_API_KEY", anthropic_key),
        ):
            trimmed = raw_val.strip()
            if not trimmed:
                continue
            if keyring_active and self.secret_store.set_secret(key_name, trimmed):
                # Strip plaintext key from .env.local once safely persisted to OS Keyring.
                env.pop(key_name, None)
                stored_any_in_keyring = True
            else:
                env[key_name] = trimmed

        if local_base_url.strip():
            env["NIDOAI_LOCAL_BASE_URL"] = local_base_url.strip()
        elif primary_backend == "local":
            env["NIDOAI_LOCAL_BASE_URL"] = _lazy_attr("OLLAMA_DEFAULT_BASE_URL")
        else:
            env.pop("NIDOAI_LOCAL_BASE_URL", None)

        if local_model.strip():
            env["NIDOAI_LOCAL_MODEL"] = local_model.strip()

        live_note = ""
        if verify_live:
            if primary_backend == "nido":
                _, nido_msg, _ = self.nido_account.refresh_session(force=False)
                live_note = f" · {nido_msg}"
            else:
                resolved_key = {
                    "gemini": gemini_key.strip() or self.load_env().get("GEMINI_API_KEY", ""),
                    "openai": openai_key.strip() or self.load_env().get("OPENAI_API_KEY", ""),
                    "anthropic": anthropic_key.strip() or self.load_env().get("ANTHROPIC_API_KEY", ""),
                    "local": "",
                }.get(primary_backend, "")
                v_res = _lazy_attr("live_verify_backend")(
                    primary_backend,
                    api_key=resolved_key,
                    local_base_url=env.get("NIDOAI_LOCAL_BASE_URL", ""),
                    local_model=env.get("NIDOAI_LOCAL_MODEL", ""),
                )
                if primary_backend == "local" and v_res.get("selectedModel") and not local_model.strip():
                    env["NIDOAI_LOCAL_MODEL"] = str(v_res["selectedModel"])
                live_note = f" · {v_res['message']}"

        self._write_env_file(env)

        self.welcome_done_file.write_text(
            datetime.datetime.now(datetime.timezone.utc).isoformat() + "\n",
            encoding="utf-8",
        )

        self._apply_gateway_service_state(True, restart_service=restart_service)

        if stored_any_in_keyring:
            return tx(
                f"Đã lưu cấu hình NidoAI ({self.secret_store.mode_label_vi()})!{live_note}",
                f"Saved NidoAI settings ({self.secret_store.mode_label_vi()})!{live_note}",
            )
        return tx(f"Đã lưu cấu hình NidoAI!{live_note}", f"Saved NidoAI settings!{live_note}")

    def probe_gateway_health_detail(self) -> dict[str, Any] | None:
        env = self.load_env_file_only()
        port = os.environ.get("NIDOAI_PORT") or env.get("NIDOAI_PORT") or "18090"
        url = f"http://127.0.0.1:{port}/healthz"
        import urllib.request

        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data if isinstance(data, dict) else None
        except Exception:
            return None

    def probe_gateway_health(self) -> tuple[bool, str]:
        payload = self.probe_gateway_health_detail()
        if not payload:
            return False, tx(
                "Trợ lý AI NidoOS đang chuẩn bị khởi động (sẽ tự bật sau khi lưu cài đặt)",
                "NidoOS AI Assistant is starting up (activates automatically after saving settings)",
            )
        pb = payload.get("primaryBackend", {})
        kind = pb.get("kind", "gemini")
        configured = bool(pb.get("configured", False))
        configured_raw = bool(pb.get("configuredRaw", configured))
        reachable = bool(pb.get("reachable", configured))
        caps = payload.get("capabilities", {})
        vision_txt = tx(" · hỗ trợ ảnh", " · Vision ready") if caps.get("vision") else ""
        if kind == "nido":
            nido_acct = self.get_nido_account_status(refresh_quota=False)
            if nido_acct.get("signedIn") and configured:
                email_lbl = nido_acct.get("email") or tr("Tài khoản Nido")
                plan_lbl = nido_acct.get("planName") or "Nido"
                return True, tx(f"Đang dùng {email_lbl} ({plan_lbl})", f"Using {email_lbl} ({plan_lbl})")
            return True, tx("Chưa đăng nhập Tài khoản Nido hoặc nguồn AI", "Not signed in to Nido Account or AI source")
        if kind == "local" and configured_raw and not reachable:
            state_txt = tx("chưa bật AI ngoại tuyến", "offline AI not running")
        elif kind == "local" and configured and reachable:
            local_info = _lazy_attr("probe_local_ai_runtimes")(self.home_dir)
            if not local_info.get("hasReadyLocalModel"):
                state_txt = tx("AI ngoại tuyến đã bật nhưng chưa tải mô hình nào", "offline AI ready with 0 models")
            else:
                v_note = tx(" · hỗ trợ ảnh", " · Vision") if local_info.get("hasVisionLocalModel") else tx(" · chỉ văn bản", " · text only")
                m_cnt = len(local_info["installedModels"])
                state_txt = tx(f"sẵn sàng ({m_cnt} mô hình{v_note})", f"ready ({m_cnt} model(s){v_note})")
        elif configured and reachable:
            state_txt = tx(f"sẵn sàng{vision_txt}", f"ready{vision_txt}")
        else:
            state_txt = tx("chưa kết nối tài khoản hoặc mô hình AI", "no AI account or model configured")
        kind_lbl = {
            "nido": "Nido AI",
            "gemini": "Google Gemini",
            "openai": "OpenAI",
            "anthropic": "Claude",
            "local": tx("AI ngoại tuyến", "Offline AI"),
        }.get(kind, kind)
        return True, tx(f"Trợ lý AI đang hoạt động ({kind_lbl} — {state_txt})", f"AI Assistant active ({kind_lbl} — {state_txt})")

    @staticmethod
    def _nido_profile_can_be_primary(profile: dict[str, Any] | None) -> bool:
        if not isinstance(profile, dict):
            return False
        if not bool(profile.get("isPro", False)):
            return False
        quota = profile.get("quota")
        if isinstance(quota, dict):
            return int(quota.get("aiCreditsRemaining") or 0) > 0
        return True

    def _activate_nido_account_gateway_env(self, set_as_primary: bool = True) -> None:
        env = self.load_env_file_only()
        if len(env.get("NIDOAI_CLIENT_TOKEN", "")) < 16:
            env["NIDOAI_CLIENT_TOKEN"] = f"nidoai_{secrets.token_hex(24)}"
        env["NIDOAI_ENABLED"] = "1"
        if set_as_primary:
            env["NIDOAI_PRIMARY_BACKEND"] = "nido"
        self._write_env_file(env)

    def login_nido_account(
        self,
        email: str,
        password: str,
        set_as_primary: bool = True,
        restart_service: bool = True,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        ok, msg, profile = self.nido_account.login(email, password, set_as_primary=set_as_primary)
        if ok:
            effective_primary = bool(set_as_primary and self._nido_profile_can_be_primary(profile))
            self._activate_nido_account_gateway_env(set_as_primary=effective_primary)
            cur = self.load_ai_policy()
            providers = list(cur.get("signedInProviders") or [])
            if "nido" not in providers:
                providers.insert(0, "nido")
            self._write_ai_policy(bool(cur.get("setupCompleted", False)), True, providers)
            self._apply_gateway_service_state(True, restart_service=restart_service)
        return ok, msg, profile

    def register_nido_account(
        self,
        email: str,
        password: str,
        full_name: str = "",
        set_as_primary: bool = True,
        restart_service: bool = True,
    ) -> tuple[bool, str, dict[str, Any]]:
        ok, msg, detail = self.nido_account.register(
            email, password, full_name=full_name, set_as_primary=set_as_primary
        )
        if ok and detail.get("profile"):
            effective_primary = bool(
                set_as_primary and self._nido_profile_can_be_primary(detail.get("profile"))
            )
            self._activate_nido_account_gateway_env(set_as_primary=effective_primary)
            cur = self.load_ai_policy()
            providers = list(cur.get("signedInProviders") or [])
            if "nido" not in providers:
                providers.insert(0, "nido")
            self._write_ai_policy(bool(cur.get("setupCompleted", False)), True, providers)
            self._apply_gateway_service_state(True, restart_service=restart_service)
        return ok, msg, detail

    def resend_nido_confirmation(self, email: str) -> tuple[bool, str]:
        return self.nido_account.resend_confirmation(email)

    def logout_nido_account(self, restart_service: bool = True) -> tuple[bool, str]:
        ok, msg = self.nido_account.logout()
        cur = self.load_ai_policy()
        providers = [p for p in (cur.get("signedInProviders") or []) if p != "nido"]
        self._write_ai_policy(
            bool(cur.get("setupCompleted", False)),
            bool(cur.get("aiEnabled", True)),
            providers,
        )
        self._apply_gateway_service_state(self.is_ai_enabled(), restart_service=restart_service)
        return ok, msg

    def set_os_sync_enabled(self, enabled: bool) -> dict[str, Any] | None:
        return self.nido_account.set_sync_enabled(enabled)

    def export_os_sync_bundle(self, dest_path: Path | None = None) -> tuple[bool, str, Path]:
        return self.nido_account.export_sync_bundle(dest_path=dest_path)

    def import_os_sync_bundle(
        self, src_path: Path | None = None, restart_service: bool = True
    ) -> tuple[bool, str, list[str]]:
        ok, msg, restored = self.nido_account.import_sync_bundle(src_path=src_path)
        if ok and "ai-policy" in restored:
            self._apply_gateway_service_state(self.is_ai_enabled(), restart_service=restart_service)
        return ok, msg, restored

    def get_cached_ai_readiness_report(self) -> dict[str, Any]:
        """Instantaneous cached snapshot using zero subprocesses or HTTP probes for UI startup."""
        hw = _lazy_attr("detect_hardware_fast")(self.home_dir)
        empty_local: dict[str, Any] = {
            "ollama": {
                "installed": False,
                "running": False,
                "state": "checking",
                "models": [],
                "visionModels": [],
            },
            "runtimes": [],
            "activeRuntime": None,
            "installedModels": [],
            "visionModels": [],
            "hasReadyLocalModel": False,
            "hasVisionLocalModel": False,
        }
        cached_map = _lazy_attr("read_agents_status")(self.nidoai_dir)
        cached_states: list[dict[str, Any]] = []
        for spec in _lazy_attr("MANAGED_AGENT_SPECS"):
            entry = dict(
                cached_map.get(spec.id)
                or {
                    "id": spec.id,
                    "installed": False,
                    "signedIn": False,
                    "authMethod": spec.auth_method,
                    "source": "nidohub",
                }
            )
            cached_states.append(entry)
        nido_acct = self.get_nido_account_status(refresh_quota=False)
        rep = _lazy_attr("build_ai_readiness_report")(
            hw, empty_local, None, cached_states, nido_account=nido_acct
        )
        rep["ollamaStatusVi"] = tr("Đang kiểm tra AI ngoại tuyến...")
        rep["agents"] = cached_states
        return rep

    def get_ai_readiness_report(
        self, persist_agents: bool = False, refresh_nido: bool = False
    ) -> dict[str, Any]:
        hw = _lazy_attr("detect_hardware")(self.home_dir)
        local_info = _lazy_attr("probe_local_ai_runtimes")(self.home_dir)
        gw_health = self.probe_gateway_health_detail()
        agents = self.probe_agent_accounts(persist=persist_agents)
        nido_acct = self.get_nido_account_status(refresh_quota=refresh_nido)
        rep = _lazy_attr("build_ai_readiness_report")(
            hw, local_info, gw_health, agents, nido_account=nido_acct
        )
        rep["agents"] = agents
        return rep

    def probe_agent_accounts(self, persist: bool = True) -> list[dict[str, Any]]:
        return _lazy_attr("probe_all_agents")(self.home_dir, self.nidoai_dir, persist=persist)

    def connect_agent(self, provider_id: str) -> tuple[bool, str]:
        # Uses zero-root SHA-512-verified user-scoped npm bootstrap automatically when npm is missing.
        return _lazy_attr("connect_agent_provider")(provider_id, self.home_dir, self.nidoai_dir)

    def install_ollama(self, on_progress: Any = None) -> tuple[bool, str]:
        if not shutil.which("zstd"):
            if on_progress:
                on_progress(3, tr("Đang chuẩn bị công cụ cài đặt NidoOS..."))
            ok_z, msg_z, _ = self.app_store.install_item(
                {"name": "zstd", "source": "ubuntu-apt", "packages": ["zstd"]}
            )
            if not ok_z:
                return False, tx(
                    f"Không cài được thành phần giải nén: {msg_z}",
                    f"Could not install extraction component: {msg_z}",
                )
        ok, msg, _ = _lazy_attr("install_ollama_user")(self.home_dir, on_progress=on_progress)
        return ok, msg

    def activate_local_model(self, model_name: str) -> tuple[bool, str]:
        clean_model = model_name.strip()
        if not clean_model:
            return False, tr("Tên mô hình AI ngoại tuyến không được để trống.")
        ol_bin = _lazy_attr("resolve_ollama_binary")(self.home_dir)
        if ol_bin:
            _lazy_attr("ensure_ollama_running")(self.home_dir, ol_bin)
        saved_msg = self.save_ai_settings(
            primary_backend="local",
            local_base_url=_lazy_attr("OLLAMA_DEFAULT_BASE_URL"),
            local_model=clean_model,
            restart_service=True,
            verify_live=True,
        )
        return True, tx(
            f"Đã bật AI ngoại tuyến với mô hình {clean_model}. {saved_msg}",
            f"Enabled offline AI with {clean_model}. {saved_msg}",
        )

    def pull_and_activate_local_model(
        self,
        model_name: str,
        on_progress: Any = None,
        handle: Any = None,
        skip_pull: bool = False,
    ) -> tuple[bool, str]:
        if skip_pull:
            return self.activate_local_model(model_name)
        ok_p, msg_p = _lazy_attr("pull_ollama_model")(
            model_name, self.home_dir, on_progress=on_progress, handle=handle
        )
        if not ok_p:
            return False, msg_p
        saved_msg = self.save_ai_settings(
            primary_backend="local",
            local_base_url=_lazy_attr("OLLAMA_DEFAULT_BASE_URL"),
            local_model=model_name,
            restart_service=True,
            verify_live=True,
        )
        return True, f"{msg_p} {saved_msg}"

    def unload_local_models(
        self,
        stop_user_service: bool = False,
        unload_fn: Any = None,
    ) -> tuple[bool, str]:
        """Evict loaded Ollama weights from RAM/VRAM; optionally stop NidoOS user ollama.service."""
        unloader = unload_fn or _lazy_attr("unload_ollama_models")
        ok_u, unloaded, msg_u = unloader()
        stopped_user = False
        if stop_user_service:
            stopped_user = bool(self._platform_adapter.services.stop_local_runtime("ollama", home_dir=self.home_dir))
        if stopped_user and not unloaded:
            return True, tr("Đã tắt AI ngoại tuyến để giải phóng bộ nhớ RAM.")
        if stopped_user:
            return ok_u, f"{msg_u} " + tx("Đã tắt AI ngoại tuyến trên máy.", "Stopped offline AI on this device.")
        return ok_u, msg_u

    def deactivate_local_model(
        self,
        restart_service: bool = True,
        unload_fn: Any = None,
        agent_states: list[dict[str, Any]] | None = None,
    ) -> tuple[bool, str]:
        """Deactivate Ollama as primary backend, release loaded RAM, and restore best cloud/account route."""
        self.unload_local_models(stop_user_service=True, unload_fn=unload_fn)
        full_env = self.load_env()
        nido_status = self.get_nido_account_status(refresh_quota=False)
        nido_pro = bool(nido_status.get("signedIn") and nido_status.get("isPro"))
        agents = (
            agent_states
            if agent_states is not None
            else _lazy_attr("read_agents_status")(self.nidoai_dir)
        )
        signed_agents = [
            AGENT_DISPLAY_LABELS.get(str(a.get("id", "")).lower(), str(a.get("id", "")))
            for a in (agents or [])
            if isinstance(a, dict) and a.get("signedIn") and a.get("id")
        ]

        if nido_pro and (full_env.get("NIDO_ACCOUNT_ACCESS_TOKEN") or full_env.get("NIDO_ACCOUNT_REFRESH_TOKEN")):
            fallback = "nido"
            target_label = tr("Tài khoản Nido")
        elif (full_env.get("GEMINI_API_KEY") or "").strip():
            fallback = "gemini"
            target_label = "Google Gemini"
        elif (full_env.get("OPENAI_API_KEY") or "").strip():
            fallback = "openai"
            target_label = "OpenAI"
        elif (full_env.get("ANTHROPIC_API_KEY") or "").strip():
            fallback = "anthropic"
            target_label = "Anthropic Claude"
        else:
            # CLI-only (e.g. Google Pro/Ultra via agy) or unconfigured:
            # clear NIDOAI_LOCAL_BASE_URL cleanly without logging out agy or nagging for API key.
            fallback = "gemini"
            target_label = (
                tx(f"tài khoản {', '.join(signed_agents)}", f"{', '.join(signed_agents)}")
                if signed_agents
                else tx("chế độ chờ", "standby")
            )

        # Preserve NIDOAI_LOCAL_MODEL so re-enabling Ollama later recalls the user's model
        saved_local_model = (full_env.get("NIDOAI_LOCAL_MODEL") or "").strip()
        self.save_ai_settings(
            primary_backend=fallback,
            local_base_url="",
            local_model=saved_local_model,
            restart_service=restart_service,
            verify_live=False,
        )
        return (
            True,
            tx(
                f"Đã tắt AI ngoại tuyến và giải phóng RAM — chuyển về {target_label}.",
                f"Stopped offline AI and freed RAM — switched back to {target_label}.",
            ),
        )

    def disconnect_agent(self, provider_id: str) -> tuple[bool, str]:
        return _lazy_attr("disconnect_agent_provider")(provider_id, self.home_dir, self.nidoai_dir)

    def load_catalog_items(
        self,
        include_arch_probe: bool = False,
        hide_unsupported: bool = True,
    ) -> list[dict[str, Any]]:
        return self.app_store.load_catalog_entries(
            include_arch_probe=include_arch_probe,
            hide_unsupported=hide_unsupported,
        )

    def install_packages(self, packages: list[str]) -> tuple[bool, str]:
        if not self._platform_adapter.capabilities.get("systemPackages", False):
            return False, tx(
                "Cài đặt gói hệ thống chỉ áp dụng trên NidoOS.",
                "System package installation is only available on NidoOS.",
            )
        ok, msg, _ = self.app_store.install_item(
            {"name": ", ".join(packages), "source": "ubuntu-apt", "packages": packages}
        )
        return ok, msg

    def configure_printer(
        self,
        queue_name: str,
        uri: str,
        model: str,
        handle: Any = None,
        on_progress: Any = None,
    ) -> tuple[bool, str, bool]:
        if not self._platform_adapter.capabilities.get("printers", False):
            return (
                False,
                tx(
                    "Cấu hình máy in tự động chỉ áp dụng trên NidoOS.",
                    "Automated printer setup is only available on NidoOS.",
                ),
                False,
            )
        op = handle or _lazy_attr("OperationHandle")(label=tx(f"Cấu hình máy in {queue_name}", f"Configure printer {queue_name}"))
        return self.app_store._run_streaming_helper(
            ["configure-printer", "--name", queue_name, "--uri", uri, "--model", model],
            op,
            on_progress=on_progress,
        )

    def install_hardware_drivers(
        self,
        handle: Any = None,
        on_progress: Any = None,
    ) -> tuple[bool, str, bool]:
        """Install recommended NVIDIA/Wi-Fi drivers via nido-pkg-helper."""
        if not self._platform_adapter.capabilities.get("drivers", False):
            return (
                False,
                tx(
                    "Cài đặt trình điều khiển phần cứng chỉ áp dụng trên NidoOS.",
                    "Hardware driver installation is only available on NidoOS.",
                ),
                False,
            )
        op = handle or _lazy_attr("OperationHandle")(label=tr("Cài đặt trình điều khiển phần cứng"))
        return self.app_store._run_streaming_helper(
            ["install-hardware-drivers"],
            op,
            on_progress=on_progress,
        )

    def _telemetry_bin(self) -> str | None:
        env_bin = (os.environ.get("NIDO_TELEMETRY_BIN") or "").strip()
        if env_bin and Path(env_bin).is_file():
            return env_bin
        sys_bin = Path("/usr/bin/nido-telemetry")
        if sys_bin.is_file() and os.access(sys_bin, os.X_OK):
            return str(sys_bin)
        return None

    def _telemetry_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["HOME"] = str(self.home_dir)
        if str(self.home_dir) != str(Path.home()):
            env["XDG_CONFIG_HOME"] = str(self.home_dir / ".config")
            env["XDG_CACHE_HOME"] = str(self.home_dir / ".cache")
        else:
            env.setdefault("XDG_CONFIG_HOME", str(self.home_dir / ".config"))
            env.setdefault("XDG_CACHE_HOME", str(self.home_dir / ".cache"))
        return env

    def _run_telemetry(
        self, args: list[str], *, stdin_text: str | None = None, timeout: float = 12.0
    ) -> tuple[bool, str, str]:
        tbin = self._telemetry_bin()
        if not tbin:
            return False, "", tr("Tính năng gửi báo lỗi hiện chưa khả dụng trên máy này.")
        cmd = [sys.executable, tbin, *args] if not os.access(tbin, os.X_OK) else [tbin, *args]
        try:
            proc = subprocess.run(
                cmd,
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self._telemetry_env(),
                check=False,
            )
            return proc.returncode == 0, (proc.stdout or "").strip(), (proc.stderr or "").strip()
        except Exception as exc:
            return False, "", str(exc)

    def get_browser_companion_status(self, root: Path = Path("/")) -> dict[str, Any]:
        """Inspect Nido Browser Companion Native Host, AMO signature, and browser policies."""
        host_bin = root / "usr/libexec/nido-browser-companion/nido-browser-host"
        sync_bin = root / "usr/libexec/nido-browser-companion/nido-browser-policy-sync"
        xpi_path = root / "usr/share/nido-browser-companion/browser-companion@nido-holdings.com.xpi"
        ch_zip = root / "usr/share/nido-browser-companion/nido-browser-companion-chrome.zip"
        ff_manifest = root / "usr/lib/mozilla/native-messaging-hosts/com.nidoholdings.nido_browser_host.json"
        cr_manifest = root / "etc/chromium/native-messaging-hosts/com.nidoholdings.nido_browser_host.json"
        gc_manifest = root / "etc/opt/chrome/native-messaging-hosts/com.nidoholdings.nido_browser_host.json"
        ed_manifest = root / "etc/opt/edge/native-messaging-hosts/com.nidoholdings.nido_browser_host.json"
        ff_policy = root / "etc/firefox/policies/policies.json"

        installed = host_bin.is_file()
        host_healthy = False
        if installed and root == Path("/"):
            try:
                proc = subprocess.run(
                    [str(host_bin), "--health-check"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                host_healthy = proc.returncode == 0
            except Exception:
                host_healthy = False
        elif installed:
            host_healthy = True

        amo_signed = False
        if xpi_path.is_file():
            try:
                with zipfile.ZipFile(xpi_path, "r") as zf:
                    amo_signed = any(
                        n == "META-INF/mozilla.rsa"
                        or n == "META-INF/mozilla.sf"
                        or (n.startswith("META-INF/") and (n.endswith(".rsa") or n.endswith(".sf")))
                        for n in zf.namelist()
                    )
            except Exception:
                amo_signed = False

        ff_policy_synced = ff_policy.is_file()
        if sync_bin.is_file() and root == Path("/"):
            try:
                psync = subprocess.run(
                    [str(sync_bin), "--status", "--json"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if psync.returncode == 0 and psync.stdout.strip():
                    sdata = json.loads(psync.stdout)
                    if isinstance(sdata, dict):
                        amo_signed = bool(sdata.get("amoSigned", amo_signed))
                        ff_policy_synced = bool(sdata.get("firefoxPolicySynced", ff_policy_synced))
            except Exception:
                pass

        chrome_manifest_ready = any(p.is_file() for p in (cr_manifest, gc_manifest, ed_manifest))
        ff_manifest_ready = ff_manifest.is_file()

        if not installed:
            summary_vi = "Chưa cài Tiện ích trình duyệt Nido — bạn có thể cài trong mục Ứng dụng."
            summary_en = "Nido Browser Extension is not installed — install it from Apps."
        elif host_healthy and amo_signed and ff_policy_synced:
            summary_vi = "Đã sẵn sàng — Trợ lý Nido tự động kết nối với trình duyệt."
            summary_en = "Ready — Nido Assistant is automatically connected to your browser."
        elif host_healthy:
            summary_vi = "Đã kết nối — mở trình duyệt để bật Tiện ích trình duyệt Nido."
            summary_en = "Connected — open your browser to enable the Nido Browser Extension."
        else:
            summary_vi = "Cần kiểm tra lại kết nối Tiện ích trình duyệt Nido."
            summary_en = "Nido Browser Extension connection needs attention."

        return {
            "installed": installed,
            "hostHealthy": host_healthy,
            "amoSigned": amo_signed,
            "firefoxPolicySynced": ff_policy_synced,
            "firefoxManifestReady": ff_manifest_ready,
            "chromeManifestReady": chrome_manifest_ready,
            "chromeBundlePath": str(ch_zip),
            "xpiPath": str(xpi_path),
            "summaryVi": summary_vi,
            "summaryEn": summary_en,
        }

    def get_telemetry_status(self) -> dict[str, Any]:
        mpol = self.load_managed_policy()
        tel_locked = _lazy_attr("is_telemetry_locked_off")(mpol) or _lazy_attr("is_exam_mode_active")(mpol)
        default_status: dict[str, Any] = {
            "consentAsked": bool(tel_locked),
            "activeStatsEnabled": False,
            "crashReportsEnabled": False,
            "liveSession": False,
            "envOptedOut": False,
            "managedLockedOff": bool(tel_locked),
            "lastHeartbeatDay": "",
        }
        if tel_locked:
            return default_status
        ok, out, _ = self._run_telemetry(["status", "--json"], timeout=5.0)
        if not ok or not out:
            return default_status
        try:
            parsed = json.loads(out)
            if isinstance(parsed, dict):
                default_status.update(parsed)
        except Exception:
            pass
        return default_status

    def set_telemetry_preferences(
        self,
        *,
        active_stats: bool | None = None,
        crash_reports: bool | None = None,
        consent_asked: bool = True,
    ) -> tuple[bool, dict[str, Any]]:
        mpol = self.load_managed_policy()
        if _lazy_attr("is_telemetry_locked_off")(mpol) or _lazy_attr("is_exam_mode_active")(mpol):
            return False, self.get_telemetry_status()
        args = ["set", "--json", "--consent-asked", "true" if consent_asked else "false"]
        if active_stats is not None:
            args.extend(["--active-stats", "on" if active_stats else "off"])
        if crash_reports is not None:
            args.extend(["--crash-reports", "on" if crash_reports else "off"])
        ok, out, _ = self._run_telemetry(args, timeout=5.0)
        if ok and out:
            try:
                parsed = json.loads(out)
                if isinstance(parsed, dict):
                    return True, parsed
            except Exception:
                pass
        return ok, self.get_telemetry_status()

    def preview_telemetry_heartbeat(self) -> tuple[bool, str]:
        ok, out, err = self._run_telemetry(["preview-heartbeat"], timeout=5.0)
        return ok, (out if ok else (err or tr("Không tạo được bản xem trước.")))

    def preview_redacted_diagnostics(self) -> tuple[bool, str]:
        ok, out, err = self._run_telemetry(["preview-diagnostics"], timeout=15.0)
        return ok, (out if ok else (err or tr("Không đọc được nhật ký chẩn đoán.")))

    def submit_os_feedback(
        self,
        *,
        category: str,
        subject: str,
        message: str,
        email: str = "",
        include_diagnostics: bool = True,
    ) -> tuple[bool, str, str]:
        args = [
            "send-feedback",
            "--category",
            (category or "bug").strip() or "bug",
            "--subject",
            subject.strip(),
            "--email",
            email.strip(),
            "--message-stdin",
            "--json",
        ]
        if include_diagnostics:
            args.append("--include-diagnostics")
        ok, out, err = self._run_telemetry(args, stdin_text=message.strip(), timeout=18.0)
        if out:
            try:
                parsed = json.loads(out)
                if isinstance(parsed, dict):
                    fb_id = str(parsed.get("feedbackId") or "")
                    if parsed.get("ok"):
                        return (
                            True,
                            tx(
                                f"Đã gửi báo cáo thành công (mã #{fb_id}). Cảm ơn bạn đã góp ý cho NidoOS!",
                                f"Feedback submitted (ID #{fb_id}). Thank you for helping improve NidoOS!",
                            ),
                            fb_id,
                        )
                    return False, str(parsed.get("error") or tr("Không gửi được báo cáo.")), fb_id
            except Exception:
                pass
        return False, (err or tr("Không thể kết nối tới máy chủ phản hồi NidoOS.")), ""

    def trigger_heartbeat_async(self) -> None:
        tbin = self._telemetry_bin()
        if not tbin:
            return
        cmd = [sys.executable, tbin, "send-heartbeat"] if not os.access(tbin, os.X_OK) else [tbin, "send-heartbeat"]
        env = self._telemetry_env()
        threading.Thread(
            target=lambda: subprocess.run(
                cmd,
                capture_output=True,
                timeout=10,
                env=env,
                check=False,
            ),
            daemon=True,
        ).start()

    def get_fleet_status(self, check_services: bool = True) -> dict[str, Any]:
        return _lazy_attr("load_fleet_ui_status")(
            managed_policy_path=self._managed_policy_path,
            check_services=check_services,
        )

    def _run_fleet_pkg_helper(
        self,
        subcmd: list[str],
        *,
        stdin_text: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[bool, str]:
        return self._platform_adapter.packages.run_privileged_helper(
            subcmd,
            lang=get_lang(),
            stdin_text=stdin_text,
            timeout=timeout,
        )

    def enroll_fleet_device(
        self,
        server_url: str,
        enroll_token: str,
        *,
        group_hint: str = "",
        hostname: str = "",
        ca_file_path: str = "",
        ca_pem: str = "",
    ) -> tuple[bool, str]:
        srv = (server_url or "").strip().rstrip("/")
        tok = (enroll_token or "").strip()
        grp = (group_hint or "").strip()
        host = (hostname or "").strip()
        if not srv.startswith("https://"):
            return False, tr("Địa chỉ máy chủ tổ chức bắt buộc phải dùng kết nối an toàn HTTPS.")
        if not tok or any(c.isspace() for c in tok):
            return False, tr("Vui lòng nhập mã kích hoạt thiết bị hợp lệ.")

        ca_pem_clean = (ca_pem or "").strip()
        ca_clean = (ca_file_path or "").strip()
        if ca_pem_clean:
            if len(ca_pem_clean.encode("utf-8", errors="ignore")) > 65536 or "\x00" in ca_pem_clean:
                return False, tr("Tệp chứng chỉ quá lớn hoặc không đúng định dạng.")
            if "-----BEGIN CERTIFICATE-----" not in ca_pem_clean or "-----END CERTIFICATE-----" not in ca_pem_clean:
                return False, tr("Tệp chứng chỉ nội bộ không đúng định dạng PEM.")
        elif ca_clean:
            ca_p = Path(ca_clean)
            if not ca_p.is_file():
                return False, tr("Không tìm thấy tệp chứng chỉ đã chọn.")
            try:
                raw_bytes = ca_p.read_bytes()
            except OSError as exc:
                return False, tx(f"Không đọc được tệp chứng chỉ: {exc}", f"Failed to read certificate file: {exc}")
            if len(raw_bytes) > 65536 or b"\x00" in raw_bytes:
                return False, tr("Tệp chứng chỉ quá lớn hoặc không đúng định dạng.")
            ca_pem_clean = raw_bytes.decode("utf-8", errors="replace").strip()
            if "-----BEGIN CERTIFICATE-----" not in ca_pem_clean or "-----END CERTIFICATE-----" not in ca_pem_clean:
                return False, tr("Tệp chứng chỉ nội bộ không đúng định dạng PEM.")

        payload = json.dumps(
            {
                "server": srv,
                "token": tok,
                "group": grp,
                "hostname": host,
                "caPem": ca_pem_clean,
            },
            ensure_ascii=False,
        )
        return self._run_fleet_pkg_helper(["fleet-enroll", "--payload-stdin"], stdin_text=payload, timeout=60.0)

    def probe_fleet_server(
        self,
        server_url: str,
        *,
        ca_file_path: str = "",
        ca_pem: str = "",
        timeout: float = 6.0,
    ) -> tuple[bool, str, dict[str, Any]]:
        return _lazy_attr("probe_fleet_server")(
            server_url,
            ca_file_path=ca_file_path,
            ca_pem=ca_pem,
            timeout=timeout,
        )

    def parse_fleet_quick_config(self, raw_text: str) -> tuple[bool, str, dict[str, str]]:
        return _lazy_attr("parse_fleet_quick_config")(raw_text)

    def read_fleet_sync_logs(self, max_lines: int = 80) -> str:
        return _lazy_attr("read_fleet_sync_logs")(max_lines=max_lines)

    def sync_fleet_now(self) -> tuple[bool, str]:
        return self._run_fleet_pkg_helper(["fleet-sync"], timeout=45.0)

    def unenroll_fleet_device(self) -> tuple[bool, str]:
        return self._run_fleet_pkg_helper(["fleet-unenroll"], timeout=45.0)

    def is_agent_execution_ready(self) -> tuple[bool, str]:
        if not self.is_ai_enabled():
            return (
                False,
                tr("Trợ lý AI đang TẮT trên NidoOS. Mở tab Cài đặt để bật lại và đăng nhập ít nhất 1 tài khoản AI trước khi chạy tác vụ."),
            )
        if os.environ.get("NIDOAGENT_ALLOW_UNCONFIGURED_TEST") == "1":
            return True, ""
        nido_acct = self.get_nido_account_status(refresh_quota=False)
        if nido_acct.get("signedIn"):
            return True, ""
        agents_list = self.probe_agent_accounts(persist=False)
        if any(bool(a.get("signedIn")) for a in agents_list):
            return True, ""
        gw_detail = self.probe_gateway_health_detail() or {}
        if bool((gw_detail.get("primaryBackend") or {}).get("configured")):
            return True, ""
        local_info = _lazy_attr("probe_local_ai_runtimes")(self.home_dir)
        ol = local_info.get("ollama") or {}
        if bool(ol.get("running")) and bool(local_info.get("installedModels")):
            return True, ""
        return (
            False,
            tr("Chưa đăng nhập tài khoản AI. Vào mục Cài đặt để đăng nhập Tài khoản Nido, Google, ChatGPT, Claude hoặc bật AI ngoại tuyến."),
        )

    def run_agent_task(
        self,
        prompt: str,
        files: list[str] | None = None,
        out_path: str | None = None,
        timeout_sec: float = 180.0,
        handle: Any = None,
        raw_mode: bool = False,
        no_history: bool = False,
        on_chunk: Any = None,
    ) -> tuple[bool, str]:
        ready, block_msg = self.is_agent_execution_ready()
        if not ready:
            return False, block_msg
        self.ensure_gateway_ready(start_service="NIDOAGENT_BIN" not in os.environ)
        agent_bin = os.environ.get("NIDOAGENT_BIN") or shutil.which("nidoagent") or "/usr/bin/nidoagent"
        argv = [agent_bin, "ask"]
        if raw_mode:
            argv.append("--raw")
        if no_history:
            argv.append("--no-history")
        for fpath in files or []:
            argv.extend(["--file", fpath])
        if out_path:
            argv.extend(["--out", out_path])
        argv.append(prompt.strip() or tx("Tóm tắt nội dung và tạo báo cáo tổng hợp.", "Summarize the content and generate a report."))

        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True if on_chunk is None else False,
            start_new_session=True,
        )
        if handle is not None:
            handle.attach(proc, use_pgid=True)

        def _kill_proc_group() -> None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    proc.kill()

        if on_chunk is None:
            try:
                stdout, stderr = proc.communicate(timeout=timeout_sec)
            except subprocess.TimeoutExpired:
                _kill_proc_group()
                try:
                    proc.communicate(timeout=1.0)
                except Exception:
                    pass
                return (
                    False,
                    tx(
                        f"Tác vụ Trợ lý quá thời gian chờ ({int(timeout_sec)} giây) và đã được dừng an toàn.",
                        f"Assistant task timed out ({int(timeout_sec)}s) and was safely stopped.",
                    ),
                )
            if handle is not None and getattr(handle, "cancelled", False):
                return False, tr("Đã dừng tác vụ Trợ lý.")
            output = (stdout or "") + ("\n" + stderr if stderr else "")
            return proc.returncode == 0, output.strip()

        # Live streaming mode: drain stderr in background thread so buffers never deadlock.
        stderr_chunks: list[bytes] = []

        def _drain_stderr() -> None:
            if proc.stderr is None:
                return
            try:
                while True:
                    chunk = proc.stderr.read(4096)
                    if not chunk:
                        break
                    stderr_chunks.append(chunk)
            except Exception:
                pass

        err_thread = threading.Thread(target=_drain_stderr, daemon=True)
        err_thread.start()

        stdout_chunks: list[bytes] = []
        deadline = time.monotonic() + float(timeout_sec)
        timed_out = False
        stdout_fd = proc.stdout.fileno() if proc.stdout is not None else -1
        while stdout_fd >= 0:
            if handle is not None and getattr(handle, "cancelled", False):
                _kill_proc_group()
                break
            rem = deadline - time.monotonic()
            if rem <= 0:
                timed_out = True
                _kill_proc_group()
                break
            try:
                rlist, _, _ = select.select([stdout_fd], [], [], min(0.25, rem))
            except (OSError, ValueError):
                break
            if not rlist:
                if proc.poll() is not None:
                    # Drain any remaining bytes after exit
                    try:
                        tail = os.read(stdout_fd, 65536)
                        if tail:
                            stdout_chunks.append(tail)
                            try:
                                on_chunk(tail.decode("utf-8", errors="replace"))
                            except Exception:
                                pass
                    except OSError:
                        pass
                    break
                continue
            try:
                data = os.read(stdout_fd, 4096)
            except OSError:
                break
            if not data:
                break
            stdout_chunks.append(data)
            try:
                on_chunk(data.decode("utf-8", errors="replace"))
            except Exception:
                pass

        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            _kill_proc_group()
        err_thread.join(timeout=1.0)

        if timed_out:
            return (
                False,
                tx(
                    f"Tác vụ Trợ lý quá thời gian chờ ({int(timeout_sec)} giây) và đã được dừng an toàn.",
                    f"Assistant task timed out ({int(timeout_sec)}s) and was safely stopped.",
                ),
            )
        if handle is not None and getattr(handle, "cancelled", False):
            return False, tr("Đã dừng tác vụ Trợ lý.")
        stdout_str = b"".join(stdout_chunks).decode("utf-8", errors="replace")
        stderr_str = b"".join(stderr_chunks).decode("utf-8", errors="replace")
        output = stdout_str + ("\n" + stderr_str if stderr_str.strip() else "")
        return proc.returncode == 0, output.strip()

    def get_assistant_source_pill(
        self,
        ai_on: bool | None = None,
        agent_states: list[dict[str, Any]] | None = None,
        nido_acct: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """Return compact (label, status_level) for the active AI status pill in Trợ lý."""
        is_on = self.is_ai_enabled() if ai_on is None else bool(ai_on)
        if not is_on:
            return tr("AI đang tắt"), "muted"
        detail = self.get_assistant_source_detail(
            ai_on=True,
            agent_states=agent_states,
            nido_acct=nido_acct,
        )
        if detail in {"Chưa kết nối AI", tr("Chưa kết nối AI")}:
            return tr("Chưa bật AI"), "warn"
        return tr("AI sẵn sàng"), "ok"

    def get_assistant_source_detail(
        self,
        ai_on: bool | None = None,
        agent_states: list[dict[str, Any]] | None = None,
        nido_acct: dict[str, Any] | None = None,
    ) -> str:
        """Return concrete active AI source name/model for tooltips."""
        is_on = self.is_ai_enabled() if ai_on is None else bool(ai_on)
        if not is_on:
            return tr("Trợ lý AI đang tắt")
        env = self.load_env()
        primary = (env.get("NIDOAI_PRIMARY_BACKEND") or "").strip().lower()
        local_model = (env.get("NIDOAI_LOCAL_MODEL") or "").strip()
        if primary == "local" and local_model:
            return tx(f"AI ngoại tuyến · {local_model[:20]}", f"Offline AI · {local_model[:20]}")
        acct = nido_acct if isinstance(nido_acct, dict) else self.get_nido_account_status(refresh_quota=False)
        if primary == "nido" and acct.get("signedIn"):
            return tr("Tài khoản Nido")
        agents = agent_states if isinstance(agent_states, list) else _lazy_attr("read_agents_status")(self.nidoai_dir)
        signed = [
            AGENT_DISPLAY_LABELS.get(str(a.get("id", "")).lower(), str(a.get("id", "")))
            for a in (agents or [])
            if isinstance(a, dict) and a.get("signedIn") and a.get("id")
        ]
        if signed:
            return signed[0]
        if acct.get("signedIn"):
            return tr("Tài khoản Nido")
        if (env.get("GEMINI_API_KEY") or "").strip():
            return "Google Gemini"
        if (env.get("OPENAI_API_KEY") or "").strip():
            return "OpenAI"
        if (env.get("ANTHROPIC_API_KEY") or "").strip():
            return "Anthropic Claude"
        return tr("Chưa kết nối AI")

    def export_text_to_office(
        self,
        doc_type: str,
        content: str,
        title: str = "",
        open_app: bool = True,
        fallback_title: str = "",
    ) -> dict[str, Any]:
        return _lazy_attr("create_office_document")(
            self.home_dir,
            doc_type,
            content,
            title=title,
            open_app=open_app,
            fallback_title=fallback_title,
        )

    def confirm_pending_action(self, token: str) -> dict[str, Any]:
        return _lazy_attr("confirm_pending_action")(self.home_dir, token)

    def cancel_pending_action(self, token: str) -> bool:
        return bool(_lazy_attr("cancel_pending_action")(self.home_dir, token))

    def undo_organize_folder(self, undo_id: str) -> dict[str, Any]:
        return _lazy_attr("undo_organize_folder")(self.home_dir, undo_id)

    def read_clipboard_text(self) -> tuple[bool, str]:
        return _lazy_attr("read_clipboard_text")()

    def get_kb_connected_apps(self) -> list[dict[str, Any]]:
        return list(_lazy_attr("get_kb_connected_apps")(home_dir=self.home_dir))

    def list_kb_user_memory(self) -> dict[str, Any]:
        return dict(_lazy_attr("list_kb_user_memory")(home_dir=self.home_dir))

    def set_kb_user_memory(self, key: str, value: str) -> dict[str, Any]:
        return dict(_lazy_attr("set_kb_user_memory")(key, value, home_dir=self.home_dir))

    def delete_kb_user_memory(self, key: str) -> dict[str, Any]:
        return dict(_lazy_attr("delete_kb_user_memory")(key, home_dir=self.home_dir))

    def run_assistant_chat_turn(
        self,
        user_text: str,
        history: list[dict[str, Any]] | None = None,
        files: list[str] | None = None,
        handle: Any = None,
        on_chunk: Any = None,
        on_status: Any = None,
    ) -> dict[str, Any]:
        """Run Tier 1 instant local tools first (<50ms); fall back to streaming NidoAgent + safe action cards."""
        local_res = _lazy_attr("try_instant_local_command")(
            user_text,
            home_dir=self.home_dir,
            attached_files=files,
        )
        if isinstance(local_res, dict) and local_res.get("handled"):
            return {
                "ok": True,
                "reply": str(local_res.get("reply") or ""),
                "actions": list(local_res.get("actions") or []),
                "tier": "local",
            }

        web_context, extra_context = _lazy_attr("prepare_assistant_context")(
            user_text,
            home_dir=self.home_dir,
            attached_files=files,
            on_status=on_status,
        )

        kb_guidance = ""
        if "<nido_kb_guidance>" not in (extra_context or "") and len(user_text.strip()) >= 4:
            kb_res = _lazy_attr("query_app_knowledge")(user_text, home_dir=self.home_dir, top_apps=2, top_actions=3)
            if kb_res.get("ok") and any(a.get("needsOnboarding") for a in kb_res.get("apps") or []):
                kb_guidance = str(kb_res.get("promptBlock") or "")

        prompt_full = _lazy_attr("build_assistant_turn_prompt")(
            user_text,
            history=history,
            attached_files=files,
            web_context=web_context,
            extra_context=extra_context,
            kb_guidance=kb_guidance,
        )
        ok_ai, raw_reply = self.run_agent_task(
            prompt_full,
            files=files,
            out_path=None,
            handle=handle,
            raw_mode=True,
            no_history=True,
            on_chunk=on_chunk,
        )
        if not ok_ai:
            return {"ok": False, "reply": raw_reply, "actions": [], "tier": "ai"}

        clean_reply, actions = _lazy_attr("parse_and_execute_ai_actions")(
            raw_reply,
            user_text,
            home_dir=self.home_dir,
            untrusted_context_present=bool((web_context or "").strip() or (extra_context or "").strip() or files),
        )
        return {
            "ok": True,
            "reply": clean_reply if (clean_reply or actions) else raw_reply,
            "actions": actions,
            "tier": "ai",
        }


ALLOWED_SETTINGS_PANELS = frozenset(
    {
        "wifi",
        "network",
        "bluetooth",
        "sound",
        "display",
        "power",
        "printers",
        "online-accounts",
        "users",
        "system",
        "about",
    }
)

_SHORT_STATUS_PREFIXES = (
    "thư mục ",
    "không tìm thấy",
    "không thể ",
    "chưa tìm thấy",
    "chỉ hỗ trợ",
    "đã bật ",
    "đã tắt ",
    "đã mở ",
    "đã khóa ",
    "đã chuẩn bị lệnh",
    "đã giải phóng",
    "đã dừng ",
    "hệ thống đã cập nhật mới nhất",
    "lỗi:",
    "folder ",
    "not found",
    "cannot ",
    "failed to ",
    "only ",
    "switched ",
    "turned ",
    "opened ",
    "locked ",
    "prepared ",
    "unloaded ",
    "system is up to date",
    "error:",
)


def should_show_office_export_buttons(text: str, ok: bool = True, tier: str = "ai") -> bool:
    """Only show Word/Excel export buttons on substantive replies, never on short errors or one-line statuses."""
    if not ok:
        return False
    raw = (text or "").strip()
    if not raw:
        return False
    plain = _lazy_attr("render_markdown_to_plain")(raw).strip()
    if not plain:
        return False
    non_empty_lines = [ln for ln in plain.splitlines() if ln.strip()]
    if "|" in raw and "---" in raw:
        return True
    if len(plain) < 120 and len(non_empty_lines) <= 1:
        return False
    low = plain.lower()
    if any(low.startswith(p) for p in _SHORT_STATUS_PREFIXES) and len(non_empty_lines) < 4:
        return False
    return True


_WEEKDAY_VI: dict[str, str] = {
    "mon": "Thứ 2",
    "tue": "Thứ 3",
    "wed": "Thứ 4",
    "thu": "Thứ 5",
    "fri": "Thứ 6",
    "sat": "Thứ 7",
    "sun": "Chủ nhật",
}

_WEEKDAY_EN: dict[str, str] = {
    "mon": "Mon",
    "tue": "Tue",
    "wed": "Wed",
    "thu": "Thu",
    "fri": "Fri",
    "sat": "Sat",
    "sun": "Sun",
}


def format_weekday_vi(code: str) -> str:
    """Convert short English weekday codes (Mon..Sun) to localized weekday labels."""
    clean = (code or "").strip()
    if is_en():
        return _WEEKDAY_EN.get(clean.lower(), clean or "Fri")
    return _WEEKDAY_VI.get(clean.lower(), clean or "Thứ 6")


def build_assistant_starters(home_dir: Path | None = None) -> tuple[tuple[str, str], ...]:
    """Return 8 balanced starter suggestions aligned with XDG user dirs & Hylki Email."""
    _, dl_rel = _lazy_attr("resolve_xdg_user_dir")(home_dir, "downloads")
    return (
        (
            tx("Kiểm tra RAM & dung lượng máy", "Check RAM & disk usage"),
            tx("Máy đang tốn RAM ở đâu?", "Check RAM usage"),
        ),
        (
            tx(f"Sắp xếp thư mục {dl_rel} (xem trước)", f"Organize {dl_rel} folder (preview)"),
            tx(f"Sắp xếp thư mục {dl_rel}", "Organize Downloads"),
        ),
        (
            tx("Kiểm tra cập nhật hệ thống", "Check for system updates"),
            tx("Kiểm tra cập nhật hệ thống", "Check for updates"),
        ),
        (
            tx("Kiểm tra sức khỏe NidoOS", "Run NidoOS health check"),
            tx("Kiểm tra sức khỏe hệ thống", "System health check"),
        ),
        (
            tx("Xem lịch & nhắc việc hôm nay", "Check today's schedule"),
            tx("Xem lịch hôm nay", "Check my schedule today"),
        ),
        (
            tx("Kiểm tra & tóm tắt thư mới", "Check & summarize new emails"),
            tx("Tóm tắt các email mới hôm nay", "Summarize new emails today"),
        ),
        (
            tx("Đọc thư đang mở", "Read open email thread"),
            tx("Đọc luồng thư đang mở trong Hylki", "Read open email thread in Hylki"),
        ),
        (
            tx("Tạo bảng Excel chi tiêu tháng này", "Create monthly budget spreadsheet"),
            tx(
                "Tạo file Excel bảng quản lý chi tiêu tháng này gồm 5 hạng mục mẫu và mở NidoOffice",
                "Create an Excel monthly budget spreadsheet with 5 sample categories and open in NidoOffice",
            ),
        ),
    )


def _spawn_detached(argv: list[str]) -> bool:
    """Spawn a short-lived external app/URL launcher and reap it in a daemon thread (zero zombies)."""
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


def build_hub_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NidoHub Desktop")
    parser.add_argument(
        "--page",
        choices=("assistant", "apps", "updates", "settings", "appearance", "recovery", "fleet", "agent", "welcome", "printers"),
        default="assistant",
        help="Initial NidoHub tab to open (legacy aliases agent/welcome/printers still supported)",
    )
    parser.add_argument(
        "--first-login",
        action="store_true",
        help="Launch mandatory AI ON/OFF onboarding if not yet completed, else exit immediately",
    )
    parser.add_argument(
        "--onboarding",
        action="store_true",
        help="Open the mandatory AI ON/OFF & Account Sign-in onboarding screen",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run headless backend self-tests and exit",
    )
    parser.add_argument(
        "--core-json",
        default=None,
        help="Execute headless Nido Core JSON API command (apiVersion 1) and exit without GTK",
    )
    parser.add_argument(
        "--core-platform",
        choices=("linux", "darwin", "win32", "ios", "android"),
        default=None,
        help="Target platform override for --core-json",
    )
    parser.add_argument(
        "--core-home",
        default=None,
        help="Optional home directory override for --core-json",
    )
    parser.add_argument(
        "--core-enabled",
        choices=("true", "false"),
        default=None,
        help="Enabled value for `--core-json ai-set`",
    )
    parser.add_argument(
        "--core-mark-completed",
        action="store_true",
        help="Mark onboarding completed when running `--core-json ai-set`",
    )
    parser.add_argument(
        "--core-restart-service",
        action="store_true",
        help="Restart gateway service and sync automations during `--core-json ai-set`",
    )
    parser.add_argument(
        "--core-panel",
        default=None,
        help="Panel ID for `--core-json settings-panel-plan`",
    )
    parser.add_argument(
        "--core-apps",
        default=None,
        help="Comma-separated app IDs for `--core-json apps-status|suite-health`",
    )
    parser.add_argument(
        "--core-out",
        default=None,
        help="Output file path for `--core-json host-contract-export`",
    )
    parser.add_argument(
        "--run-automation",
        default=None,
        help="Run a scheduled NidoHub automation headlessly (zero GTK) and exit",
    )
    parser.add_argument(
        "--fire-reminder",
        default=None,
        help="Fire a scheduled one-shot NidoHub reminder notification headlessly and exit",
    )
    parser.add_argument(
        "package_file",
        nargs="?",
        default=None,
        help="Optional local .deb or .flatpakref file to inspect and install",
    )
    return parser


def parse_hub_argv(argv: list[str] | None = None) -> argparse.Namespace:
    return build_hub_arg_parser().parse_args(argv)


def build_settings_panel_argv(panel: str, platform_name: str = "linux") -> list[str]:
    """Build a safe argv list to open an allowlisted system settings panel via PlatformAdapter."""
    adapter = _lazy_attr("create_platform_adapter")(platform_name=platform_name)
    return adapter.desktop.build_settings_panel_argv(panel)


def launch_settings_panel(panel: str, platform_name: str = "linux") -> tuple[bool, str]:
    """Open an allowlisted system settings panel in a detached process."""
    adapter = _lazy_attr("create_platform_adapter")(platform_name=platform_name)
    return adapter.desktop.launch_settings_panel(panel, spawn_fn=_spawn_detached)


def run_self_test() -> int:
    if __name__ == "__main__":
        for deferred_mod in (
            "agent_accounts",
            "ai_discovery",
            "app_store",
            "assistant_actions",
            "assistant_tools",
            "markdown_render",
            "nido_account",
            "printer_probe",
            "urllib.request",
        ):
            assert deferred_mod not in sys.modules, (
                f"{deferred_mod} must remain lazily imported at NidoHub startup"
            )
    from self_test import run_self_test as _run_self_test

    return _run_self_test(sys.modules[__name__])


def can_launch_gtk() -> bool:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        import gi  # type: ignore

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk  # noqa: F401

        return True
    except Exception:
        return False


def _format_nido_account_subtitle(acct: dict[str, Any]) -> str:
    if acct.get("signedIn"):
        who = str(acct.get("fullName") or acct.get("email") or tr("Đã đăng nhập")).strip()
        email = str(acct.get("email") or "").strip()
        if email and who != email:
            who = f"{who} ({email})"
        plan = tr(str(acct.get("planName") or "Miễn phí (Free)"))
        quota = acct.get("quota") if isinstance(acct.get("quota"), dict) else {}
        if acct.get("isPro") and quota:
            rem = int(quota.get("aiCreditsRemaining") or 0)
            tot = int(quota.get("aiCreditsQuota") or 0)
            return tx(f"{who} · {plan} (còn {rem}/{tot} lượt AI)", f"{who} · {plan} ({rem}/{tot} AI credits left)")
        return f"{who} · {plan}"
    return tr("Đăng nhập một lần cho NidoOffice, NidoAgent và sao lưu cài đặt NidoOS.")


AGENT_DISPLAY_LABELS: dict[str, str] = {
    "agy": "Google / Gemini",
    "codex": "ChatGPT / OpenAI",
    "claude": "Claude / Anthropic",
}


def _format_agent_row_title(spec: Any) -> str:
    return AGENT_DISPLAY_LABELS.get(str(getattr(spec, "id", "")), str(getattr(spec, "display_name", "")))


def _format_other_ai_accounts_summary(states_map: dict[str, dict[str, Any]]) -> str:
    connected: list[str] = []
    for pid in ("agy", "codex", "claude"):
        st = states_map.get(pid) or {}
        if st.get("signedIn"):
            connected.append(AGENT_DISPLAY_LABELS.get(pid, pid))
    if connected:
        return tx(
            f"Đã kết nối {len(connected)} tài khoản: {', '.join(connected)}",
            f"Connected {len(connected)} account(s): {', '.join(connected)}",
        )
    return tr("Tùy chọn đăng nhập bằng tài khoản Google, ChatGPT hoặc Claude.")


def _format_agent_status_subtitle(spec: Any, state: dict[str, Any]) -> str:
    if state.get("signedIn"):
        raw_acct = str(state.get("accountLabel") or "").strip()
        acct = re.sub(r"\s*\(\d+\s+models?\s+ready\)", "", raw_acct, flags=re.IGNORECASE).strip()
        raw_plan = str(state.get("plan") or "").strip()
        plan = re.sub(r"\s*\(Ultra\s*/\s*Pro\s*/\s*Free\)", "", raw_plan, flags=re.IGNORECASE).strip()
        detail = acct or plan or tr("Đã kết nối")
        if acct and plan and plan.lower() not in acct.lower():
            detail = f"{acct} · {plan}"
        return detail
    if state.get("installed"):
        return tr("Đã sẵn sàng — bấm để đăng nhập qua trình duyệt.")
    return tr("Chưa kết nối — bấm để đăng nhập qua trình duyệt.")


_APP_LAUNCH_CANDIDATES: dict[str, tuple[str, ...]] = {
    "office-cli": ("nidooffice-desktop",),
    "nidooffice-desktop": ("nidooffice-desktop",),
    "sen-viet": ("nido-vielotus-settings", "vielotus-settings"),
    "nidobox": ("nidobox",),
    "nidoagent-desktop": ("nidoagent-desktop",),
    "hylki": ("hylki",),
    "geary": ("geary",),
    "nidocut": ("nidocut-desktop", "nidocut"),
    "firefox-deb": ("firefox",),
    "firefox": ("firefox",),
    "google-chrome": ("google-chrome-stable", "google-chrome"),
    "microsoft-edge": ("microsoft-edge-stable", "microsoft-edge"),
    "brave-browser": ("brave-browser",),
    "chromium": ("chromium", "chromium-browser"),
    "code": ("code",),
    "vscode": ("code",),
    "vlc": ("vlc",),
    "gimp": ("gimp",),
    "obs-studio": ("obs",),
    "obsidian": ("obsidian",),
    "libreoffice": ("libreoffice",),
    "telegram-desktop": ("telegram-desktop",),
}


def _resolve_launch_command(
    item: dict[str, Any],
    *,
    which_fn: Any = None,
) -> tuple[str, list[str]] | None:
    """Resolve a safe allowlisted launch command for an installed app card."""
    resolver = which_fn or shutil.which
    web_url = str(item.get("webappUrl") or "").strip()
    if web_url.startswith(("http://", "https://")) and not any(ord(c) < 32 for c in web_url):
        return ("url", [web_url])

    flatpak_id = str(item.get("flatpakId") or "").strip()
    if flatpak_id and re.match(r"^[A-Za-z0-9_.-]+$", flatpak_id) and resolver("flatpak"):
        return ("cmd", ["flatpak", "run", flatpak_id])

    keys: list[str] = []
    item_id = str(item.get("id") or "").strip().lower()
    if item_id:
        keys.append(item_id)
    for pkg in item.get("packages") or []:
        p = str(pkg or "").strip().lower()
        if p:
            keys.append(p)
            if p.startswith("apt-"):
                keys.append(p[4:])
    if item_id.startswith("apt-"):
        keys.append(item_id[4:])

    for k in keys:
        for bin_name in _APP_LAUNCH_CANDIDATES.get(k, ()):
            found = resolver(bin_name)
            if found:
                return ("cmd", [str(found)])
    return None


def _resolve_opened_package_path(raw: str | None, base_dir: str | None = None) -> Path | None:
    if not raw:
        return None
    val = raw.strip()
    if val.startswith("file://"):
        import urllib.parse

        parsed = urllib.parse.urlparse(val)
        val = urllib.parse.unquote(parsed.path)
    p = Path(val).expanduser()
    if not p.is_absolute() and base_dir:
        p = Path(base_dir) / p
    if p.is_file() and p.suffix.lower() in (".deb", ".flatpakref"):
        return p.resolve()
    return None


def run_gtk_app(
    backend: NidoHubBackend,
    initial_page: str,
    package_file: Path | None = None,
    onboarding_mode: bool = False,
    first_login_launch: bool = False,
    cli_argv: list[str] | None = None,
    focus_fleet: bool = False,
    focus_browser: bool = False,
    focus_updates: bool = False,
    focus_recovery: bool = False,
    focus_appearance: bool = False,
) -> int:
    import gi  # type: ignore

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # type: ignore

    _theme_css_provider: list[Any] = [None]

    def _load_provider_css(prov: Any, css_text: str) -> None:
        if hasattr(prov, "load_from_string"):
            prov.load_from_string(css_text)
        else:
            prov.load_from_data(css_text.encode("utf-8"))

    def _apply_hub_theme_css(prefs_override: dict[str, Any] | None = None) -> None:
        try:
            display = Gdk.Display.get_default()
            if display is None:
                return
            cur_p = prefs_override if prefs_override is not None else read_shell_ui_prefs()
            dyn_css = build_user_theme_css(
                str(cur_p.get("color_scheme") or "prefer-dark"),
                str(cur_p.get("accent_palette") or "jade"),
                str(cur_p.get("text_tone") or "default"),
            )
            if _theme_css_provider[0] is None:
                tprov = Gtk.CssProvider()
                Gtk.StyleContext.add_provider_for_display(
                    display, tprov, Gtk.STYLE_PROVIDER_PRIORITY_USER
                )
                _theme_css_provider[0] = tprov
            _load_provider_css(_theme_css_provider[0], dyn_css)
        except Exception:
            pass

    def _install_css() -> None:
        try:
            display = Gdk.Display.get_default()
            if display is None:
                return
            provider = Gtk.CssProvider()
            _load_provider_css(provider, NIDO_HUB_CSS)
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            _apply_hub_theme_css()
        except Exception:
            pass

    def _wrap_clamped(child: Any, max_width: int = 860) -> Any:
        clamp = Adw.Clamp(maximum_size=max_width, tightening_threshold=min(680, max_width))
        clamp.set_child(child)
        return clamp

    def _make_scrolled_canvas(max_width: int = 860) -> tuple[Any, Any]:
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        if hasattr(scroll, "set_policy"):
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        if hasattr(scroll, "set_min_content_width"):
            scroll.set_min_content_width(280)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        vbox.set_margin_top(18)
        vbox.set_margin_bottom(24)
        vbox.set_margin_start(20)
        vbox.set_margin_end(20)
        scroll.set_child(_wrap_clamped(vbox, max_width=max_width))
        return scroll, vbox

    def _set_badge_state(badge: Any, label_text: str, ready: bool) -> None:
        disp_lbl = tr(label_text)
        badge.set_text(disp_lbl)
        for cls in ("nido-badge-ok", "nido-badge-warn", "nido-badge-muted"):
            badge.remove_css_class(cls)
        low_lbl = disp_lbl.lower()
        if ready:
            badge.add_css_class("nido-badge-ok")
        elif "tắt" in low_lbl or low_lbl in {"off", "disabled", "ai off", "locked in exam mode", "disabled by organization policy"}:
            badge.add_css_class("nido-badge-muted")
        else:
            badge.add_css_class("nido-badge-warn")

    def _make_plain_row(row: Any, title: str, subtitle: str | None = None) -> Any:
        if hasattr(row, "set_use_markup"):
            row.set_use_markup(False)
        row.set_title(tr(title))
        if subtitle is not None and hasattr(row, "set_subtitle"):
            row.set_subtitle(tr(subtitle))
        return row

    def _make_group(title: str = "", description: str = "") -> Any:
        kwargs: dict[str, str] = {}
        if title:
            kwargs["title"] = escape_markup(tr(title))
        if description:
            kwargs["description"] = escape_markup(tr(description))
        return Adw.PreferencesGroup(**kwargs)

    def _add_toast(overlay: Any, message: str) -> None:
        disp_msg = tr(message)
        toast = Adw.Toast.new(disp_msg)
        if hasattr(toast, "set_use_markup"):
            toast.set_use_markup(False)
        else:
            toast.set_title(escape_markup(disp_msg))
        overlay.add_toast(toast)

    class NidoHubApp(Adw.Application):
        def __init__(self) -> None:
            single_inst = os.environ.get("NIDO_HUB_SINGLE_INSTANCE", "1").strip().lower() not in {"0", "false", "no"}
            flags = (
                Gio.ApplicationFlags.HANDLES_COMMAND_LINE
                if (single_inst and hasattr(Gio.ApplicationFlags, "HANDLES_COMMAND_LINE"))
                else Gio.ApplicationFlags.NON_UNIQUE
            )
            super().__init__(
                application_id="com.nidoholdings.NidoHub",
                flags=flags,
            )
            self.selected_files: list[str] = []
            self._win: Any = None
            self._reopen_handler: Any = None
            self._restart_requested: bool = False
            self._restart_page: str = "apps"
            self._initial_req = (
                initial_page,
                package_file,
                onboarding_mode,
                first_login_launch,
                focus_fleet,
                focus_browser,
                focus_updates,
                focus_recovery,
                focus_appearance,
            )

        def do_command_line(self, command_line: Any) -> int:
            raw_args = list(command_line.get_arguments() or [])
            if self._win is not None and self._reopen_handler is not None:
                try:
                    parsed = parse_hub_argv(raw_args[1:])
                except SystemExit:
                    self._win.present()
                    return 0
                if parsed.first_login and not backend.is_onboarding_required():
                    return 0
                caller_cwd = command_line.get_cwd() if hasattr(command_line, "get_cwd") else None
                uri_req = parse_nido_uri(parsed.package_file)
                if uri_req is not None:
                    pkg = None
                    req_page = uri_req["page"]
                    req_ob = bool(uri_req["onboarding"])
                    req_focus_fleet = bool(uri_req["focus_fleet"])
                    req_focus_browser = bool(uri_req["focus_browser"])
                    req_focus_updates = bool(uri_req.get("focus_updates"))
                    req_focus_recovery = bool(uri_req.get("focus_recovery"))
                    req_focus_appearance = bool(uri_req.get("focus_appearance"))
                else:
                    pkg = _resolve_opened_package_path(parsed.package_file, base_dir=caller_cwd)
                    req_page = "apps" if pkg is not None else resolve_page_name(parsed.page)
                    req_ob = bool(
                        pkg is None and (parsed.onboarding or (parsed.first_login and backend.is_onboarding_required()))
                    )
                    req_focus_fleet = bool(pkg is None and wants_fleet_focus(parsed.page))
                    req_focus_browser = False
                    req_focus_updates = bool(pkg is None and wants_updates_focus(parsed.page))
                    req_focus_recovery = bool(pkg is None and wants_recovery_focus(parsed.page))
                    req_focus_appearance = bool(pkg is None and wants_appearance_focus(parsed.page))
                self._reopen_handler(req_page, pkg, req_ob, req_focus_fleet, req_focus_browser, req_focus_updates, req_focus_recovery, req_focus_appearance)
                self._win.present()
                return 0
            self.do_activate()
            return 0

        def do_activate(self) -> None:
            if self._win is not None:
                self._win.present()
                return
            req_init_page, req_pkg_file, req_ob_mode, req_first_login, req_focus_fleet, req_focus_browser, req_focus_updates, req_focus_recovery, req_focus_appearance = self._initial_req
            _install_css()
            Gtk.Window.set_default_icon_name("com.nidoholdings.NidoHub")
            win = Adw.ApplicationWindow(application=self)
            self._win = win
            win.set_icon_name("com.nidoholdings.NidoHub")
            win.set_title("NidoHub")
            win.set_default_size(980, 700)
            win.set_size_request(740, 540)

            narrow_layout = [False]
            narrow_listeners: list[Any] = []
            bp_narrow_ref: list[Any] = [None]

            def _register_narrow_listener(fn: Any) -> None:
                narrow_listeners.append(fn)
                try:
                    fn(narrow_layout[0])
                except Exception:
                    pass

            if hasattr(Adw, "Breakpoint") and hasattr(Adw, "BreakpointCondition") and hasattr(win, "add_breakpoint"):
                try:
                    bp_narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 820sp"))
                    bp_narrow_ref[0] = bp_narrow

                    def _set_narrow_mode(is_narrow: bool) -> None:
                        if narrow_layout[0] == is_narrow:
                            return
                        narrow_layout[0] = is_narrow
                        for cb in list(narrow_listeners):
                            try:
                                cb(is_narrow)
                            except Exception:
                                pass

                    bp_narrow.connect("apply", lambda _b: _set_narrow_mode(True))
                    bp_narrow.connect("unapply", lambda _b: _set_narrow_mode(False))
                    win.add_breakpoint(bp_narrow)
                except Exception:
                    pass

            root_stack = Gtk.Stack()
            root_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            onboarding_active = [bool(req_ob_mode)]
            allow_close = [False]
            window_closed = [False]
            ob_poll_source_id: list[int] = [0]
            ob_poll_ticks = [0]
            active_package_file: list[Path | None] = [req_pkg_file]
            active_tasks: dict[str, Any] = {"store": None, "agent": None, "ollama": None}

            def _ui_idle(fn: Any) -> None:
                def _guarded() -> bool:
                    if window_closed[0]:
                        return False
                    return bool(fn())

                GLib.idle_add(_guarded)

            toolbar = Adw.ToolbarView()
            header = Adw.HeaderBar()
            stack = Adw.ViewStack()
            if hasattr(stack, "set_hhomogeneous"):
                stack.set_hhomogeneous(False)
            if hasattr(stack, "set_vhomogeneous"):
                stack.set_vhomogeneous(False)

            switcher = Adw.ViewSwitcher()
            switcher.set_stack(stack)
            switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
            header.set_title_widget(switcher)
            toolbar.add_top_bar(header)

            managed_pol_init = backend.load_managed_policy()
            managed_locks_init = _lazy_attr("effective_hub_locks")(managed_pol_init)
            managed_banner = Adw.Banner()
            if hasattr(managed_banner, "set_use_markup"):
                managed_banner.set_use_markup(False)
            if hasattr(managed_banner, "set_button_label"):
                managed_banner.set_button_label(tr("Quản trị"))
                managed_banner.connect("button-clicked", lambda _b: open_fleet_management())

            def _refresh_managed_banner() -> None:
                cur_pol = backend.load_managed_policy()
                cur_locks = _lazy_attr("effective_hub_locks")(cur_pol)
                managed_locks_init.clear()
                managed_locks_init.update(cur_locks)
                if cur_pol.get("managed"):
                    org_lbl = str(cur_pol.get("orgName") or tr("Tổ chức / Trường học"))
                    grp_lbl = str(cur_pol.get("fleetGroup") or "").strip()
                    scope_lbl = f"{org_lbl} ({grp_lbl})" if grp_lbl else org_lbl
                    if _lazy_attr("is_exam_mode_active")(cur_pol):
                        managed_banner.set_title(
                            tx(
                                f"Chế độ Thi đang bật ({scope_lbl}) — AI, NidoDrop LAN và USB lưu trữ đã bị khóa.",
                                f"Exam Mode active ({scope_lbl}) — AI, NidoDrop LAN, and USB storage are locked.",
                            )
                        )
                        managed_banner.add_css_class("error")
                    else:
                        managed_banner.remove_css_class("error")
                        managed_banner.set_title(
                            tx(
                                f"Thiết bị được quản trị bởi {scope_lbl}",
                                f"Managed by {scope_lbl}",
                            )
                        )
                    managed_banner.set_revealed(True)
                else:
                    managed_banner.remove_css_class("error")
                    managed_banner.set_revealed(False)

            _refresh_managed_banner()
            toolbar.add_top_bar(managed_banner)

            toast_overlay = Adw.ToastOverlay()
            toast_overlay.set_child(stack)
            toolbar.set_content(toast_overlay)

            def _make_skeleton(label_text: str) -> Any:
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                box.set_valign(Gtk.Align.CENTER)
                box.set_halign(Gtk.Align.CENTER)
                box.set_vexpand(True)
                box.set_hexpand(True)
                spinner = Gtk.Spinner()
                spinner.set_size_request(28, 28)
                if hasattr(spinner, "start"):
                    spinner.start()
                lbl = Gtk.Label(label=label_text)
                lbl.add_css_class("dim-label")
                box.append(spinner)
                box.append(lbl)
                return box

            page_hosts: dict[str, Any] = {}
            _skeleton_labels: dict[str, str] = {}
            for page_id, tab_title, icon_name, skel_label in get_nav_tabs():
                host = Adw.Bin()
                page_hosts[page_id] = host
                _skeleton_labels[page_id] = skel_label
                stack.add_titled_with_icon(host, page_id, tab_title, icon_name)

            target_initial_page = resolve_page_name(req_init_page)
            stack.set_visible_child_name(target_initial_page)

            onboarding_host = Adw.Bin()
            root_stack.add_named(onboarding_host, "onboarding")
            root_stack.add_named(toolbar, "main")

            if req_ob_mode:
                onboarding_host.set_child(_make_skeleton(tr("Đang chuẩn bị trình thiết lập Trợ lý AI...")))
                root_stack.set_visible_child_name("onboarding")
            else:
                page_hosts[target_initial_page].set_child(
                    _make_skeleton(_skeleton_labels.get(target_initial_page, tr("Đang tải...")))
                )
                root_stack.set_visible_child_name("main")

            built_pages: set[str] = set()
            ui_hooks: dict[str, Any] = {}
            memory_refresh_cbs: list[Any] = []
            assistant_tab_state: dict[str, bool | None] = {"ai_on": None, "agent_ready": None}
            readiness_in_flight = [False]

            _MEMORY_FRIENDLY_LABELS: dict[str, tuple[str, str]] = {
                "defaultSaveDir": ("Thư mục lưu tệp mặc định", "Default save folder"),
                "preferredLanguage": ("Ngôn ngữ phản hồi ưu tiên", "Preferred reply language"),
                "emailSignature": ("Chữ ký cuối thư nháp", "Draft email signature"),
                "workingHours": ("Khung giờ làm việc", "Working hours"),
            }

            def _notify_memory_views() -> None:
                for cb in list(memory_refresh_cbs):
                    try:
                        cb()
                    except Exception:
                        pass

            ui_hooks["refresh_memory_views"] = _notify_memory_views

            def _build_memory_editor_widget(
                toast_target: Any,
                include_header_action: bool = True,
            ) -> tuple[Any, Any]:
                mem_root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

                mem_list_group = _make_group(
                    title="Trí nhớ cá nhân",
                    description="Chỉ lưu thói quen sử dụng của bạn — không bao giờ lưu mật khẩu hoặc khóa bảo mật.",
                )
                mem_rows_list: list[Any] = []

                add_exp = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Thêm hoặc cập nhật ghi nhớ mới",
                    "Chọn thói quen phổ biến hoặc đặt tên ghi nhớ riêng để Trợ lý điền sẵn lần sau.",
                )
                if hasattr(add_exp, "set_expanded"):
                    add_exp.set_expanded(False)

                preset_keys = ["defaultSaveDir", "preferredLanguage", "emailSignature", "workingHours", "__custom__"]
                preset_labels = [
                    tx("Thư mục lưu tệp mặc định", "Default save folder"),
                    tx("Ngôn ngữ phản hồi ưu tiên", "Preferred reply language"),
                    tx("Chữ ký cuối thư nháp", "Draft email signature"),
                    tx("Khung giờ làm việc", "Working hours"),
                    tx("Tên ghi nhớ tùy chỉnh...", "Custom preference name..."),
                ]
                preset_row = _make_plain_row(
                    Adw.ComboRow(model=Gtk.StringList.new(preset_labels)),
                    "Mục ghi nhớ",
                )
                preset_row.set_selected(0)
                custom_key_row = _make_plain_row(Adw.EntryRow(), "Tên khóa ghi nhớ")
                custom_key_row.set_visible(False)
                val_entry_row = _make_plain_row(Adw.EntryRow(), "Giá trị ưu tiên")

                def _on_preset_changed(_row: Any, _pspec: Any) -> None:
                    idx = int(preset_row.get_selected())
                    is_cust = 0 <= idx < len(preset_keys) and preset_keys[idx] == "__custom__"
                    custom_key_row.set_visible(is_cust)

                preset_row.connect("notify::selected", _on_preset_changed)

                save_mem_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Lưu vào bộ nhớ riêng tư",
                    "Lưu cục bộ trên máy với quyền chỉ mình bạn đọc được.",
                )
                save_mem_btn = Gtk.Button(label=tr("Lưu ghi nhớ"), valign=Gtk.Align.CENTER)
                save_mem_btn.add_css_class("suggested-action")
                save_mem_row.add_suffix(save_mem_btn)
                add_exp.add_row(preset_row)
                add_exp.add_row(custom_key_row)
                add_exp.add_row(val_entry_row)
                add_exp.add_row(save_mem_row)

                if include_header_action and hasattr(mem_list_group, "set_header_suffix"):
                    quick_add_btn = Gtk.Button(label=tr("+ Thêm ghi nhớ"), valign=Gtk.Align.CENTER)
                    quick_add_btn.add_css_class("flat")
                    quick_add_btn.connect(
                        "clicked",
                        lambda _b: add_exp.set_expanded(True) if hasattr(add_exp, "set_expanded") else None,
                    )
                    mem_list_group.set_header_suffix(quick_add_btn)

                def _refresh_mem_ui() -> None:
                    for old_r in mem_rows_list:
                        mem_list_group.remove(old_r)
                    mem_rows_list.clear()

                    res = backend.list_kb_user_memory()
                    items = dict(res.get("items") or {}) if res.get("ok") else {}
                    if not items:
                        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                        empty_box.set_margin_top(10)
                        empty_box.set_margin_bottom(10)
                        empty_box.set_margin_start(14)
                        empty_box.set_margin_end(14)
                        et_lbl = Gtk.Label(label=tr("Chưa có ghi nhớ cá nhân nào"), xalign=0.0)
                        et_lbl.add_css_class("heading")
                        es_lbl = Gtk.Label(
                            label=tr("Chọn nhanh một thói quen bên dưới để Trợ lý điền sẵn mỗi lần sử dụng:"),
                            xalign=0.0,
                            wrap=True,
                        )
                        es_lbl.add_css_class("dim-label")
                        es_lbl.add_css_class("caption")
                        chips_row = Gtk.FlowBox()
                        chips_row.set_selection_mode(Gtk.SelectionMode.NONE)
                        chips_row.set_column_spacing(6)
                        chips_row.set_row_spacing(6)
                        chips_row.set_halign(Gtk.Align.START)

                        quick_presets = [
                            ("defaultSaveDir", tr("Thư mục lưu tệp"), "~/Documents"),
                            ("emailSignature", tr("Chữ ký thư"), ""),
                            ("preferredLanguage", tr("Ngôn ngữ trả lời"), tr("Tiếng Việt")),
                        ]
                        for pk, plbl, pdefault in quick_presets:
                            qbtn = Gtk.Button(label=f"+ {plbl}")
                            qbtn.add_css_class("nido-cat-pill")

                            def _pick_quick(_b: Gtk.Button, key_i: str = pk, def_val: str = pdefault) -> None:
                                if key_i in preset_keys:
                                    preset_row.set_selected(preset_keys.index(key_i))
                                    custom_key_row.set_visible(False)
                                if def_val and not val_entry_row.get_text().strip():
                                    val_entry_row.set_text(def_val)
                                if hasattr(add_exp, "set_expanded"):
                                    add_exp.set_expanded(True)
                                if hasattr(val_entry_row, "grab_focus"):
                                    val_entry_row.grab_focus()

                            qbtn.connect("clicked", _pick_quick)
                            chips_row.append(qbtn)

                        empty_box.append(et_lbl)
                        empty_box.append(es_lbl)
                        empty_box.append(chips_row)
                        empty_r = Gtk.ListBoxRow()
                        empty_r.set_activatable(False)
                        empty_r.set_child(empty_box)
                        mem_list_group.add(empty_r)
                        mem_rows_list.append(empty_r)
                        return

                    for k, v in items.items():
                        vi_lbl, en_lbl = _MEMORY_FRIENDLY_LABELS.get(k, (k, k))
                        disp_title = tx(vi_lbl, en_lbl)
                        row = _make_plain_row(Adw.ActionRow(), disp_title, str(v))
                        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                        btns.set_valign(Gtk.Align.CENTER)

                        edit_b = Gtk.Button(icon_name="document-edit-symbolic", tooltip_text=tr("Sửa"))
                        edit_b.add_css_class("flat")

                        def _on_edit(_b: Gtk.Button, mk: str = k, mv: str = str(v)) -> None:
                            if mk in preset_keys:
                                preset_row.set_selected(preset_keys.index(mk))
                                custom_key_row.set_visible(False)
                            else:
                                preset_row.set_selected(len(preset_keys) - 1)
                                custom_key_row.set_visible(True)
                                custom_key_row.set_text(mk)
                            val_entry_row.set_text(mv)
                            if hasattr(add_exp, "set_expanded"):
                                add_exp.set_expanded(True)

                        edit_b.connect("clicked", _on_edit)

                        del_b = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=tr("Xóa"))
                        del_b.add_css_class("flat")

                        def _on_del(_b: Gtk.Button, mk: str = k) -> None:
                            backend.delete_kb_user_memory(mk)
                            _notify_memory_views()
                            _add_toast(toast_target, tx("Đã xóa mục ghi nhớ.", "Preference removed."))

                        del_b.connect("clicked", _on_del)
                        btns.append(edit_b)
                        btns.append(del_b)
                        row.add_suffix(btns)
                        mem_list_group.add(row)
                        mem_rows_list.append(row)

                def _on_save_mem(_b: Gtk.Button) -> None:
                    idx = int(preset_row.get_selected())
                    raw_k = (
                        custom_key_row.get_text().strip()
                        if (0 <= idx < len(preset_keys) and preset_keys[idx] == "__custom__")
                        else (preset_keys[idx] if 0 <= idx < len(preset_keys) else "")
                    )
                    raw_v = val_entry_row.get_text().strip()
                    if not raw_k or not raw_v:
                        _add_toast(
                            toast_target,
                            tx("Vui lòng nhập đầy đủ tên và giá trị ghi nhớ.", "Please enter both name and value."),
                        )
                        return
                    res_s = backend.set_kb_user_memory(raw_k, raw_v)
                    if not res_s.get("ok"):
                        _add_toast(
                            toast_target,
                            tx(
                                "Không thể lưu thông tin nhạy cảm vào trí nhớ cá nhân.",
                                "Sensitive credentials cannot be stored in personal preferences.",
                            ),
                        )
                        return
                    val_entry_row.set_text("")
                    custom_key_row.set_text("")
                    if hasattr(add_exp, "set_expanded"):
                        add_exp.set_expanded(False)
                    _notify_memory_views()
                    _add_toast(toast_target, tx("Đã lưu ghi nhớ cá nhân.", "Personal preference saved."))

                save_mem_btn.connect("clicked", _on_save_mem)
                add_group = _make_group()
                add_group.add(add_exp)
                mem_root.append(mem_list_group)
                mem_root.append(add_group)
                memory_refresh_cbs.append(_refresh_mem_ui)
                _refresh_mem_ui()
                return mem_root, _refresh_mem_ui

            def open_fleet_management() -> None:
                onboarding_active[0] = False
                root_stack.set_visible_child_name("main")
                _ensure_page_built("settings")
                stack.set_visible_child_name("settings")
                if ui_hooks.get("focus_fleet") is not None:
                    ui_hooks["focus_fleet"]()

            def _stop_ob_poll() -> None:
                if ob_poll_source_id[0]:
                    try:
                        GLib.source_remove(ob_poll_source_id[0])
                    except Exception:
                        pass
                    ob_poll_source_id[0] = 0

            def _on_open_panel(_btn: Any, panel: str) -> None:
                ok_open, msg_open = launch_settings_panel(panel)
                if not ok_open:
                    _add_toast(toast_overlay, msg_open)

            def _open_nido_account_dialog(
                on_signed_in: Any,
                toast_target: Any,
            ) -> None:
                use_adw_dialog = hasattr(Adw, "Dialog")
                if use_adw_dialog:
                    dlg = Adw.Dialog(title=tr("Tài khoản Nido"), content_width=440, content_height=420)
                    dlg_tb = Adw.ToolbarView()
                    dlg_hb = Adw.HeaderBar()
                    dlg_tb.add_top_bar(dlg_hb)
                else:
                    dlg = Adw.Window(title=tr("Tài khoản Nido"), modal=True)
                    dlg.set_transient_for(win)
                    dlg.set_default_size(440, 420)
                    dlg_tb = Adw.ToolbarView()
                    dlg_hb = Adw.HeaderBar()
                    dlg_tb.add_top_bar(dlg_hb)

                body_scroll, body_box = _make_scrolled_canvas(max_width=420)
                mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
                mode_row.add_css_class("linked")
                mode_row.set_halign(Gtk.Align.CENTER)
                btn_mode_login = Gtk.ToggleButton(label=tr("Đăng nhập"), active=True)
                btn_mode_reg = Gtk.ToggleButton(label=tr("Tạo tài khoản"))
                btn_mode_reg.set_group(btn_mode_login)
                mode_row.append(btn_mode_login)
                mode_row.append(btn_mode_reg)
                body_box.append(mode_row)

                form_group = _make_group(
                    title="Đăng nhập Tài khoản Nido",
                    description="Dùng chung cho NidoOffice, Trợ lý NidoAgent và đồng bộ cài đặt NidoOS.",
                )
                name_row = _make_plain_row(Adw.EntryRow(), "Họ và tên")
                name_row.set_visible(False)
                email_row = _make_plain_row(Adw.EntryRow(), "Email")
                pass_row = _make_plain_row(Adw.PasswordEntryRow(), "Mật khẩu")
                form_group.add(name_row)
                form_group.add(email_row)
                form_group.add(pass_row)
                body_box.append(form_group)

                status_lbl = Gtk.Label(xalign=0.0, wrap=True)
                status_lbl.add_css_class("dim-label")
                status_lbl.set_visible(False)
                body_box.append(status_lbl)

                btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                btn_bar.set_halign(Gtk.Align.END)
                resend_btn = Gtk.Button(label=tr("Gửi lại xác nhận"))
                resend_btn.set_visible(False)
                cancel_btn = Gtk.Button(label=tr("Đóng"))
                submit_btn = Gtk.Button(label=tr("Đăng nhập"))
                submit_btn.add_css_class("suggested-action")
                submit_btn.add_css_class("pill")
                btn_bar.append(resend_btn)
                btn_bar.append(cancel_btn)
                btn_bar.append(submit_btn)
                body_box.append(btn_bar)

                def _close_dlg() -> None:
                    dlg.close()

                def _sync_mode(*_a: Any) -> None:
                    is_reg = bool(btn_mode_reg.get_active())
                    name_row.set_visible(is_reg)
                    submit_btn.set_label(tr("Tạo tài khoản") if is_reg else tr("Đăng nhập"))
                    resend_btn.set_visible(False)
                    status_lbl.set_visible(False)

                btn_mode_login.connect("toggled", _sync_mode)
                btn_mode_reg.connect("toggled", _sync_mode)
                cancel_btn.connect("clicked", lambda _b: _close_dlg())

                def _on_resend(_b: Gtk.Button) -> None:
                    em = email_row.get_text().strip()
                    if not em:
                        return
                    _b.set_sensitive(False)

                    def worker() -> None:
                        _, msg_r = backend.resend_nido_confirmation(em)

                        def done() -> bool:
                            _b.set_sensitive(True)
                            status_lbl.set_text(msg_r)
                            status_lbl.set_visible(True)
                            return False

                            _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                resend_btn.connect("clicked", _on_resend)

                def _on_submit(*_a: Any) -> None:
                    is_reg = bool(btn_mode_reg.get_active())
                    em = email_row.get_text().strip()
                    pw = pass_row.get_text()
                    nm = name_row.get_text().strip()
                    submit_btn.set_sensitive(False)
                    submit_btn.set_label(tr("Đang xử lý..."))
                    status_lbl.set_visible(False)

                    def worker() -> None:
                        if is_reg:
                            ok_a, msg_a, detail = backend.register_nido_account(
                                em, pw, full_name=nm, set_as_primary=True, restart_service=True
                            )
                            needs_confirm = bool(ok_a and detail.get("emailConfirmationRequired"))
                            acct_now = backend.get_nido_account_status(refresh_quota=False) if (ok_a and not needs_confirm) else None
                        else:
                            ok_a, msg_a, acct_now = backend.login_nido_account(
                                em, pw, set_as_primary=True, restart_service=True
                            )
                            needs_confirm = False

                        def done() -> bool:
                            submit_btn.set_sensitive(True)
                            submit_btn.set_label(tr("Tạo tài khoản") if is_reg else tr("Đăng nhập"))
                            if needs_confirm:
                                status_lbl.set_text(msg_a)
                                status_lbl.set_visible(True)
                                resend_btn.set_visible(True)
                                btn_mode_login.set_active(True)
                                return False
                            if not ok_a:
                                status_lbl.set_text(msg_a)
                                status_lbl.set_visible(True)
                                return False
                            _add_toast(toast_target, msg_a[:150])
                            _close_dlg()
                            on_signed_in(acct_now or backend.get_nido_account_status(refresh_quota=False))
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                submit_btn.connect("clicked", _on_submit)
                pass_row.connect("entry-activated", _on_submit)

                dlg_tb.set_content(body_scroll)
                if use_adw_dialog:
                    dlg.set_child(dlg_tb)
                    dlg.present(win)
                else:
                    dlg.set_content(dlg_tb)
                    dlg.present()

            def _format_banner_line(
                gw_line: str,
                agent_states_list: list[dict[str, Any]],
                caps: dict[str, Any],
                nido_acct: dict[str, Any] | None = None,
            ) -> str:
                if not backend.is_ai_enabled():
                    return tr("Trợ lý AI đang tắt trên NidoOS — bật công tắc bên dưới khi bạn muốn sử dụng.")
                if nido_acct and nido_acct.get("signedIn") and caps.get("nidooffice_ai", {}).get("ready"):
                    acct_lbl = nido_acct.get("email") or tr("Tài khoản Nido")
                    plan_lbl = tr(str(nido_acct.get("planName") or "Nido"))
                    return tx(
                        f"Đã kết nối {acct_lbl} ({plan_lbl}).",
                        f"Connected {acct_lbl} ({plan_lbl}).",
                    )
                signed = [
                    AGENT_DISPLAY_LABELS.get(str(a.get("id", "")).lower(), str(a.get("id", "")))
                    for a in agent_states_list
                    if a.get("signedIn")
                ]
                if signed and ("chưa cấu hình" in gw_line or "no model" in gw_line.lower()):
                    names = ", ".join(signed)
                    return tx(
                        f"Đã kết nối {names} cho NidoOffice và NidoAgent.",
                        f"Connected {names} for NidoOffice and NidoAgent.",
                    )
                return gw_line

            def _apply_nido_account_main_ui(acct: dict[str, Any]) -> None:
                fn = ui_hooks.get("apply_nido_account_main")
                if fn is not None:
                    fn(acct)

            def _apply_assistant_tab_availability(ai_on: bool, agent_ready: bool) -> None:
                assistant_tab_state["ai_on"] = bool(ai_on)
                assistant_tab_state["agent_ready"] = bool(agent_ready)
                fn = ui_hooks.get("apply_assistant_tab")
                if fn is not None:
                    fn(ai_on, agent_ready)

            def refresh_readiness_ui(
                persist_agents: bool = False,
                show_toast: bool = False,
                refresh_nido: bool = False,
                ensure_gateway: bool = False,
            ) -> None:
                if readiness_in_flight[0] and not show_toast:
                    return
                readiness_in_flight[0] = True

                def worker() -> None:
                    try:
                        if (
                            ensure_gateway
                            and backend.is_ai_enabled()
                            and not backend.is_onboarding_required()
                        ):
                            backend.ensure_gateway_ready(start_service=True)
                        agents_list = backend.probe_agent_accounts(persist=persist_agents)
                        hw = _lazy_attr("detect_hardware")(backend.home_dir)
                        local_info = _lazy_attr("probe_local_ai_runtimes")(backend.home_dir)
                        gw_detail = backend.probe_gateway_health_detail()
                        nido_acct = backend.get_nido_account_status(refresh_quota=refresh_nido)
                        full_env = backend.load_env()
                        rep = _lazy_attr("build_ai_readiness_report")(
                            hw, local_info, gw_detail, agents_list, nido_account=nido_acct
                        )
                        _, gw_line = backend.probe_gateway_health()
                        banner_line = _format_banner_line(
                            gw_line, agents_list, rep["capabilities"], nido_acct=nido_acct
                        )
                        states_map = {e["id"]: e for e in agents_list}

                        def apply_ui() -> bool:
                            ai_on_now = backend.is_ai_enabled()
                            _apply_assistant_tab_availability(
                                ai_on_now,
                                bool(rep["capabilities"]["nidoagent"].get("ready")),
                            )
                            settings_fn = ui_hooks.get("apply_settings_readiness")
                            if settings_fn is not None:
                                settings_fn(
                                    ai_on_now,
                                    banner_line,
                                    rep,
                                    nido_acct,
                                    states_map,
                                    full_env,
                                )
                            if onboarding_active[0] and "update_onboarding_from_readiness" in ui_hooks:
                                ui_hooks["update_onboarding_from_readiness"](agents_list, nido_acct)
                            if show_toast:
                                _add_toast(toast_overlay, banner_line[:160])
                            return False

                        _ui_idle(apply_ui)
                    finally:
                        readiness_in_flight[0] = False

                threading.Thread(target=worker, daemon=True).start()

            def _enter_onboarding_view(
                initial_states: list[dict[str, Any]] | None = None,
                initial_nido: dict[str, Any] | None = None,
                toast_msg: str | None = None,
            ) -> None:
                _ensure_onboarding_built()
                onboarding_active[0] = True
                ui_hooks["on_enter_onboarding"](
                    initial_states=initial_states,
                    initial_nido=initial_nido,
                    toast_msg=toast_msg,
                )

            def _ensure_settings_built() -> None:
                if "settings" in built_pages:
                    return
                # --- Page 3: Settings, AI Accounts & System Sync ---
                ai_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                banner = Adw.Banner()
                if hasattr(banner, "set_use_markup"):
                    banner.set_use_markup(False)
                ai_enabled_init = backend.is_ai_enabled()
                gw_msg = (
                    tr("Trợ lý AI đang tắt trên NidoOS — bật công tắc bên dưới khi bạn muốn sử dụng.")
                    if not ai_enabled_init
                    else tr("Đang kiểm tra trạng thái Trợ lý AI...")
                )
                banner.set_title(gw_msg if hasattr(banner, "set_use_markup") else escape_markup(gw_msg))
                banner.set_revealed(not ai_enabled_init)
                ai_box.append(banner)

                ai_scroll, ai_page = _make_scrolled_canvas(max_width=760)
                settings_section_cb: list[Any] = [None]
                env = backend.load_env_file_only()
                initial_report = backend.get_cached_ai_readiness_report()
                initial_states_list = list(initial_report.get("agents") or [])
                initial_states = {entry["id"]: entry for entry in initial_states_list}
                initial_nido_acct = initial_report.get("nidoAccount") or backend.get_nido_account_status(
                    refresh_quota=False
                )

                # Responsive 3-Tile Capability Section (placed after Accounts per user workflow)
                cap_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                cap_hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                cap_hdr_title = Gtk.Label(label=tr("Trạng thái ứng dụng AI"), xalign=0.0)
                cap_hdr_title.add_css_class("heading")
                cap_hdr_sub = Gtk.Label(
                    label=tr("Bấm vào từng mục để xem chi tiết cấu hình."),
                    xalign=0.0,
                    wrap=True,
                )
                cap_hdr_sub.add_css_class("dim-label")
                cap_hdr_sub.add_css_class("caption")
                cap_hdr.append(cap_hdr_title)
                cap_hdr.append(cap_hdr_sub)
                cap_section.append(cap_hdr)

                cap_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                cap_strip.set_homogeneous(True)
                cap_tiles: dict[str, tuple[Any, Any, Any, Any, Any]] = {}
                short_cap_titles = {
                    "nidobox_ocr": tr("Nhận diện ảnh"),
                    "nidooffice_ai": "NidoOffice",
                    "nidoagent": "NidoAgent",
                }
                for cap_key in ("nidobox_ocr", "nidooffice_ai", "nidoagent"):
                    cap = initial_report["capabilities"][cap_key]
                    tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    tile.add_css_class("nido-status-tile")
                    tile.set_tooltip_text(str(cap.get("detail") or ""))
                    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    t_lbl = Gtk.Label(label=short_cap_titles.get(cap_key, cap["title"]), xalign=0.0, hexpand=True)
                    t_lbl.add_css_class("nido-status-title")
                    b_lbl = Gtk.Label()
                    b_lbl.add_css_class("nido-status-badge")
                    _set_badge_state(b_lbl, cap["badge"], bool(cap.get("ready")))
                    hdr_row.append(t_lbl)
                    hdr_row.append(b_lbl)
                    s_lbl = Gtk.Label(
                        label=str(cap.get("summary") or cap.get("detail") or ""),
                        xalign=0.0,
                        wrap=True,
                    )
                    s_lbl.add_css_class("dim-label")
                    detail_rev = Gtk.Revealer()
                    detail_rev.set_reveal_child(False)
                    detail_rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
                    d_lbl = Gtk.Label(label=str(cap.get("detail") or ""), xalign=0.0, wrap=True)
                    d_lbl.add_css_class("dim-label")
                    d_lbl.add_css_class("caption")
                    d_lbl.set_margin_top(2)
                    detail_rev.set_child(d_lbl)
                    click_ctrl = Gtk.GestureClick()

                    def _on_tile_tap(_g: Any, _n: int, _x: float, _y: float, rev: Any = detail_rev) -> None:
                        rev.set_reveal_child(not bool(rev.get_reveal_child()))

                    click_ctrl.connect("released", _on_tile_tap)
                    tile.add_controller(click_ctrl)
                    tile.append(hdr_row)
                    tile.append(s_lbl)
                    tile.append(detail_rev)
                    cap_strip.append(tile)
                    cap_tiles[cap_key] = (t_lbl, b_lbl, s_lbl, d_lbl, tile)

                def _on_cap_strip_narrow(is_narrow: bool) -> None:
                    cap_strip.set_orientation(
                        Gtk.Orientation.VERTICAL if is_narrow else Gtk.Orientation.HORIZONTAL
                    )
                    cap_strip.set_homogeneous(not is_narrow)

                _register_narrow_listener(_on_cap_strip_narrow)
                cap_section.append(cap_strip)

                # Group 1: Master AI Control (compact, single refresh action in header)
                ai_control_group = _make_group(
                    title="Trợ lý AI",
                    description="Bật để dùng AI trong NidoOffice, NidoBox và NidoAgent; tắt để máy chạy hoàn toàn ngoại tuyến.",
                )
                refresh_all_btn = Gtk.Button(label=tr("Làm mới"), valign=Gtk.Align.CENTER)
                refresh_all_btn.add_css_class("flat")
                refresh_all_btn.connect(
                    "clicked",
                    lambda _b: refresh_readiness_ui(persist_agents=True, show_toast=True, refresh_nido=True),
                )
                if hasattr(ai_control_group, "set_header_suffix"):
                    ai_control_group.set_header_suffix(refresh_all_btn)

                ai_master_guard = [False]
                ai_master_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Bật Trợ lý AI",
                    "Dùng chung cho toàn bộ ứng dụng NidoOS.",
                )
                ai_master_switch.set_active(ai_enabled_init)
                if managed_locks_init.get("lockAiSettings"):
                    ai_master_switch.set_sensitive(False)
                    if _lazy_attr("is_exam_mode_active")(managed_pol_init):
                        ai_master_switch.set_subtitle(tr("Chế độ Thi đang bật — AI bị khóa bởi quản trị viên."))
                    elif managed_pol_init.get("ai", {}).get("mode") == "managed-proxy":
                        ai_master_switch.set_subtitle(tr("Đang dùng AI do tổ chức quản lý."))
                    else:
                        ai_master_switch.set_subtitle(tr("Đã khóa bởi chính sách tổ chức."))
                ai_control_group.add(ai_master_switch)

                init_routing = _lazy_attr("describe_ai_routing_state")(
                    env.get("NIDOAI_PRIMARY_BACKEND", "gemini"),
                    env.get("NIDOAI_LOCAL_MODEL", ""),
                    initial_report["local"],
                    initial_states_list,
                    nido_account=initial_nido_acct,
                    env_keys=env,
                )
                ai_routing_state: dict[str, Any] = dict(init_routing)
                ai_routing_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Chế độ ưu tiên AI",
                    init_routing["subtitle"],
                )
                ai_routing_btn = Gtk.Button(
                    label=init_routing["actionLabel"] or tr("Bật AI ngoại tuyến"),
                    valign=Gtk.Align.CENTER,
                )
                ai_routing_btn.set_visible(init_routing["actionKind"] != "none")
                ai_routing_row.add_suffix(ai_routing_btn)
                ai_control_group.add(ai_routing_row)

                # Forward refs updated by refresh_readiness_ui()
                ollama_status_row: Any = None
                ollama_install_btn: Any = None
                ollama_unload_btn: Any = None
                ollama_model_btns: list[tuple[str, Gtk.Label, Gtk.Button]] = []
                custom_ollama_rows: list[Any] = []
                ollama_rec_ids: list[str] = []
                ollama_installed_cache: set[str] = set()
                ollama_active_state: dict[str, Any] = {
                    "is_local_primary": env.get("NIDOAI_PRIMARY_BACKEND", "gemini") == "local",
                    "active_model": env.get("NIDOAI_LOCAL_MODEL", "").strip(),
                }
                agent_rows: dict[str, tuple[Any, Gtk.Button, Any]] = {}
                nido_acct_row: Any = None
                nido_auth_btn: Any = None
                other_ai_expander: Any = None
                sync_toggle_row: Any = None
                sync_toggle_guard = [False]

                def _apply_nido_account_main_ui(acct: dict[str, Any]) -> None:
                    signed_in = bool(acct.get("signedIn"))
                    if nido_acct_row is not None:
                        nido_acct_row.set_subtitle(_format_nido_account_subtitle(acct))
                    if nido_auth_btn is not None:
                        nido_auth_btn.set_label(tr("Đăng xuất") if signed_in else tr("Đăng nhập"))
                        if signed_in:
                            nido_auth_btn.remove_css_class("suggested-action")
                        else:
                            nido_auth_btn.add_css_class("suggested-action")
                        nido_auth_btn.set_sensitive(True)
                    if sync_toggle_row is not None:
                        sync_obj = acct.get("sync") if isinstance(acct.get("sync"), dict) else {}
                        sync_toggle_guard[0] = True
                        try:
                            sync_toggle_row.set_active(bool(sync_obj.get("enabled")))
                            sync_toggle_row.set_sensitive(signed_in)
                        finally:
                            sync_toggle_guard[0] = False

                def _apply_agent_rows_ui(states_map: dict[str, dict[str, Any]]) -> None:
                    if other_ai_expander is not None:
                        other_ai_expander.set_subtitle(_format_other_ai_accounts_summary(states_map))
                    for spec in _lazy_attr("MANAGED_AGENT_SPECS"):
                        if spec.id not in agent_rows:
                            continue
                        st = states_map.get(spec.id, {"installed": False, "signedIn": False})
                        row_w, btn_w, _ = agent_rows[spec.id]
                        row_w.set_subtitle(_format_agent_status_subtitle(spec, st))
                        if st.get("signedIn"):
                            btn_w.set_label(tr("Đăng xuất"))
                        elif st.get("installed"):
                            btn_w.set_label(tr("Đăng nhập"))
                        elif getattr(spec, "download_url", ""):
                            btn_w.set_label(tr("Tải về"))
                        else:
                            btn_w.set_label(tr("Cài & đăng nhập"))
                        btn_w.set_sensitive(True)

                # Group 2: Accounts & Settings Sync (Nido Account primary + collapsible secondary AI accounts & sync)
                accounts_group = _make_group(
                    title="Tài khoản",
                    description="Quản lý Tài khoản Nido, tài khoản AI kết nối thêm và đồng bộ cài đặt.",
                )
                nido_acct_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Tài khoản Nido",
                    _format_nido_account_subtitle(initial_nido_acct),
                )
                nido_auth_btn = Gtk.Button(
                    label=tr("Đăng xuất") if initial_nido_acct.get("signedIn") else tr("Đăng nhập"),
                    valign=Gtk.Align.CENTER,
                )
                if not initial_nido_acct.get("signedIn"):
                    nido_auth_btn.add_css_class("suggested-action")

                def _on_nido_auth_clicked(_b: Gtk.Button) -> None:
                    if _b.get_label() == tr("Đăng xuất"):
                        _b.set_sensitive(False)
                        _b.set_label(tr("Đang đăng xuất..."))

                        def worker() -> None:
                            _, msg_out = backend.logout_nido_account(restart_service=True)

                            def done() -> bool:
                                _add_toast(toast_overlay, msg_out[:140])
                                refresh_readiness_ui(persist_agents=False)
                                return False

                            _ui_idle(done)

                        threading.Thread(target=worker, daemon=True).start()
                        return

                    _open_nido_account_dialog(
                        lambda _acct: refresh_readiness_ui(persist_agents=False),
                        toast_overlay,
                    )

                nido_auth_btn.connect("clicked", _on_nido_auth_clicked)
                nido_acct_row.add_suffix(nido_auth_btn)
                accounts_group.add(nido_acct_row)

                init_banner = (
                    gw_msg
                    if not ai_enabled_init
                    else _format_banner_line(
                        gw_msg, initial_states_list, initial_report["capabilities"], nido_acct=initial_nido_acct
                    )
                )
                banner.set_title(
                    init_banner if hasattr(banner, "set_use_markup") else escape_markup(init_banner)
                )

                def refresh_agent_rows() -> None:
                    refresh_readiness_ui(persist_agents=True, show_toast=False)

                other_ai_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Tài khoản AI khác",
                    _format_other_ai_accounts_summary(initial_states),
                )
                if hasattr(other_ai_expander, "set_expanded"):
                    other_ai_expander.set_expanded(False)

                for spec in _lazy_attr("MANAGED_AGENT_SPECS"):
                    st = initial_states.get(spec.id, {"installed": False, "signedIn": False})
                    row = _make_plain_row(
                        Adw.ActionRow(),
                        _format_agent_row_title(spec),
                        _format_agent_status_subtitle(spec, st),
                    )
                    btn_label = (
                        tr("Đăng xuất")
                        if st.get("signedIn")
                        else (
                            tr("Đăng nhập")
                            if st.get("installed")
                            else (tr("Tải về") if getattr(spec, "download_url", "") else tr("Cài & đăng nhập"))
                        )
                    )
                    act_btn = Gtk.Button(label=btn_label, valign=Gtk.Align.CENTER)

                    def on_agent_btn_clicked(
                        _b: Gtk.Button, pid: str = spec.id
                    ) -> None:
                        is_logout = _b.get_label() == tr("Đăng xuất")
                        _b.set_sensitive(False)
                        _b.set_label(tr("Đang xử lý..."))

                        def worker() -> None:
                            if is_logout:
                                ok_a, msg_a = backend.disconnect_agent(pid)
                            else:
                                ok_a, msg_a = backend.connect_agent(pid)

                            def finish_ui() -> bool:
                                _add_toast(toast_overlay, msg_a[:140])
                                refresh_agent_rows()
                                return False

                            _ui_idle(finish_ui)

                        threading.Thread(target=worker, daemon=True).start()

                    act_btn.connect("clicked", on_agent_btn_clicked)
                    row.add_suffix(act_btn)
                    other_ai_expander.add_row(row)
                    agent_rows[spec.id] = (row, act_btn, spec)

                accounts_group.add(other_ai_expander)

                sync_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Đồng bộ & sao lưu cài đặt",
                    "Lưu hoặc khôi phục bảng gõ tắt SenBoard, tùy chọn NidoBox và cấu hình AI.",
                )
                if hasattr(sync_expander, "set_expanded"):
                    sync_expander.set_expanded(False)

                sync_toggle_row = _make_plain_row(
                    Adw.SwitchRow(),
                    "Ghi nhận trạng thái đồng bộ",
                    "Cần đăng nhập Tài khoản Nido để gắn hồ sơ sao lưu vào tài khoản.",
                )
                sync_toggle_guard[0] = True
                try:
                    sync_toggle_row.set_active(bool((initial_nido_acct.get("sync") or {}).get("enabled")))
                    sync_toggle_row.set_sensitive(bool(initial_nido_acct.get("signedIn")))
                finally:
                    sync_toggle_guard[0] = False

                def _on_sync_toggled(sw: Any, _pspec: Any) -> None:
                    if sync_toggle_guard[0]:
                        return
                    backend.set_os_sync_enabled(bool(sw.get_active()))
                    _add_toast(
                        toast_overlay,
                        "Đã bật ghi nhận đồng bộ cài đặt." if sw.get_active() else "Đã tắt ghi nhận đồng bộ cài đặt.",
                    )

                sync_toggle_row.connect("notify::active", _on_sync_toggled)
                sync_expander.add_row(sync_toggle_row)

                sync_export_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Sao lưu cài đặt ra tệp",
                    "Xuất bảng gõ tắt SenBoard, tùy chọn NidoBox và cài đặt AI (không bao gồm mật khẩu hay khóa).",
                )
                sync_export_btn = Gtk.Button(label=tr("Sao lưu..."), valign=Gtk.Align.CENTER)

                def _run_export_sync(dest: Path | None) -> None:
                    sync_export_btn.set_sensitive(False)

                    def worker() -> None:
                        _, msg_e, _ = backend.export_os_sync_bundle(dest_path=dest)

                        def done() -> bool:
                            sync_export_btn.set_sensitive(True)
                            _add_toast(toast_overlay, msg_e[:150])
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_export_clicked(_b: Gtk.Button) -> None:
                    if hasattr(Gtk.FileDialog, "save"):
                        fdlg = Gtk.FileDialog(title=tr("Lưu bản sao lưu cài đặt NidoOS"))
                        if hasattr(fdlg, "set_initial_name"):
                            fdlg.set_initial_name("nidoos-settings-backup.json")

                        def _on_saved(d: Any, res: Any) -> None:
                            try:
                                gf = d.save_finish(res)
                                if gf and gf.get_path():
                                    _run_export_sync(Path(gf.get_path()))
                            except Exception:
                                pass

                        fdlg.save(win, None, _on_saved)
                    else:
                        _run_export_sync(None)

                sync_export_btn.connect("clicked", _on_export_clicked)
                sync_export_row.add_suffix(sync_export_btn)
                sync_expander.add_row(sync_export_row)

                sync_import_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Khôi phục cài đặt từ tệp",
                    "Nạp lại hồ sơ cài đặt NidoOS đã sao lưu trước đó.",
                )
                sync_import_btn = Gtk.Button(label=tr("Khôi phục..."), valign=Gtk.Align.CENTER)

                def _run_import_sync(src: Path | None) -> None:
                    sync_import_btn.set_sensitive(False)

                    def worker() -> None:
                        ok_i, msg_i, _ = backend.import_os_sync_bundle(src_path=src, restart_service=True)

                        def done() -> bool:
                            sync_import_btn.set_sensitive(True)
                            _add_toast(toast_overlay, msg_i[:150])
                            if ok_i:
                                refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_import_clicked(_b: Gtk.Button) -> None:
                    if hasattr(Gtk.FileDialog, "open"):
                        fdlg = Gtk.FileDialog(title=tr("Chọn tệp sao lưu cài đặt NidoOS"))

                        def _on_opened(d: Any, res: Any) -> None:
                            try:
                                gf = d.open_finish(res)
                                if gf and gf.get_path():
                                    _run_import_sync(Path(gf.get_path()))
                            except Exception:
                                pass

                        fdlg.open(win, None, _on_opened)
                    else:
                        _run_import_sync(None)

                sync_import_btn.connect("clicked", _on_import_clicked)
                sync_import_row.add_suffix(sync_import_btn)
                sync_expander.add_row(sync_import_row)
                accounts_group.add(sync_expander)

                # Group 3: Advanced & System (all rows collapsed by default via Adw.ExpanderRow)
                advanced_system_group = _make_group(
                    title="Nâng cao & Hệ thống",
                    description="Mở rộng khi cần dùng khóa kết nối riêng, AI ngoại tuyến hoặc cài đặt NidoOS.",
                )
                apikey_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Khóa kết nối AI cá nhân",
                    "Nhập trực tiếp khóa Google Gemini, OpenAI, Anthropic hoặc địa chỉ máy chủ AI riêng.",
                )
                if hasattr(apikey_expander, "set_expanded"):
                    apikey_expander.set_expanded(False)

                model_list = Gtk.StringList.new([label for _, label in get_providers()])
                prov_row = _make_plain_row(Adw.ComboRow(model=model_list), "Nguồn AI ưu tiên")
                cur_prov = env.get("NIDOAI_PRIMARY_BACKEND", "gemini")
                prov_idx = next((i for i, (k, _) in enumerate(PROVIDERS) if k == cur_prov), 0)
                prov_row.set_selected(prov_idx)
                apikey_expander.add_row(prov_row)

                free_key_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Lấy khóa Google Gemini miễn phí",
                    "Mở Google AI Studio trên trình duyệt để tạo khóa dùng cho nhận diện ảnh và soạn thảo.",
                )
                get_key_btn = Gtk.Button(label=tr("Lấy khóa"), valign=Gtk.Align.CENTER)
                get_key_btn.connect(
                    "clicked",
                    lambda _b: _add_toast(
                        toast_overlay,
                        tr("Đã mở Google AI Studio trong trình duyệt.")
                        if backend.open_external_url(GEMINI_FREE_KEY_URL)
                        else tx(f"Mở trình duyệt truy cập: {GEMINI_FREE_KEY_URL}", f"Open in browser: {GEMINI_FREE_KEY_URL}"),
                    ),
                )
                free_key_row.add_suffix(get_key_btn)
                apikey_expander.add_row(free_key_row)

                gemini_row = _make_plain_row(Adw.PasswordEntryRow(), "Khóa Google Gemini")
                gemini_row.set_text(env.get("GEMINI_API_KEY", ""))
                apikey_expander.add_row(gemini_row)

                openai_row = _make_plain_row(Adw.PasswordEntryRow(), "Khóa OpenAI")
                openai_row.set_text(env.get("OPENAI_API_KEY", ""))
                apikey_expander.add_row(openai_row)

                anthropic_row = _make_plain_row(Adw.PasswordEntryRow(), "Khóa Anthropic Claude")
                anthropic_row.set_text(env.get("ANTHROPIC_API_KEY", ""))
                apikey_expander.add_row(anthropic_row)

                ollama_row = _make_plain_row(
                    Adw.EntryRow(), "Địa chỉ máy chủ AI trên máy"
                )
                ollama_row.set_text(env.get("NIDOAI_LOCAL_BASE_URL", ""))
                apikey_expander.add_row(ollama_row)

                local_model_row = _make_plain_row(
                    Adw.EntryRow(), "Mô hình AI ngoại tuyến mặc định (ví dụ: gemma3:4b)"
                )
                local_model_row.set_text(env.get("NIDOAI_LOCAL_MODEL", ""))
                apikey_expander.add_row(local_model_row)

                btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                btn_box.set_valign(Gtk.Align.CENTER)

                save_btn = Gtk.Button(label=tr("Lưu & kiểm tra"), valign=Gtk.Align.CENTER)
                save_btn.add_css_class("suggested-action")

                check_btn = Gtk.Button(label=tr("Kiểm tra kết nối"), valign=Gtk.Align.CENTER)
                btn_box.append(check_btn)
                btn_box.append(save_btn)

                api_action_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Lưu cấu hình kết nối AI",
                    "Lưu an toàn vào kho bảo mật NidoOS và kiểm tra kết nối ngay.",
                )
                api_action_row.add_suffix(btn_box)
                apikey_expander.add_row(api_action_row)

                def on_save_clicked(_btn: Gtk.Button) -> None:
                    sel = prov_row.get_selected()
                    kind = PROVIDERS[sel][0] if 0 <= sel < len(PROVIDERS) else "gemini"
                    g_key = gemini_row.get_text()
                    o_key = openai_row.get_text()
                    a_key = anthropic_row.get_text()
                    l_url = ollama_row.get_text()
                    l_mod = local_model_row.get_text()
                    _btn.set_sensitive(False)
                    _btn.set_label(tr("Đang kiểm tra..."))

                    def worker() -> None:
                        saved_msg = backend.save_ai_settings(
                            primary_backend=kind,
                            gemini_key=g_key,
                            openai_key=o_key,
                            anthropic_key=a_key,
                            local_base_url=l_url,
                            local_model=l_mod,
                            restart_service=True,
                            verify_live=True,
                        )

                        def finish() -> bool:
                            _btn.set_sensitive(True)
                            _btn.set_label(tr("Lưu & kiểm tra"))
                            _add_toast(toast_overlay, saved_msg[:160])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def on_check_clicked(_btn: Gtk.Button) -> None:
                    refresh_readiness_ui(persist_agents=True, show_toast=True)

                save_btn.connect("clicked", on_save_clicked)
                check_btn.connect("clicked", on_check_clicked)
                if managed_locks_init.get("lockAiSettings"):
                    save_btn.set_sensitive(False)
                    for _row_w in (gemini_row, openai_row, anthropic_row, ollama_row, local_model_row, prov_row):
                        _row_w.set_sensitive(False)
                    apikey_expander.set_sensitive(False)
                advanced_system_group.add(apikey_expander)

                # Collapsed Local Offline AI Expander
                ollama_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "AI ngoại tuyến trên máy",
                    "Tải và chạy mô hình trực tiếp trên máy tính khi không có mạng.",
                )
                if hasattr(ollama_expander, "set_expanded"):
                    ollama_expander.set_expanded(False)

                ol_prog_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                ol_prog_box.set_margin_top(6)
                ol_prog_box.set_margin_bottom(6)
                ol_prog_box.set_margin_start(12)
                ol_prog_box.set_margin_end(12)
                ol_prog_lbl = Gtk.Label(xalign=0)
                ol_prog_lbl.set_ellipsize(3)
                ol_prog_bar = Gtk.ProgressBar()
                ol_prog_box.append(ol_prog_lbl)
                ol_prog_box.append(ol_prog_bar)
                ol_prog_row = Adw.PreferencesRow()
                ol_prog_row.set_child(ol_prog_box)
                ol_prog_row.set_visible(False)
                ollama_expander.add_row(ol_prog_row)

                ol_init = initial_report["local"]["ollama"]
                ollama_status_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Bộ máy AI ngoại tuyến",
                    initial_report["ollamaStatusVi"],
                )
                ollama_status_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                ollama_status_btns.set_valign(Gtk.Align.CENTER)
                ollama_unload_btn = Gtk.Button(label=tr("Giải phóng RAM"), valign=Gtk.Align.CENTER)
                ollama_unload_btn.add_css_class("flat")
                ollama_unload_btn.set_visible(bool(ol_init.get("running")))
                ollama_install_btn = Gtk.Button(
                    label=tr("Đã cài") if ol_init.get("installed") else tr("Cài AI ngoại tuyến"),
                    valign=Gtk.Align.CENTER,
                )
                if ol_init.get("installed"):
                    ollama_install_btn.set_visible(False)
                else:
                    ollama_install_btn.add_css_class("suggested-action")

                def _set_ol_progress(pct: int, text: str) -> None:
                    def _ui() -> bool:
                        ol_prog_row.set_visible(True)
                        ol_prog_bar.set_fraction(max(0.0, min(1.0, pct / 100.0)))
                        ol_prog_lbl.set_text(text)
                        return False

                    _ui_idle(_ui)

                def on_install_ollama_clicked(_b: Gtk.Button) -> None:
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang cài..."))
                    _set_ol_progress(2, tr("Đang chuẩn bị cài đặt AI ngoại tuyến..."))

                    def worker() -> None:
                        ok_o, msg_o = backend.install_ollama(on_progress=_set_ol_progress)

                        def finish() -> bool:
                            if ok_o:
                                ol_prog_row.set_visible(False)
                            _add_toast(toast_overlay, msg_o[:150])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _trigger_unload_local(trigger_btn: Gtk.Button) -> None:
                    if active_tasks["ollama"] is not None:
                        _add_toast(toast_overlay, "Đang có tác vụ AI ngoại tuyến khác chạy.")
                        return
                    ol_handle = _lazy_attr("OperationHandle")(label=tr("Giải phóng RAM AI ngoại tuyến"))
                    active_tasks["ollama"] = ol_handle
                    trigger_btn.set_sensitive(False)
                    trigger_btn.set_label(tr("Đang giải phóng..."))

                    def worker() -> None:
                        stop_usr = not bool(ollama_active_state.get("is_local_primary"))
                        _, msg_u = backend.unload_local_models(stop_user_service=stop_usr)

                        def finish() -> bool:
                            active_tasks["ollama"] = None
                            trigger_btn.set_sensitive(True)
                            trigger_btn.set_label(tr("Giải phóng RAM"))
                            _add_toast(toast_overlay, msg_u[:150])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _trigger_deactivate_local(trigger_btn: Gtk.Button) -> None:
                    if active_tasks["ollama"] is not None:
                        _add_toast(toast_overlay, "Đang có tác vụ AI ngoại tuyến khác chạy.")
                        return
                    ol_handle = _lazy_attr("OperationHandle")(label=tr("Tắt AI ngoại tuyến"))
                    active_tasks["ollama"] = ol_handle
                    trigger_btn.set_sensitive(False)
                    trigger_btn.set_label(tr("Đang chuyển..."))

                    def worker() -> None:
                        ok_d, msg_d = backend.deactivate_local_model(restart_service=True)

                        def finish() -> bool:
                            active_tasks["ollama"] = None
                            trigger_btn.set_sensitive(True)
                            if ok_d:
                                ollama_row.set_text("")
                            _add_toast(toast_overlay, msg_d[:150])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                ollama_unload_btn.connect("clicked", _trigger_unload_local)
                ollama_install_btn.connect("clicked", on_install_ollama_clicked)
                ollama_status_btns.append(ollama_unload_btn)
                ollama_status_btns.append(ollama_install_btn)
                ollama_status_row.add_suffix(ollama_status_btns)
                ollama_expander.add_row(ollama_status_row)

                installed_models_init = list(initial_report["local"].get("installedModels", []))
                ollama_installed_cache.update(installed_models_init)
                cur_primary_init = env.get("NIDOAI_PRIMARY_BACKEND", "gemini")
                cur_local_model_init = env.get("NIDOAI_LOCAL_MODEL", "").strip()

                def _is_model_match(installed_name: str, target_id: str) -> bool:
                    return installed_name == target_id or installed_name.startswith(f"{target_id}:")

                def _trigger_local_model_action(
                    btn: Gtk.Button, target_mid: str, already_pulled: bool
                ) -> None:
                    if active_tasks["ollama"] is not None:
                        _add_toast(toast_overlay, "Đang có tác vụ AI ngoại tuyến khác chạy.")
                        return
                    ol_handle = _lazy_attr("OperationHandle")(
                        label=tx(
                            f"{'Kích hoạt' if already_pulled else 'Tải'} {target_mid}",
                            f"{'Activate' if already_pulled else 'Pull'} {target_mid}",
                        )
                    )
                    active_tasks["ollama"] = ol_handle
                    btn.set_sensitive(False)
                    btn.set_label(tr("Đang bật...") if already_pulled else tr("Đang tải..."))
                    _set_ol_progress(
                        10 if already_pulled else 4,
                        tx(
                            f"Đang kết nối mô hình cục bộ {target_mid}...",
                            f"Connecting local model {target_mid}...",
                        )
                        if already_pulled
                        else tx(
                            f"Đang tải và bật {target_mid}...",
                            f"Downloading and enabling {target_mid}...",
                        ),
                    )

                    def worker() -> None:
                        ok_m, msg_m = backend.pull_and_activate_local_model(
                            target_mid,
                            on_progress=_set_ol_progress,
                            handle=ol_handle,
                            skip_pull=already_pulled,
                        )

                        def finish() -> bool:
                            active_tasks["ollama"] = None
                            ol_prog_row.set_visible(False)
                            if ok_m:
                                ollama_row.set_text(_lazy_attr("OLLAMA_DEFAULT_BASE_URL"))
                                local_model_row.set_text(target_mid)
                                local_idx = next(
                                    (i for i, (k, _) in enumerate(PROVIDERS) if k == "local"), 3
                                )
                                prov_row.set_selected(local_idx)
                            _add_toast(toast_overlay, msg_m[:150])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_ai_routing_btn_clicked(_b: Gtk.Button) -> None:
                    kind = str(ai_routing_state.get("actionKind") or "none")
                    if kind == "deactivate_local":
                        _trigger_deactivate_local(_b)
                    elif kind == "activate_local":
                        target_m = str(ai_routing_state.get("suggestedLocalModel") or "").strip()
                        if target_m:
                            _trigger_local_model_action(_b, target_m, True)

                ai_routing_btn.connect("clicked", _on_ai_routing_btn_clicked)

                for rec in initial_report["recommendedModels"]:
                    mid = str(rec["id"])
                    ollama_rec_ids.append(mid)
                    tags: list[str] = []
                    if rec["recommended"]:
                        tags.append(tr("Khuyên dùng"))
                    elif not rec["fits_hardware"]:
                        tags.append(tx(f"Cần từ {rec['min_ram_gb']:.0f} GB RAM", f"Needs {rec['min_ram_gb']:.0f}+ GB RAM"))
                    tags.append(f"~{rec['size_gb']:.1f} GB")
                    if rec["supports_vision"]:
                        tags.append(tr("Hỗ trợ ảnh"))
                    m_row = _make_plain_row(
                        Adw.ActionRow(),
                        rec["label"],
                        f"{' · '.join(tags)} — {rec['reason_vi']}",
                    )
                    is_pulled = any(_is_model_match(m, mid) for m in ollama_installed_cache)
                    is_active = cur_primary_init == "local" and _is_model_match(
                        cur_local_model_init, mid
                    )
                    m_suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    m_suffix.set_valign(Gtk.Align.CENTER)
                    m_badge = Gtk.Label(label=tr("Đang dùng"), valign=Gtk.Align.CENTER)
                    m_badge.add_css_class("nido-status-badge")
                    m_badge.add_css_class("nido-badge-ok")
                    m_badge.set_visible(is_active)
                    m_btn = Gtk.Button(
                        label=tr("Ngưng dùng") if is_active else (tr("Kích hoạt") if is_pulled else tr("Tải & bật")),
                        valign=Gtk.Align.CENTER,
                    )
                    if not is_active and (rec["recommended"] or is_pulled):
                        m_btn.add_css_class("suggested-action")

                    def on_pull_model_clicked(_b: Gtk.Button, target_mid: str = mid) -> None:
                        active_now = bool(ollama_active_state.get("is_local_primary")) and _is_model_match(
                            str(ollama_active_state.get("active_model") or ""), target_mid
                        )
                        if active_now:
                            _trigger_deactivate_local(_b)
                            return
                        pulled_now = any(
                            _is_model_match(m, target_mid) for m in ollama_installed_cache
                        )
                        _trigger_local_model_action(_b, target_mid, pulled_now)

                    m_btn.connect("clicked", on_pull_model_clicked)
                    m_suffix.append(m_badge)
                    m_suffix.append(m_btn)
                    m_row.add_suffix(m_suffix)
                    ollama_expander.add_row(m_row)
                    ollama_model_btns.append((mid, m_badge, m_btn))

                def _rebuild_custom_ollama_rows(
                    installed_list: list[str],
                    active_local_model: str,
                    is_local_primary: bool,
                ) -> None:
                    for old_row in list(custom_ollama_rows):
                        try:
                            ollama_expander.remove(old_row)
                        except Exception:
                            pass
                    custom_ollama_rows.clear()
                    custom_items = _lazy_attr("list_custom_ollama_models")(
                        installed_list, ollama_rec_ids
                    )
                    for cm in custom_items:
                        cm_id = str(cm["id"])
                        cm_sub = (
                            tr("Đã tải trên máy · Hỗ trợ ảnh (OCR) & văn bản")
                            if cm.get("supports_vision")
                            else tr("Đã tải trên máy · Xử lý văn bản & lệnh")
                        )
                        cm_row = _make_plain_row(Adw.ActionRow(), cm_id, cm_sub)
                        cm_active = is_local_primary and (
                            active_local_model == cm_id
                            or active_local_model == cm_id.split(":", 1)[0]
                        )
                        cm_suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        cm_suffix.set_valign(Gtk.Align.CENTER)
                        cm_badge = Gtk.Label(label=tr("Đang dùng"), valign=Gtk.Align.CENTER)
                        cm_badge.add_css_class("nido-status-badge")
                        cm_badge.add_css_class("nido-badge-ok")
                        cm_badge.set_visible(cm_active)
                        cm_btn = Gtk.Button(
                            label=tr("Ngưng dùng") if cm_active else tr("Kích hoạt"),
                            valign=Gtk.Align.CENTER,
                        )
                        if not cm_active:
                            cm_btn.add_css_class("suggested-action")
                        if cm_active:
                            cm_btn.connect("clicked", lambda _b: _trigger_deactivate_local(_b))
                        else:
                            cm_btn.connect(
                                "clicked",
                                lambda _b, target_mid=cm_id: _trigger_local_model_action(
                                    _b, target_mid, True
                                ),
                            )
                        cm_suffix.append(cm_badge)
                        cm_suffix.append(cm_btn)
                        cm_row.add_suffix(cm_suffix)
                        ollama_expander.add_row(cm_row)
                        custom_ollama_rows.append(cm_row)

                _rebuild_custom_ollama_rows(
                    installed_models_init, cur_local_model_init, cur_primary_init == "local"
                )
                advanced_system_group.add(ollama_expander)

                # Collapsed System & Device Accounts Expander
                system_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Hệ thống & Tài khoản máy",
                    "Email, ổ đĩa đám mây, người dùng máy tính và cấu hình phần cứng.",
                )
                if hasattr(system_expander, "set_expanded"):
                    system_expander.set_expanded(False)

                lang_modes = ("auto", "vi", "en")
                lang_labels = [tx("Tự động (theo hệ thống)", "Auto (System)"), "Tiếng Việt", "English"]
                lang_pref_row = _make_plain_row(
                    Adw.ComboRow(model=Gtk.StringList.new(lang_labels)),
                    tx("Ngôn ngữ giao diện", "Interface language"),
                    tx("Áp dụng sau khi khởi động lại NidoHub.", "Applies after restarting NidoHub."),
                )
                cur_lang_pref = get_lang_preference()
                lang_init_idx = lang_modes.index(cur_lang_pref) if cur_lang_pref in lang_modes else 0
                lang_pref_guard = [True]
                lang_pref_row.set_selected(lang_init_idx)
                lang_pref_guard[0] = False
                lang_restart_btn = Gtk.Button(
                    label=tr("Khởi động lại NidoHub"),
                    valign=Gtk.Align.CENTER,
                )
                lang_restart_btn.add_css_class("suggested-action")
                lang_restart_btn.set_visible(False)
                lang_pref_row.add_suffix(lang_restart_btn)

                def _on_lang_selected(_row: Any, _pspec: Any) -> None:
                    if lang_pref_guard[0]:
                        return
                    sel_i = int(_row.get_selected())
                    chosen_mode = lang_modes[sel_i] if 0 <= sel_i < len(lang_modes) else "auto"
                    set_lang_preference(chosen_mode)
                    lang_restart_btn.set_visible(True)
                    _add_toast(
                        toast_overlay,
                        tx(
                            "Đã lưu ngôn ngữ giao diện — bấm Khởi động lại NidoHub để áp dụng.",
                            "Interface language saved — click Restart NidoHub to apply.",
                        ),
                    )

                def _on_lang_restart_clicked(_b: Gtk.Button) -> None:
                    self._restart_requested = True
                    self._restart_page = "settings"
                    allow_close[0] = True
                    self.quit()

                lang_pref_row.connect("notify::selected", _on_lang_selected)
                lang_restart_btn.connect("clicked", _on_lang_restart_clicked)
                system_expander.add_row(lang_pref_row)

                goa_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Email & Đám mây",
                    "Kết nối hộp thư, Google Drive, OneDrive và Lịch của bạn.",
                )
                goa_btn = Gtk.Button(label=tr("Mở cài đặt"), valign=Gtk.Align.CENTER)
                goa_btn.connect("clicked", _on_open_panel, "online-accounts")
                goa_row.add_suffix(goa_btn)
                goa_row.set_activatable_widget(goa_btn)
                system_expander.add_row(goa_row)

                users_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Người dùng máy tính",
                    "Đổi mật khẩu đăng nhập, ảnh đại diện hoặc thêm tài khoản mới.",
                )
                users_btn = Gtk.Button(label=tr("Quản lý"), valign=Gtk.Align.CENTER)
                users_btn.connect("clicked", _on_open_panel, "users")
                users_row.add_suffix(users_btn)
                users_row.set_activatable_widget(users_btn)
                system_expander.add_row(users_row)

                hw_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Cấu hình máy",
                    f"{initial_report['hardwareLineVi']} · {initial_report['ollamaStatusVi']}",
                )
                system_expander.add_row(hw_row)

                bc_init = backend.get_browser_companion_status()
                bc_row = Adw.ActionRow()
                bc_row.set_title(escape_markup(tx("Tiện ích trình duyệt Nido", "Nido Browser Extension")))
                bc_row.set_subtitle(escape_markup(tx(bc_init["summaryVi"], bc_init["summaryEn"])))
                bc_btn = Gtk.Button(label=tx("Chi tiết", "Details"), valign=Gtk.Align.CENTER)

                def _on_browser_details_clicked(_b: Gtk.Button) -> None:
                    st_bc = backend.get_browser_companion_status()
                    details_txt = "\n".join(
                        [
                            tx(
                                f"Kết nối Trợ lý Nido: {'Sẵn sàng' if (st_bc['installed'] and st_bc['hostHealthy']) else ('Đã cài (chưa kết nối)' if st_bc['installed'] else 'Chưa cài đặt')}",
                                f"Nido Assistant Connection: {'Ready' if (st_bc['installed'] and st_bc['hostHealthy']) else ('Installed (offline)' if st_bc['installed'] else 'Not installed')}",
                            ),
                            tx(
                                f"Tự động bật trên Firefox: {'Đã bật' if (st_bc['amoSigned'] and st_bc['firefoxPolicySynced']) else 'Chưa bật'}",
                                f"Firefox Auto-Setup: {'Enabled' if (st_bc['amoSigned'] and st_bc['firefoxPolicySynced']) else 'Not enabled'}",
                            ),
                            tx(
                                f"Hỗ trợ Chrome / Edge / Brave: {'Sẵn sàng' if st_bc['chromeManifestReady'] else 'Chưa thiết lập'}",
                                f"Chrome / Edge / Brave Support: {'Ready' if st_bc['chromeManifestReady'] else 'Not configured'}",
                            ),
                            "",
                            tx(
                                "Tính năng tích hợp khi lướt web:",
                                "Built-in browser features:",
                            ),
                            tx(
                                "  • Mở nhanh Trợ lý Nido ngay trên thanh bên trình duyệt",
                                "  • Open Nido Assistant directly in your browser sidebar",
                            ),
                            tx(
                                "  • Xem nhanh tài liệu Word, Excel, PDF bằng NidoOffice",
                                "  • Open Word, Excel, and PDF documents directly in NidoOffice",
                            ),
                            tx(
                                "  • Gửi tệp và hình ảnh nhanh giữa các thiết bị qua NidoBox",
                                "  • Share files and images quickly across devices with NidoBox",
                            ),
                        ]
                    )
                    _show_monospace_preview_dialog(
                        tx("Tiện ích trình duyệt Nido", "Nido Browser Extension"),
                        details_txt,
                    )

                bc_btn.connect("clicked", _on_browser_details_clicked)
                bc_row.add_suffix(bc_btn)
                bc_row.set_activatable_widget(bc_btn)
                system_expander.add_row(bc_row)

                def _focus_browser_section() -> None:
                    if settings_section_cb[0] is not None:
                        settings_section_cb[0]("system")
                    if hasattr(system_expander, "set_expanded"):
                        system_expander.set_expanded(True)
                    try:
                        bc_row.grab_focus()
                    except Exception:
                        pass

                ui_hooks["focus_browser"] = _focus_browser_section

                reopen_ob_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Trình thiết lập AI lần đầu",
                    "Mở lại màn hình hướng dẫn chọn chế độ AI và đăng nhập tài khoản.",
                )
                reopen_ob_btn = Gtk.Button(label=tr("Mở hướng dẫn"), valign=Gtk.Align.CENTER)
                reopen_ob_btn.connect("clicked", lambda _b: _enter_onboarding_view())
                reopen_ob_row.add_suffix(reopen_ob_btn)
                reopen_ob_row.set_activatable_widget(reopen_ob_btn)
                system_expander.add_row(reopen_ob_row)

                advanced_system_group.add(system_expander)

                def _apply_ai_sections_visibility(ai_on: bool) -> None:
                    ai_routing_row.set_visible(bool(ai_on))
                    for exp in (other_ai_expander, apikey_expander, ollama_expander):
                        if not ai_on and hasattr(exp, "set_expanded"):
                            exp.set_expanded(False)
                        exp.set_visible(bool(ai_on))

                _apply_ai_sections_visibility(ai_enabled_init)

                def _show_monospace_preview_dialog(dialog_title: str, body_text: str) -> None:
                    dlg = Gtk.Window(
                        transient_for=win,
                        modal=True,
                        title=tr(dialog_title),
                    )
                    dlg.set_default_size(640, 440)
                    dlg_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                    dlg_box.set_margin_top(16)
                    dlg_box.set_margin_bottom(16)
                    dlg_box.set_margin_start(16)
                    dlg_box.set_margin_end(16)
                    dlg_scroll = Gtk.ScrolledWindow(vexpand=True)
                    dlg_scroll.add_css_class("frame")
                    tv = Gtk.TextView()
                    tv.set_editable(False)
                    tv.set_cursor_visible(False)
                    tv.set_monospace(True)
                    tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
                    tv.set_top_margin(10)
                    tv.set_bottom_margin(10)
                    tv.set_left_margin(10)
                    tv.set_right_margin(10)
                    tv.get_buffer().set_text(body_text or tr("(Trống)"))
                    dlg_scroll.set_child(tv)
                    dlg_box.append(dlg_scroll)
                    close_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
                    close_row.set_halign(Gtk.Align.END)
                    close_btn = Gtk.Button(label=tr("Đóng"))
                    close_btn.connect("clicked", lambda _b: dlg.close())
                    close_row.append(close_btn)
                    dlg_box.append(close_row)
                    dlg.set_child(dlg_box)
                    dlg.present()

                # Group 3B: Privacy, Anonymous Stats & Direct Bug Reporting
                privacy_group = _make_group(
                    title="Quyền riêng tư & Báo lỗi",
                    description="Kiểm soát thống kê ẩn danh và gửi phản hồi trực tiếp cho đội ngũ NidoOS.",
                )
                tel_init = backend.get_telemetry_status()
                privacy_guard = [False]

                privacy_stats_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Thống kê thiết bị ẩn danh",
                    "Gửi tín hiệu đếm máy hoạt động hằng ngày bằng mã ngẫu nhiên đổi mỗi tháng, không thu thập dữ liệu cá nhân.",
                )
                privacy_stats_switch.set_active(bool(tel_init.get("activeStatsEnabled")))

                privacy_crash_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Tự động báo lỗi ứng dụng NidoOS",
                    "Chỉ gửi báo cáo lỗi đã ẩn thông tin cá nhân khi các ứng dụng NidoOS gặp sự cố bất thường.",
                )
                privacy_crash_switch.set_active(bool(tel_init.get("crashReportsEnabled")))

                def _on_privacy_switch_changed(_sw: Any, _pspec: Any) -> None:
                    if privacy_guard[0]:
                        return
                    want_stats = bool(privacy_stats_switch.get_active())
                    want_crash = bool(privacy_crash_switch.get_active())

                    def worker() -> None:
                        ok_s, _st = backend.set_telemetry_preferences(
                            active_stats=want_stats,
                            crash_reports=want_crash,
                            consent_asked=True,
                        )
                        if ok_s and want_stats:
                            backend.trigger_heartbeat_async()

                        def done() -> bool:
                            if ok_s:
                                _add_toast(toast_overlay, "Đã cập nhật tùy chọn quyền riêng tư NidoOS.")
                            else:
                                _add_toast(toast_overlay, "Không lưu được tùy chọn quyền riêng tư.")
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                privacy_stats_switch.connect("notify::active", _on_privacy_switch_changed)
                privacy_crash_switch.connect("notify::active", _on_privacy_switch_changed)
                if managed_locks_init.get("lockTelemetry"):
                    privacy_guard[0] = True
                    privacy_stats_switch.set_active(False)
                    privacy_crash_switch.set_active(False)
                    privacy_stats_switch.set_sensitive(False)
                    privacy_crash_switch.set_sensitive(False)
                    privacy_guard[0] = False

                preview_hb_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Dữ liệu thống kê hằng ngày",
                    "Xem chính xác thông tin ẩn danh trước khi gửi đi.",
                )
                preview_hb_btn = Gtk.Button(label=tr("Xem dữ liệu"), valign=Gtk.Align.CENTER)

                def _on_preview_hb_clicked(_b: Gtk.Button) -> None:
                    _ok_p, preview_txt = backend.preview_telemetry_heartbeat()
                    _show_monospace_preview_dialog("Dữ liệu thống kê thiết bị ẩn danh", preview_txt)

                preview_hb_btn.connect("clicked", _on_preview_hb_clicked)
                preview_hb_row.add_suffix(preview_hb_btn)
                preview_hb_row.set_activatable_widget(preview_hb_btn)

                feedback_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Báo lỗi & Góp ý cho NidoOS",
                    "Gửi mô tả sự cố kèm nhật ký chẩn đoán đã ẩn thông tin cá nhân.",
                )
                feedback_expander.set_expanded(False)

                fb_categories: list[tuple[str, str]] = [
                    ("bug", tr("Báo lỗi hệ thống")),
                    ("hardware", tr("Tương thích phần cứng & Thiết bị")),
                    ("install", tr("Cài đặt & Kho ứng dụng")),
                    ("feature", tr("Đề xuất tính năng mới")),
                    ("other", tr("Góp ý khác")),
                ]
                fb_cat_row = _make_plain_row(
                    Adw.ComboRow(model=Gtk.StringList.new([lbl for _, lbl in fb_categories])),
                    "Phân loại",
                )
                fb_cat_row.set_selected(0)

                fb_subject_row = _make_plain_row(Adw.EntryRow(), "Tiêu đề ngắn")
                fb_email_row = _make_plain_row(Adw.EntryRow(), "Email liên hệ (không bắt buộc)")

                fb_msg_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                fb_msg_box.set_margin_top(8)
                fb_msg_box.set_margin_bottom(8)
                fb_msg_box.set_margin_start(12)
                fb_msg_box.set_margin_end(12)
                fb_msg_lbl = Gtk.Label(label=tr("Mô tả chi tiết lỗi hoặc góp ý"), xalign=0.0)
                fb_msg_lbl.add_css_class("dim-label")
                fb_msg_scroll = Gtk.ScrolledWindow()
                fb_msg_scroll.set_min_content_height(110)
                fb_msg_scroll.add_css_class("frame")
                fb_msg_view = Gtk.TextView()
                fb_msg_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
                fb_msg_view.set_top_margin(8)
                fb_msg_view.set_bottom_margin(8)
                fb_msg_view.set_left_margin(10)
                fb_msg_view.set_right_margin(10)
                fb_msg_scroll.set_child(fb_msg_view)
                fb_msg_box.append(fb_msg_lbl)
                fb_msg_box.append(fb_msg_scroll)
                fb_msg_wrap = Adw.PreferencesRow()
                fb_msg_wrap.set_activatable(False)
                fb_msg_wrap.set_child(fb_msg_box)

                fb_diag_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Đính kèm nhật ký chẩn đoán đã ẩn thông tin cá nhân",
                    "Tự động che email, thư mục cá nhân, khóa bảo mật và địa chỉ mạng nội bộ.",
                )
                fb_diag_switch.set_active(True)

                fb_actions_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Xem trước & Gửi báo cáo",
                    "Bạn có thể kiểm tra nhật ký đã lọc trước khi gửi.",
                )
                fb_preview_diag_btn = Gtk.Button(label=tr("Xem nhật ký"), valign=Gtk.Align.CENTER)
                fb_send_btn = Gtk.Button(label=tr("Gửi báo cáo"), valign=Gtk.Align.CENTER)
                fb_send_btn.add_css_class("suggested-action")
                fb_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, valign=Gtk.Align.CENTER)
                fb_btn_box.append(fb_preview_diag_btn)
                fb_btn_box.append(fb_send_btn)
                fb_actions_row.add_suffix(fb_btn_box)

                def _on_fb_preview_diag(_b: Gtk.Button) -> None:
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang lọc nhật ký..."))

                    def worker() -> None:
                        _ok_d, diag_txt = backend.preview_redacted_diagnostics()

                        def done() -> bool:
                            _b.set_sensitive(True)
                            _b.set_label(tr("Xem nhật ký"))
                            _show_monospace_preview_dialog(
                                "Nhật ký chẩn đoán (đã ẩn thông tin cá nhân)",
                                diag_txt,
                            )
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_fb_send_clicked(_b: Gtk.Button) -> None:
                    sel_idx = int(fb_cat_row.get_selected())
                    cat_val = fb_categories[sel_idx][0] if 0 <= sel_idx < len(fb_categories) else "bug"
                    subj_txt = fb_subject_row.get_text().strip()
                    email_txt = fb_email_row.get_text().strip()
                    buf = fb_msg_view.get_buffer()
                    msg_txt = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
                    include_diag = bool(fb_diag_switch.get_active())
                    if len(subj_txt) < 2:
                        _add_toast(toast_overlay, "Vui lòng nhập tiêu đề ngắn gọn (tối thiểu 2 ký tự).")
                        return
                    if len(msg_txt) < 10:
                        _add_toast(toast_overlay, "Vui lòng mô tả chi tiết hơn (tối thiểu 10 ký tự).")
                        return
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang gửi..."))

                    def worker() -> None:
                        ok_send, msg_res, _fb_id = backend.submit_os_feedback(
                            category=cat_val,
                            subject=subj_txt,
                            message=msg_txt,
                            email=email_txt,
                            include_diagnostics=include_diag,
                        )

                        def done() -> bool:
                            _b.set_sensitive(True)
                            _b.set_label(tr("Gửi báo cáo"))
                            _add_toast(toast_overlay, msg_res[:160])
                            if ok_send:
                                fb_subject_row.set_text("")
                                buf.set_text("")
                                feedback_expander.set_expanded(False)
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                fb_preview_diag_btn.connect("clicked", _on_fb_preview_diag)
                fb_send_btn.connect("clicked", _on_fb_send_clicked)

                feedback_expander.add_row(fb_cat_row)
                feedback_expander.add_row(fb_subject_row)
                feedback_expander.add_row(fb_email_row)
                feedback_expander.add_row(fb_msg_wrap)
                feedback_expander.add_row(fb_diag_switch)
                feedback_expander.add_row(fb_actions_row)

                privacy_group.add(privacy_stats_switch)
                privacy_group.add(privacy_crash_switch)
                privacy_group.add(preview_hb_row)
                privacy_group.add(feedback_expander)

                # Group: Organization & Lab Fleet Management (visible when nido-fleet-agent installed or managed)
                fleet_group = _make_group(
                    title="Quản trị tổ chức và phòng máy",
                    description="Kết nối máy vào máy chủ trường học hoặc doanh nghiệp để nhận chính sách tự động.",
                )
                fleet_init = backend.get_fleet_status(check_services=False)
                fleet_last_state: dict[str, Any] = dict(fleet_init)

                fleet_status_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Trạng thái kết nối",
                    "Chưa kết nối tới máy chủ quản trị.",
                )
                fleet_status_suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                fleet_status_suffix.set_valign(Gtk.Align.CENTER)
                fleet_badge = Gtk.Label(valign=Gtk.Align.CENTER)
                fleet_badge.add_css_class("nido-status-badge")
                fleet_sync_btn = Gtk.Button(label=tr("Đồng bộ ngay"), valign=Gtk.Align.CENTER)
                fleet_sync_btn.add_css_class("flat")
                fleet_status_suffix.append(fleet_badge)
                fleet_status_suffix.append(fleet_sync_btn)
                fleet_status_row.add_suffix(fleet_status_suffix)
                fleet_group.add(fleet_status_row)

                # Horizontal 3-tile policy summary strip (AI / Network+USB / Session Reset)
                fleet_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                fleet_strip.set_homogeneous(True)
                fleet_strip.set_margin_top(6)
                fleet_strip.set_margin_bottom(6)

                def _on_fleet_strip_narrow(is_narrow: bool) -> None:
                    fleet_strip.set_orientation(
                        Gtk.Orientation.VERTICAL if is_narrow else Gtk.Orientation.HORIZONTAL
                    )
                    fleet_strip.set_homogeneous(not is_narrow)

                _register_narrow_listener(_on_fleet_strip_narrow)
                fleet_strip_tiles: dict[str, tuple[Any, Any]] = {}
                for fk, ftitle in (
                    ("ai", "Trợ lý AI"),
                    ("net_usb", "Mạng và USB"),
                    ("reset", "Làm mới phiên"),
                ):
                    ftile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    ftile.add_css_class("nido-status-tile")
                    fhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    ft_lbl = Gtk.Label(label=tr(ftitle), xalign=0.0, hexpand=True)
                    ft_lbl.set_ellipsize(3)
                    ft_lbl.add_css_class("nido-status-title")
                    fb_lbl = Gtk.Label()
                    fb_lbl.add_css_class("nido-status-badge")
                    fhdr.append(ft_lbl)
                    fhdr.append(fb_lbl)
                    fd_lbl = Gtk.Label(xalign=0.0)
                    fd_lbl.set_ellipsize(3)
                    fd_lbl.add_css_class("dim-label")
                    ftile.append(fhdr)
                    ftile.append(fd_lbl)
                    fleet_strip.append(ftile)
                    fleet_strip_tiles[fk] = (fb_lbl, fd_lbl)
                fleet_strip_row = Adw.PreferencesRow()
                fleet_strip_row.set_child(fleet_strip)
                fleet_group.add(fleet_strip_row)

                fleet_info_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Máy chủ và thiết bị",
                    "—",
                )
                fleet_info_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                fleet_info_btns.set_valign(Gtk.Align.CENTER)
                fleet_console_btn = Gtk.Button(label=tr("Mở bảng quản trị"), valign=Gtk.Align.CENTER)
                fleet_console_btn.add_css_class("flat")
                fleet_logs_btn = Gtk.Button(label=tr("Nhật ký"), valign=Gtk.Align.CENTER)
                fleet_logs_btn.add_css_class("flat")
                fleet_console_url_state = [""]

                def _on_open_fleet_console(_b: Gtk.Button) -> None:
                    target_u = fleet_console_url_state[0]
                    if target_u.startswith("https://"):
                        try:
                            Gio.AppInfo.launch_default_for_uri(target_u, None)
                        except Exception:
                            _add_toast(toast_overlay, "Không thể mở trình duyệt cho địa chỉ máy chủ.")

                def _open_fleet_logs_dialog(_b: Gtk.Button | None = None) -> None:
                    use_adw_dialog = hasattr(Adw, "Dialog")
                    if use_adw_dialog:
                        dlg_l = Adw.Dialog(title=tr("Nhật ký đồng bộ phòng máy"), content_width=620, content_height=420)
                    else:
                        dlg_l = Adw.Window(title=tr("Nhật ký đồng bộ phòng máy"), modal=True)
                        dlg_l.set_transient_for(win)
                        dlg_l.set_default_size(620, 420)
                    dlg_tb = Adw.ToolbarView()
                    dlg_hb = Adw.HeaderBar()
                    dlg_tb.add_top_bar(dlg_hb)

                    wrap_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                    wrap_box.set_margin_top(14)
                    wrap_box.set_margin_bottom(14)
                    wrap_box.set_margin_start(14)
                    wrap_box.set_margin_end(14)

                    log_scroll = Gtk.ScrolledWindow()
                    log_scroll.set_vexpand(True)
                    log_scroll.set_hexpand(True)
                    log_tv = Gtk.TextView()
                    log_tv.set_editable(False)
                    log_tv.set_cursor_visible(False)
                    log_tv.set_monospace(True)
                    log_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
                    log_tv.set_top_margin(10)
                    log_tv.set_bottom_margin(10)
                    log_tv.set_left_margin(12)
                    log_tv.set_right_margin(12)
                    log_buf = log_tv.get_buffer()
                    log_buf.set_text(backend.read_fleet_sync_logs())
                    log_scroll.set_child(log_tv)
                    wrap_box.append(log_scroll)

                    btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    btn_bar.set_halign(Gtk.Align.END)
                    btn_ref = Gtk.Button(label=tr("Làm mới"))
                    btn_cpy = Gtk.Button(label=tr("Sao chép"))
                    btn_cls = Gtk.Button(label=tr("Đóng"))
                    btn_cls.add_css_class("suggested-action")
                    btn_bar.append(btn_ref)
                    btn_bar.append(btn_cpy)
                    btn_bar.append(btn_cls)
                    wrap_box.append(btn_bar)

                    def _do_reload_logs(_btn: Any = None) -> None:
                        log_buf.set_text(backend.read_fleet_sync_logs())

                    def _do_copy_logs(_btn: Any = None) -> None:
                        start_it, end_it = log_buf.get_bounds()
                        txt_l = log_buf.get_text(start_it, end_it, False)
                        try:
                            disp = Gdk.Display.get_default()
                            if disp is not None:
                                disp.get_clipboard().set(txt_l)
                                _add_toast(toast_overlay, "Đã sao chép nhật ký đồng bộ.")
                        except Exception:
                            _add_toast(toast_overlay, "Không thể sao chép vào bảng nhớ tạm.")

                    btn_ref.connect("clicked", _do_reload_logs)
                    btn_cpy.connect("clicked", _do_copy_logs)
                    btn_cls.connect("clicked", lambda _btn: dlg_l.close())

                    dlg_tb.set_content(wrap_box)
                    if use_adw_dialog:
                        dlg_l.set_child(dlg_tb)
                        dlg_l.present(win)
                    else:
                        dlg_l.set_content(dlg_tb)
                        dlg_l.present()

                fleet_console_btn.connect("clicked", _on_open_fleet_console)
                fleet_logs_btn.connect("clicked", _open_fleet_logs_dialog)
                fleet_info_btns.append(fleet_logs_btn)
                fleet_info_btns.append(fleet_console_btn)
                fleet_info_row.add_suffix(fleet_info_btns)
                fleet_group.add(fleet_info_row)

                fleet_enroll_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Kết nối máy chủ tổ chức",
                    "Nhập địa chỉ máy chủ và mã kích hoạt do bộ phận IT cung cấp.",
                )
                fleet_quick_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Nhập nhanh cấu hình",
                    "Chọn tệp cấu hình hoặc dán mã mời kết nối từ bộ phận IT.",
                )
                fleet_quick_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                fleet_quick_btns.set_valign(Gtk.Align.CENTER)
                fleet_import_file_btn = Gtk.Button(label=tr("Chọn tệp cấu hình"), valign=Gtk.Align.CENTER)
                fleet_import_file_btn.add_css_class("flat")
                fleet_paste_cfg_btn = Gtk.Button(label=tr("Dán mã mời"), valign=Gtk.Align.CENTER)
                fleet_paste_cfg_btn.add_css_class("flat")
                fleet_quick_btns.append(fleet_import_file_btn)
                fleet_quick_btns.append(fleet_paste_cfg_btn)
                fleet_quick_row.add_suffix(fleet_quick_btns)

                fleet_server_entry = _make_plain_row(Adw.EntryRow(), "Địa chỉ máy chủ (HTTPS)")
                fleet_token_entry = _make_plain_row(Adw.PasswordEntryRow(), "Mã kích hoạt thiết bị")
                fleet_group_entry = _make_plain_row(Adw.EntryRow(), "Phòng máy hoặc nhóm (tùy chọn)")
                fleet_hostname_entry = _make_plain_row(Adw.EntryRow(), "Tên máy hiển thị (tùy chọn)")
                fleet_ca_entry = _make_plain_row(Adw.EntryRow(), "Chứng chỉ máy chủ nội bộ (tùy chọn)")
                fleet_inline_ca_pem = [""]
                fleet_ca_programmatic = [False]

                def _on_ca_entry_changed(_e: Any) -> None:
                    if not fleet_ca_programmatic[0]:
                        fleet_inline_ca_pem[0] = ""

                fleet_ca_entry.connect("changed", _on_ca_entry_changed)
                fleet_ca_pick_btn = Gtk.Button(label=tr("Chọn tệp"), valign=Gtk.Align.CENTER)
                fleet_ca_pick_btn.add_css_class("flat")

                def _on_pick_ca_file(_b: Gtk.Button) -> None:
                    if hasattr(Gtk, "FileDialog") and hasattr(Gtk.FileDialog, "open"):
                        fdlg = Gtk.FileDialog(title=tr("Chọn tệp chứng chỉ máy chủ nội bộ"))

                        def _on_ca_picked(d: Any, res: Any) -> None:
                            try:
                                gf = d.open_finish(res)
                                if gf and gf.get_path():
                                    fleet_inline_ca_pem[0] = ""
                                    fleet_ca_programmatic[0] = True
                                    try:
                                        fleet_ca_entry.set_text(gf.get_path())
                                    finally:
                                        fleet_ca_programmatic[0] = False
                            except Exception:
                                pass

                        fdlg.open(win, None, _on_ca_picked)

                fleet_ca_pick_btn.connect("clicked", _on_pick_ca_file)
                fleet_ca_entry.add_suffix(fleet_ca_pick_btn)

                fleet_enroll_act_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Kích hoạt kết nối thiết bị",
                    "Xác thực quản trị viên một lần để đăng ký máy vào phòng máy.",
                )
                fleet_enroll_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                fleet_enroll_btns.set_valign(Gtk.Align.CENTER)
                fleet_test_btn = Gtk.Button(label=tr("Kiểm tra máy chủ"), valign=Gtk.Align.CENTER)
                fleet_test_btn.add_css_class("flat")
                fleet_enroll_btn = Gtk.Button(label=tr("Kết nối máy chủ"), valign=Gtk.Align.CENTER)
                fleet_enroll_btn.add_css_class("suggested-action")
                fleet_enroll_btns.append(fleet_test_btn)
                fleet_enroll_btns.append(fleet_enroll_btn)
                fleet_enroll_act_row.add_suffix(fleet_enroll_btns)

                def _apply_quick_config_text(raw_text: str) -> tuple[bool, str]:
                    ok_q, msg_q, cfg_q = backend.parse_fleet_quick_config(raw_text)
                    if not ok_q:
                        return False, msg_q
                    fleet_server_entry.set_text(cfg_q["server"])
                    if cfg_q["token"]:
                        fleet_token_entry.set_text(cfg_q["token"])
                    if cfg_q["group"]:
                        fleet_group_entry.set_text(cfg_q["group"])
                    if cfg_q["hostname"]:
                        fleet_hostname_entry.set_text(cfg_q["hostname"])
                    fleet_ca_programmatic[0] = True
                    try:
                        if cfg_q["caPem"]:
                            fleet_inline_ca_pem[0] = cfg_q["caPem"]
                            fleet_ca_entry.set_text(tr("(Chứng chỉ nhúng từ tệp cấu hình)"))
                        elif cfg_q["caFile"]:
                            fleet_inline_ca_pem[0] = ""
                            fleet_ca_entry.set_text(cfg_q["caFile"])
                    finally:
                        fleet_ca_programmatic[0] = False
                    fleet_enroll_act_row.set_subtitle(
                        tr("Đã điền cấu hình — bấm Kiểm tra máy chủ hoặc Kết nối máy chủ.")
                    )
                    return True, msg_q

                def _open_quick_paste_dialog(initial_text: str = "") -> None:
                    use_adw_dialog = hasattr(Adw, "Dialog")
                    if use_adw_dialog:
                        dlg_q = Adw.Dialog(title=tr("Dán cấu hình kết nối nhanh"), content_width=520, content_height=340)
                    else:
                        dlg_q = Adw.Window(title=tr("Dán cấu hình kết nối nhanh"), modal=True)
                        dlg_q.set_transient_for(win)
                        dlg_q.set_default_size(520, 340)
                    dlg_tb = Adw.ToolbarView()
                    dlg_hb = Adw.HeaderBar()
                    dlg_tb.add_top_bar(dlg_hb)

                    box_q = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                    box_q.set_margin_top(14)
                    box_q.set_margin_bottom(14)
                    box_q.set_margin_start(14)
                    box_q.set_margin_end(14)

                    hint_q = Gtk.Label(
                        label=tr("Dán mã cấu hình hoặc liên kết mời kết nối do bộ phận IT cung cấp:"),
                        xalign=0.0,
                        wrap=True,
                    )
                    hint_q.add_css_class("dim-label")
                    box_q.append(hint_q)

                    scr_q = Gtk.ScrolledWindow()
                    scr_q.set_vexpand(True)
                    tv_q = Gtk.TextView()
                    tv_q.set_monospace(True)
                    tv_q.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
                    tv_q.set_top_margin(8)
                    tv_q.set_bottom_margin(8)
                    tv_q.set_left_margin(10)
                    tv_q.set_right_margin(10)
                    buf_q = tv_q.get_buffer()
                    if initial_text:
                        buf_q.set_text(initial_text)
                    scr_q.set_child(tv_q)
                    box_q.append(scr_q)

                    bar_q = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    bar_q.set_halign(Gtk.Align.END)
                    btn_cancel_q = Gtk.Button(label=tr("Đóng"))
                    btn_apply_q = Gtk.Button(label=tr("Áp dụng"))
                    btn_apply_q.add_css_class("suggested-action")
                    bar_q.append(btn_cancel_q)
                    bar_q.append(btn_apply_q)
                    box_q.append(bar_q)

                    def _do_apply_q(_btn: Any = None) -> None:
                        s_it, e_it = buf_q.get_bounds()
                        ok_a, msg_a = _apply_quick_config_text(buf_q.get_text(s_it, e_it, False))
                        _add_toast(toast_overlay, msg_a)
                        if ok_a:
                            dlg_q.close()

                    btn_cancel_q.connect("clicked", lambda _btn: dlg_q.close())
                    btn_apply_q.connect("clicked", _do_apply_q)
                    dlg_tb.set_content(box_q)
                    if use_adw_dialog:
                        dlg_q.set_child(dlg_tb)
                        dlg_q.present(win)
                    else:
                        dlg_q.set_content(dlg_tb)
                        dlg_q.present()

                def _on_import_quick_file(_b: Gtk.Button) -> None:
                    if hasattr(Gtk, "FileDialog") and hasattr(Gtk.FileDialog, "open"):
                        fdlg = Gtk.FileDialog(title=tr("Chọn tệp cấu hình phòng máy"))

                        def _on_picked(d: Any, res: Any) -> None:
                            try:
                                gf = d.open_finish(res)
                                p_str = gf.get_path() if gf else ""
                                if not p_str:
                                    return
                                raw_b = Path(p_str).read_bytes()
                                if len(raw_b) > 131072:
                                    _add_toast(toast_overlay, "Tệp cấu hình quá lớn (tối đa 128 KB).")
                                    return
                                _ok_f, msg_f = _apply_quick_config_text(raw_b.decode("utf-8", errors="replace"))
                                _add_toast(toast_overlay, msg_f)
                            except Exception:
                                pass

                        fdlg.open(win, None, _on_picked)

                def _on_paste_quick_cfg(_b: Gtk.Button) -> None:
                    try:
                        disp = Gdk.Display.get_default()
                        cb = disp.get_clipboard() if disp is not None else None
                        if cb is not None and hasattr(cb, "read_text_async"):
                            def _on_clip(src: Any, res: Any) -> None:
                                clip_txt = ""
                                try:
                                    clip_txt = src.read_text_finish(res) or ""
                                except Exception:
                                    clip_txt = ""
                                if clip_txt.strip():
                                    ok_c, msg_c = _apply_quick_config_text(clip_txt)
                                    if ok_c:
                                        _add_toast(toast_overlay, msg_c)
                                        return
                                _open_quick_paste_dialog(clip_txt)

                            cb.read_text_async(None, _on_clip)
                            return
                    except Exception:
                        pass
                    _open_quick_paste_dialog("")

                fleet_import_file_btn.connect("clicked", _on_import_quick_file)
                fleet_paste_cfg_btn.connect("clicked", _on_paste_quick_cfg)

                for fr in (
                    fleet_quick_row,
                    fleet_server_entry,
                    fleet_token_entry,
                    fleet_group_entry,
                    fleet_hostname_entry,
                    fleet_ca_entry,
                    fleet_enroll_act_row,
                ):
                    fleet_enroll_expander.add_row(fr)
                fleet_group.add(fleet_enroll_expander)

                fleet_admin_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Tác vụ quản trị thiết bị",
                    "Cần mật khẩu quản trị máy để ngắt kết nối khỏi tổ chức.",
                )
                fleet_admin_expander.set_expanded(False)
                fleet_unenroll_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Rời khỏi tổ chức",
                    "Gỡ bỏ chính sách trường học và đưa máy về chế độ cá nhân độc lập.",
                )
                fleet_unenroll_btn = Gtk.Button(label=tr("Ngắt kết nối"), valign=Gtk.Align.CENTER)
                fleet_unenroll_btn.add_css_class("destructive-action")
                fleet_unenroll_row.add_suffix(fleet_unenroll_btn)
                fleet_admin_expander.add_row(fleet_unenroll_row)
                fleet_group.add(fleet_admin_expander)

                def _apply_fleet_status_ui(fst: dict[str, Any]) -> None:
                    fleet_last_state.clear()
                    fleet_last_state.update(fst)
                    is_inst = bool(fst.get("installed"))
                    is_enrolled = bool(fst.get("enrolled"))
                    is_managed = bool(fst.get("managed"))
                    exam_on = bool(fst.get("examModeActive"))
                    fleet_group.set_visible(is_inst or is_enrolled or is_managed)

                    org_txt = str(fst.get("orgName") or tr("Tổ chức")).strip()
                    grp_txt = str(fst.get("fleetGroup") or "").strip()
                    scope_txt = f"{org_txt} — {grp_txt}" if grp_txt else org_txt
                    rev_num = int(fst.get("policyRevision") or 0)

                    sync_ok = bool(fst.get("lastSyncOk", True))
                    last_err = str(fst.get("lastError") or "").strip()
                    sync_ts_lbl = _lazy_attr("format_fleet_timestamp")(fst.get("lastSyncedAt") or "")

                    if exam_on:
                        _set_badge_state(fleet_badge, "Chế độ Thi", False)
                        reason = str(fst.get("examReason") or "").strip()
                        fleet_status_row.set_subtitle(
                            f"{scope_txt} · {reason}"
                            if reason
                            else tx(
                                f"{scope_txt} · Đang khóa thiết bị phục vụ kỳ thi.",
                                f"{scope_txt} · Device locked for exam session.",
                            )
                        )
                    elif is_enrolled and not sync_ok and last_err:
                        _set_badge_state(fleet_badge, "Lỗi đồng bộ", False)
                        fleet_status_row.set_subtitle(
                            tx(
                                f"{scope_txt} · Lỗi đồng bộ: {last_err[:110]}",
                                f"{scope_txt} · Sync error: {last_err[:110]}",
                            )
                        )
                    elif is_enrolled and is_managed:
                        _set_badge_state(fleet_badge, "Đang quản trị", True)
                        fleet_status_row.set_subtitle(
                            tx(
                                f"{scope_txt} · Đang áp dụng cấu hình tổ chức phiên bản {rev_num}.",
                                f"{scope_txt} · Organization settings v{rev_num} applied.",
                            )
                        )
                    elif is_enrolled:
                        _set_badge_state(fleet_badge, "Đã kết nối", True)
                        fleet_status_row.set_subtitle(
                            tx(
                                f"{scope_txt} · Đã đăng ký với máy chủ quản trị.",
                                f"{scope_txt} · Enrolled with management server.",
                            )
                        )
                    else:
                        _set_badge_state(fleet_badge, "Chưa kết nối", False)
                        fleet_status_row.set_subtitle(
                            tr("Máy đang chạy ở chế độ cá nhân độc lập.")
                        )

                    fleet_sync_btn.set_visible(is_inst and is_enrolled)
                    fleet_strip_row.set_visible(is_enrolled or is_managed)
                    fleet_info_row.set_visible(is_enrolled)
                    fleet_admin_expander.set_visible(is_inst and is_enrolled)

                    if is_enrolled or is_managed:
                        ai_m = str(fst.get("aiMode") or "user-managed")
                        ai_b, ai_d = fleet_strip_tiles["ai"]
                        if exam_on or ai_m == "disabled":
                            _set_badge_state(ai_b, "Đang tắt", False)
                            ai_d.set_text(
                                tr("Bị khóa trong Chế độ Thi")
                                if exam_on
                                else tr("Tắt theo chính sách tổ chức")
                            )
                        elif ai_m == "managed-proxy":
                            _set_badge_state(ai_b, "Tổ chức", True)
                            mdl = str(fst.get("aiModel") or "").strip()
                            brk = tr("Sẵn sàng") if fst.get("brokerReady") else tr("Chờ phiên người dùng")
                            ai_d.set_text(f"{mdl} · {brk}" if mdl else brk)
                        else:
                            _set_badge_state(ai_b, "Cá nhân", True)
                            ai_d.set_text(tr("Người dùng tự quản lý tài khoản AI"))

                        nu_b, nu_d = fleet_strip_tiles["net_usb"]
                        net_p = str(fst.get("networkProfile") or "standard")
                        usb_m = str(fst.get("usbStorage") or "allow")
                        usb_labels = {
                            "allow": tr("USB mở"),
                            "read-only": tr("USB chỉ đọc"),
                            "block": tr("USB khóa"),
                        }
                        net_labels = {
                            "standard": tr("Chuẩn"),
                            "lab": tr("Phòng máy"),
                            "exam": tr("Phòng thi"),
                        }
                        _set_badge_state(nu_b, net_labels.get(net_p, net_p), net_p != "exam")
                        nu_lbl = net_labels.get(net_p, net_p)
                        usb_lbl = usb_labels.get(usb_m, usb_m)
                        nu_d.set_text(
                            tx(
                                f"Mạng {nu_lbl} · {usb_lbl}",
                                f"{nu_lbl} network · {usb_lbl}",
                            )
                        )

                        rs_b, rs_d = fleet_strip_tiles["reset"]
                        sr_on = bool(fst.get("sessionResetEnabled"))
                        sr_users = list(fst.get("sessionResetUsers") or [])
                        _set_badge_state(rs_b, "Bật" if sr_on else "Đang tắt", sr_on)
                        users_str = ", ".join(sr_users[:3])
                        rs_d.set_text(
                            tx(
                                f"Tự làm sạch tài khoản {users_str}",
                                f"Auto-clean accounts {users_str}",
                            )
                            if sr_on and sr_users
                            else tr("Không tự đặt lại thư mục")
                        )

                    srv_u = str(fst.get("serverUrl") or "").strip()
                    host_lbl = str(fst.get("hostname") or "").strip() or tr("Thiết bị hiện tại")
                    svc_lbl = tr("Dịch vụ nền đang chạy") if fst.get("serviceActive") else tr("Dịch vụ nền chưa chạy")
                    fleet_console_url_state[0] = srv_u
                    fleet_console_btn.set_visible(srv_u.startswith("https://"))
                    info_parts = [host_lbl, srv_u or tr("Nội bộ"), svc_lbl]
                    if sync_ts_lbl:
                        info_parts.append(tx(f"Đồng bộ {sync_ts_lbl}", f"Synced {sync_ts_lbl}"))
                    dev_short = str(fst.get("deviceId") or "").strip()[:10]
                    if dev_short:
                        info_parts.append(tx(f"Mã {dev_short}", f"ID {dev_short}"))
                    fleet_info_row.set_subtitle(" · ".join(info_parts))

                    if srv_u and not fleet_server_entry.get_text().strip():
                        fleet_server_entry.set_text(srv_u)
                    fleet_enroll_expander.set_visible(is_inst)
                    fleet_enroll_expander.set_expanded(False)

                    _refresh_managed_banner()
                    locks_now = backend.get_hub_locks()
                    ai_master_guard[0] = True
                    ai_master_switch.set_active(backend.is_ai_enabled())
                    ai_master_guard[0] = False
                    if locks_now.get("lockAiSettings"):
                        ai_master_switch.set_sensitive(False)
                    else:
                        ai_master_switch.set_sensitive(True)
                        ai_master_switch.set_subtitle(tr("Dùng chung cho toàn bộ ứng dụng NidoOS."))

                def refresh_fleet_ui() -> None:
                    def worker() -> None:
                        fst = backend.get_fleet_status(check_services=True)

                        def apply_ui() -> bool:
                            _apply_fleet_status_ui(fst)
                            return False

                        _ui_idle(apply_ui)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_fleet_test_clicked(_b: Gtk.Button) -> None:
                    srv_txt = fleet_server_entry.get_text().strip()
                    ca_inline = fleet_inline_ca_pem[0].strip()
                    ca_txt = "" if ca_inline else fleet_ca_entry.get_text().strip()
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang kiểm tra..."))

                    def worker() -> None:
                        _ok_p, msg_p, _data_p = backend.probe_fleet_server(
                            srv_txt,
                            ca_file_path=ca_txt,
                            ca_pem=ca_inline,
                        )

                        def finish() -> bool:
                            _b.set_sensitive(True)
                            _b.set_label(tr("Kiểm tra máy chủ"))
                            fleet_enroll_act_row.set_subtitle(msg_p[:180])
                            _add_toast(toast_overlay, msg_p[:160])
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_fleet_enroll_clicked(_b: Gtk.Button) -> None:
                    srv_txt = fleet_server_entry.get_text().strip()
                    tok_txt = fleet_token_entry.get_text().strip()
                    grp_txt = fleet_group_entry.get_text().strip()
                    host_txt = fleet_hostname_entry.get_text().strip()
                    ca_inline = fleet_inline_ca_pem[0].strip()
                    ca_txt = "" if ca_inline else fleet_ca_entry.get_text().strip()
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang kết nối..."))

                    def worker() -> None:
                        ok_e, msg_e = backend.enroll_fleet_device(
                            srv_txt,
                            tok_txt,
                            group_hint=grp_txt,
                            hostname=host_txt,
                            ca_file_path=ca_txt,
                            ca_pem=ca_inline,
                        )

                        def finish() -> bool:
                            _b.set_sensitive(True)
                            _b.set_label(tr("Kết nối máy chủ"))
                            fleet_enroll_act_row.set_subtitle(msg_e[:180])
                            _add_toast(toast_overlay, msg_e[:160])
                            if ok_e:
                                fleet_token_entry.set_text("")
                                fleet_inline_ca_pem[0] = ""
                                refresh_fleet_ui()
                                refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_fleet_sync_clicked(_b: Gtk.Button) -> None:
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang đồng bộ..."))

                    def worker() -> None:
                        ok_s, msg_s = backend.sync_fleet_now()

                        def finish() -> bool:
                            _b.set_sensitive(True)
                            _b.set_label(tr("Đồng bộ ngay"))
                            _add_toast(toast_overlay, msg_s[:160])
                            refresh_fleet_ui()
                            if ok_s:
                                refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _do_fleet_unenroll() -> None:
                    fleet_unenroll_btn.set_sensitive(False)
                    fleet_unenroll_btn.set_label(tr("Đang ngắt..."))

                    def worker() -> None:
                        ok_u, msg_u = backend.unenroll_fleet_device()

                        def finish() -> bool:
                            fleet_unenroll_btn.set_sensitive(True)
                            fleet_unenroll_btn.set_label(tr("Ngắt kết nối"))
                            _add_toast(toast_overlay, msg_u[:160])
                            if ok_u:
                                refresh_fleet_ui()
                                refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(finish)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_fleet_unenroll_clicked(_b: Gtk.Button) -> None:
                    if hasattr(Adw, "AlertDialog"):
                        dlg_u = Adw.AlertDialog(
                            heading=tr("Ngắt kết nối khỏi tổ chức"),
                            body=tr("Máy sẽ ngừng đồng bộ chính sách trường học và trở về chế độ cá nhân. Bạn cần nhập mật khẩu quản trị máy để xác nhận."),
                        )
                        dlg_u.add_response("cancel", tr("Giữ nguyên"))
                        dlg_u.add_response("confirm", tr("Ngắt kết nối"))
                        dlg_u.set_response_appearance("confirm", Adw.ResponseAppearance.DESTRUCTIVE)
                        dlg_u.set_default_response("cancel")
                        dlg_u.set_close_response("cancel")

                        def _on_u_resp(_d: Any, resp_id: str) -> None:
                            if resp_id == "confirm":
                                _do_fleet_unenroll()

                        dlg_u.connect("response", _on_u_resp)
                        dlg_u.present(win)
                    else:
                        _do_fleet_unenroll()

                fleet_test_btn.connect("clicked", _on_fleet_test_clicked)
                fleet_enroll_btn.connect("clicked", _on_fleet_enroll_clicked)
                fleet_sync_btn.connect("clicked", _on_fleet_sync_clicked)
                fleet_unenroll_btn.connect("clicked", _on_fleet_unenroll_clicked)
                _apply_fleet_status_ui(fleet_init)
                ui_hooks["refresh_fleet"] = refresh_fleet_ui

                def focus_fleet_section() -> None:
                    if settings_section_cb[0] is not None:
                        settings_section_cb[0]("system")
                    refresh_fleet_ui()
                    if not fleet_last_state.get("enrolled"):
                        fleet_enroll_expander.set_expanded(True)

                    def _scroll_fleet() -> bool:
                        if window_closed[0]:
                            return False
                        scrolled = False
                        try:
                            vp = sys_scroll.get_child()
                            if vp is not None and hasattr(vp, "scroll_to"):
                                vp.scroll_to(fleet_group, None)
                                scrolled = True
                        except Exception:
                            pass
                        if not scrolled:
                            try:
                                vadj = sys_scroll.get_vadjustment()
                                if vadj is not None:
                                    vadj.set_value(max(0.0, vadj.get_upper() - vadj.get_page_size()))
                            except Exception:
                                pass
                        try:
                            target_widget = (
                                fleet_status_row if fleet_last_state.get("enrolled") else fleet_server_entry
                            )
                            target_widget.grab_focus()
                        except Exception:
                            pass
                        return False

                    GLib.timeout_add(90, _scroll_fleet)

                ui_hooks["focus_fleet"] = focus_fleet_section

                # Build 5 clean split-view panes for Settings
                ai_page.append(ai_control_group)
                ai_page.append(accounts_group)
                ai_page.append(cap_section)

                conn_scroll, conn_page = _make_scrolled_canvas(max_width=760)
                conn_group = _make_group(
                    title="Ứng dụng kết nối cùng Trợ lý",
                    description="Trạng thái sẵn sàng của từng công cụ trên NidoOS để Trợ lý thao tác an toàn.",
                )
                conn_refresh_btn = Gtk.Button(label=tr("Làm mới"), valign=Gtk.Align.CENTER)
                conn_refresh_btn.add_css_class("flat")
                if hasattr(conn_group, "set_header_suffix"):
                    conn_group.set_header_suffix(conn_refresh_btn)
                conn_page.append(conn_group)
                conn_rows_list: list[Any] = []
                conn_sidebar_badge = Gtk.Label(label="", valign=Gtk.Align.CENTER)
                conn_sidebar_badge.add_css_class("nido-status-badge")
                conn_sidebar_badge.add_css_class("nido-badge-muted")

                def _refresh_connected_apps_settings() -> None:
                    conn_refresh_btn.set_sensitive(False)

                    def _wk() -> None:
                        entries = backend.get_kb_connected_apps()

                        def _apply() -> bool:
                            conn_refresh_btn.set_sensitive(True)
                            for old_r in conn_rows_list:
                                conn_group.remove(old_r)
                            conn_rows_list.clear()
                            ready_cnt = sum(1 for e in entries if e.get("ready"))
                            tot_cnt = len(entries)
                            conn_sidebar_badge.set_text(f"{ready_cnt}/{tot_cnt}" if tot_cnt else "")
                            conn_sidebar_badge.set_visible(bool(tot_cnt))
                            for cls in ("nido-badge-ok", "nido-badge-warn"):
                                conn_sidebar_badge.remove_css_class(cls)
                            conn_sidebar_badge.add_css_class("nido-badge-ok" if ready_cnt == tot_cnt else "nido-badge-warn")

                            for ent in entries:
                                ready = bool(ent.get("ready"))
                                setup_state = str(ent.get("setupState") or ("ready" if ready else "needs_install"))
                                launch_cmd = str(ent.get("launchCmd") or "").strip()
                                row = _make_plain_row(
                                    Adw.ActionRow(),
                                    str(ent.get("label") or ent.get("appId") or ""),
                                    str(ent.get("summary") or ""),
                                )
                                suf = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                                suf.set_valign(Gtk.Align.CENTER)
                                if ready:
                                    badge_txt = tr("Sẵn sàng")
                                    badge_cls = "nido-badge-ok"
                                elif setup_state == "needs_setup":
                                    badge_txt = tr("Chưa kết nối")
                                    badge_cls = "nido-badge-warn"
                                else:
                                    badge_txt = tr("Chưa cài")
                                    badge_cls = "nido-badge-muted"
                                badge = Gtk.Label(label=badge_txt)
                                badge.add_css_class("nido-status-badge")
                                badge.add_css_class(badge_cls)
                                suf.append(badge)
                                if not ready:
                                    if setup_state == "needs_setup" and launch_cmd:
                                        app_disp = {"hylki": "Hylki", "geary": "Geary", "firefox": "Firefox", "nidobox": "NidoBox", "nidooffice-desktop": "NidoOffice", "nidocut": "NidoCut"}.get(launch_cmd, launch_cmd.title())
                                        go_btn = Gtk.Button(label=tx(f"Mở {app_disp}", f"Open {app_disp}"))
                                        go_btn.add_css_class("nido-chip-btn")

                                        def _launch_setup_app(_b: Gtk.Button, cmd_s: str = launch_cmd, name_s: str = app_disp) -> None:
                                            resolved_b = shutil.which(cmd_s)
                                            if resolved_b and _spawn_detached([resolved_b]):
                                                _add_toast(
                                                    toast_overlay,
                                                    tx(
                                                        f"Đang mở {name_s} để kết nối tài khoản...",
                                                        f"Opening {name_s} to complete setup...",
                                                    ),
                                                )
                                            else:
                                                _add_toast(
                                                    toast_overlay,
                                                    tx(f"Không tìm thấy {name_s}.", f"Could not find {name_s}."),
                                                )

                                        go_btn.connect("clicked", _launch_setup_app)
                                    else:
                                        go_btn = Gtk.Button(label=tr("Cài đặt"))
                                        go_btn.add_css_class("nido-chip-btn")
                                        go_btn.connect(
                                            "clicked",
                                            lambda _b, te=ent: (
                                                _ensure_page_built("apps"),
                                                stack.set_visible_child_name("apps"),
                                                ui_hooks["focus_store_category"](
                                                    str(te.get("storeCategory") or "all"),
                                                    str(te.get("storeQuery") or ""),
                                                )
                                                if ui_hooks.get("focus_store_category") is not None
                                                else None,
                                            ),
                                        )
                                    suf.append(go_btn)
                                row.add_suffix(suf)
                                conn_group.add(row)
                                conn_rows_list.append(row)
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                conn_refresh_btn.connect("clicked", lambda _b: _refresh_connected_apps_settings())
                _refresh_connected_apps_settings()

                mem_set_scroll, mem_set_page = _make_scrolled_canvas(max_width=760)
                mem_set_editor, _refresh_settings_mem = _build_memory_editor_widget(toast_overlay)
                mem_set_page.append(mem_set_editor)

                priv_scroll, priv_page = _make_scrolled_canvas(max_width=760)
                priv_page.append(privacy_group)

                sys_scroll, sys_page = _make_scrolled_canvas(max_width=760)
                sys_page.append(advanced_system_group)
                sys_page.append(fleet_group)

                recovery_scroll, recovery_page = _make_scrolled_canvas(max_width=760)
                recovery_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, homogeneous=True)
                recovery_tiles: dict[str, tuple[Any, Any]] = {}
                for rk, rtitle in (
                    ("health", tr("Tình trạng máy")),
                    ("repair", tr("Cài đặt ứng dụng")),
                    ("backup", tr("Bản sao lưu")),
                ):
                    rtile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    rtile.add_css_class("nido-status-tile")
                    rhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    rt_lbl = Gtk.Label(label=rtitle, xalign=0.0, hexpand=True)
                    rt_lbl.set_ellipsize(3)
                    rt_lbl.add_css_class("nido-status-title")
                    rb_lbl = Gtk.Label()
                    rb_lbl.add_css_class("nido-status-badge")
                    rhdr.append(rt_lbl)
                    rhdr.append(rb_lbl)
                    rd_lbl = Gtk.Label(xalign=0.0)
                    rd_lbl.set_ellipsize(3)
                    rd_lbl.add_css_class("dim-label")
                    rtile.append(rhdr)
                    rtile.append(rd_lbl)
                    recovery_strip.append(rtile)
                    recovery_tiles[rk] = (rb_lbl, rd_lbl)
                _set_badge_state(recovery_tiles["health"][0], "Chưa kiểm tra", False)
                recovery_tiles["health"][1].set_text(tr("Bấm Kiểm tra máy để xem chi tiết."))
                _set_badge_state(recovery_tiles["repair"][0], "Sẵn sàng", True)
                recovery_tiles["repair"][1].set_text(tr("Chưa phát hiện cài đặt dở."))
                _set_badge_state(recovery_tiles["backup"][0], "Chưa sao lưu", False)
                recovery_tiles["backup"][1].set_text(tr("Chọn thư mục để sao lưu an toàn."))
                recovery_page.append(recovery_strip)

                # Group 1: Kiểm tra máy
                diag_group = _make_group(
                    title=tr("Kiểm tra máy"),
                    description=tr("Kiểm tra tình trạng hệ thống, dịch vụ AI và bảo mật thiết bị."),
                )
                diag_btn = Gtk.Button(label=tr("Kiểm tra máy"), valign=Gtk.Align.CENTER)
                diag_btn.add_css_class("suggested-action")
                if hasattr(diag_group, "set_header_suffix"):
                    diag_group.set_header_suffix(diag_btn)
                diag_summary_row = _make_plain_row(
                    Adw.ActionRow(),
                    tr("Kết quả kiểm tra gần nhất"),
                    tr("Phân tách rõ mục đạt, cảnh báo, lỗi và mục chưa kiểm tra."),
                )
                diag_badge = Gtk.Label(valign=Gtk.Align.CENTER)
                diag_badge.add_css_class("nido-status-badge")
                _set_badge_state(diag_badge, "Chưa kiểm tra", False)
                diag_summary_row.add_suffix(diag_badge)
                diag_group.add(diag_summary_row)

                diag_details_exp = _make_plain_row(
                    Adw.ExpanderRow(),
                    tr("Chi tiết từng mục kiểm tra"),
                    tr("Hiển thị các lỗi, cảnh báo và mục chưa kiểm tra khi không dùng mạng."),
                )
                diag_details_exp.set_expanded(False)
                diag_detail_rows: list[Any] = []
                diag_group.add(diag_details_exp)
                recovery_page.append(diag_group)

                # Group 2: Sửa cài đặt ứng dụng
                repair_group = _make_group(
                    title=tr("Sửa cài đặt ứng dụng"),
                    description=tr("Xem trước thay đổi và hoàn tất các cài đặt còn dang dở an toàn."),
                )
                repair_plan_row = _make_plain_row(
                    Adw.ActionRow(),
                    tr("Kế hoạch sửa chữa hiện tại"),
                    tr("Bấm Xem kế hoạch để kiểm tra các gói bị ảnh hưởng trước khi thực thi."),
                )
                repair_btns_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                repair_btns_box.set_valign(Gtk.Align.CENTER)
                repair_preview_btn = Gtk.Button(label=tr("Xem kế hoạch"), valign=Gtk.Align.CENTER)
                repair_preview_btn.add_css_class("nido-chip-btn")
                repair_exec_btn = Gtk.Button(label=tr("Sửa cài đặt"), valign=Gtk.Align.CENTER)
                repair_exec_btn.add_css_class("nido-chip-btn")
                repair_btns_box.append(repair_preview_btn)
                repair_btns_box.append(repair_exec_btn)
                repair_plan_row.add_suffix(repair_btns_box)
                repair_group.add(repair_plan_row)

                repair_hist_exp = _make_plain_row(
                    Adw.ExpanderRow(),
                    tr("Nhật ký kiểm tra và khôi phục"),
                    tr("Các lần sửa chữa và sao lưu gần đây trên thiết bị."),
                )
                repair_hist_exp.set_expanded(False)
                repair_hist_rows: list[Any] = []
                repair_group.add(repair_hist_exp)
                recovery_page.append(repair_group)

                # Group 3: Tạo bản sao lưu
                backup_group = _make_group(
                    title=tr("Tạo bản sao lưu"),
                    description=tr("Sao lưu chọn lọc tài liệu, cấu hình NidoOS và danh sách ứng dụng."),
                )
                default_backup_dir = str((backend.home_dir / "Backups" / "NidoOS").expanduser())
                backup_dest_row = Adw.EntryRow()
                backup_dest_row.set_title(tr("Thư mục lưu bản sao lưu"))
                backup_dest_row.set_text(default_backup_dir)
                pick_backup_btn = Gtk.Button(label=tr("Chọn thư mục"), valign=Gtk.Align.CENTER)
                pick_backup_btn.add_css_class("nido-chip-btn")
                backup_dest_row.add_suffix(pick_backup_btn)
                backup_group.add(backup_dest_row)

                backup_space_row = _make_plain_row(
                    Adw.ActionRow(),
                    tr("Dung lượng khả dụng tại thư mục đích"),
                    "—",
                )
                backup_group.add(backup_space_row)

                bak_doc_sw = _make_plain_row(
                    Adw.SwitchRow(),
                    tr("Tài liệu cá nhân"),
                    tr("Sao lưu toàn bộ thư mục Tài liệu với dữ liệu gia tăng."),
                )
                bak_doc_sw.set_active(True)
                bak_desk_sw = _make_plain_row(
                    Adw.SwitchRow(),
                    tr("Màn hình nền"),
                    tr("Sao lưu tệp đang để ngoài màn hình nền."),
                )
                bak_desk_sw.set_active(False)
                bak_cfg_sw = _make_plain_row(
                    Adw.SwitchRow(),
                    tr("Cấu hình NidoOS an toàn"),
                    tr("Không tự xuất mật khẩu hay khóa cá nhân; giữ nguyên chính sách tổ chức khi khôi phục."),
                )
                bak_cfg_sw.set_active(True)
                bak_apps_sw = _make_plain_row(
                    Adw.SwitchRow(),
                    tr("Danh sách ứng dụng đã cài"),
                    tr("Ghi nhận danh mục ứng dụng để tiện cài lại trên máy mới."),
                )
                bak_apps_sw.set_active(True)
                bak_encrypt_all_sw = _make_plain_row(
                    Adw.SwitchRow(),
                    tr("Mã hóa toàn bộ bản sao lưu"),
                    tr("Mã hóa tất cả tài liệu và cấu hình bằng AES-256 + HMAC (khuyến nghị khi lưu ra USB hoặc ổ ngoài)."),
                )
                bak_encrypt_all_sw.set_active(False)
                bak_sens_sw = _make_plain_row(
                    Adw.SwitchRow(),
                    tr("Kèm dữ liệu nhạy cảm có mã hóa"),
                    tr("Nếu không bật Mã hóa toàn bộ, tài liệu thường chỉ được nén; riêng khóa và tài khoản luôn được mã hóa bằng mật khẩu."),
                )
                bak_sens_sw.set_active(False)

                bak_pass_row = Adw.PasswordEntryRow()
                bak_pass_row.set_title(tr("Mật khẩu mã hóa (tối thiểu 8 ký tự)"))
                bak_pass_row.set_visible(False)
                bak_pass_confirm_row = Adw.PasswordEntryRow()
                bak_pass_confirm_row.set_title(tr("Nhập lại mật khẩu mã hóa"))
                bak_pass_confirm_row.set_visible(False)

                def _on_bak_enc_toggled(_sw: Any, _param: Any) -> None:
                    on = bool(bak_encrypt_all_sw.get_active() or bak_sens_sw.get_active())
                    bak_pass_row.set_visible(on)
                    bak_pass_confirm_row.set_visible(on)

                bak_encrypt_all_sw.connect("notify::active", _on_bak_enc_toggled)
                bak_sens_sw.connect("notify::active", _on_bak_enc_toggled)

                for bw in (
                    bak_doc_sw,
                    bak_desk_sw,
                    bak_cfg_sw,
                    bak_apps_sw,
                    bak_encrypt_all_sw,
                    bak_sens_sw,
                    bak_pass_row,
                    bak_pass_confirm_row,
                ):
                    backup_group.add(bw)

                backup_actions_row = _make_plain_row(
                    Adw.ActionRow(),
                    tr("Thực hiện và kiểm tra khôi phục"),
                    tr("Kiểm tra bản sao lưu trên thư mục tạm để chắc chắn có thể khôi phục."),
                )
                bak_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                bak_btns.set_valign(Gtk.Align.CENTER)
                bak_create_btn = Gtk.Button(label=tr("Tạo bản sao lưu"), valign=Gtk.Align.CENTER)
                bak_create_btn.add_css_class("suggested-action")
                bak_verify_btn = Gtk.Button(label=tr("Kiểm tra bản sao lưu"), valign=Gtk.Align.CENTER)
                bak_verify_btn.add_css_class("nido-chip-btn")
                bak_restore_test_btn = Gtk.Button(label=tr("Thử khôi phục"), valign=Gtk.Align.CENTER)
                bak_restore_test_btn.add_css_class("nido-chip-btn")
                bak_btns.append(bak_create_btn)
                bak_btns.append(bak_verify_btn)
                bak_btns.append(bak_restore_test_btn)
                backup_actions_row.add_suffix(bak_btns)
                backup_group.add(backup_actions_row)
                recovery_page.append(backup_group)

                recovery_sidebar_badge = Gtk.Label(label="", valign=Gtk.Align.CENTER)
                recovery_sidebar_badge.add_css_class("nido-status-badge")
                recovery_sidebar_badge.add_css_class("nido-badge-muted")
                recovery_sidebar_badge.set_visible(False)

                def _update_backup_space_label() -> None:
                    raw_dest = backup_dest_row.get_text().strip() or default_backup_dir
                    probe = Path(raw_dest).expanduser()
                    while not probe.exists() and probe.parent != probe:
                        probe = probe.parent
                    try:
                        st_v = os.statvfs(str(probe))
                        free_gib = (st_v.f_bavail * st_v.f_frsize) / (1024 ** 3)
                        backup_space_row.set_subtitle(
                            tx(
                                f"Còn trống khoảng {free_gib:.1f} GiB tại {probe}",
                                f"Approximately {free_gib:.1f} GiB free at {probe}",
                            )
                        )
                    except OSError:
                        backup_space_row.set_subtitle(str(probe))

                backup_dest_row.connect("changed", lambda _e: _update_backup_space_label())

                def _refresh_recovery_history_ui() -> None:
                    entries = _lazy_attr("load_recovery_history")(limit=10)
                    for old in repair_hist_rows:
                        repair_hist_exp.remove(old)
                    repair_hist_rows.clear()
                    if not entries:
                        erow = _make_plain_row(
                            Adw.ActionRow(),
                            tr("Chưa có nhật ký"),
                            tr("Các lần sửa chữa và sao lưu sẽ hiển thị tại đây."),
                        )
                        repair_hist_exp.add_row(erow)
                        repair_hist_rows.append(erow)
                        return
                    for ent in entries[:8]:
                        ok_e = bool(ent.get("ok"))
                        act_e = str(ent.get("action") or "recovery")
                        ts_e = str(ent.get("timestampUtc") or "")[:19].replace("T", " ")
                        hrow = _make_plain_row(
                            Adw.ActionRow(),
                            f"{act_e} ({ts_e})" if ts_e else act_e,
                            str(ent.get("summary") or "")[:140],
                        )
                        hb = Gtk.Label(label=tr("Đạt") if ok_e else tr("Lỗi"), valign=Gtk.Align.CENTER)
                        hb.add_css_class("nido-status-badge")
                        hb.add_css_class("nido-badge-ok" if ok_e else "nido-badge-warn")
                        hrow.add_suffix(hb)
                        repair_hist_exp.add_row(hrow)
                        repair_hist_rows.append(hrow)

                def _on_pick_backup_folder(_b: Gtk.Button) -> None:
                    if hasattr(Gtk, "FileDialog"):
                        dlg = Gtk.FileDialog(title=tr("Chọn thư mục lưu bản sao lưu"))

                        def _on_done(d: Any, res: Any) -> None:
                            try:
                                folder = d.select_folder_finish(res)
                                if folder is not None and folder.get_path():
                                    backup_dest_row.set_text(folder.get_path())
                            except Exception:
                                pass

                        dlg.select_folder(win, None, _on_done)
                    else:
                        _add_toast(toast_overlay, tr("Nhập trực tiếp đường dẫn thư mục vào ô bên trái."))

                pick_backup_btn.connect("clicked", _on_pick_backup_folder)

                def _run_diagnose_ui() -> None:
                    diag_btn.set_sensitive(False)
                    diag_summary_row.set_subtitle(tr("Đang kiểm tra trạng thái hệ thống..."))

                    def _wk() -> None:
                        res_d = _lazy_attr("run_machine_diagnose")()

                        def _apply() -> bool:
                            diag_btn.set_sensitive(True)
                            cnt = res_d.get("counts") or {}
                            errs = int(cnt.get("errors") or 0)
                            warns = int(cnt.get("warnings") or 0)
                            passed_c = int(cnt.get("passed") or 0)
                            unck_c = int(cnt.get("notChecked") or 0)
                            all_ok = bool(res_d.get("ok", False))
                            _set_badge_state(
                                diag_badge,
                                "Ổn định" if (all_ok and warns == 0) else ("Cần chú ý" if errs == 0 else "Có lỗi"),
                                all_ok and warns == 0,
                            )
                            _set_badge_state(
                                recovery_tiles["health"][0],
                                "Ổn định" if (all_ok and warns == 0) else ("Cần chú ý" if errs == 0 else "Có lỗi"),
                                all_ok and warns == 0,
                            )
                            summary_line = tx(
                                f"{passed_c} đạt · {warns} cảnh báo · {errs} lỗi · {unck_c} chưa kiểm tra",
                                f"{passed_c} passed · {warns} warnings · {errs} errors · {unck_c} not checked",
                            )
                            diag_summary_row.set_subtitle(summary_line)
                            recovery_tiles["health"][1].set_text(summary_line)
                            recovery_sidebar_badge.set_visible(errs > 0 or warns > 0)
                            if errs > 0:
                                recovery_sidebar_badge.set_text(tx(f"{errs} lỗi", f"{errs} error(s)"))
                                recovery_sidebar_badge.remove_css_class("nido-badge-muted")
                                recovery_sidebar_badge.add_css_class("nido-badge-warn")
                            elif warns > 0:
                                recovery_sidebar_badge.set_text(tx(f"{warns} cảnh báo", f"{warns} warn"))
                                recovery_sidebar_badge.remove_css_class("nido-badge-muted")
                                recovery_sidebar_badge.add_css_class("nido-badge-warn")

                            for old in diag_detail_rows:
                                diag_details_exp.remove(old)
                            diag_detail_rows.clear()
                            combined = (
                                [(tr("Lỗi"), "nido-badge-warn", x) for x in (res_d.get("errors") or [])]
                                + [(tr("Cảnh báo"), "nido-badge-warn", x) for x in (res_d.get("warnings") or [])]
                                + [(tr("Chưa kiểm tra"), "nido-badge-muted", x) for x in (res_d.get("notChecked") or [])]
                                + [(tr("Đạt"), "nido-badge-ok", x) for x in (res_d.get("passed") or [])[:6]]
                            )
                            for lbl_b, cls_b, item in combined[:16]:
                                drow = _make_plain_row(
                                    Adw.ActionRow(),
                                    str(item.get("name") or ""),
                                    str(item.get("detail") or ""),
                                )
                                dbadge = Gtk.Label(label=lbl_b, valign=Gtk.Align.CENTER)
                                dbadge.add_css_class("nido-status-badge")
                                dbadge.add_css_class(cls_b)
                                drow.add_suffix(dbadge)
                                diag_details_exp.add_row(drow)
                                diag_detail_rows.append(drow)
                            if errs > 0 or warns > 0:
                                diag_details_exp.set_expanded(True)
                            _lazy_attr("record_recovery_event")("diagnose", all_ok, summary_line)
                            _refresh_recovery_history_ui()
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                diag_btn.connect("clicked", lambda _b: _run_diagnose_ui())

                last_repair_plan: list[dict[str, Any]] = [{}]

                def _preview_repair_ui(on_ready: Any = None) -> None:
                    repair_preview_btn.set_sensitive(False)

                    def _wk() -> None:
                        plan = _lazy_attr("preview_repair_plan")()

                        def _apply() -> bool:
                            repair_preview_btn.set_sensitive(True)
                            last_repair_plan[0] = plan
                            blocked = list(plan.get("blockedProtectedRemovals") or [])
                            safe = bool(plan.get("safeToRun", True))
                            needs = bool(plan.get("needsAction", False))
                            if blocked:
                                blocked_s = ", ".join(blocked)
                                msg_p = tx(
                                    f"Đã chặn sửa vì có nguy cơ gỡ gói cốt lõi: {blocked_s}",
                                    f"Repair blocked to protect core packages: {blocked_s}",
                                )
                                repair_exec_btn.set_sensitive(False)
                                _set_badge_state(recovery_tiles["repair"][0], "Đã chặn", False)
                                recovery_tiles["repair"][1].set_text(msg_p)
                            elif needs:
                                pending = list(plan.get("unconfiguredPackages") or []) + list(plan.get("toInstall") or [])
                                msg_p = tx(
                                    f"Phát hiện {len(pending)} mục cần hoàn tất hoặc sửa phụ thuộc.",
                                    f"Found {len(pending)} item(s) needing completion or dependency repair.",
                                )
                                repair_exec_btn.set_sensitive(True)
                                _set_badge_state(recovery_tiles["repair"][0], "Cần sửa", False)
                                recovery_tiles["repair"][1].set_text(msg_p)
                            else:
                                msg_p = tr("Các gói ứng dụng hiện tại đang ở trạng thái ổn định.")
                                repair_exec_btn.set_sensitive(safe)
                                _set_badge_state(recovery_tiles["repair"][0], "Sẵn sàng", True)
                                recovery_tiles["repair"][1].set_text(msg_p)
                            repair_plan_row.set_subtitle(msg_p)
                            if on_ready is not None:
                                on_ready(plan)
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                repair_preview_btn.connect("clicked", lambda _b: _preview_repair_ui())

                def _execute_repair_confirmed() -> None:
                    repair_exec_btn.set_sensitive(False)
                    repair_plan_row.set_subtitle(tr("Đang hoàn tất và sửa cài đặt ứng dụng..."))

                    def _wk() -> None:
                        ok_r, msg_r, _can = backend.app_store.repair_apt()

                        def _apply() -> bool:
                            repair_exec_btn.set_sensitive(True)
                            _lazy_attr("record_recovery_event")("repair-apt", ok_r, msg_r[:160])
                            _refresh_recovery_history_ui()
                            _set_badge_state(recovery_tiles["repair"][0], "Đã sửa" if ok_r else "Lỗi", ok_r)
                            recovery_tiles["repair"][1].set_text(msg_r[:140])
                            repair_plan_row.set_subtitle(msg_r[:160])
                            _add_toast(toast_overlay, msg_r[:160])
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                def _on_repair_exec_clicked(_b: Gtk.Button) -> None:
                    def _show_confirm(plan: dict[str, Any]) -> None:
                        if not bool(plan.get("safeToRun", True)):
                            _add_toast(toast_overlay, tr("Thao tác bị chặn để bảo vệ thành phần cốt lõi."))
                            return
                        pend = list(plan.get("unconfiguredPackages") or []) + list(plan.get("toInstall") or [])
                        preview_desc = (
                            tx(
                                f"Hệ thống sẽ hoàn tất {len(pend)} gói còn dở và sửa phụ thuộc. Bạn sẽ được yêu cầu nhập mật khẩu quản trị.",
                                f"The system will complete {len(pend)} pending package(s) and fix dependencies. Administrator authentication will be requested.",
                            )
                            if pend
                            else tr("Hệ thống sẽ kiểm tra và đồng bộ lại các cài đặt ứng dụng. Bạn sẽ được yêu cầu nhập mật khẩu quản trị.")
                        )
                        if hasattr(Adw, "AlertDialog"):
                            dlg_r = Adw.AlertDialog(
                                heading=tr("Xác nhận sửa cài đặt ứng dụng"),
                                body=preview_desc,
                            )
                            dlg_r.add_response("cancel", tr("Hủy"))
                            dlg_r.add_response("apply", tr("Xác nhận sửa"))
                            dlg_r.set_response_appearance("apply", Adw.ResponseAppearance.SUGGESTED)
                            dlg_r.set_default_response("cancel")
                            dlg_r.connect("response", lambda _d, rid: _execute_repair_confirmed() if rid == "apply" else None)
                            dlg_r.present(win)
                        else:
                            _execute_repair_confirmed()

                    _preview_repair_ui(on_ready=_show_confirm)

                repair_exec_btn.connect("clicked", _on_repair_exec_clicked)

                def _selected_backup_categories() -> list[str]:
                    cats: list[str] = []
                    if bak_doc_sw.get_active():
                        cats.append("documents")
                    if bak_desk_sw.get_active():
                        cats.append("desktop")
                    if bak_cfg_sw.get_active():
                        cats.append("nido_config")
                    if bak_apps_sw.get_active():
                        cats.append("app_list")
                    return cats

                def _on_create_backup_clicked(_b: Gtk.Button) -> None:
                    cats = _selected_backup_categories()
                    if not cats:
                        _add_toast(toast_overlay, tr("Hãy chọn ít nhất một nhóm nội dung để sao lưu."))
                        return
                    enc_all = bool(bak_encrypt_all_sw.get_active())
                    inc_sens = bool(bak_sens_sw.get_active())
                    pp1 = bak_pass_row.get_text() if hasattr(bak_pass_row, "get_text") else ""
                    pp2 = bak_pass_confirm_row.get_text() if hasattr(bak_pass_confirm_row, "get_text") else ""
                    if enc_all or inc_sens:
                        if len(pp1) < 8:
                            _add_toast(toast_overlay, tr("Mật khẩu mã hóa phải dài ít nhất 8 ký tự."))
                            return
                        if pp1 != pp2:
                            _add_toast(toast_overlay, tr("Hai lần nhập mật khẩu mã hóa không khớp."))
                            return
                    dest_p = Path(backup_dest_row.get_text().strip() or default_backup_dir).expanduser()
                    bak_create_btn.set_sensitive(False)

                    def _wk() -> None:
                        res_b = _lazy_attr("run_user_backup")(
                            dest=dest_p,
                            categories=cats,
                            include_sensitive=inc_sens,
                            encrypt_all=enc_all,
                            passphrase=pp1,
                            home_dir=backend.home_dir,
                        )

                        def _apply() -> bool:
                            bak_create_btn.set_sensitive(True)
                            ok_b = bool(res_b.get("ok"))
                            if ok_b:
                                n_files = int(res_b.get("totalFiles") or 0)
                                scope = str(res_b.get("encryptionScope") or "none")
                                perm_ok = bool(res_b.get("permissionsEnforced", True))
                                scope_vi = (
                                    "toàn bộ đã mã hóa"
                                    if scope == "full"
                                    else ("chỉ mã hóa phần nhạy cảm; tài liệu thường chỉ nén" if scope == "sensitive-only" else "chỉ nén, chưa mã hóa")
                                )
                                scope_en = (
                                    "fully encrypted"
                                    if scope == "full"
                                    else ("sensitive vault encrypted only; documents compressed" if scope == "sensitive-only" else "compressed only, unencrypted")
                                )
                                msg_b = tx(
                                    f"Đã sao lưu {n_files} tệp ({scope_vi}) vào {res_b.get('snapshotId')}.",
                                    f"Backed up {n_files} files ({scope_en}) in {res_b.get('snapshotId')}.",
                                )
                                if not perm_ok and scope != "full":
                                    msg_b += " " + tr("Lưu ý: ổ đích không hỗ trợ phân quyền Unix 0600, nên bật Mã hóa toàn bộ.")
                                _set_badge_state(recovery_tiles["backup"][0], "Đã sao lưu", True)
                                recovery_tiles["backup"][1].set_text(msg_b[:120])
                                bak_pass_row.set_text("")
                                bak_pass_confirm_row.set_text("")
                            else:
                                msg_b = str(res_b.get("message") or tr("Không tạo được bản sao lưu."))
                                _set_badge_state(recovery_tiles["backup"][0], "Lỗi sao lưu", False)
                                recovery_tiles["backup"][1].set_text(msg_b[:120])
                            backup_actions_row.set_subtitle(msg_b[:160])
                            _refresh_recovery_history_ui()
                            _update_backup_space_label()
                            _add_toast(toast_overlay, msg_b[:160])
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                def _on_verify_backup_clicked(_b: Gtk.Button) -> None:
                    dest_p = Path(backup_dest_row.get_text().strip() or default_backup_dir).expanduser()
                    pp1 = (
                        bak_pass_row.get_text()
                        if ((bak_encrypt_all_sw.get_active() or bak_sens_sw.get_active()) and hasattr(bak_pass_row, "get_text"))
                        else ""
                    )
                    bak_verify_btn.set_sensitive(False)

                    def _wk() -> None:
                        res_v = _lazy_attr("verify_user_backup")(backup_dir=dest_p, passphrase=pp1)

                        def _apply() -> bool:
                            bak_verify_btn.set_sensitive(True)
                            ok_v = bool(res_v.get("ok"))
                            if ok_v:
                                msg_v = tx(
                                    f"Bản sao lưu toàn vẹn ({int(res_v.get('verifiedFiles') or 0)} tệp đạt kiểm tra).",
                                    f"Backup verified cleanly ({int(res_v.get('verifiedFiles') or 0)} files checked).",
                                )
                            else:
                                msg_v = str(res_v.get("vaultError") or res_v.get("message") or tr("Bản sao lưu chưa đạt kiểm tra."))
                            backup_actions_row.set_subtitle(msg_v[:160])
                            _add_toast(toast_overlay, msg_v[:160])
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                def _on_restore_test_clicked(_b: Gtk.Button) -> None:
                    dest_p = Path(backup_dest_row.get_text().strip() or default_backup_dir).expanduser()
                    enc_all = bool(bak_encrypt_all_sw.get_active())
                    inc_sens = bool(bak_sens_sw.get_active())
                    pp1 = bak_pass_row.get_text() if ((enc_all or inc_sens) and hasattr(bak_pass_row, "get_text")) else ""
                    if (enc_all or inc_sens) and len(pp1) < 8:
                        _add_toast(toast_overlay, tr("Nhập mật khẩu mã hóa để thử khôi phục bản sao lưu."))
                        return
                    bak_restore_test_btn.set_sensitive(False)

                    def _wk() -> None:
                        res_r = _lazy_attr("test_restore_backup")(
                            backup_dir=dest_p,
                            include_sensitive=inc_sens,
                            passphrase=pp1,
                            verify=True,
                        )

                        def _apply() -> bool:
                            bak_restore_test_btn.set_sensitive(True)
                            ok_r = bool(res_r.get("ok") and res_r.get("verifyOk"))
                            if ok_r:
                                vcnt = int(res_r.get("verifiedFiles") or 0)
                                skip_cnt = len(res_r.get("skippedPolicyProtected") or [])
                                msg_r = tx(
                                    f"Thử khôi phục thành công {vcnt} tệp trên thư mục tạm (giữ nguyên {skip_cnt} mục chính sách tổ chức).",
                                    f"Test restore verified {vcnt} files in temp folder ({skip_cnt} organization policy files preserved).",
                                )
                            else:
                                msg_r = str(res_r.get("message") or tr("Thử khôi phục chưa thành công."))
                            backup_actions_row.set_subtitle(msg_r[:160])
                            _refresh_recovery_history_ui()
                            _add_toast(toast_overlay, msg_r[:160])
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_wk, daemon=True).start()

                bak_create_btn.connect("clicked", _on_create_backup_clicked)
                bak_verify_btn.connect("clicked", _on_verify_backup_clicked)
                bak_restore_test_btn.connect("clicked", _on_restore_test_clicked)

                def _refresh_recovery_panel() -> None:
                    _update_backup_space_label()
                    _refresh_recovery_history_ui()

                def focus_recovery_section() -> None:
                    if settings_section_cb[0] is not None:
                        settings_section_cb[0]("recovery")
                    _refresh_recovery_panel()

                ui_hooks["focus_recovery"] = focus_recovery_section

                # Appearance & Top Bar settings pane (Nido Calm Shell)
                app_ui_scroll, app_ui_box = _make_scrolled_canvas(max_width=760)
                _shell_prefs_syncing = [False]

                def _spawn_tool_detached(argv: list[str]) -> None:
                    try:
                        subprocess.Popen(
                            argv,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            start_new_session=True,
                        )
                    except OSError:
                        pass

                style_grp = _make_group(title="Giao diện & Thanh menu")
                theme_row = _make_plain_row(Adw.ActionRow(), "Chế độ màu")
                theme_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                btn_theme_dark = Gtk.Button(label=tr("Tối"))
                btn_theme_light = Gtk.Button(label=tr("Sáng"))
                for b_t in (btn_theme_dark, btn_theme_light):
                    b_t.add_css_class("nido-choice-tile")
                    theme_btn_box.append(b_t)
                theme_row.add_suffix(theme_btn_box)
                style_grp.add(theme_row)

                accent_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Màu chủ đạo",
                    "Áp dụng cho cả chế độ Tối và Sáng theo bảng màu logo NidoOS",
                )
                accent_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                accent_buttons: dict[str, Any] = {}
                for acc_key, acc_label in (
                    ("jade", tr("Ngọc bích")),
                    ("amber", tr("Hổ phách")),
                    ("slate", tr("Khói bạc")),
                ):
                    abtn = Gtk.Button()
                    abtn.add_css_class("nido-choice-tile")
                    abox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                    adot = Gtk.Box(valign=Gtk.Align.CENTER)
                    adot.add_css_class("nido-swatch-dot")
                    adot.add_css_class(f"nido-swatch-{acc_key}")
                    albl = Gtk.Label(label=acc_label)
                    abox.append(adot)
                    abox.append(albl)
                    abtn.set_child(abox)
                    accent_btn_box.append(abtn)
                    accent_buttons[acc_key] = abtn
                accent_row.add_suffix(accent_btn_box)
                style_grp.add(accent_row)

                text_tone_row = Adw.PreferencesRow()
                text_tone_row.set_activatable(False)
                text_tone_col = Gtk.Box(
                    orientation=Gtk.Orientation.VERTICAL,
                    spacing=8,
                    margin_top=12,
                    margin_bottom=12,
                    margin_start=14,
                    margin_end=14,
                )
                tt_title = Gtk.Label(label=tr("Màu chữ giao diện"), xalign=0.0)
                tt_title.add_css_class("heading")
                tt_sub = Gtk.Label(
                    label=tr("Tùy chỉnh sắc độ chữ tối ưu độ đọc trên thanh menu và ứng dụng"),
                    xalign=0.0,
                    wrap=True,
                )
                tt_sub.add_css_class("dim-label")
                tt_sub.add_css_class("caption")
                text_tone_box = Gtk.Box(
                    orientation=Gtk.Orientation.HORIZONTAL,
                    spacing=6,
                    homogeneous=True,
                )
                text_tone_buttons: dict[str, Any] = {}
                for tone_key, tone_label in (
                    ("default", tr("Dịu mắt")),
                    ("crisp", tr("Sắc nét")),
                    ("warm", tr("Ấm áp")),
                    ("tinted", tr("Theo màu nhấn")),
                ):
                    tbtn = Gtk.Button(label=tone_label)
                    tbtn.add_css_class("nido-choice-tile")
                    text_tone_box.append(tbtn)
                    text_tone_buttons[tone_key] = tbtn
                text_tone_col.append(tt_title)
                text_tone_col.append(tt_sub)
                text_tone_col.append(text_tone_box)
                text_tone_row.set_child(text_tone_col)
                style_grp.add(text_tone_row)

                bar_row = _make_plain_row(Adw.ActionRow(), "Kiểu thanh menu")
                bar_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                btn_bar_pills = Gtk.Button(label=tr("Nổi 3 cụm"))
                btn_bar_solid = Gtk.Button(label=tr("Liền mạch"))
                for b_m in (btn_bar_pills, btn_bar_solid):
                    b_m.add_css_class("nido-choice-tile")
                    bar_btn_box.append(b_m)
                bar_row.add_suffix(bar_btn_box)
                style_grp.add(bar_row)

                bottom_bar_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Thanh tác vụ dưới",
                    "Chỉ hiện ứng dụng đang mở; mở ứng dụng mới từ góc trái hoặc Super+K",
                )
                bottom_bar_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                btn_bottom_capsule = Gtk.Button(label=tr("Viên nang"))
                btn_bottom_rail = Gtk.Button(label=tr("Dải mảnh"))
                btn_bottom_classic = Gtk.Button(label=tr("Dock gọn"))
                for b_bot in (btn_bottom_capsule, btn_bottom_rail, btn_bottom_classic):
                    b_bot.add_css_class("nido-choice-tile")
                    bottom_bar_box.append(b_bot)
                bottom_bar_row.add_suffix(bottom_bar_box)
                style_grp.add(bottom_bar_row)
                app_ui_box.append(style_grp)

                bar_items_grp = _make_group(title="Thành phần thanh menu")
                shell_switches: dict[str, Any] = {}
                for sk, stitle in (
                    ("enable-blur", "Mờ nền kính"),
                    ("show-workspace-dots", "Chấm không gian"),
                    ("show-quick-bar-button", "Tìm nhanh (Super+K)"),
                    ("show-ai-quick-toggle", "Nút NidoAI trong menu nhanh"),
                    ("show-nidobox-pill", "NidoBox trên thanh menu"),
                    ("compact-dock", "Dock gọn nổi"),
                ):
                    sw_r = _make_plain_row(Adw.SwitchRow(), stitle)

                    def _on_sw_notify(widget: Any, _pspec: Any, pref_key: str = sk) -> None:
                        if _shell_prefs_syncing[0]:
                            return
                        apply_shell_ui_pref(pref_key, widget.get_active())

                    sw_r.connect("notify::active", _on_sw_notify)
                    bar_items_grp.add(sw_r)
                    shell_switches[sk] = sw_r
                app_ui_box.append(bar_items_grp)

                eco_grp = _make_group(title="Hệ sinh thái Nido")
                eco_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, homogeneous=True)
                for eco_title, eco_ico, eco_cb in (
                    ("NidoOffice", "x-office-document-symbolic", lambda: _spawn_tool_detached(["nidooffice-desktop"])),
                    ("NidoBox", "applets-screenshooter-symbolic", lambda: _spawn_tool_detached(["nidobox"])),
                    ("SenBoard", "input-keyboard-symbolic", lambda: _spawn_tool_detached(["nido-vielotus-settings"])),
                    (tr("Kiểm tra & khôi phục"), "document-revert-symbolic", lambda: settings_section_cb[0]("recovery") if settings_section_cb[0] else None),
                ):
                    ebtn = Gtk.Button()
                    ebtn.add_css_class("nido-eco-tile")
                    ebox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
                    eico = Gtk.Image.new_from_icon_name(eco_ico)
                    eico.set_pixel_size(20)
                    elbl = Gtk.Label(label=eco_title)
                    elbl.add_css_class("nido-status-title")
                    ebox.append(eico)
                    ebox.append(elbl)
                    ebtn.set_child(ebox)
                    ebtn.connect("clicked", lambda _b, fn=eco_cb: fn())
                    eco_strip.append(ebtn)
                eco_grp.add(eco_strip)
                app_ui_box.append(eco_grp)

                def _refresh_appearance_panel() -> None:
                    _shell_prefs_syncing[0] = True
                    try:
                        cur = read_shell_ui_prefs()
                        is_dark = cur["color_scheme"] == "prefer-dark"
                        cur_accent = normalize_accent_palette(cur.get("accent_palette", "jade"))
                        cur_tone = normalize_text_tone(cur.get("text_tone", "default"))
                        is_pills = cur["bar_style"] != "solid"
                        cur_bottom = cur.get("bottom_bar_style", "stage-capsule")
                        for btn_w, active in (
                            (btn_theme_dark, is_dark),
                            (btn_theme_light, not is_dark),
                            *((accent_buttons[ak], cur_accent == ak) for ak in ("jade", "amber", "slate")),
                            *((text_tone_buttons[tk], cur_tone == tk) for tk in ("default", "crisp", "warm", "tinted")),
                            (btn_bar_pills, is_pills),
                            (btn_bar_solid, not is_pills),
                            (btn_bottom_capsule, cur_bottom == "stage-capsule"),
                            (btn_bottom_rail, cur_bottom == "focus-rail"),
                            (btn_bottom_classic, cur_bottom == "classic-dock"),
                        ):
                            if active:
                                btn_w.add_css_class("nido-choice-tile-active")
                            else:
                                btn_w.remove_css_class("nido-choice-tile-active")
                        for sk, sw_w in shell_switches.items():
                            sw_w.set_active(bool(cur.get(sk, False)))
                        _apply_hub_theme_css(cur)
                    finally:
                        _shell_prefs_syncing[0] = False

                def _set_theme(val: str) -> None:
                    apply_shell_ui_pref("color_scheme", val)
                    _refresh_appearance_panel()

                def _set_accent(val: str) -> None:
                    apply_shell_ui_pref("accent-palette", val)
                    _refresh_appearance_panel()

                def _set_text_tone(val: str) -> None:
                    apply_shell_ui_pref("text-tone", val)
                    _refresh_appearance_panel()

                def _set_bar(val: str) -> None:
                    apply_shell_ui_pref("bar-style", val)
                    _refresh_appearance_panel()

                def _set_bottom_bar(val: str) -> None:
                    apply_shell_ui_pref("bottom-bar-style", val)
                    _refresh_appearance_panel()

                btn_theme_dark.connect("clicked", lambda _b: _set_theme("prefer-dark"))
                btn_theme_light.connect("clicked", lambda _b: _set_theme("default"))
                for ak, abtn_w in accent_buttons.items():
                    abtn_w.connect("clicked", lambda _b, v=ak: _set_accent(v))
                for tk, tbtn_w in text_tone_buttons.items():
                    tbtn_w.connect("clicked", lambda _b, v=tk: _set_text_tone(v))
                btn_bar_pills.connect("clicked", lambda _b: _set_bar("floating-pills"))
                btn_bar_solid.connect("clicked", lambda _b: _set_bar("solid"))
                btn_bottom_capsule.connect("clicked", lambda _b: _set_bottom_bar("stage-capsule"))
                btn_bottom_rail.connect("clicked", lambda _b: _set_bottom_bar("focus-rail"))
                btn_bottom_classic.connect("clicked", lambda _b: _set_bottom_bar("classic-dock"))
                _refresh_appearance_panel()

                def focus_appearance_section() -> None:
                    if settings_section_cb[0] is not None:
                        settings_section_cb[0]("appearance")
                    _refresh_appearance_panel()

                ui_hooks["focus_appearance"] = focus_appearance_section

                settings_detail_stack = Gtk.Stack()
                settings_detail_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
                if hasattr(settings_detail_stack, "set_hhomogeneous"):
                    settings_detail_stack.set_hhomogeneous(False)
                if hasattr(settings_detail_stack, "set_vhomogeneous"):
                    settings_detail_stack.set_vhomogeneous(False)
                settings_detail_stack.set_vexpand(True)
                settings_detail_stack.set_hexpand(True)
                settings_detail_stack.add_named(ai_scroll, "ai")
                settings_detail_stack.add_named(app_ui_scroll, "appearance")
                settings_detail_stack.add_named(conn_scroll, "connected")
                settings_detail_stack.add_named(mem_set_scroll, "memory")
                settings_detail_stack.add_named(priv_scroll, "privacy")
                settings_detail_stack.add_named(recovery_scroll, "recovery")
                settings_detail_stack.add_named(sys_scroll, "system")
                settings_detail_stack.set_visible_child_name("ai")

                sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                sidebar_box.set_margin_top(14)
                sidebar_box.set_margin_bottom(14)
                sidebar_box.set_margin_start(10)
                sidebar_box.set_margin_end(10)

                sidebar_list = Gtk.ListBox()
                sidebar_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
                sidebar_list.add_css_class("navigation-sidebar")

                sidebar_items: list[tuple[str, str, str, Any]] = [
                    ("ai", tr("Trợ lý AI & Tài khoản"), "user-available-symbolic", None),
                    ("appearance", tr("Giao diện"), "preferences-desktop-appearance-symbolic", None),
                    ("connected", tr("Ứng dụng AI"), "network-workgroup-symbolic", conn_sidebar_badge),
                    ("memory", tr("Trí nhớ cá nhân"), "bookmark-new-symbolic", None),
                    ("privacy", tr("Quyền riêng tư"), "security-high-symbolic", None),
                    ("recovery", tr("Kiểm tra & khôi phục"), "document-revert-symbolic", recovery_sidebar_badge),
                    ("system", tr("Hệ thống & Quản trị"), "preferences-system-symbolic", None),
                ]
                sidebar_rows: dict[str, Any] = {}
                sidebar_keys: list[str] = []
                for skey, slbl, sico, sbadge in sidebar_items:
                    lrow = Gtk.ListBoxRow()
                    rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                    rbox.add_css_class("nido-sidebar-row")
                    ico_w = Gtk.Image.new_from_icon_name(sico)
                    lbl_w = Gtk.Label(label=slbl, xalign=0.0, hexpand=True)
                    lbl_w.set_ellipsize(3)
                    rbox.append(ico_w)
                    rbox.append(lbl_w)
                    if sbadge is not None:
                        rbox.append(sbadge)
                    lrow.set_child(rbox)
                    sidebar_list.append(lrow)
                    sidebar_rows[skey] = lrow
                    sidebar_keys.append(skey)

                sidebar_scroll = Gtk.ScrolledWindow(vexpand=True)
                sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                sidebar_scroll.set_child(sidebar_list)
                sidebar_box.append(sidebar_scroll)

                settings_content_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, vexpand=True, hexpand=True)
                settings_compact_nav = Gtk.FlowBox()
                settings_compact_nav.set_selection_mode(Gtk.SelectionMode.NONE)
                settings_compact_nav.set_column_spacing(6)
                settings_compact_nav.set_row_spacing(6)
                settings_compact_nav.set_margin_top(10)
                settings_compact_nav.set_margin_bottom(4)
                settings_compact_nav.set_margin_start(16)
                settings_compact_nav.set_margin_end(16)
                settings_compact_nav.set_visible(False)
                settings_compact_btns: dict[str, Any] = {}
                for skey, slbl, _sico, _sbadge in sidebar_items:
                    cbtn = Gtk.Button(label=slbl)
                    cbtn.add_css_class("nido-cat-pill")
                    cbtn.connect("clicked", lambda _b, k=skey: _select_settings_section(k))
                    settings_compact_nav.append(cbtn)
                    settings_compact_btns[skey] = cbtn
                settings_content_wrap.append(_wrap_clamped(settings_compact_nav, max_width=760))
                settings_content_wrap.append(settings_detail_stack)

                use_split = hasattr(Adw, "NavigationSplitView") and hasattr(Adw, "NavigationPage")
                split_view_ref: list[Any] = [None]
                if use_split:
                    split_view = Adw.NavigationSplitView()
                    split_view.set_min_sidebar_width(204)
                    split_view.set_max_sidebar_width(228)
                    split_view.set_vexpand(True)
                    split_view.set_hexpand(True)
                    sp_page = Adw.NavigationPage.new(sidebar_box, tr("Cài đặt"))
                    ct_page = Adw.NavigationPage.new(settings_content_wrap, tr("Chi tiết"))
                    split_view.set_sidebar(sp_page)
                    split_view.set_content(ct_page)
                    split_view_ref[0] = split_view
                    if bp_narrow_ref[0] is not None and hasattr(bp_narrow_ref[0], "add_setter"):
                        try:
                            bp_narrow_ref[0].add_setter(split_view, "collapsed", True)
                            bp_narrow_ref[0].add_setter(settings_compact_nav, "visible", True)
                        except Exception:
                            pass
                    ai_box.append(split_view)
                else:
                    fallback_split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0, vexpand=True, hexpand=True)
                    sidebar_box.set_size_request(240, -1)
                    fallback_split.append(sidebar_box)
                    fallback_split.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
                    fallback_split.append(settings_content_wrap)
                    ai_box.append(fallback_split)

                def _sync_compact_settings_pills(active_key: str) -> None:
                    for k, btn_w in settings_compact_btns.items():
                        if k == active_key:
                            btn_w.add_css_class("nido-cat-pill-active")
                        else:
                            btn_w.remove_css_class("nido-cat-pill-active")

                def _select_settings_section(sec_key: str) -> None:
                    key = sec_key if sec_key in sidebar_rows else "ai"
                    target_row = sidebar_rows[key]
                    if sidebar_list.get_selected_row() is not target_row:
                        sidebar_list.select_row(target_row)
                    settings_detail_stack.set_visible_child_name(key)
                    _sync_compact_settings_pills(key)
                    if key == "connected":
                        _refresh_connected_apps_settings()
                    elif key == "memory":
                        _refresh_settings_mem()
                    elif key == "recovery":
                        _refresh_recovery_panel()
                    elif key == "appearance":
                        _refresh_appearance_panel()
                    if split_view_ref[0] is not None and split_view_ref[0].get_collapsed():
                        split_view_ref[0].set_show_content(True)

                def _on_sidebar_row_selected(_lb: Any, row: Any) -> None:
                    if row is None:
                        return
                    for skey, lrow in sidebar_rows.items():
                        if lrow is row:
                            settings_detail_stack.set_visible_child_name(skey)
                            _sync_compact_settings_pills(skey)
                            if skey == "connected":
                                _refresh_connected_apps_settings()
                            elif skey == "memory":
                                _refresh_settings_mem()
                            elif skey == "recovery":
                                _refresh_recovery_panel()
                            if split_view_ref[0] is not None and split_view_ref[0].get_collapsed():
                                split_view_ref[0].set_show_content(True)
                            break

                sidebar_list.connect("row-selected", _on_sidebar_row_selected)
                sidebar_list.select_row(sidebar_rows["ai"])
                _sync_compact_settings_pills("ai")

                def _on_settings_narrow(is_narrow: bool) -> None:
                    settings_compact_nav.set_visible(is_narrow)
                    if split_view_ref[0] is not None:
                        split_view_ref[0].set_collapsed(is_narrow)
                        split_view_ref[0].set_show_content(True)
                    else:
                        sidebar_box.set_visible(not is_narrow)

                _register_narrow_listener(_on_settings_narrow)
                settings_section_cb[0] = _select_settings_section
                ui_hooks["focus_settings_section"] = _select_settings_section
                ui_hooks["refresh_connected_settings"] = _refresh_connected_apps_settings
                page_hosts["settings"].set_child(ai_box)

                def on_master_ai_toggled(sw: Any, _pspec: Any) -> None:
                    if ai_master_guard[0]:
                        return
                    if backend.get_hub_locks().get("lockAiSettings"):
                        ai_master_guard[0] = True
                        sw.set_active(backend.is_ai_enabled())
                        ai_master_guard[0] = False
                        _add_toast(toast_overlay, "Cấu hình AI đang bị khóa theo chính sách tổ chức.")
                        return
                    want_on = bool(sw.get_active())

                    def worker() -> None:
                        if not want_on:
                            msg_t = backend.set_ai_enabled(False, restart_service=True)

                            def done_off() -> bool:
                                _add_toast(toast_overlay, msg_t[:150])
                                banner.set_title(
                                    tr("Trợ lý AI đang tắt trên NidoOS — bật công tắc bên dưới khi bạn muốn sử dụng.")
                                )
                                banner.set_revealed(True)
                                for ck in ("nidobox_ocr", "nidooffice_ai", "nidoagent"):
                                    if ck in cap_tiles:
                                        _, b_lbl, s_lbl, d_lbl, tile_w = cap_tiles[ck]
                                        _set_badge_state(b_lbl, "Đang tắt", False)
                                        s_lbl.set_text(tr("AI đang tắt"))
                                        off_msg = tr("Đã tắt trên NidoOS — bật lại Trợ lý AI ở mục trên khi cần.")
                                        d_lbl.set_text(off_msg)
                                        tile_w.set_tooltip_text(off_msg)
                                _apply_ai_sections_visibility(False)
                                _apply_assistant_tab_availability(False, False)
                                return False

                            _ui_idle(done_off)
                            return

                        fresh_agents = backend.probe_agent_accounts(persist=True)
                        fresh_nido = backend.get_nido_account_status(refresh_quota=False)
                        gate_now = evaluate_ai_onboarding_gate(True, fresh_agents, nido_account=fresh_nido)
                        if not gate_now["canComplete"]:
                            def open_gate() -> bool:
                                _apply_nido_account_main_ui(fresh_nido)
                                _enter_onboarding_view(
                                    initial_states=fresh_agents,
                                    initial_nido=fresh_nido,
                                    toast_msg=tr(
                                        "Vui lòng đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý "
                                        "(Google/Gemini, ChatGPT, Claude)."
                                    ),
                                )
                                return False

                            _ui_idle(open_gate)
                            return

                        msg_t = backend.set_ai_enabled(
                            True,
                            restart_service=True,
                            signed_in_providers=gate_now["signedInProviders"],
                        )

                        def done_on() -> bool:
                            _add_toast(toast_overlay, msg_t[:150])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(done_on)

                    threading.Thread(target=worker, daemon=True).start()

                ai_master_switch.connect("notify::active", on_master_ai_toggled)
                ui_hooks["apply_nido_account_main"] = _apply_nido_account_main_ui

                def _apply_settings_readiness(
                    ai_on_now: bool,
                    banner_line: str,
                    rep: dict[str, Any],
                    nido_acct: dict[str, Any],
                    states_map: dict[str, dict[str, Any]],
                    full_env: dict[str, str],
                ) -> None:
                    banner.set_title(
                        banner_line
                        if hasattr(banner, "set_use_markup")
                        else escape_markup(banner_line)
                    )
                    banner.set_revealed(not ai_on_now)
                    _apply_ai_sections_visibility(ai_on_now)
                    hw_row.set_subtitle(
                        f"{rep['hardwareLineVi']} · {rep['ollamaStatusVi']}"
                    )
                    for ck in ("nidobox_ocr", "nidooffice_ai", "nidoagent"):
                        c_info = rep["capabilities"][ck]
                        _, b_lbl, s_lbl, d_lbl, tile_w = cap_tiles[ck]
                        if not ai_on_now:
                            _set_badge_state(b_lbl, "Đang tắt", False)
                            s_lbl.set_text(tr("AI đang tắt"))
                            off_msg = tr("Đã tắt trên NidoOS — bật lại Trợ lý AI ở mục trên khi cần.")
                            d_lbl.set_text(off_msg)
                            tile_w.set_tooltip_text(off_msg)
                        else:
                            _set_badge_state(
                                b_lbl, c_info["badge"], bool(c_info.get("ready"))
                            )
                            s_lbl.set_text(str(c_info.get("summary") or c_info.get("detail") or ""))
                            d_lbl.set_text(str(c_info.get("detail") or ""))
                            tile_w.set_tooltip_text(str(c_info.get("detail") or ""))
                    _apply_nido_account_main_ui(nido_acct)
                    _apply_agent_rows_ui(states_map)
                    if not gemini_row.get_text() and full_env.get("GEMINI_API_KEY"):
                        gemini_row.set_text(full_env["GEMINI_API_KEY"])
                    if not openai_row.get_text() and full_env.get("OPENAI_API_KEY"):
                        openai_row.set_text(full_env["OPENAI_API_KEY"])
                    if not anthropic_row.get_text() and full_env.get("ANTHROPIC_API_KEY"):
                        anthropic_row.set_text(full_env["ANTHROPIC_API_KEY"])
                    p_kind = full_env.get("NIDOAI_PRIMARY_BACKEND", "gemini")
                    providers_now = get_providers()
                    p_idx = next((i for i, (k, _) in enumerate(providers_now) if k == p_kind), 0)
                    prov_row.set_selected(p_idx)
                    ol_info = rep["local"]["ollama"]
                    if ollama_status_row is not None:
                        ollama_status_row.set_subtitle(rep["ollamaStatusVi"])
                    if ollama_unload_btn is not None:
                        ollama_unload_btn.set_visible(bool(ol_info.get("running")))
                        ollama_unload_btn.set_sensitive(True)
                        ollama_unload_btn.set_label(tr("Giải phóng RAM"))
                    if ollama_install_btn is not None:
                        if ol_info.get("installed"):
                            ollama_install_btn.set_visible(False)
                        else:
                            ollama_install_btn.set_visible(True)
                            ollama_install_btn.set_label(tr("Cài AI ngoại tuyến"))
                            ollama_install_btn.set_sensitive(True)
                            ollama_install_btn.add_css_class("suggested-action")
                    installed_list = list(rep["local"].get("installedModels", []))
                    ollama_installed_cache.clear()
                    ollama_installed_cache.update(installed_list)
                    active_local_model = full_env.get("NIDOAI_LOCAL_MODEL", "").strip()
                    is_local_primary = p_kind == "local"
                    ollama_active_state["is_local_primary"] = is_local_primary
                    ollama_active_state["active_model"] = active_local_model
                    routing_now = _lazy_attr("describe_ai_routing_state")(
                        p_kind,
                        active_local_model,
                        rep["local"],
                        list(states_map.values()),
                        nido_account=nido_acct,
                        env_keys=full_env,
                    )
                    ai_routing_state.clear()
                    ai_routing_state.update(routing_now)
                    ai_routing_row.set_subtitle(routing_now["subtitle"])
                    ai_routing_btn.set_visible(routing_now["actionKind"] != "none")
                    ai_routing_btn.set_sensitive(True)
                    if routing_now["actionLabel"]:
                        ai_routing_btn.set_label(routing_now["actionLabel"])
                    if not ollama_row.get_text() and full_env.get("NIDOAI_LOCAL_BASE_URL"):
                        ollama_row.set_text(full_env["NIDOAI_LOCAL_BASE_URL"])
                    if not local_model_row.get_text() and active_local_model:
                        local_model_row.set_text(active_local_model)
                    for mid, mbadge, mbtn in ollama_model_btns:
                        is_pulled = any(
                            _is_model_match(m, mid) for m in ollama_installed_cache
                        )
                        is_active = is_local_primary and _is_model_match(
                            active_local_model, mid
                        )
                        mbadge.set_visible(is_active)
                        if is_active:
                            mbtn.set_label(tr("Ngưng dùng"))
                            mbtn.set_sensitive(True)
                            mbtn.remove_css_class("suggested-action")
                        else:
                            mbtn.set_label(tr("Kích hoạt") if is_pulled else tr("Tải & bật"))
                            mbtn.set_sensitive(True)
                            if is_pulled:
                                mbtn.add_css_class("suggested-action")
                            else:
                                mbtn.remove_css_class("suggested-action")
                    _rebuild_custom_ollama_rows(
                        installed_list, active_local_model, is_local_primary
                    )

                ui_hooks["apply_settings_readiness"] = _apply_settings_readiness

                def _sync_settings_from_onboarding(
                    ai_on: bool,
                    g_key: str,
                    o_key: str,
                    a_key: str,
                    prov_sel: int,
                    stats_on: bool | None = None,
                    crash_on: bool | None = None,
                ) -> None:
                    ai_master_guard[0] = True
                    try:
                        ai_master_switch.set_active(ai_on)
                    finally:
                        ai_master_guard[0] = False
                    if stats_on is not None or crash_on is not None:
                        privacy_guard[0] = True
                        try:
                            if stats_on is not None:
                                privacy_stats_switch.set_active(bool(stats_on))
                            if crash_on is not None:
                                privacy_crash_switch.set_active(bool(crash_on))
                        finally:
                            privacy_guard[0] = False
                    _apply_ai_sections_visibility(ai_on)
                    if g_key:
                        gemini_row.set_text(g_key)
                    if o_key:
                        openai_row.set_text(o_key)
                    if a_key:
                        anthropic_row.set_text(a_key)
                    prov_row.set_selected(prov_sel)

                ui_hooks["sync_settings_from_onboarding"] = _sync_settings_from_onboarding
                refresh_readiness_ui(
                    persist_agents=False,
                    ensure_gateway=(not onboarding_mode),
                )
                built_pages.add("settings")

            def _ensure_apps_built() -> None:
                if "apps" in built_pages:
                    return
                # --- Page 2: Software Center & Updates ---
                apps_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

                # Live Operation Progress Bar (revealed during install / remove / update / repair)
                op_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                op_box.set_margin_top(12)
                op_box.set_margin_bottom(6)
                op_box.set_margin_start(20)
                op_box.set_margin_end(20)
                op_box.set_visible(False)

                op_top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                op_status_lbl = Gtk.Label(label="", xalign=0.0, hexpand=True)
                op_status_lbl.set_ellipsize(3)  # Pango.EllipsizeMode.END
                op_cancel_btn = Gtk.Button(label=tr("Hủy"))
                op_repair_btn = Gtk.Button(label=tr("Sửa lỗi cài đặt"))
                op_repair_btn.add_css_class("destructive-action")
                op_repair_btn.set_visible(False)
                op_restart_btn = Gtk.Button(label=tr("Khởi động lại NidoHub"))
                op_restart_btn.add_css_class("suggested-action")
                op_restart_btn.set_visible(False)

                def _on_restart_hub(_b: Gtk.Button) -> None:
                    self._restart_requested = True
                    self._restart_page = "apps"
                    allow_close[0] = True
                    self.quit()

                op_restart_btn.connect("clicked", _on_restart_hub)
                op_top_row.append(op_status_lbl)
                op_top_row.append(op_cancel_btn)
                op_top_row.append(op_repair_btn)
                op_top_row.append(op_restart_btn)

                op_progress = Gtk.ProgressBar()
                op_box.append(op_top_row)
                op_box.append(op_progress)
                apps_outer.append(_wrap_clamped(op_box, max_width=860))

                # Search & Action Toolbar (aligned with the 860px card stack, wraps cleanly on narrow screens)
                apps_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                apps_ctrl.set_margin_top(14)
                apps_ctrl.set_margin_bottom(4)
                apps_ctrl.set_margin_start(20)
                apps_ctrl.set_margin_end(20)

                apps_search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, hexpand=True)
                search_entry = Gtk.SearchEntry(hexpand=True)
                search_entry.set_placeholder_text(tr("Tìm ứng dụng..."))
                search_entry.set_tooltip_text(tr("Nhập tên ứng dụng để lọc hoặc nhấn Enter để tìm trực tuyến"))
                cat_keys = list(_lazy_attr("CATEGORY_LABELS").keys())
                get_cat_lbl = _lazy_attr("get_category_label")
                selected_cat_ref = ["all"]
                apps_search_row.append(search_entry)

                apps_action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                refresh_updates_btn = Gtk.Button(
                    icon_name="view-refresh-symbolic",
                    tooltip_text=tr("Kiểm tra bản cập nhật mới"),
                )
                sys_update_btn = Gtk.Button(label=tr("Cập nhật tất cả"))
                sys_update_btn.add_css_class("suggested-action")
                if managed_locks_init.get("lockAppStore"):
                    sys_update_btn.set_sensitive(False)
                apps_action_row.append(refresh_updates_btn)
                apps_action_row.append(sys_update_btn)

                apps_ctrl.append(apps_search_row)
                apps_ctrl.append(apps_action_row)

                def _on_apps_ctrl_narrow(is_narrow: bool) -> None:
                    apps_ctrl.set_orientation(
                        Gtk.Orientation.VERTICAL if is_narrow else Gtk.Orientation.HORIZONTAL
                    )
                    apps_action_row.set_halign(Gtk.Align.END)

                _register_narrow_listener(_on_apps_ctrl_narrow)
                apps_outer.append(_wrap_clamped(apps_ctrl, max_width=860))

                # Horizontal category filter pill bar (single source of truth, aligned to 860px)
                cat_pills_box = Gtk.FlowBox()
                cat_pills_box.set_selection_mode(Gtk.SelectionMode.NONE)
                cat_pills_box.set_column_spacing(6)
                cat_pills_box.set_row_spacing(6)
                cat_pills_box.set_margin_top(6)
                cat_pills_box.set_margin_bottom(2)
                cat_pills_box.set_margin_start(20)
                cat_pills_box.set_margin_end(20)
                cat_pill_btns: dict[str, Any] = {}

                def _sync_cat_pills() -> None:
                    cur_cat = selected_cat_ref[0]
                    for ck, cbtn in cat_pill_btns.items():
                        if ck == cur_cat:
                            cbtn.add_css_class("nido-cat-pill-active")
                        else:
                            cbtn.remove_css_class("nido-cat-pill-active")

                for ck in cat_keys:
                    cpb = Gtk.Button(label=get_cat_lbl(ck))
                    cpb.add_css_class("nido-cat-pill")

                    def _on_cat_pill(_b: Gtk.Button, cat_k: str = ck) -> None:
                        selected_cat_ref[0] = cat_k
                        _sync_cat_pills()
                        render_app_rows(current_items)

                    cpb.connect("clicked", _on_cat_pill)
                    cat_pills_box.append(cpb)
                    cat_pill_btns[ck] = cpb
                _sync_cat_pills()
                apps_outer.append(_wrap_clamped(cat_pills_box, max_width=860))

                apps_scroll, apps_page = _make_scrolled_canvas(max_width=860)
                apps_outer.append(apps_scroll)

                # Horizontal 3-Tile Summary Strip at top of Apps page
                apps_summary_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                apps_summary_strip.set_homogeneous(True)

                def _make_apps_summary_tile(title_txt: str, badge_txt: str, sub_txt: str) -> tuple[Any, Any, Any]:
                    tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    tile.add_css_class("nido-status-tile")
                    hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    tl = Gtk.Label(label=tr(title_txt), xalign=0.0, hexpand=True)
                    tl.add_css_class("nido-status-title")
                    tl.set_ellipsize(3)
                    bl = Gtk.Label(label=tr(badge_txt))
                    bl.add_css_class("nido-status-badge")
                    bl.add_css_class("nido-badge-muted")
                    hrow.append(tl)
                    hrow.append(bl)
                    sl = Gtk.Label(label=tr(sub_txt), xalign=0.0, wrap=True)
                    sl.add_css_class("dim-label")
                    sl.add_css_class("caption")
                    tile.append(hrow)
                    tile.append(sl)
                    return tile, bl, sl

                tile_upd_w, tile_upd_badge, tile_upd_sub = _make_apps_summary_tile(
                    "Cập nhật hệ thống",
                    "Đang kiểm tra",
                    "Đang kiểm tra trạng thái bản mới nhất",
                )
                tile_apps_w, tile_apps_badge, tile_apps_sub = _make_apps_summary_tile(
                    "Ứng dụng trên máy",
                    "Sẵn sàng",
                    "Các công cụ tối ưu riêng cho NidoOS",
                )
                tile_prt_w, tile_prt_badge, tile_prt_sub = _make_apps_summary_tile(
                    "Máy in & Máy quét",
                    "Đang tìm",
                    "Tự nhận máy in USB và Wi-Fi",
                )
                apps_summary_strip.append(tile_upd_w)
                apps_summary_strip.append(tile_apps_w)
                apps_summary_strip.append(tile_prt_w)

                def _on_apps_strip_narrow(is_narrow: bool) -> None:
                    apps_summary_strip.set_orientation(
                        Gtk.Orientation.VERTICAL if is_narrow else Gtk.Orientation.HORIZONTAL
                    )
                    apps_summary_strip.set_homogeneous(not is_narrow)

                _register_narrow_listener(_on_apps_strip_narrow)
                apps_page.append(apps_summary_strip)

                pkg_file_cur = active_package_file[0]
                local_pkg_group = None
                local_pkg_install_btn = None
                local_pkg_meta: dict[str, Any] | None = None
                if pkg_file_cur is not None and pkg_file_cur.is_file():
                    if pkg_file_cur.suffix.lower() == ".deb":
                        try:
                            local_pkg_meta = backend.app_store.inspect_local_deb(pkg_file_cur)
                        except Exception as exc:
                            local_pkg_meta = {
                                "path": str(pkg_file_cur),
                                "package": pkg_file_cur.name,
                                "version": "",
                                "arch": "",
                                "summary": str(exc),
                                "invalid": True,
                            }
                        try:
                            sz_bytes = pkg_file_cur.stat().st_size
                            size_label = (
                                f"{sz_bytes / (1024 * 1024):.1f} MB"
                                if sz_bytes >= 1024 * 1024
                                else f"{max(1, sz_bytes // 1024)} KB"
                            )
                        except OSError:
                            size_label = ""
                        group_desc = (
                            tx(
                                f"Tệp đã mở: {pkg_file_cur.name} ({size_label})",
                                f"Opened file: {pkg_file_cur.name} ({size_label})",
                            )
                            if size_label
                            else tx(
                                f"Tệp đã mở: {pkg_file_cur.name}",
                                f"Opened file: {pkg_file_cur.name}",
                            )
                        )
                        local_pkg_group = _make_group(
                            title="Cài đặt ứng dụng từ tệp",
                            description=group_desc,
                        )
                        local_pkg_name = str(local_pkg_meta.get("package") or "")
                        local_pkg_arch = _lazy_attr("normalize_arch_name")(str(local_pkg_meta.get("arch") or ""))
                        local_pkg_arch_incompatible = bool(
                            local_pkg_arch
                            and local_pkg_arch != "all"
                            and local_pkg_arch != backend.app_store.host_arch
                        )
                        local_pkg_core_blocked = local_pkg_name in CORE_UNREPLACEABLE_LOCAL_PACKAGES
                        pkg_title = f"{local_pkg_meta['package']} {local_pkg_meta['version']}".strip()
                        local_summary = (
                            tx(
                                "Tệp cài đặt này không tương thích với dòng máy NidoOS hiện tại.",
                                "This installer is not compatible with this NidoOS device.",
                            )
                            if local_pkg_arch_incompatible
                            else (
                                tx(
                                    f"Không thể cài đặt: tệp này định thay thế thành phần hệ thống NidoOS ({local_pkg_name}).",
                                    f"Cannot install: this file attempts to replace a core NidoOS component ({local_pkg_name}).",
                                )
                                if local_pkg_core_blocked
                                else str(local_pkg_meta.get("summary") or str(pkg_file_cur))
                            )
                        )
                        local_row = _make_plain_row(
                            Adw.ActionRow(),
                            pkg_title,
                            local_summary,
                        )
                        local_pkg_install_btn = Gtk.Button(label=tr("Cài đặt"), valign=Gtk.Align.CENTER)
                        local_row.add_suffix(local_pkg_install_btn)
                        local_pkg_group.add(local_row)

                        local_guard_row = _make_plain_row(
                            Adw.ActionRow(),
                            "Kiểm tra độ an toàn",
                            "Đang kiểm tra mức độ tương thích với NidoOS...",
                        )
                        local_pkg_group.add(local_guard_row)

                        if local_pkg_meta.get("invalid") or local_pkg_arch_incompatible or local_pkg_core_blocked:
                            local_pkg_install_btn.set_sensitive(False)
                            local_pkg_install_btn.set_label(tr("Đã chặn"))
                            local_guard_row.set_title(tr("Đã chặn để bảo vệ hệ thống"))
                            local_guard_row.set_subtitle(local_summary)
                        else:
                            local_pkg_install_btn.set_sensitive(False)
                            local_pkg_install_btn.set_label(tr("Đang kiểm tra..."))

                            def _check_local_deb_safety_bg(
                                pf: Path = pkg_file_cur,
                                pname: str = local_pkg_name,
                                parch: str = str(local_pkg_meta.get("arch") or ""),
                                harch: str = backend.app_store.host_arch,
                                btn: Gtk.Button = local_pkg_install_btn,
                                grow: Any = local_guard_row,
                            ) -> None:
                                safety = evaluate_local_deb_safety(pf, pname, parch, harch)

                                def _apply_safety() -> bool:
                                    if safety["blocked"]:
                                        btn.set_sensitive(False)
                                        btn.set_label(tr("Đã chặn"))
                                        btn.remove_css_class("suggested-action")
                                        btn.remove_css_class("destructive-action")
                                        grow.set_title(tr("Đã chặn để bảo vệ hệ thống"))
                                        grow.set_subtitle(safety["reason"])
                                    else:
                                        btn.set_sensitive(True)
                                        btn.set_label(tr("Cài đặt"))
                                        if safety["isCoreOverride"]:
                                            btn.remove_css_class("suggested-action")
                                            btn.add_css_class("destructive-action")
                                            grow.set_title(tr("Cảnh báo thành phần hệ thống"))
                                        else:
                                            btn.remove_css_class("destructive-action")
                                            btn.add_css_class("suggested-action")
                                            grow.set_title(tr("Nguồn ngoài kho chính thức"))
                                        grow.set_subtitle(safety["notice"])
                                    return False

                                _ui_idle(_apply_safety)

                            threading.Thread(target=_check_local_deb_safety_bg, daemon=True).start()

                        apps_page.append(local_pkg_group)
                    elif pkg_file_cur.suffix.lower() == ".flatpakref":
                        local_pkg_group = _make_group(
                            title="Cài đặt ứng dụng từ tệp",
                            description=tx(
                                f"Tệp đã mở: {pkg_file_cur.name}",
                                f"Opened file: {pkg_file_cur.name}",
                            ),
                        )
                        local_row = _make_plain_row(
                            Adw.ActionRow(),
                            pkg_file_cur.stem,
                            "Cài đặt ứng dụng cho tài khoản hiện tại.",
                        )
                        local_pkg_install_btn = Gtk.Button(label=tr("Cài đặt"), valign=Gtk.Align.CENTER)
                        local_pkg_install_btn.add_css_class("suggested-action")
                        local_row.add_suffix(local_pkg_install_btn)
                        local_pkg_group.add(local_row)
                        apps_page.append(local_pkg_group)

                maint_group = _make_group()
                maint_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Cập nhật hệ thống NidoOS",
                    "Cập nhật tính năng mới, bản vá bảo mật và tối ưu hệ thống NidoOS.",
                )
                if hasattr(maint_expander, "set_expanded"):
                    maint_expander.set_expanded(False)
                maint_group.add(maint_expander)
                apps_page.append(maint_group)

                if hasattr(Gtk, "GestureClick"):
                    try:
                        upd_click = Gtk.GestureClick.new()
                        upd_click.connect(
                            "released",
                            lambda *_a: maint_expander.set_expanded(not maint_expander.get_expanded())
                            if hasattr(maint_expander, "set_expanded")
                            else None,
                        )
                        tile_upd_w.add_controller(upd_click)
                    except Exception:
                        pass

                def _make_flow_section(title_txt: str, desc_txt: str) -> tuple[Any, Any]:
                    sec = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                    hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    t_lbl = Gtk.Label(label=tr(title_txt), xalign=0.0)
                    t_lbl.add_css_class("heading")
                    d_lbl = Gtk.Label(label=tr(desc_txt), xalign=0.0, wrap=True)
                    d_lbl.add_css_class("dim-label")
                    d_lbl.add_css_class("caption")
                    hdr.append(t_lbl)
                    hdr.append(d_lbl)
                    sec.append(hdr)
                    fb = Gtk.FlowBox()
                    fb.set_selection_mode(Gtk.SelectionMode.NONE)
                    fb.set_min_children_per_line(2)
                    fb.set_max_children_per_line(2)
                    fb.set_homogeneous(True)
                    fb.set_column_spacing(10)
                    fb.set_row_spacing(10)

                    def _on_fb_narrow(is_narrow: bool, flow_w: Any = fb) -> None:
                        cols = 1 if is_narrow else 2
                        flow_w.set_min_children_per_line(cols)
                        flow_w.set_max_children_per_line(cols)

                    _register_narrow_listener(_on_fb_narrow)
                    sec.append(fb)
                    return sec, fb

                recommended_apps_group, recommended_apps_flow = _make_flow_section(
                    "Đề xuất cho NidoOS",
                    "Ứng dụng mở rộng từ hệ sinh thái Nido tích hợp sâu Trợ lý AI — tùy chọn cài thêm hoặc gỡ bỏ bất cứ lúc nào.",
                )
                apps_page.append(recommended_apps_group)

                apps_group, store_apps_flow = _make_flow_section(
                    "Kho ứng dụng",
                    "Ứng dụng cài thêm được kiểm duyệt và tương thích với thiết bị này.",
                )
                apps_page.append(apps_group)

                active_op: dict[str, Any] = {"handle": None}
                startup_hub_ver: list[str] = [backend.app_store.get_installed_deb_version("nido-hub")]
                rendered_maint_rows: list[Any] = []
                current_items: list[dict[str, Any]] = backend.load_catalog_items(include_arch_probe=False)

                def start_store_operation(
                    label: str,
                    fn: Any,
                    on_done: Any = None,
                ) -> None:
                    if backend.get_hub_locks().get("lockAppStore"):
                        _add_toast(toast_overlay, "Cài đặt và gỡ ứng dụng đã bị quản trị viên khóa.")
                        return
                    if active_op["handle"] is not None:
                        _add_toast(toast_overlay, "Đang có tác vụ cài đặt/cập nhật khác chạy.")
                        return
                    handle = _lazy_attr("OperationHandle")(label=label)
                    active_op["handle"] = handle
                    active_tasks["store"] = handle
                    op_box.set_visible(True)
                    op_repair_btn.set_visible(False)
                    op_restart_btn.set_visible(False)
                    op_cancel_btn.set_visible(True)
                    op_cancel_btn.set_sensitive(True)
                    op_progress.set_visible(True)
                    op_progress.set_fraction(0.05)
                    op_status_lbl.set_text(f"{label}...")

                    def on_prog(pct: int, msg: str, safe_cancel: bool) -> None:
                        def _ui() -> bool:
                            op_progress.set_fraction(max(0.0, min(1.0, pct / 100.0)))
                            op_status_lbl.set_text(msg)
                            op_cancel_btn.set_sensitive(safe_cancel)
                            return False

                        _ui_idle(_ui)

                    def worker() -> None:
                        before_ver = startup_hub_ver[0] or backend.app_store.get_installed_deb_version("nido-hub")
                        ok_op, msg_op, needs_repair = fn(handle, on_prog)
                        after_ver = backend.app_store.get_installed_deb_version("nido-hub") if ok_op else ""
                        hub_upgraded = bool(
                            ok_op and _lazy_attr("did_package_version_change")(before_ver, after_ver)
                        )

                        def _finish() -> bool:
                            active_op["handle"] = None
                            active_tasks["store"] = None
                            op_cancel_btn.set_visible(False)
                            op_progress.set_fraction(1.0 if ok_op else 0.0)
                            if ok_op and hub_upgraded:
                                op_box.set_visible(True)
                                op_progress.set_visible(False)
                                op_repair_btn.set_visible(False)
                                op_restart_btn.set_visible(True)
                                op_status_lbl.set_text(
                                    tx(
                                        f"NidoHub đã nâng cấp lên v{after_ver} — khởi động lại để dùng phiên bản mới.",
                                        f"NidoHub upgraded to v{after_ver} — restart to use the new version.",
                                    )
                                )
                                _add_toast(
                                    toast_overlay,
                                    tx(
                                        f"NidoHub đã nâng cấp lên v{after_ver} — bấm Khởi động lại NidoHub để tải giao diện mới.",
                                        f"NidoHub upgraded to v{after_ver} — click Restart NidoHub to load the new UI.",
                                    ),
                                )
                            else:
                                op_status_lbl.set_text(msg_op[:160])
                                op_repair_btn.set_visible(bool(needs_repair))
                                if ok_op:
                                    op_box.set_visible(False)
                                _add_toast(toast_overlay, msg_op[:140])
                            reload_catalog_view(search_entry.get_text(), online_search=False)
                            if ui_hooks.get("refresh_fleet") is not None:
                                ui_hooks["refresh_fleet"]()
                            if ui_hooks.get("refresh_dev_ide_tip") is not None:
                                ui_hooks["refresh_dev_ide_tip"]()
                            if on_done is not None:
                                on_done()
                            return False

                        _ui_idle(_finish)

                    threading.Thread(target=worker, daemon=True).start()

                def on_cancel_op(_b: Gtk.Button) -> None:
                    h = active_op["handle"]
                    if h is None:
                        return
                    ok_c, msg_c = h.cancel()
                    _add_toast(toast_overlay, msg_c)
                    if ok_c:
                        _b.set_sensitive(False)

                op_cancel_btn.connect("clicked", on_cancel_op)
                op_repair_btn.connect(
                    "clicked",
                    lambda _b: start_store_operation(
                        tr("Sửa lỗi cài đặt ứng dụng"),
                        lambda h, cb: backend.app_store.repair_apt(handle=h, on_progress=cb),
                    ),
                )
                refresh_updates_btn.connect(
                    "clicked",
                    lambda _b: start_store_operation(
                        tr("Kiểm tra bản cập nhật mới"),
                        lambda h, cb: backend.app_store.refresh_apt_index(handle=h, on_progress=cb),
                    ),
                )
                sys_update_btn.connect(
                    "clicked",
                    lambda _b: start_store_operation(
                        tr("Cập nhật tất cả hệ thống và ứng dụng"),
                        lambda h, cb: backend.app_store.upgrade_system(handle=h, on_progress=cb),
                    ),
                )
                if local_pkg_install_btn is not None and pkg_file_cur is not None:
                    if pkg_file_cur.suffix.lower() == ".deb":
                        local_pkg_install_btn.connect(
                            "clicked",
                            lambda _b, pf=pkg_file_cur: start_store_operation(
                                tx(f"Cài đặt {pf.name}", f"Install {pf.name}"),
                                lambda h, cb, p=pf: backend.app_store.install_local_deb(
                                    p, handle=h, on_progress=cb
                                ),
                            ),
                        )
                    elif pkg_file_cur.suffix.lower() == ".flatpakref":
                        local_pkg_install_btn.connect(
                            "clicked",
                            lambda _b, pf=pkg_file_cur: start_store_operation(
                                tx(f"Cài đặt {pf.name}", f"Install {pf.name}"),
                                lambda h, cb, p=pf: backend.app_store.install_flatpakref(
                                    p, handle=h, on_progress=cb
                                ),
                            ),
                        )

                def _build_app_card(item: dict[str, Any]) -> Any:
                    is_sys = bool(item.get("systemApp", item.get("source") == "nido-apt"))
                    is_prot = bool(item.get("protected") or is_sys)
                    is_inst = bool(item.get("installed"))
                    has_update = bool(is_inst and item.get("updateAvailable"))
                    upd_checked = bool(item.get("updateChecked", False))
                    inst_ver = str(item.get("installedVersion") or "").strip()
                    cand_ver = str(item.get("candidateVersion") or "").strip()

                    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                    card.add_css_class("nido-app-card")
                    card.set_hexpand(True)

                    top_r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    cat_icons = {
                        "nido": "applications-system-symbolic",
                        "office": "x-office-document-symbolic",
                        "internet": "web-browser-symbolic",
                        "media": "applications-multimedia-symbolic",
                        "dev": "utilities-terminal-symbolic",
                    }
                    ico = Gtk.Image.new_from_icon_name(cat_icons.get(str(item.get("category") or ""), "application-x-executable-symbolic"))
                    ico.set_pixel_size(20)
                    ico.add_css_class("dim-label")
                    top_r.append(ico)

                    title_lbl = Gtk.Label(label=str(item["name"]), xalign=0.0, hexpand=True)
                    title_lbl.add_css_class("nido-status-title")
                    title_lbl.set_ellipsize(3)
                    title_lbl.set_max_width_chars(24)
                    top_r.append(title_lbl)

                    if not is_inst:
                        st_txt, st_ok = tr("Chưa cài"), False
                    elif has_update:
                        st_txt, st_ok = (tx(f"Bản mới {cand_ver}", f"Update {cand_ver}") if cand_ver else tr("Có cập nhật")), False
                    else:
                        st_txt = tr("Đã mới nhất") if upd_checked else (f"v{inst_ver}" if inst_ver else tr("Đã cài"))
                        st_ok = True
                    st_pill = Gtk.Label(label=st_txt, valign=Gtk.Align.CENTER)
                    st_pill.add_css_class("nido-status-badge")
                    if not is_inst:
                        st_pill.add_css_class("nido-badge-muted")
                    elif has_update:
                        st_pill.add_css_class("nido-badge-warn")
                    else:
                        st_pill.add_css_class("nido-badge-ok" if st_ok else "nido-badge-muted")
                    top_r.append(st_pill)
                    card.append(top_r)

                    desc_raw = str(item.get("description") or "")
                    note_raw = str(item.get("archNote") or "").strip()
                    if (not is_inst) and note_raw and ("MB" in note_raw or "không" in note_raw.lower() or "not" in note_raw.lower()):
                        desc_txt = f"{desc_raw} ({note_raw})"
                    else:
                        desc_txt = desc_raw
                    desc_lbl = Gtk.Label(label=desc_txt, xalign=0.0, wrap=True, vexpand=True)
                    desc_lbl.add_css_class("dim-label")
                    desc_lbl.add_css_class("caption")
                    desc_lbl.set_max_width_chars(38)
                    if hasattr(desc_lbl, "set_lines"):
                        desc_lbl.set_lines(2)
                        desc_lbl.set_ellipsize(3)
                    desc_lbl.set_valign(Gtk.Align.START)
                    card.append(desc_lbl)

                    bot_r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    source_tag = tr("Đi kèm NidoOS") if is_sys else str(item.get("sourceLabel") or "")
                    src_lbl = Gtk.Label(label=source_tag, xalign=0.0, hexpand=True)
                    src_lbl.add_css_class("dim-label")
                    src_lbl.add_css_class("caption")
                    src_lbl.set_ellipsize(3)
                    bot_r.append(src_lbl)

                    btn_box_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    btn_box_row.set_valign(Gtk.Align.CENTER)

                    if not is_inst:
                        act_btn = Gtk.Button(label=tr("Cài đặt"))
                        act_btn.add_css_class("suggested-action")
                        act_btn.add_css_class("nido-chip-btn")
                        if managed_locks_init.get("lockAppStore"):
                            act_btn.set_sensitive(False)
                        act_btn.connect(
                            "clicked",
                            lambda _b, target=item: start_store_operation(
                                tx(f"Cài đặt {target['name']}", f"Install {target['name']}"),
                                lambda h, cb, t=target: backend.app_store.install_item(
                                    t, handle=h, on_progress=cb
                                ),
                            ),
                        )
                        btn_box_row.append(act_btn)
                    elif has_update:
                        upd_btn = Gtk.Button(label=tr("Cập nhật"))
                        upd_btn.add_css_class("suggested-action")
                        upd_btn.add_css_class("nido-chip-btn")
                        upd_btn.connect(
                            "clicked",
                            lambda _b, target=item: start_store_operation(
                                tx(f"Cập nhật {target['name']}", f"Update {target['name']}"),
                                lambda h, cb, t=target: backend.app_store.install_item(
                                    t, handle=h, on_progress=cb
                                ),
                            ),
                        )
                        btn_box_row.append(upd_btn)

                    if is_inst and item.get("id") == "nido-fleet-agent":
                        open_fleet_btn = Gtk.Button(label=tr("Mở"))
                        open_fleet_btn.add_css_class("nido-chip-btn")
                        open_fleet_btn.connect("clicked", lambda _b: open_fleet_management())
                        btn_box_row.append(open_fleet_btn)
                    elif is_inst:
                        launch_spec = _resolve_launch_command(item)
                        if launch_spec is not None:
                            l_kind, l_args = launch_spec
                            open_app_btn = Gtk.Button(label=tr("Mở"))
                            open_app_btn.add_css_class("nido-chip-btn")

                            def _on_open_installed_app(
                                _b: Gtk.Button,
                                kind_v: str = l_kind,
                                args_v: list[str] = l_args,
                                app_name: str = str(item.get("name") or ""),
                            ) -> None:
                                ok_l = (
                                    backend.open_external_url(args_v[0])
                                    if kind_v == "url"
                                    else _spawn_detached(args_v)
                                )
                                if ok_l:
                                    _add_toast(
                                        toast_overlay,
                                        tx(f"Đang mở {app_name}...", f"Launching {app_name}..."),
                                    )
                                else:
                                    _add_toast(
                                        toast_overlay,
                                        tx(
                                            f"Không thể khởi chạy {app_name}.",
                                            f"Could not launch {app_name}.",
                                        ),
                                    )

                            open_app_btn.connect("clicked", _on_open_installed_app)
                            btn_box_row.append(open_app_btn)

                    if is_inst and not is_prot:
                        rem_btn = Gtk.Button(label=tr("Gỡ"))
                        rem_btn.add_css_class("nido-chip-btn")
                        if managed_locks_init.get("lockAppStore"):
                            rem_btn.set_sensitive(False)
                        rem_btn.connect(
                            "clicked",
                            lambda _b, target=item: start_store_operation(
                                tx(f"Gỡ {target['name']}", f"Remove {target['name']}"),
                                lambda h, cb, t=target: backend.app_store.remove_item(
                                    t, handle=h, on_progress=cb
                                ),
                            ),
                        )
                        btn_box_row.append(rem_btn)

                    homepage_url = str(item.get("homepageUrl") or "").strip()
                    if homepage_url.startswith("https://"):
                        web_btn = Gtk.Button(label=tr("Trang chủ"))
                        web_btn.add_css_class("flat")
                        web_btn.add_css_class("nido-chip-btn")
                        web_btn.set_tooltip_text(homepage_url)
                        web_btn.connect(
                            "clicked",
                            lambda _b, u=homepage_url: backend.open_external_url(u),
                        )
                        btn_box_row.append(web_btn)

                    bot_r.append(btn_box_row)
                    card.append(bot_r)
                    return card

                def render_app_rows(items_to_show: list[dict[str, Any]]) -> None:
                    for fb in (recommended_apps_flow, store_apps_flow):
                        while (ch := fb.get_first_child()) is not None:
                            fb.remove(ch)

                    selected_cat = selected_cat_ref[0]
                    q_low = search_entry.get_text().strip().lower()

                    _sys_only, store_only = _lazy_attr("split_system_and_store_items")(items_to_show)
                    has_recommended = any(
                        bool(it.get("recommended")) and (it.get("archSupported") is not False or it.get("installed"))
                        for it in store_only
                    )
                    if "recommended" in cat_pill_btns:
                        cat_pill_btns["recommended"].set_visible(has_recommended)
                    if selected_cat == "recommended" and not has_recommended:
                        selected_cat = "all"
                        selected_cat_ref[0] = "all"
                        _sync_cat_pills()
                    rec_cnt = 0
                    store_cnt = 0
                    inst_total = sum(1 for it in store_only if it.get("installed"))
                    tile_apps_badge.set_text(tx(f"{inst_total} đã cài", f"{inst_total} installed"))
                    for cls in ("nido-badge-ok", "nido-badge-muted"):
                        tile_apps_badge.remove_css_class(cls)
                    tile_apps_badge.add_css_class("nido-badge-ok" if inst_total else "nido-badge-muted")
                    tile_apps_sub.set_text(
                        tx(
                            f"Hiển thị {len(store_only)} ứng dụng cài thêm tương thích",
                            f"Showing {len(store_only)} compatible optional apps",
                        )
                    )

                    for item in store_only:
                        if item.get("archSupported") is False and not item.get("installed"):
                            continue
                        if selected_cat == "recommended":
                            if not item.get("recommended"):
                                continue
                        elif selected_cat != "all" and item.get("category") != selected_cat:
                            continue
                        if q_low:
                            hay = f"{item['name']} {item['description']} {' '.join(item.get('packages', []))} {item.get('flatpakId', '')}".lower()
                            if q_low not in hay:
                                continue

                        card = _build_app_card(item)
                        if item.get("recommended") and selected_cat in ("all", "recommended") and not q_low:
                            recommended_apps_flow.append(card)
                            rec_cnt += 1
                        else:
                            store_apps_flow.append(card)
                            store_cnt += 1

                    recommended_apps_group.set_visible(rec_cnt > 0)
                    apps_group.set_visible(selected_cat != "recommended" or store_cnt > 0)

                    if not rec_cnt and not store_cnt:
                        apps_group.set_visible(True)
                        empty_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                        empty_card.add_css_class("nido-app-card")
                        el1 = Gtk.Label(label=tr("Không tìm thấy ứng dụng tương thích"), xalign=0.0)
                        el1.add_css_class("nido-status-title")
                        el2 = Gtk.Label(label=tr("Thử từ khóa khác hoặc chọn danh mục Tất cả."), xalign=0.0, wrap=True)
                        el2.add_css_class("dim-label")
                        el2.add_css_class("caption")
                        empty_card.append(el1)
                        empty_card.append(el2)
                        store_apps_flow.append(empty_card)

                def _make_maint_pill(text: str, css_variant: str) -> Gtk.Label:
                    lbl = Gtk.Label(label=text, valign=Gtk.Align.CENTER)
                    lbl.add_css_class("nido-status-badge")
                    lbl.add_css_class(css_variant)
                    return lbl

                def render_maint_rows(
                    maint_status: dict[str, Any] | None,
                    buckets: dict[str, Any] | None,
                    system_items: list[dict[str, Any]] | None = None,
                ) -> None:
                    for old_mr in rendered_maint_rows:
                        maint_expander.remove(old_mr)
                    rendered_maint_rows.clear()

                    sys_list = list(system_items) if system_items is not None else _lazy_attr("split_system_and_store_items")(current_items)[0]
                    sys_statuses = _lazy_attr("build_system_app_update_statuses")(sys_list, buckets)
                    nido_updated_apps = [st for st in sys_statuses if st.get("updateAvailable")]

                    # 1. Unified NidoOS System Updates row
                    if buckets is None or not buckets.get("checked", True):
                        nido_sub = (
                            tr("Đang kiểm tra bản cập nhật hệ thống và ứng dụng NidoOS...")
                            if buckets is None
                            else tr("Chưa thể kiểm tra cập nhật NidoOS lúc này.")
                        )
                        nido_row = _make_plain_row(Adw.ActionRow(), "Toàn bộ hệ thống NidoOS", nido_sub)
                        nido_row.add_suffix(
                            _make_maint_pill(
                                tr("Đang kiểm tra") if buckets is None else tr("Chưa rõ"),
                                "nido-badge-muted",
                            )
                        )
                    else:
                        nido_pkgs = buckets.get("nido", [])
                        if nido_pkgs or nido_updated_apps:
                            upd_names = ", ".join(st["name"] for st in nido_updated_apps[:4])
                            nido_sub_txt = (
                                tx(
                                    f"Có bản cập nhật mới cho: {upd_names}.",
                                    f"Updates available for: {upd_names}.",
                                )
                                if upd_names
                                else tx(
                                    f"Có {len(nido_pkgs)} bản cập nhật mới cho NidoOS.",
                                    f"{len(nido_pkgs)} NidoOS updates available.",
                                )
                            )
                            nido_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Toàn bộ hệ thống NidoOS",
                                nido_sub_txt,
                            )
                            nido_btn = Gtk.Button(label=tr("Cập nhật NidoOS"), valign=Gtk.Align.CENTER)
                            nido_btn.add_css_class("suggested-action")
                            nido_btn.connect(
                                "clicked",
                                lambda _b: start_store_operation(
                                    tr("Cập nhật NidoOS"),
                                    lambda h, cb: backend.app_store.upgrade_scope("nido", handle=h, on_progress=cb),
                                ),
                            )
                            nido_row.add_suffix(nido_btn)
                        else:
                            nido_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Toàn bộ hệ thống NidoOS",
                                "Hệ thống và tất cả ứng dụng đi kèm NidoOS đều đang ở phiên bản mới nhất.",
                            )
                            nido_row.add_suffix(_make_maint_pill(tr("Đã mới nhất"), "nido-badge-ok"))
                    maint_expander.add_row(nido_row)
                    rendered_maint_rows.append(nido_row)

                    # 1b. Per-app protected NidoOS system components (updates + open only, NEVER removable)
                    for st in sys_statuses:
                        app_item = st["item"]
                        app_name = str(st["name"])
                        inst_v = str(st.get("installedVersion") or "").strip()
                        cand_v = str(st.get("candidateVersion") or "").strip()
                        has_upd = bool(st.get("updateAvailable"))
                        if has_upd:
                            sub_txt = (
                                tx(
                                    f"Có bản mới: v{inst_v} → v{cand_v}",
                                    f"Update available: v{inst_v} → v{cand_v}",
                                )
                                if (inst_v and cand_v)
                                else tx(
                                    "Có bản cập nhật mới · đi kèm NidoOS.",
                                    "Update available · included with NidoOS.",
                                )
                            )
                        else:
                            ver_part = f" (v{inst_v})" if inst_v else ""
                            sub_txt = tx(
                                f"Đi kèm NidoOS{ver_part} · cập nhật cùng hệ thống.",
                                f"Included with NidoOS{ver_part} · updates with the OS.",
                            )
                        srow = _make_plain_row(Adw.ActionRow(), app_name, sub_txt)
                        sbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                        sbox.set_valign(Gtk.Align.CENTER)
                        if has_upd:
                            sbox.append(
                                _make_maint_pill(
                                    tx(f"Bản mới {cand_v}", f"Update {cand_v}") if cand_v else tr("Có cập nhật"),
                                    "nido-badge-warn",
                                )
                            )
                            u_btn = Gtk.Button(label=tr("Cập nhật"), valign=Gtk.Align.CENTER)
                            u_btn.add_css_class("suggested-action")
                            u_btn.connect(
                                "clicked",
                                lambda _b, target=app_item: start_store_operation(
                                    tx(f"Cập nhật {target['name']}", f"Update {target['name']}"),
                                    lambda h, cb, t=target: backend.app_store.install_item(
                                        t, handle=h, on_progress=cb
                                    ),
                                ),
                            )
                            sbox.append(u_btn)
                        else:
                            sbox.append(_make_maint_pill(tr("Đã mới nhất"), "nido-badge-ok"))
                            launch_spec = _resolve_launch_command(app_item)
                            if launch_spec is not None:
                                l_kind, l_args = launch_spec
                                o_btn = Gtk.Button(label=tr("Mở"), valign=Gtk.Align.CENTER)
                                o_btn.connect(
                                    "clicked",
                                    lambda _b, kv=l_kind, av=l_args, nm=app_name: (
                                        backend.open_external_url(av[0]) if kv == "url" else _spawn_detached(av)
                                    )
                                    and _add_toast(toast_overlay, tx(f"Đang mở {nm}...", f"Launching {nm}...")),
                                )
                                sbox.append(o_btn)
                        srow.add_suffix(sbox)
                        maint_expander.add_row(srow)
                        rendered_maint_rows.append(srow)

                    # 2. NidoOS security & core system updates
                    sec_auto = bool((maint_status or {}).get("securityUpdatesAuto"))
                    sec_note = (
                        tr("Tự động cập nhật bảo mật đang bật.")
                        if sec_auto
                        else tr("Tự động cập nhật bảo mật chưa bật.")
                    )
                    if buckets is None or not buckets.get("checked", True):
                        ub_sub = tx(
                            f"Đang kiểm tra bản vá bảo mật và cập nhật hệ thống NidoOS. {sec_note}",
                            f"Checking NidoOS security patches and system updates. {sec_note}",
                        )
                        ub_row = _make_plain_row(Adw.ActionRow(), "Bảo mật & nền tảng NidoOS", ub_sub)
                        ub_row.add_suffix(
                            _make_maint_pill(
                                tr("Đang kiểm tra") if buckets is None else tr("Chưa rõ"),
                                "nido-badge-muted",
                            )
                        )
                    else:
                        ub_sec = buckets.get("ubuntuSecurity", [])
                        ub_sys = buckets.get("ubuntuSystem", [])
                        n_sec = len(ub_sec)
                        n_sys = len(ub_sys)
                        if n_sec > 0 and n_sys > 0:
                            ub_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Bảo mật & nền tảng NidoOS",
                                tx(
                                    f"Có {n_sec} bản vá bảo mật và {n_sys} cập nhật hệ thống NidoOS mới. {sec_note}",
                                    f"{n_sec} NidoOS security patches and {n_sys} system updates available. {sec_note}",
                                ),
                            )
                            ub_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                            ub_btns.set_valign(Gtk.Align.CENTER)
                            sec_btn = Gtk.Button(label=tr("Cập nhật bảo mật"), valign=Gtk.Align.CENTER)
                            sec_btn.connect(
                                "clicked",
                                lambda _b: start_store_operation(
                                    tr("Cập nhật bảo mật NidoOS"),
                                    lambda h, cb: backend.app_store.upgrade_scope("security", handle=h, on_progress=cb),
                                ),
                            )
                            ub_btn = Gtk.Button(label=tr("Cập nhật hệ thống"), valign=Gtk.Align.CENTER)
                            ub_btn.connect(
                                "clicked",
                                lambda _b: start_store_operation(
                                    tr("Cập nhật bảo mật & nền tảng NidoOS"),
                                    lambda h, cb: backend.app_store.upgrade_scope("ubuntu", handle=h, on_progress=cb),
                                ),
                            )
                            ub_btns.append(sec_btn)
                            ub_btns.append(ub_btn)
                            ub_row.add_suffix(ub_btns)
                        elif n_sec > 0:
                            ub_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Bảo mật & nền tảng NidoOS",
                                tx(
                                    f"Có {n_sec} bản vá bảo mật NidoOS mới. {sec_note}",
                                    f"{n_sec} NidoOS security patches available. {sec_note}",
                                ),
                            )
                            sec_btn = Gtk.Button(label=tr("Cập nhật bảo mật"), valign=Gtk.Align.CENTER)
                            sec_btn.connect(
                                "clicked",
                                lambda _b: start_store_operation(
                                    tr("Cập nhật bảo mật NidoOS"),
                                    lambda h, cb: backend.app_store.upgrade_scope("security", handle=h, on_progress=cb),
                                ),
                            )
                            ub_row.add_suffix(sec_btn)
                        elif n_sys > 0:
                            ub_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Bảo mật & nền tảng NidoOS",
                                tx(
                                    f"Có {n_sys} cập nhật hệ thống NidoOS mới. {sec_note}",
                                    f"{n_sys} NidoOS system updates available. {sec_note}",
                                ),
                            )
                            ub_btn = Gtk.Button(label=tr("Cập nhật hệ thống"), valign=Gtk.Align.CENTER)
                            ub_btn.connect(
                                "clicked",
                                lambda _b: start_store_operation(
                                    tr("Cập nhật bảo mật & nền tảng NidoOS"),
                                    lambda h, cb: backend.app_store.upgrade_scope("ubuntu", handle=h, on_progress=cb),
                                ),
                            )
                            ub_row.add_suffix(ub_btn)
                        else:
                            ub_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Bảo mật & nền tảng NidoOS",
                                tx(
                                    f"Hệ thống và bảo mật NidoOS đã mới nhất. {sec_note}",
                                    f"NidoOS security and core system are up to date. {sec_note}",
                                ),
                            )
                            ub_row.add_suffix(_make_maint_pill(tr("Đã mới nhất"), "nido-badge-ok"))
                    maint_expander.add_row(ub_row)
                    rendered_maint_rows.append(ub_row)

                    # 3. Extra third-party apps (when available)
                    if buckets is not None:
                        n_extra = len(buckets.get("thirdPartyApt", [])) + len(buckets.get("flatpak", []))
                        if n_extra > 0:
                            extra_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Ứng dụng cài thêm",
                                tx(
                                    f"Có {n_extra} ứng dụng cài thêm có phiên bản mới.",
                                    f"{n_extra} third-party apps have updates available.",
                                ),
                            )
                            extra_btn = Gtk.Button(label=tr("Cập nhật tất cả"), valign=Gtk.Align.CENTER)
                            extra_btn.connect(
                                "clicked",
                                lambda _b: start_store_operation(
                                    tr("Cập nhật tất cả hệ thống và ứng dụng"),
                                    lambda h, cb: backend.app_store.upgrade_system(handle=h, on_progress=cb),
                                ),
                            )
                            extra_row.add_suffix(extra_btn)
                            maint_expander.add_row(extra_row)
                            rendered_maint_rows.append(extra_row)

                        if buckets.get("rebootRequired"):
                            rb_row = _make_plain_row(
                                Adw.ActionRow(),
                                "Cần khởi động lại máy",
                                "Bản cập nhật hệ thống quan trọng đã sẵn sàng và sẽ áp dụng sau khi khởi động lại máy.",
                            )
                            rb_row.add_suffix(_make_maint_pill(tr("Chờ khởi động lại"), "nido-badge-warn"))
                            maint_expander.add_row(rb_row)
                            rendered_maint_rows.append(rb_row)

                def reload_catalog_view(query: str = "", online_search: bool = False) -> None:
                    def worker() -> None:
                        ms = backend.app_store.probe_system_maintenance_status()
                        buckets = backend.app_store.probe_update_buckets()
                        maint_desc = tx(
                            "Cập nhật tính năng mới, bản vá bảo mật và tối ưu hệ thống NidoOS.",
                            "Install new NidoOS features, security patches, and system improvements.",
                        )
                        if online_search and query.strip():
                            fetched = backend.app_store.search_packages_native_first(
                                query.strip(), include_flathub=True
                            )
                        else:
                            fetched = backend.load_catalog_items(include_arch_probe=True)

                        def _apply() -> bool:
                            if hasattr(maint_expander, "set_subtitle"):
                                maint_expander.set_subtitle(escape_markup(maint_desc))
                            for cls in ("nido-badge-ok", "nido-badge-warn", "nido-badge-muted"):
                                tile_upd_badge.remove_css_class(cls)
                            if buckets is None or not buckets.get("checked", True):
                                tile_upd_badge.set_text(tr("Đang kiểm tra"))
                                tile_upd_badge.add_css_class("nido-badge-muted")
                                tile_upd_sub.set_text(tr("Đang kiểm tra bản mới trên hệ thống"))
                            else:
                                tot_upd = (
                                    len(buckets.get("nido", []))
                                    + len(buckets.get("ubuntuSecurity", []))
                                    + len(buckets.get("ubuntuSystem", []))
                                    + len(buckets.get("thirdPartyApt", []))
                                    + len(buckets.get("flatpak", []))
                                )
                                if tot_upd > 0:
                                    tile_upd_badge.set_text(tx(f"{tot_upd} bản mới", f"{tot_upd} updates"))
                                    tile_upd_badge.add_css_class("nido-badge-warn")
                                    tile_upd_sub.set_text(tr("Có bản cập nhật mới sẵn sàng cài đặt"))
                                else:
                                    tile_upd_badge.set_text(tr("Đã mới nhất"))
                                    tile_upd_badge.add_css_class("nido-badge-ok")
                                    tile_upd_sub.set_text(tr("Đang chạy bản ổn định mới nhất"))
                                if hasattr(maint_expander, "set_expanded"):
                                    maint_expander.set_expanded(
                                        tot_upd > 0 or bool(buckets.get("rebootRequired"))
                                    )

                            current_items[:] = fetched
                            sys_items_now, _store_items_now = _lazy_attr("split_system_and_store_items")(current_items)
                            if buckets is not None and buckets.get("checked", True):
                                _lazy_attr("write_update_status_cache")(
                                    _lazy_attr("build_system_app_update_statuses")(sys_items_now, buckets),
                                    buckets,
                                    home_dir=backend.home_dir,
                                )
                            render_maint_rows(ms, buckets, system_items=sys_items_now)
                            render_app_rows(current_items)
                            if ui_hooks.get("refresh_pa4_strip") is not None:
                                ui_hooks["refresh_pa4_strip"]()
                            if ui_hooks.get("refresh_connected_settings") is not None:
                                ui_hooks["refresh_connected_settings"]()
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=worker, daemon=True).start()

                render_maint_rows(None, None)
                render_app_rows(current_items)
                # Dynamically probe vendor & Flathub architecture compatibility in background
                reload_catalog_view("", online_search=False)

                search_entry.connect("search-changed", lambda _e: render_app_rows(current_items))
                search_entry.connect(
                    "activate",
                    lambda e: reload_catalog_view(e.get_text(), online_search=True),
                )

                # --- Printers & Drivers (Merged Group inside Apps) ---
                printers_group = _make_group(
                    title="Máy in & Trình điều khiển",
                    description="Tự nhận máy in USB và Wi-Fi hiện đại; chỉ tải thêm trình điều khiển khi dòng máy cần.",
                )
                printer_status_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Đang tìm máy in USB và mạng nội bộ...",
                    "Nhấn Làm mới sau khi cắm cáp USB hoặc bật Wi-Fi cho máy in.",
                )
                printer_refresh_btn = Gtk.Button(label=tr("Làm mới"), valign=Gtk.Align.CENTER)
                printer_sys_btn = Gtk.Button(label=tr("Cài đặt hệ thống"), valign=Gtk.Align.CENTER)
                printer_sys_btn.connect("clicked", _on_open_panel, "printers")
                p_hdr_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                p_hdr_btns.append(printer_refresh_btn)
                p_hdr_btns.append(printer_sys_btn)
                printer_status_row.add_suffix(p_hdr_btns)
                printers_group.add(printer_status_row)

                lan_printer_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Thêm máy in mạng văn phòng",
                    "Nhập địa chỉ IP của máy in hoặc máy photocopy trong mạng nội bộ.",
                )
                if hasattr(lan_printer_expander, "set_expanded"):
                    lan_printer_expander.set_expanded(False)

                lan_ip_row = _make_plain_row(Adw.EntryRow(), "Địa chỉ IP hoặc liên kết máy in (ví dụ: 192.168.1.50)")
                lan_printer_expander.add_row(lan_ip_row)

                adapter_models = _lazy_attr("get_universal_adapter_models")()
                adapter_keys = list(adapter_models.keys())
                adapter_labels = Gtk.StringList.new([adapter_models[k][0] for k in adapter_keys])
                lan_adapter_row = _make_plain_row(Adw.ComboRow(model=adapter_labels), "Kiểu máy in")
                lan_adapter_row.set_selected(0)
                lan_printer_expander.add_row(lan_adapter_row)

                lan_add_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Kết nối máy in mạng",
                    "Sử dụng trình điều khiển tiêu chuẩn có sẵn trên hệ thống.",
                )
                lan_add_btn = Gtk.Button(label=tr("Thêm máy in"), valign=Gtk.Align.CENTER)
                lan_add_btn.add_css_class("suggested-action")
                lan_add_row.add_suffix(lan_add_btn)
                lan_printer_expander.add_row(lan_add_row)
                printers_group.add(lan_printer_expander)

                printer_dynamic_rows: list[Any] = []
                lan_in_group = [True]

                def _refresh_printers_ui() -> None:
                    printer_refresh_btn.set_sensitive(False)

                    def worker() -> None:
                        detected = _lazy_attr("probe_printers")(host_arch=backend.app_store.host_arch)

                        def _apply() -> bool:
                            printer_refresh_btn.set_sensitive(True)
                            for old in printer_dynamic_rows:
                                printers_group.remove(old)
                            printer_dynamic_rows.clear()

                            for cls in ("nido-badge-ok", "nido-badge-warn", "nido-badge-muted"):
                                tile_prt_badge.remove_css_class(cls)
                            if not detected:
                                tile_prt_badge.set_text(tr("Chưa có"))
                                tile_prt_badge.add_css_class("nido-badge-muted")
                                tile_prt_sub.set_text(tr("Cắm USB hoặc thêm máy in mạng"))
                                printer_status_row.set_title(tr("Chưa tìm thấy máy in"))
                                printer_status_row.set_subtitle(
                                    tr("Cắm cáp USB hoặc mở mục Thêm máy in mạng văn phòng bên dưới.")
                                )
                                return False

                            tile_prt_badge.set_text(tx(f"{len(detected)} sẵn sàng", f"{len(detected)} ready"))
                            tile_prt_badge.add_css_class("nido-badge-ok")
                            tile_prt_sub.set_text(str(detected[0].name))
                            printer_status_row.set_title(
                                tx(f"Tìm thấy {len(detected)} máy in", f"Found {len(detected)} printer(s)")
                            )
                            printer_status_row.set_subtitle(
                                tr("Chọn Kết nối ngay hoặc cài trình điều khiển nếu máy yêu cầu.")
                            )
                            if lan_in_group[0]:
                                printers_group.remove(lan_printer_expander)
                                lan_in_group[0] = False

                            for pr in detected:
                                sub_txt = f"{pr.adapter_label} — {pr.note_vi}"
                                p_row = _make_plain_row(Adw.ActionRow(), pr.name, sub_txt)
                                if pr.status == "needs-apt" and pr.recommended_packages:
                                    pkgs_list = list(pr.recommended_packages)
                                    act_b = Gtk.Button(label=tr("Cài trình điều khiển"), valign=Gtk.Align.CENTER)
                                    act_b.add_css_class("suggested-action")
                                    act_b.connect(
                                        "clicked",
                                        lambda _b, pl=pkgs_list, pname=pr.name: (
                                            start_store_operation(
                                                tx(f"Cài trình điều khiển {pname}", f"Install driver {pname}"),
                                                lambda h, cb, p=pl: backend.app_store._run_streaming_helper(
                                                    ["install-apt", *p], h, on_progress=cb
                                                ),
                                                on_done=_refresh_printers_ui,
                                            ),
                                        ),
                                    )
                                    p_row.add_suffix(act_b)
                                elif pr.status == "adapter-available" and pr.uri and pr.recommended_model:
                                    act_b = Gtk.Button(label=tr("Kết nối ngay"), valign=Gtk.Align.CENTER)
                                    act_b.add_css_class("suggested-action")
                                    q_default = "".join(c if c.isalnum() or c in "_-" else "_" for c in pr.name).strip("_") or "NidoPrinter"
                                    act_b.connect(
                                        "clicked",
                                        lambda _b, qn=q_default[:48], u=pr.uri, m=pr.recommended_model, pn=pr.name: (
                                            start_store_operation(
                                                tx(f"Kết nối máy in {pn}", f"Connect printer {pn}"),
                                                lambda h, cb, q=qn, uri_v=u, mod_v=m: backend.configure_printer(
                                                    q, uri_v, mod_v, handle=h, on_progress=cb
                                                ),
                                                on_done=_refresh_printers_ui,
                                            ),
                                        ),
                                    )
                                    p_row.add_suffix(act_b)
                                else:
                                    act_b = Gtk.Button(label=tr("Mở cài đặt"), valign=Gtk.Align.CENTER)
                                    act_b.connect("clicked", _on_open_panel, "printers")
                                    p_row.add_suffix(act_b)

                                printers_group.add(p_row)
                                printer_dynamic_rows.append(p_row)

                            printers_group.add(lan_printer_expander)
                            lan_in_group[0] = True
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_add_lan_printer(_btn: Gtk.Button) -> None:
                    host_val = lan_ip_row.get_text().strip()
                    idx = int(lan_adapter_row.get_selected())
                    akey = adapter_keys[idx] if 0 <= idx < len(adapter_keys) else "everywhere"
                    try:
                        qn, quri, qmod = _lazy_attr("build_network_printer_spec")(host_val, akey)
                    except ValueError as exc:
                        _add_toast(toast_overlay, str(exc))
                        return
                    start_store_operation(
                        tx(f"Thêm máy in {qn}", f"Add printer {qn}"),
                        lambda h, cb: backend.configure_printer(qn, quri, qmod, handle=h, on_progress=cb),
                        on_done=_refresh_printers_ui,
                    )

                printer_refresh_btn.connect("clicked", lambda _b: _refresh_printers_ui())
                lan_add_btn.connect("clicked", _on_add_lan_printer)

                hw_driver_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Trình điều khiển đồ họa & Wi-Fi",
                    "Đang kiểm tra phần cứng...",
                )
                hw_driver_btn = Gtk.Button(label=tr("Kiểm tra & cài"), valign=Gtk.Align.CENTER)
                hw_driver_row.add_suffix(hw_driver_btn)
                printers_group.add(hw_driver_row)

                def _refresh_hw_drivers_ui() -> None:
                    hw_driver_btn.set_sensitive(False)

                    def worker() -> None:
                        info = probe_hardware_drivers()

                        def _apply() -> bool:
                            hw_driver_btn.set_sensitive(True)
                            hw_driver_row.set_subtitle(info["summary"])
                            if info["needsInstall"]:
                                hw_driver_btn.set_label(tr("Cài trình điều khiển"))
                                hw_driver_btn.add_css_class("suggested-action")
                            else:
                                hw_driver_btn.set_label(tr("Kiểm tra & cài"))
                                hw_driver_btn.remove_css_class("suggested-action")
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=worker, daemon=True).start()

                hw_driver_btn.connect(
                    "clicked",
                    lambda _b: start_store_operation(
                        tr("Cài đặt trình điều khiển phần cứng"),
                        lambda h, cb: backend.install_hardware_drivers(handle=h, on_progress=cb),
                        on_done=_refresh_hw_drivers_ui,
                    ),
                )

                apps_page.append(printers_group)
                _refresh_printers_ui()
                _refresh_hw_drivers_ui()

                def _focus_store_category(cat_id: str, query: str = "") -> None:
                    search_entry.set_text(query)
                    if cat_id in cat_keys:
                        selected_cat_ref[0] = cat_id
                        _sync_cat_pills()
                    reload_catalog_view(query, online_search=False)

                def _focus_updates_section() -> None:
                    if hasattr(maint_expander, "set_expanded"):
                        maint_expander.set_expanded(True)
                    reload_catalog_view(search_entry.get_text(), online_search=False)

                ui_hooks["start_store_operation"] = start_store_operation
                ui_hooks["focus_store_category"] = _focus_store_category
                ui_hooks["focus_updates"] = _focus_updates_section
                page_hosts["apps"].set_child(apps_outer)
                built_pages.add("apps")

            def _ensure_assistant_built() -> None:
                if "assistant" in built_pages:
                    return

                def _clear_container(container: Any) -> None:
                    try:
                        cur_f = win.get_focus()
                        if cur_f is not None and hasattr(cur_f, "is_ancestor") and cur_f.is_ancestor(container):
                            win.set_focus(None)
                    except Exception:
                        pass
                    while True:
                        child = container.get_first_child()
                        if child is None:
                            break
                        container.remove(child)

                agent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                agent_box.set_margin_top(14)
                agent_box.set_margin_bottom(16)
                agent_box.set_margin_start(20)
                agent_box.set_margin_end(20)
                agent_box.set_vexpand(True)

                # --- Compact Top Sub-Mode Bar (adaptive for 740px & 1.25x scaling) ---
                top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                top_bar.set_hexpand(True)

                mode_switch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
                mode_switch_box.add_css_class("linked")
                mode_switch_box.set_halign(Gtk.Align.START)
                btn_mode_chat = Gtk.ToggleButton(label=tr("Trò chuyện"), active=True)
                btn_mode_auto = Gtk.ToggleButton(label=tr("Tự động hóa"))
                btn_mode_auto.set_group(btn_mode_chat)
                btn_mode_memory = Gtk.ToggleButton(label=tr("Trí nhớ cá nhân"))
                btn_mode_memory.set_group(btn_mode_chat)
                mode_switch_box.append(btn_mode_chat)
                mode_switch_box.append(btn_mode_auto)
                mode_switch_box.append(btn_mode_memory)
                top_bar.append(mode_switch_box)

                spacer_top = Gtk.Box(hexpand=True)
                top_bar.append(spacer_top)

                def _make_ellipsized_dd_factory(max_chars: int) -> Any:
                    factory = Gtk.SignalListItemFactory()

                    def _on_setup(_f: Any, list_item: Any) -> None:
                        lbl = Gtk.Label(
                            xalign=0.0,
                            ellipsize=Pango.EllipsizeMode.END,
                            max_width_chars=max_chars,
                        )
                        list_item.set_child(lbl)

                    def _on_bind(_f: Any, list_item: Any) -> None:
                        lbl = list_item.get_child()
                        item = list_item.get_item()
                        if lbl is not None and item is not None:
                            lbl.set_text(str(item.get_string() or ""))

                    factory.connect("setup", _on_setup)
                    factory.connect("bind", _on_bind)
                    return factory

                chat_top_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                session_ids: list[str] = []
                syncing_session_dd = [False]
                session_model = Gtk.StringList.new([tr("Cuộc trò chuyện mới")])
                session_dd = Gtk.DropDown(model=session_model)
                session_dd.set_factory(_make_ellipsized_dd_factory(22))
                session_dd.set_list_factory(_make_ellipsized_dd_factory(46))
                session_dd.set_size_request(140, -1)
                new_chat_btn = Gtk.Button(label=tr("Mới"))
                clear_hist_btn = Gtk.MenuButton(icon_name="user-trash-symbolic")
                clear_hist_btn.add_css_class("flat")
                clear_hist_btn.set_tooltip_text(tr("Xóa lịch sử trò chuyện"))
                clear_pop = Gtk.Popover()
                clear_pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                clear_pop_box.set_margin_top(6)
                clear_pop_box.set_margin_bottom(6)
                clear_pop_box.set_margin_start(6)
                clear_pop_box.set_margin_end(6)
                clear_cur_btn = Gtk.Button(label=tr("Xóa cuộc trò chuyện này"))
                clear_cur_btn.add_css_class("flat")
                clear_all_btn = Gtk.Button(label=tr("Xóa toàn bộ lịch sử"))
                clear_all_btn.add_css_class("flat")
                clear_all_btn.add_css_class("destructive-action")
                clear_pop_box.append(clear_cur_btn)
                clear_pop_box.append(clear_all_btn)
                clear_pop.set_child(clear_pop_box)
                clear_hist_btn.set_popover(clear_pop)
                source_pill_btn = Gtk.Button(label=tr("Đang kiểm tra..."))
                source_pill_btn.add_css_class("pill")
                source_pill_btn.add_css_class("nido-status-badge")
                source_pill_btn.add_css_class("nido-badge-muted")
                source_pill_btn.set_tooltip_text(tr("Mở Cài đặt AI để đổi mô hình hoặc tài khoản"))
                chat_top_controls.append(session_dd)
                chat_top_controls.append(new_chat_btn)
                chat_top_controls.append(clear_hist_btn)
                chat_top_controls.append(source_pill_btn)
                top_bar.append(chat_top_controls)

                auto_top_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                auto_top_controls.set_visible(False)
                add_rem_btn = Gtk.Button(label=tr("+ Nhắc việc"))
                add_rem_btn.add_css_class("pill")
                add_auto_btn = Gtk.Button(label=tr("+ Quy trình"))
                add_auto_btn.add_css_class("suggested-action")
                add_auto_btn.add_css_class("pill")
                auto_top_controls.append(add_rem_btn)
                auto_top_controls.append(add_auto_btn)
                top_bar.append(auto_top_controls)

                def _on_assistant_narrow(is_narrow: bool) -> None:
                    if is_narrow:
                        top_bar.set_orientation(Gtk.Orientation.VERTICAL)
                        top_bar.set_spacing(8)
                        spacer_top.set_visible(False)
                        chat_top_controls.set_hexpand(True)
                        session_dd.set_hexpand(True)
                        auto_top_controls.set_halign(Gtk.Align.START)
                    else:
                        top_bar.set_orientation(Gtk.Orientation.HORIZONTAL)
                        top_bar.set_spacing(10)
                        spacer_top.set_visible(True)
                        chat_top_controls.set_hexpand(False)
                        session_dd.set_hexpand(False)
                        auto_top_controls.set_halign(Gtk.Align.END)
                    if empty_ico_ref[0] is not None:
                        empty_ico_ref[0].set_visible(not is_narrow)

                empty_ico_ref: list[Any] = [None]
                _register_narrow_listener(_on_assistant_narrow)

                agent_box.append(top_bar)

                # --- Live Connected-Apps Capability Strip (PA4 Live State) ---
                pa4_strip_box = Gtk.FlowBox()
                pa4_strip_box.set_selection_mode(Gtk.SelectionMode.NONE)
                pa4_strip_box.set_column_spacing(6)
                pa4_strip_box.set_row_spacing(6)
                pa4_strip_box.set_halign(Gtk.Align.START)

                def _refresh_pa4_strip_ui() -> None:
                    def _worker() -> None:
                        entries = backend.get_kb_connected_apps()

                        def _apply() -> bool:
                            _clear_container(pa4_strip_box)
                            if not entries:
                                pa4_strip_box.set_visible(False)
                                return False
                            for ent in entries:
                                aid = str(ent.get("appId") or "")
                                lbl = str(ent.get("label") or aid)
                                ready = bool(ent.get("ready"))
                                setup_state = str(ent.get("setupState") or ("ready" if ready else "needs_install"))
                                if ready:
                                    pill_txt = f"{lbl} ✓"
                                elif setup_state == "needs_setup":
                                    pill_txt = f"{lbl} · {tr('Thiết lập')}"
                                else:
                                    pill_txt = f"{lbl} · {tr('Cài thêm')}"
                                pbtn = Gtk.Button(label=pill_txt)
                                pbtn.add_css_class("nido-pa4-pill")
                                pbtn.add_css_class("nido-pa4-pill-ok" if ready else "nido-pa4-pill-warn")
                                if ent.get("summary"):
                                    pbtn.set_tooltip_text(str(ent["summary"]))

                                def _on_pa4_pill(_b: Gtk.Button, target_ent: dict[str, Any] = ent) -> None:
                                    if target_ent.get("ready") or target_ent.get("setupState") == "needs_setup":
                                        _ensure_page_built("settings")
                                        stack.set_visible_child_name("settings")
                                        if ui_hooks.get("focus_settings_section") is not None:
                                            ui_hooks["focus_settings_section"]("connected")
                                    else:
                                        _ensure_page_built("apps")
                                        stack.set_visible_child_name("apps")
                                        if ui_hooks.get("focus_store_category") is not None:
                                            ui_hooks["focus_store_category"](
                                                str(target_ent.get("storeCategory") or "all"),
                                                str(target_ent.get("storeQuery") or ""),
                                            )

                                pbtn.connect("clicked", _on_pa4_pill)
                                pa4_strip_box.append(pbtn)
                            pa4_strip_box.set_visible(not btn_mode_auto.get_active() and not btn_mode_memory.get_active())
                            return False

                        _ui_idle(_apply)

                    threading.Thread(target=_worker, daemon=True).start()

                ui_hooks["refresh_pa4_strip"] = _refresh_pa4_strip_ui
                _refresh_pa4_strip_ui()
                agent_box.append(pa4_strip_box)
                submit_chat_cb: list[Any] = [None]

                # --- Slim Non-Blocking AI Gate Notice (local tools stay active even when AI is OFF) ---
                gate_group = _make_group()
                gate_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Chưa kết nối tài khoản AI",
                    "Tính toán, xem lịch, đặt nhắc việc, ghi chú và mở web vẫn hoạt động trực tiếp trên máy.",
                )
                gate_btn = Gtk.Button(label=tr("Mở Cài đặt"), valign=Gtk.Align.CENTER)
                gate_btn.add_css_class("suggested-action")
                gate_row.add_suffix(gate_btn)
                gate_group.add(gate_row)
                gate_group.set_visible(False)
                agent_box.append(gate_group)

                ui_hooks["refresh_dev_ide_tip"] = lambda: None

                def _on_agent_gate_clicked(_b: Any) -> None:
                    if not backend.is_ai_enabled():
                        _enter_onboarding_view()
                    else:
                        _ensure_settings_built()
                        stack.set_visible_child_name("settings")

                gate_btn.connect("clicked", _on_agent_gate_clicked)
                source_pill_btn.connect("clicked", _on_agent_gate_clicked)

                sub_stack = Gtk.Stack()
                sub_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
                sub_stack.set_vexpand(True)
                agent_box.append(sub_stack)

                # ================================================================
                # VIEW 1: TRÒ CHUYỆN (Single ScrolledWindow + Pinned Composer)
                # ================================================================
                chat_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                chat_page.set_vexpand(True)

                chat_scroll = Gtk.ScrolledWindow(vexpand=True)
                chat_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                messages_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                messages_box.set_margin_top(6)
                messages_box.set_margin_bottom(8)
                messages_box.set_margin_start(0)
                messages_box.set_margin_end(0)
                chat_scroll.set_child(messages_box)
                chat_page.append(chat_scroll)

                def _scroll_chat_bottom() -> bool:
                    try:
                        vadj = chat_scroll.get_vadjustment()
                        vadj.set_value(max(0.0, vadj.get_upper() - vadj.get_page_size()))
                    except Exception:
                        pass
                    return False

                # Composer state & attachments
                chat_busy = [False]
                sessions_store: dict[str, Any] = _lazy_attr("load_chat_sessions")(backend.home_dir)
                if not sessions_store.get("sessions"):
                    first_sess = _lazy_attr("create_chat_session")(backend.home_dir)
                    sessions_store = _lazy_attr("load_chat_sessions")(backend.home_dir)
                    active_session_id = [first_sess["id"]]
                else:
                    active_session_id = [
                        sessions_store.get("activeSessionId") or sessions_store["sessions"][0]["id"]
                    ]

                composer_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                composer_box.add_css_class("nido-composer-box")

                attach_chips_box = Gtk.FlowBox()
                attach_chips_box.set_selection_mode(Gtk.SelectionMode.NONE)
                attach_chips_box.set_row_spacing(4)
                attach_chips_box.set_column_spacing(6)
                attach_chips_box.set_visible(False)
                composer_box.append(attach_chips_box)

                comp_scroll = Gtk.ScrolledWindow()
                comp_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                if hasattr(comp_scroll, "set_min_content_height"):
                    comp_scroll.set_min_content_height(38)
                if hasattr(comp_scroll, "set_max_content_height"):
                    comp_scroll.set_max_content_height(110)
                if hasattr(comp_scroll, "set_propagate_natural_height"):
                    comp_scroll.set_propagate_natural_height(True)

                comp_tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
                comp_tv.add_css_class("nido-chat-tv")
                comp_tv.set_left_margin(6)
                comp_tv.set_right_margin(6)
                comp_tv.set_top_margin(4)
                comp_tv.set_bottom_margin(4)
                comp_buf = comp_tv.get_buffer()
                comp_scroll.set_child(comp_tv)
                composer_box.append(comp_scroll)

                comp_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                attach_btn = Gtk.Button()
                attach_btn.set_child(Adw.ButtonContent(icon_name="mail-attachment-symbolic", label=tr("Đính kèm")))
                attach_btn.set_tooltip_text(tr("Đính kèm tài liệu (.docx, .xlsx, .pdf, .md) hoặc ảnh"))
                attach_btn.add_css_class("flat")
                attach_btn.add_css_class("nido-chip-btn")
                paste_cb_btn = Gtk.Button(icon_name="edit-paste-symbolic")
                paste_cb_btn.set_tooltip_text(tr("Dán nội dung vừa sao chép vào ô nhập"))
                paste_cb_btn.add_css_class("flat")
                paste_cb_btn.add_css_class("nido-chip-btn")

                def _on_paste_cb(_b: Gtk.Button) -> None:
                    ok_cb, cb_txt = backend.read_clipboard_text()
                    if not ok_cb or not cb_txt.strip():
                        _add_toast(toast_overlay, "Bộ nhớ tạm hiện đang trống.")
                        return
                    start_i, end_i = comp_buf.get_bounds()
                    cur = comp_buf.get_text(start_i, end_i, False)
                    sep = "\n\n" if cur.strip() else ""
                    comp_buf.set_text(cur + sep + cb_txt.strip()[:4000])
                    _add_toast(toast_overlay, "Đã dán nội dung từ bộ nhớ tạm.")

                paste_cb_btn.connect("clicked", _on_paste_cb)
                hint_full = tr("Gợi ý: Nhắc tôi họp lúc 15:00 · Tìm tệp báo cáo · Ghi chú · Đính kèm ảnh để nhận diện chữ")
                hint_lbl = Gtk.Label(
                    label=tr("Enter gửi · Shift+Enter xuống dòng"),
                    xalign=0.0,
                    hexpand=True,
                )
                if hasattr(hint_lbl, "set_ellipsize"):
                    hint_lbl.set_ellipsize(3)
                hint_lbl.set_tooltip_text(hint_full)
                hint_lbl.add_css_class("dim-label")
                hint_lbl.add_css_class("caption")
                stop_chat_btn = Gtk.Button(label=tr("Dừng"))
                stop_chat_btn.add_css_class("destructive-action")
                stop_chat_btn.add_css_class("pill")
                stop_chat_btn.set_visible(False)
                send_btn = Gtk.Button(label=tr("Gửi"))
                send_btn.add_css_class("suggested-action")
                send_btn.add_css_class("pill")
                comp_bar.append(attach_btn)
                comp_bar.append(paste_cb_btn)
                comp_bar.append(hint_lbl)
                comp_bar.append(stop_chat_btn)
                comp_bar.append(send_btn)
                composer_box.append(comp_bar)

                chat_page.append(composer_box)
                sub_stack.add_named(chat_page, "chat")

                def _rebuild_attachment_chips() -> None:
                    _clear_container(attach_chips_box)
                    attach_chips_box.set_visible(bool(self.selected_files))
                    for idx, fpath in enumerate(list(self.selected_files)):
                        chip = Gtk.Button(label=f"{Path(fpath).name} ×")
                        chip.add_css_class("nido-chip-btn")
                        chip.set_tooltip_text(fpath)

                        def _rm(_b: Gtk.Button, pos: int = idx) -> None:
                            if 0 <= pos < len(self.selected_files):
                                self.selected_files.pop(pos)
                                _ui_idle(lambda: (_rebuild_attachment_chips(), False)[1])

                        chip.connect("clicked", _rm)
                        attach_chips_box.append(chip)

                def _get_active_session() -> dict[str, Any]:
                    for s in sessions_store.get("sessions", []):
                        if s.get("id") == active_session_id[0]:
                            return s
                    sess = _lazy_attr("create_chat_session")(backend.home_dir)
                    sessions_store.update(_lazy_attr("load_chat_sessions")(backend.home_dir))
                    active_session_id[0] = sess["id"]
                    return sess

                def _sync_session_dropdown() -> None:
                    sessions_store.update(_lazy_attr("load_chat_sessions")(backend.home_dir))
                    sess_list = list(sessions_store.get("sessions") or [])
                    if not sess_list:
                        created = _lazy_attr("create_chat_session")(backend.home_dir)
                        sessions_store.update(_lazy_attr("load_chat_sessions")(backend.home_dir))
                        sess_list = list(sessions_store.get("sessions") or [])
                        active_session_id[0] = created["id"]
                    session_ids.clear()
                    labels: list[str] = []
                    sel_idx = 0
                    for i, s in enumerate(sess_list):
                        session_ids.append(str(s["id"]))
                        labels.append(tr(str(s.get("title") or "Cuộc trò chuyện")))
                        if s["id"] == active_session_id[0]:
                            sel_idx = i
                    syncing_session_dd[0] = True
                    try:
                        session_model.splice(0, session_model.get_n_items(), labels)
                        session_dd.set_selected(sel_idx)
                    finally:
                        syncing_session_dd[0] = False

                def _run_action_card(act: dict[str, Any]) -> None:
                    kind = str(act.get("kind") or "")
                    path_str = str(act.get("path") or "")
                    if kind == "office_doc" and path_str:
                        if not _lazy_attr("open_in_nidooffice")(path_str):
                            _add_toast(
                                toast_overlay,
                                tx(f"Đã lưu tệp tại {path_str}", f"Saved file to {path_str}"),
                            )
                    elif kind == "open_file" and path_str:
                        if path_str.endswith((".docx", ".xlsx", ".pptx", ".pdf")):
                            _lazy_attr("open_in_nidooffice")(path_str)
                        else:
                            if not backend.open_local_path(path_str):
                                _add_toast(
                                    toast_overlay,
                                    tx(f"Đường dẫn: {path_str}", f"Path: {path_str}"),
                                )
                    elif kind == "open_note" and path_str:
                        if not backend.open_local_path(path_str):
                            _add_toast(
                                toast_overlay,
                                tx(f"Đã lưu ghi chú tại {path_str}", f"Saved note to {path_str}"),
                            )
                    elif kind == "open_folder" and path_str:
                        _lazy_attr("open_path_in_files")(path_str)
                    elif kind == "open_url":
                        _, msg_u = _lazy_attr("open_web_url")(str(act.get("url") or ""))
                        _add_toast(toast_overlay, msg_u)
                    elif kind == "open_settings_panel":
                        panel_id = str(act.get("panel") or "")
                        if panel_id:
                            _, msg_p = launch_settings_panel(panel_id)
                            _add_toast(toast_overlay, msg_p)
                    elif kind == "open_tab":
                        tab_id = str(act.get("tab") or "apps")
                        _ensure_page_built(tab_id)
                        stack.set_visible_child_name(tab_id)
                    elif kind == "unload_ollama":
                        def _wk_ul() -> None:
                            _, msg_u = backend.unload_local_models()
                            _ui_idle(lambda: (_add_toast(toast_overlay, msg_u), False)[1])

                        threading.Thread(target=_wk_ul, daemon=True).start()
                    elif kind == "open_app":
                        cmd_name = str(act.get("command") or "")
                        app_bin = shutil.which(cmd_name) if cmd_name else None
                        if app_bin:
                            _spawn_detached([app_bin])
                        else:
                            _add_toast(toast_overlay, tr("Không tìm thấy ứng dụng trên máy."))
                    elif kind == "open_store":
                        _ensure_page_built("apps")
                        stack.set_visible_child_name("apps")
                        if ui_hooks.get("focus_store_category") is not None:
                            ui_hooks["focus_store_category"](
                                str(act.get("category") or "all"),
                                str(act.get("query") or ""),
                            )
                    elif kind == "cancel_reminder":
                        rem_id = str(act.get("reminderId") or "")
                        if rem_id and _lazy_attr("cancel_reminder")(backend.home_dir, rem_id):
                            _add_toast(toast_overlay, "Đã hủy nhắc việc.")
                            if "refresh_automations" in ui_hooks:
                                ui_hooks["refresh_automations"]()

                def _append_action_cards(parent_box: Any, actions: list[dict[str, Any]]) -> None:
                    if not actions:
                        return
                    slot_acts = [a for a in actions if str(a.get("kind") or "") == "missing_slots"]
                    confirm_acts = [a for a in actions if str(a.get("kind") or "") == "pending_confirm"]
                    regular_acts = [
                        a for a in actions if str(a.get("kind") or "") not in {"pending_confirm", "missing_slots"}
                    ]

                    for sact in slot_acts[:1]:
                        sbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                        sbox.add_css_class("nido-slot-card")
                        sbox.set_margin_top(6)
                        stitle = Gtk.Label(
                            label=str(sact.get("title") or tr("Cần bổ sung vài thông tin trước khi thực hiện")),
                            xalign=0.0,
                            wrap=True,
                        )
                        stitle.add_css_class("heading")
                        sbox.append(stitle)

                        slot_entries: list[tuple[str, str, Any]] = []
                        for sl in list(sact.get("slots") or [])[:3]:
                            q_lbl = Gtk.Label(label=str(sl.get("question") or sl.get("name") or ""), xalign=0.0, wrap=True)
                            q_lbl.add_css_class("caption")
                            q_lbl.add_css_class("dim-label")
                            s_entry = Gtk.Entry()
                            s_entry.set_placeholder_text(tr("Nhập thông tin tại đây..."))
                            sbox.append(q_lbl)
                            sbox.append(s_entry)
                            slot_entries.append((str(sl.get("name") or ""), str(sl.get("question") or ""), s_entry))

                        s_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        s_bar.set_halign(Gtk.Align.START)
                        send_slots_btn = Gtk.Button(label=tr("Gửi thông tin"))
                        send_slots_btn.add_css_class("suggested-action")
                        send_slots_btn.add_css_class("nido-chip-btn")

                        def _on_submit_slots(_b: Gtk.Button, se: list[tuple[str, str, Any]] = slot_entries, act_id: str = str(sact.get("actionId") or "")) -> None:
                            parts = []
                            for nm, _q, ent in se:
                                val_s = ent.get_text().strip()
                                if val_s:
                                    parts.append(f"{nm}: {val_s}")
                            if not parts:
                                _add_toast(toast_overlay, tx("Vui lòng điền ít nhất một mục.", "Please fill at least one field."))
                                return
                            _b.set_sensitive(False)
                            follow_msg = tx("Bổ sung thông tin cho ", "Additional details for ") + act_id + ": " + "; ".join(parts)
                            if submit_chat_cb[0] is not None:
                                submit_chat_cb[0](follow_msg)

                        send_slots_btn.connect("clicked", _on_submit_slots)
                        s_bar.append(send_slots_btn)
                        sbox.append(s_bar)
                        parent_box.append(sbox)
                        GLib.idle_add(_scroll_chat_bottom)

                    for cact in confirm_acts[:2]:
                        cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                        cbox.add_css_class("nido-confirm-card")
                        cbox.set_margin_top(6)
                        ctitle = Gtk.Label(label=str(cact.get("title") or tr("Xác nhận thao tác")), xalign=0.0, wrap=True)
                        ctitle.add_css_class("heading")
                        csum = Gtk.Label(label=str(cact.get("summary") or ""), xalign=0.0, wrap=True)
                        csum.add_css_class("caption")
                        csum.add_css_class("dim-label")
                        cbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        cbar.set_halign(Gtk.Align.START)

                        ok_b = Gtk.Button(label=str(cact.get("confirmLabel") or tr("Xác nhận")))
                        ok_b.add_css_class("nido-chip-btn")
                        ok_b.add_css_class("destructive-action" if cact.get("destructive") else "suggested-action")
                        no_b = Gtk.Button(label=tr("Hủy"))
                        no_b.add_css_class("nido-chip-btn")
                        st_lbl = Gtk.Label(xalign=0.0, wrap=True)
                        st_lbl.add_css_class("caption")
                        st_lbl.set_visible(False)

                        tok = str(cact.get("token") or "")

                        def _on_confirm(_b: Gtk.Button, t: str = tok, ob: Any = ok_b, nb: Any = no_b, sl: Any = st_lbl, br: Any = cbar) -> None:
                            ob.set_sensitive(False)
                            nb.set_sensitive(False)
                            ob.set_label(tr("Đang thực hiện..."))

                            def _wk() -> None:
                                res_c = backend.confirm_pending_action(t)

                                def _dn() -> bool:
                                    ob.set_visible(False)
                                    nb.set_visible(False)
                                    plain_msg = _lazy_attr("render_markdown_to_plain")(str(res_c.get("message") or tr("Đã xử lý."))).strip()
                                    sl.set_text(plain_msg)
                                    sl.set_visible(True)
                                    if res_c.get("openTab"):
                                        tab_id = str(res_c["openTab"])
                                        _ensure_page_built(tab_id)
                                        stack.set_visible_child_name(tab_id)
                                    uid = str(res_c.get("undoId") or "")
                                    if uid:
                                        undo_b = Gtk.Button(label=tr("Hoàn tác"))
                                        undo_b.add_css_class("nido-chip-btn")

                                        def _on_undo(_ub: Gtk.Button, u: str = uid, ub_ref: Any = undo_b, sl2: Any = sl) -> None:
                                            ub_ref.set_sensitive(False)
                                            ur = backend.undo_organize_folder(u)

                                            def _apply_undo() -> bool:
                                                ub_ref.set_visible(False)
                                                undo_plain = _lazy_attr("render_markdown_to_plain")(str(ur.get("message") or tr("Đã hoàn tác."))).strip()
                                                sl2.set_text(undo_plain)
                                                _add_toast(toast_overlay, undo_plain)
                                                return False

                                            _ui_idle(_apply_undo)

                                        undo_b.connect("clicked", _on_undo)
                                        br.append(undo_b)
                                    _add_toast(toast_overlay, plain_msg)
                                    return False

                                _ui_idle(_dn)

                            threading.Thread(target=_wk, daemon=True).start()

                        def _on_cancel(_b: Gtk.Button, t: str = tok, ob: Any = ok_b, nb: Any = no_b, sl: Any = st_lbl) -> None:
                            backend.cancel_pending_action(t)

                            def _apply_cancel() -> bool:
                                ob.set_visible(False)
                                nb.set_visible(False)
                                sl.set_text(tr("Đã hủy thao tác này."))
                                sl.set_visible(True)
                                return False

                            _ui_idle(_apply_cancel)

                        ok_b.connect("clicked", _on_confirm)
                        no_b.connect("clicked", _on_cancel)
                        cbar.append(ok_b)
                        cbar.append(no_b)
                        cbar.append(st_lbl)
                        cbox.append(ctitle)
                        if str(cact.get("summary") or "").strip():
                            cbox.append(csum)
                        cbox.append(cbar)
                        parent_box.append(cbox)
                        GLib.idle_add(_scroll_chat_bottom)

                    if regular_acts:
                        cards_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                        cards_box.set_margin_top(6)
                        cards_box.set_halign(Gtk.Align.START)
                        for act in regular_acts[:4]:
                            kind = str(act.get("kind") or "")
                            lbl_txt = str(act.get("label") or tr("Mở"))
                            btn = Gtk.Button(label=lbl_txt)
                            btn.add_css_class("nido-chip-btn")
                            if kind == "office_doc":
                                btn.add_css_class("suggested-action")
                            btn.connect("clicked", lambda _b, a=act: _run_action_card(a))
                            cards_box.append(btn)
                            if kind in {"office_doc", "open_file"} and act.get("path"):
                                dir_btn = Gtk.Button(label=tr("Thư mục"))
                                dir_btn.add_css_class("nido-chip-btn")
                                dir_btn.connect(
                                    "clicked",
                                    lambda _b, p=act["path"]: _lazy_attr("open_path_in_files")(p),
                                )
                                cards_box.append(dir_btn)
                        parent_box.append(cards_box)

                def _add_message_bubble(
                    role: str,
                    text: str,
                    files: list[str] | None = None,
                    actions: list[dict[str, Any]] | None = None,
                ) -> dict[str, Any]:
                    row_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    row_wrap.set_hexpand(True)

                    if role == "user":
                        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                        bubble.add_css_class("nido-chat-user")
                        bubble.set_halign(Gtk.Align.END)
                        lbl = Gtk.Label(label=text, xalign=0.0, wrap=True, selectable=True)
                        lbl.set_max_width_chars(62)
                        bubble.append(lbl)
                        if files:
                            files_str = ", ".join(Path(f).name for f in files[:4])
                            f_lbl = Gtk.Label(
                                label=tx(f"Tệp: {files_str}", f"Files: {files_str}"),
                                xalign=0.0,
                                wrap=True,
                            )
                            f_lbl.add_css_class("dim-label")
                            f_lbl.add_css_class("caption")
                            bubble.append(f_lbl)
                        row_wrap.append(bubble)
                        messages_box.append(row_wrap)
                        _ui_idle(_scroll_chat_bottom)
                        return {"row": row_wrap}

                    bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    bubble.add_css_class("nido-chat-ai")
                    bubble.set_hexpand(True)

                    tv = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, cursor_visible=False)
                    tv.add_css_class("nido-chat-tv")
                    tv.set_hexpand(True)
                    tv.set_vexpand(False)
                    tv.set_valign(Gtk.Align.START)
                    tv.set_pixels_below_lines(3)
                    tbuf = tv.get_buffer()
                    disp_text = (
                        _lazy_attr("sanitize_assistant_display_text")(text)
                        if (role == "assistant" and text and text not in ("Đang suy nghĩ...", tr("Đang suy nghĩ...")))
                        else text
                    )
                    if disp_text:
                        _lazy_attr("render_markdown_to_gtk_buffer")(tbuf, disp_text)
                        _ui_idle(lambda _tv=tv: (_tv.queue_resize(), False)[1])
                    bubble.append(tv)

                    act_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                    _append_action_cards(act_slot, list(actions or []))
                    bubble.append(act_slot)

                    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    footer.set_halign(Gtk.Align.END)
                    footer.set_visible(bool(disp_text.strip()))
                    text_ref = [text]

                    copy_b = Gtk.Button(label=tr("Sao chép"))
                    copy_b.add_css_class("flat")
                    copy_b.add_css_class("nido-chip-btn")

                    def _on_copy(_b: Gtk.Button) -> None:
                        clean_src = _lazy_attr("sanitize_assistant_display_text")(text_ref[0])
                        plain = _lazy_attr("render_markdown_to_plain")(clean_src or text_ref[0]).strip()
                        if not plain:
                            return
                        try:
                            win.get_clipboard().set(plain)
                            _add_toast(toast_overlay, "Đã sao chép nội dung.")
                        except Exception:
                            pass

                    copy_b.connect("clicked", _on_copy)

                    word_b = Gtk.Button(label="Word")
                    word_b.set_tooltip_text(tr("Xuất thành tệp Word (.docx)"))
                    word_b.add_css_class("flat")
                    word_b.add_css_class("nido-chip-btn")
                    excel_b = Gtk.Button(label="Excel")
                    excel_b.set_tooltip_text(tr("Xuất thành bảng tính Excel (.xlsx)"))
                    excel_b.add_css_class("flat")
                    excel_b.add_css_class("nido-chip-btn")
                    slide_b = Gtk.Button(label="Slide")
                    slide_b.set_tooltip_text(tr("Xuất thành bài trình chiếu PowerPoint (.pptx)"))
                    slide_b.add_css_class("flat")
                    slide_b.add_css_class("nido-chip-btn")
                    pdf_b = Gtk.Button(label="PDF")
                    pdf_b.set_tooltip_text(tr("Xuất thành tài liệu PDF (.pdf)"))
                    pdf_b.add_css_class("flat")
                    pdf_b.add_css_class("nido-chip-btn")

                    def _on_export(_b: Gtk.Button, fmt: str) -> None:
                        raw_txt = text_ref[0]
                        sess_title = str(_get_active_session().get("title") or "")
                        sess_topic = _lazy_attr("extract_topic_from_user_prompt")(sess_title)
                        _b.set_sensitive(False)

                        def _run_export() -> None:
                            try:
                                res = backend.export_text_to_office(
                                    fmt,
                                    raw_txt,
                                    title="",
                                    open_app=True,
                                    fallback_title=sess_topic,
                                )
                            except Exception as exc:
                                res = {"ok": False, "error": str(exc)}

                            def _finish_export() -> bool:
                                _b.set_sensitive(True)
                                if res.get("ok"):
                                    fname = res["filename"]
                                    _add_toast(
                                        toast_overlay,
                                        tx(
                                            f"Đã tạo {fname} và mở NidoOffice.",
                                            f"Created {fname} and opened NidoOffice.",
                                        ),
                                    )
                                else:
                                    _add_toast(toast_overlay, str(res.get("error") or tr("Không thể xuất tệp.")))
                                return False

                            _ui_idle(_finish_export)

                        threading.Thread(target=_run_export, daemon=True).start()

                    word_b.connect("clicked", _on_export, "docx")
                    excel_b.connect("clicked", _on_export, "xlsx")
                    slide_b.connect("clicked", _on_export, "pptx")
                    pdf_b.connect("clicked", _on_export, "pdf")
                    can_export = should_show_office_export_buttons(text)
                    word_b.set_visible(can_export)
                    excel_b.set_visible(can_export)
                    slide_b.set_visible(can_export)
                    pdf_b.set_visible(can_export)

                    footer.append(copy_b)
                    footer.append(word_b)
                    footer.append(excel_b)
                    footer.append(slide_b)
                    footer.append(pdf_b)
                    bubble.append(footer)

                    row_wrap.append(bubble)
                    messages_box.append(row_wrap)
                    _ui_idle(_scroll_chat_bottom)
                    return {
                        "row": row_wrap,
                        "buffer": tbuf,
                        "action_slot": act_slot,
                        "footer": footer,
                        "word_btn": word_b,
                        "excel_btn": excel_b,
                        "slide_btn": slide_b,
                        "pdf_btn": pdf_b,
                        "text_ref": text_ref,
                    }

                session_visible_limits: dict[str, int] = {}

                def _sync_clear_hist_state() -> None:
                    sess_list_now = list(sessions_store.get("sessions") or [])
                    has_any = any(bool(s.get("messages")) for s in sess_list_now) or len(sess_list_now) > 1
                    clear_hist_btn.set_sensitive(bool(has_any and not chat_busy[0]))

                def _render_active_session_messages() -> None:
                    _clear_container(messages_box)
                    sess = _get_active_session()
                    sid_cur = str(sess.get("id") or "")
                    msgs = list(sess.get("messages") or [])
                    _sync_clear_hist_state()
                    if not msgs:
                        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                        empty_box.set_valign(Gtk.Align.CENTER)
                        empty_box.set_vexpand(True)
                        empty_box.set_margin_top(2)
                        empty_box.set_margin_bottom(4)

                        ico = Gtk.Image.new_from_icon_name("user-available-symbolic")
                        ico.set_pixel_size(28)
                        ico.add_css_class("dim-label")
                        ico.set_visible(not narrow_layout[0])
                        empty_ico_ref[0] = ico
                        ttl = Gtk.Label(label=tr("Bạn muốn làm gì hôm nay?"))
                        ttl.add_css_class("title-2")
                        sub = Gtk.Label(
                            label=tr("Hỏi AI, tạo Word/Excel, kiểm tra máy, sắp xếp tệp hoặc đặt nhắc việc."),
                            wrap=True,
                        )
                        sub.set_justify(Gtk.Justification.CENTER)
                        sub.add_css_class("dim-label")
                        empty_box.append(ico)
                        empty_box.append(ttl)
                        empty_box.append(sub)

                        starters_grid = Gtk.FlowBox()
                        starters_grid.set_max_children_per_line(2)
                        starters_grid.set_min_children_per_line(1)
                        starters_grid.set_row_spacing(5)
                        starters_grid.set_column_spacing(8)
                        starters_grid.set_selection_mode(Gtk.SelectionMode.NONE)
                        starters_grid.set_halign(Gtk.Align.CENTER)

                        starters = build_assistant_starters(backend.home_dir)
                        for s_title, s_prompt in starters:
                            sb = Gtk.Button(label=s_title)
                            sb.add_css_class("nido-starter-card")
                            sb.connect("clicked", lambda _b, p=s_prompt: _ui_idle(lambda: (_submit_prompt_text(p), False)[1]))
                            starters_grid.append(sb)
                        empty_box.append(starters_grid)
                        messages_box.append(empty_box)
                        return

                    default_vis = int(_lazy_attr("DEFAULT_VISIBLE_CHAT_MESSAGES"))
                    vis_limit = int(session_visible_limits.get(sid_cur, default_vis))
                    visible_msgs, hidden_count = _lazy_attr("slice_visible_chat_messages")(msgs, vis_limit)
                    if hidden_count > 0:
                        hist_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        hist_bar.set_halign(Gtk.Align.CENTER)
                        hist_bar.set_margin_bottom(4)
                        older_btn = Gtk.Button(
                            label=tx(
                                f"Hiển thị thêm {hidden_count} tin nhắn cũ hơn",
                                f"Show {hidden_count} older messages",
                            )
                        )
                        older_btn.add_css_class("pill")
                        older_btn.add_css_class("nido-chip-btn")

                        def _on_show_older(_b: Gtk.Button, sid_k: str = sid_cur, step: int = default_vis) -> None:
                            session_visible_limits[sid_k] = int(session_visible_limits.get(sid_k, step)) + step
                            _render_active_session_messages()

                        older_btn.connect("clicked", _on_show_older)
                        quick_clr_btn = Gtk.Button(label=tr("Xóa lịch sử"))
                        quick_clr_btn.add_css_class("flat")
                        quick_clr_btn.add_css_class("nido-chip-btn")
                        quick_clr_btn.connect("clicked", lambda _b: _on_clear_current_chat(_b))
                        hist_bar.append(older_btn)
                        hist_bar.append(quick_clr_btn)
                        messages_box.append(hist_bar)

                    for m in visible_msgs:
                        _add_message_bubble(
                            str(m.get("role") or "assistant"),
                            str(m.get("text") or ""),
                            files=list(m.get("files") or []),
                            actions=list(m.get("actions") or []),
                        )

                def _submit_prompt_text(override_text: str | None = None) -> None:
                    if chat_busy[0] or active_tasks.get("agent") is not None:
                        return
                    if override_text is not None:
                        prompt_txt = override_text.strip()
                    else:
                        start_it, end_it = comp_buf.get_bounds()
                        prompt_txt = comp_buf.get_text(start_it, end_it, False).strip()
                    chosen_files = list(self.selected_files)
                    if not prompt_txt and not chosen_files:
                        return
                    if not prompt_txt and chosen_files:
                        prompt_txt = tr("Tóm tắt nội dung và các điểm chính trong tệp đính kèm.")

                    if override_text is None:
                        comp_buf.set_text("")
                    self.selected_files = []
                    _rebuild_attachment_chips()

                    sess = _get_active_session()
                    prior_history = list(sess.get("messages") or [])
                    if not prior_history:
                        _clear_container(messages_box)

                    _lazy_attr("append_chat_message")(
                        backend.home_dir,
                        sess["id"],
                        "user",
                        prompt_txt,
                        files=chosen_files,
                    )
                    _sync_session_dropdown()
                    _add_message_bubble("user", prompt_txt, files=chosen_files)

                    ai_ui = _add_message_bubble("assistant", tr("Đang suy nghĩ..."), actions=[])
                    ai_ui["footer"].set_visible(False)

                    agent_handle = _lazy_attr("OperationHandle")(label="NidoAgent")
                    active_tasks["agent"] = agent_handle
                    chat_busy[0] = True
                    send_btn.set_sensitive(False)
                    clear_hist_btn.set_sensitive(False)
                    stop_chat_btn.set_visible(True)
                    stop_chat_btn.set_sensitive(True)

                    stream_state: dict[str, Any] = {"parts": [], "last_paint": 0.0}

                    def _on_chunk(chunk: str) -> None:
                        stream_state["parts"].append(chunk)
                        now_t = time.monotonic()
                        if now_t - stream_state["last_paint"] < 0.06:
                            return
                        stream_state["last_paint"] = now_t
                        raw_prev = "".join(stream_state["parts"])
                        st_prev = raw_prev.lstrip()
                        is_action_blob = st_prev.startswith('{"action"')
                        if not is_action_blob and st_prev.startswith("```") and "\n" in st_prev:
                            after_fence = st_prev.split("\n", 1)[1].lstrip()
                            is_action_blob = after_fence.startswith('{"action"')
                        finishing_msg = tr("Đang hoàn tất thao tác...")
                        if is_action_blob:
                            preview = tr("Đang xử lý nội dung và tạo tài liệu...")
                        else:
                            low_prev = raw_prev.lower()
                            cut_positions = [
                                low_prev.find(marker)
                                for marker in (
                                    "```nido-action",
                                    '```json\n{"action"',
                                    '```markdown\n{"action"',
                                    '\n{"action"',
                                )
                                if low_prev.find(marker) != -1
                            ]
                            if cut_positions:
                                preview = raw_prev[: min(cut_positions)].strip() or finishing_msg
                            else:
                                preview = raw_prev
                            if preview != finishing_msg:
                                st_p = preview.lstrip()
                                low_st_p = st_p.lower()
                                if (low_st_p.startswith("```markdown") or low_st_p.startswith("```md")) and "\n" in st_p:
                                    first_ln, rest_p = st_p.split("\n", 1)
                                    if first_ln.strip().lower() in {"```markdown", "```md"}:
                                        preview = rest_p.lstrip()

                        def _paint() -> bool:
                            ai_ui["buffer"].set_text(preview)
                            _scroll_chat_bottom()
                            return False

                        _ui_idle(_paint)

                    def _on_status(msg_s: str) -> None:
                        def _paint_s() -> bool:
                            ai_ui["buffer"].set_text(msg_s)
                            return False

                        _ui_idle(_paint_s)

                    def worker() -> None:
                        res = backend.run_assistant_chat_turn(
                            prompt_txt,
                            history=prior_history,
                            files=chosen_files,
                            handle=agent_handle,
                            on_chunk=_on_chunk,
                            on_status=_on_status,
                        )

                        def finish_turn() -> bool:
                            active_tasks["agent"] = None
                            chat_busy[0] = False
                            send_btn.set_sensitive(True)
                            stop_chat_btn.set_visible(False)
                            stop_chat_btn.set_sensitive(False)

                            final_reply = str(res.get("reply") or "").strip()
                            actions = list(res.get("actions") or [])
                            ai_ui["text_ref"][0] = final_reply
                            _lazy_attr("render_markdown_to_gtk_buffer")(ai_ui["buffer"], final_reply)
                            _clear_container(ai_ui["action_slot"])
                            _append_action_cards(ai_ui["action_slot"], actions)
                            can_export = should_show_office_export_buttons(
                                final_reply,
                                ok=bool(res.get("ok", True)),
                                tier=str(res.get("tier") or "ai"),
                            )
                            ai_ui["word_btn"].set_visible(can_export)
                            ai_ui["excel_btn"].set_visible(can_export)
                            ai_ui["slide_btn"].set_visible(can_export)
                            ai_ui["pdf_btn"].set_visible(can_export)
                            ai_ui["footer"].set_visible(bool(final_reply))

                            _lazy_attr("append_chat_message")(
                                backend.home_dir,
                                sess["id"],
                                "assistant",
                                final_reply,
                                actions=actions,
                            )
                            sessions_store.update(_lazy_attr("load_chat_sessions")(backend.home_dir))
                            _sync_clear_hist_state()
                            # Keep live chat display bounded so long conversations never clutter the view
                            live_msgs = list(_get_active_session().get("messages") or [])
                            default_vis = int(_lazy_attr("DEFAULT_VISIBLE_CHAT_MESSAGES"))
                            cur_vis = int(session_visible_limits.get(str(sess["id"]), default_vis))
                            if len(live_msgs) > cur_vis + 4:
                                _render_active_session_messages()
                            _scroll_chat_bottom()
                            return False

                        _ui_idle(finish_turn)

                    threading.Thread(target=worker, daemon=True).start()

                def _on_stop_chat(_b: Gtk.Button) -> None:
                    h = active_tasks.get("agent")
                    if h is not None:
                        h.cancel()
                        _b.set_sensitive(False)

                def _on_pick_files(_b: Gtk.Button) -> None:
                    dialog = Gtk.FileDialog(title=tr("Đính kèm tài liệu hoặc ảnh"))

                    def on_done(dlg: Any, res: Any) -> None:
                        try:
                            gfiles = dlg.open_multiple_finish(res)
                            paths = [gf.get_path() for gf in gfiles if gf.get_path()]
                            for p in paths:
                                if p not in self.selected_files:
                                    self.selected_files.append(p)
                            _rebuild_attachment_chips()
                        except Exception:
                            pass

                    dialog.open_multiple(win, None, on_done)

                def _on_new_chat(_b: Gtk.Button) -> None:
                    if chat_busy[0]:
                        return
                    sess = _lazy_attr("create_chat_session")(backend.home_dir)
                    active_session_id[0] = sess["id"]
                    session_visible_limits.pop(str(sess["id"]), None)
                    _sync_session_dropdown()
                    _render_active_session_messages()

                def _on_clear_current_chat(_b: Gtk.Button) -> None:
                    clear_pop.popdown()
                    if chat_busy[0]:
                        return
                    cur_sess = _get_active_session()
                    cur_id = str(cur_sess.get("id") or "")
                    sess_list_now = list(sessions_store.get("sessions") or [])
                    if not cur_sess.get("messages") and len(sess_list_now) <= 1:
                        _add_toast(toast_overlay, "Lịch sử trò chuyện đang trống.")
                        return
                    session_visible_limits.pop(cur_id, None)
                    if len(sess_list_now) > 1:
                        updated_store = _lazy_attr("delete_chat_session")(backend.home_dir, cur_id)
                        sessions_store.update(updated_store)
                        active_session_id[0] = str(updated_store.get("activeSessionId") or "")
                    else:
                        updated_store = _lazy_attr("clear_chat_session")(backend.home_dir, cur_id)
                        sessions_store.update(updated_store)
                    _sync_session_dropdown()
                    _render_active_session_messages()
                    _add_toast(toast_overlay, "Đã xóa cuộc trò chuyện.")

                def _on_clear_all_chats(_b: Gtk.Button) -> None:
                    clear_pop.popdown()
                    if chat_busy[0]:
                        return
                    updated_store = _lazy_attr("clear_all_chat_sessions")(backend.home_dir)
                    sessions_store.update(updated_store)
                    session_visible_limits.clear()
                    active_session_id[0] = str(updated_store.get("activeSessionId") or "")
                    _sync_session_dropdown()
                    _render_active_session_messages()
                    _add_toast(toast_overlay, "Đã xóa toàn bộ lịch sử trò chuyện.")

                def _on_session_changed(_dd: Any, _param: Any) -> None:
                    if syncing_session_dd[0] or chat_busy[0]:
                        return
                    idx = int(session_dd.get_selected())
                    if 0 <= idx < len(session_ids):
                        active_session_id[0] = session_ids[idx]
                        sessions_store["activeSessionId"] = active_session_id[0]
                        _lazy_attr("save_chat_sessions")(backend.home_dir, sessions_store)
                        _ui_idle(lambda: (_render_active_session_messages(), False)[1])

                key_ctrl = Gtk.EventControllerKey()

                def _on_comp_key(_ctrl: Any, keyval: int, _keycode: int, state: Any) -> bool:
                    is_enter = keyval in (Gdk.KEY_Return, getattr(Gdk, "KEY_KP_Enter", Gdk.KEY_Return))
                    if is_enter and not (state & Gdk.ModifierType.SHIFT_MASK):
                        _submit_prompt_text()
                        return True
                    return False

                key_ctrl.connect("key-pressed", _on_comp_key)
                comp_tv.add_controller(key_ctrl)

                attach_btn.connect("clicked", _on_pick_files)
                send_btn.connect("clicked", lambda _b: _submit_prompt_text())
                submit_chat_cb[0] = _submit_prompt_text
                stop_chat_btn.connect("clicked", _on_stop_chat)
                new_chat_btn.connect("clicked", _on_new_chat)
                clear_cur_btn.connect("clicked", _on_clear_current_chat)
                clear_all_btn.connect("clicked", _on_clear_all_chats)
                session_dd.connect("notify::selected", _on_session_changed)

                _sync_session_dropdown()
                _render_active_session_messages()

                # ================================================================
                # VIEW 2: TỰ ĐỘNG HÓA (Zero-RAM systemd timers & Folder watches)
                # ================================================================
                auto_scroll = Gtk.ScrolledWindow(vexpand=True)
                auto_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                auto_page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
                auto_page_box.set_margin_top(6)
                auto_page_box.set_margin_bottom(18)
                auto_scroll.set_child(auto_page_box)

                rem_group = _make_group(
                    title="Nhắc việc đang hẹn",
                    description="Đặt lịch để nhận thông báo đúng giờ.",
                )
                auto_group = _make_group(
                    title="Quy trình tự động",
                    description="Bật từng quy trình khi cần dùng. Khi tắt Trợ lý AI trong Cài đặt, mọi lịch chạy tự động đều tạm dừng.",
                )
                auto_page_box.append(rem_group)
                auto_page_box.append(auto_group)
                sub_stack.add_named(auto_scroll, "automation")

                rem_rows_list: list[Any] = []
                auto_rows_list: list[Any] = []

                def _open_logs_dialog(auto_id: str, title: str) -> None:
                    logs = [
                        x for x in _lazy_attr("load_automation_logs")(backend.home_dir)
                        if not auto_id or x.get("id") == auto_id
                    ][:12]
                    use_adw_dlg = hasattr(Adw, "Dialog")
                    dlg_title = tx(f"Nhật ký · {title}", f"Logs · {title}")
                    dlg = (
                        Adw.Dialog(title=dlg_title, content_width=480, content_height=360)
                        if use_adw_dlg
                        else Adw.Window(title=dlg_title, modal=True)
                    )
                    if not use_adw_dlg:
                        dlg.set_transient_for(win)
                        dlg.set_default_size(480, 360)
                    tb = Adw.ToolbarView()
                    tb.add_top_bar(Adw.HeaderBar())
                    sc, bd = _make_scrolled_canvas(max_width=460)
                    grp = _make_group(title="Lịch sử chạy gần đây")
                    if not logs:
                        grp.add(_make_plain_row(Adw.ActionRow(), "Chưa có lượt chạy nào", "Bấm 'Chạy ngay' để thử quy trình này."))
                    else:
                        for entry in logs:
                            st_icon = tr("Hoàn tất") if entry.get("ok") else tr("Lỗi")
                            at_str = str(entry.get("at") or "")[:19].replace("T", " ")
                            r = _make_plain_row(
                                Adw.ActionRow(),
                                f"{st_icon} · {at_str}",
                                str(entry.get("summary") or "")[:180],
                            )
                            out_p = str(entry.get("outputPath") or "")
                            if out_p and Path(out_p).is_file():
                                open_b = Gtk.Button(label=tr("Mở tệp"), valign=Gtk.Align.CENTER)
                                open_b.add_css_class("flat")
                                open_b.connect(
                                    "clicked",
                                    lambda _b, p=out_p: (
                                        _lazy_attr("open_in_nidooffice")(p)
                                        if p.endswith((".docx", ".xlsx"))
                                        else _lazy_attr("open_path_in_files")(p)
                                    ),
                                )
                                r.add_suffix(open_b)
                            grp.add(r)
                    bd.append(grp)
                    tb.set_content(sc)
                    if use_adw_dlg:
                        dlg.set_child(tb)
                        dlg.present(win)
                    else:
                        dlg.set_content(tb)
                        dlg.present()

                def _refresh_automations_ui() -> None:
                    try:
                        cur_f = win.get_focus()
                        if cur_f is not None and hasattr(cur_f, "is_ancestor") and (
                            cur_f.is_ancestor(rem_group) or cur_f.is_ancestor(auto_group)
                        ):
                            win.set_focus(None)
                    except Exception:
                        pass
                    for old_r in rem_rows_list:
                        rem_group.remove(old_r)
                    rem_rows_list.clear()
                    for old_a in auto_rows_list:
                        auto_group.remove(old_a)
                    auto_rows_list.clear()

                    rems = _lazy_attr("list_reminders")(backend.home_dir)
                    if not rems:
                        r0 = _make_plain_row(
                            Adw.ActionRow(),
                            "Chưa có nhắc việc nào đang hẹn",
                            "Gõ 'Nhắc tôi ... lúc 15:30' trong Trò chuyện hoặc bấm '+ Nhắc việc'.",
                        )
                        rem_group.add(r0)
                        rem_rows_list.append(r0)
                    else:
                        for rem in rems:
                            try:
                                dt_str = datetime.datetime.fromisoformat(str(rem.get("fireAt") or "")).strftime("%H:%M · %d/%m/%Y")
                            except ValueError:
                                dt_str = str(rem.get("fireAt") or "")
                            rr = _make_plain_row(Adw.ActionRow(), str(rem.get("title") or tr("Nhắc việc")), dt_str)
                            del_b = Gtk.Button(label=tr("Xóa"), valign=Gtk.Align.CENTER)
                            del_b.add_css_class("flat")
                            del_b.connect(
                                "clicked",
                                lambda _b, rid=str(rem["id"]): (
                                    _lazy_attr("cancel_reminder")(backend.home_dir, rid),
                                    _ui_idle(
                                        lambda: (
                                            _refresh_automations_ui(),
                                            _add_toast(toast_overlay, "Đã xóa nhắc việc."),
                                            False,
                                        )[2]
                                    ),
                                ),
                            )
                            rr.add_suffix(del_b)
                            rem_group.add(rr)
                            rem_rows_list.append(rr)

                    rules = _lazy_attr("list_automations")(backend.home_dir)
                    for rule in rules:
                        ttype = str(rule.get("triggerType") or "manual")
                        if ttype == "daily":
                            t_val = rule.get("triggerTime", "08:00")
                            sched_lbl = tx(f"Hằng ngày · {t_val}", f"Daily · {t_val}")
                        elif ttype == "weekly":
                            wd_val = format_weekday_vi(str(rule.get("triggerWeekday", "Fri")))
                            t_val = rule.get("triggerTime", "17:00")
                            sched_lbl = tx(
                                f"Hằng tuần ({wd_val}) · {t_val}",
                                f"Weekly ({wd_val}) · {t_val}",
                            )
                        elif ttype == "folder":
                            w_val = rule.get("watchPath") or _lazy_attr("default_ocr_watch_path")(backend.home_dir)
                            sched_lbl = tx(
                                f"Theo dõi thư mục · {w_val}",
                                f"Folder watch · {w_val}",
                            )
                        else:
                            sched_lbl = tr("Chạy thủ công")
                        desc = str(rule.get("description") or "").strip()
                        sub_txt = f"{sched_lbl} — {desc}" if desc else sched_lbl
                        ar = _make_plain_row(Adw.ActionRow(), str(rule.get("title") or rule["id"]), sub_txt)

                        run_now_b = Gtk.Button(label=tr("Chạy ngay"), valign=Gtk.Align.CENTER)
                        run_now_b.add_css_class("flat")

                        def _on_run_rule(_b: Gtk.Button, rid: str = str(rule["id"]), ttl: str = str(rule.get("title") or "")) -> None:
                            _b.set_sensitive(False)
                            _b.set_label(tr("Đang chạy..."))

                            def wk() -> None:
                                out_r = _lazy_attr("run_automation_by_id")(
                                    rid, backend.home_dir, backend.nidoai_dir
                                )

                                def dn() -> bool:
                                    _b.set_sensitive(True)
                                    _b.set_label(tr("Chạy ngay"))
                                    _add_toast(toast_overlay, f"{ttl}: {out_r.get('summary', '')[:120]}")
                                    return False

                                _ui_idle(dn)

                            threading.Thread(target=wk, daemon=True).start()

                        run_now_b.connect("clicked", _on_run_rule)

                        log_b = Gtk.Button(label=tr("Nhật ký"), valign=Gtk.Align.CENTER)
                        log_b.add_css_class("flat")
                        log_b.connect("clicked", lambda _b, rid=str(rule["id"]), ttl=str(rule.get("title") or ""): _open_logs_dialog(rid, ttl))

                        sw = Gtk.Switch(active=bool(rule.get("enabled", False)), valign=Gtk.Align.CENTER)
                        if managed_locks_init.get("lockAutomations"):
                            sw.set_active(False)
                            sw.set_sensitive(False)
                            run_now_b.set_sensitive(False)

                        def _on_toggle_rule(_s: Any, _p: Any, rid: str = str(rule["id"])) -> None:
                            _lazy_attr("toggle_automation")(backend.home_dir, rid, bool(_s.get_active()))

                        sw.connect("notify::active", _on_toggle_rule)

                        ar.add_suffix(run_now_b)
                        ar.add_suffix(log_b)
                        if not rule.get("builtin"):
                            rm_b = Gtk.Button(label=tr("Xóa"), valign=Gtk.Align.CENTER)
                            rm_b.add_css_class("flat")
                            rm_b.connect(
                                "clicked",
                                lambda _b, rid=str(rule["id"]): (
                                    _lazy_attr("delete_automation")(backend.home_dir, rid),
                                    _ui_idle(
                                        lambda: (
                                            _refresh_automations_ui(),
                                            _add_toast(toast_overlay, "Đã xóa quy trình."),
                                            False,
                                        )[2]
                                    ),
                                ),
                            )
                            ar.add_suffix(rm_b)
                        ar.add_suffix(sw)
                        auto_group.add(ar)
                        auto_rows_list.append(ar)

                ui_hooks["refresh_automations"] = _refresh_automations_ui

                def _open_new_reminder_dialog(_b: Any) -> None:
                    use_adw_dlg = hasattr(Adw, "Dialog")
                    dlg = (
                        Adw.Dialog(title=tr("Thêm nhắc việc"), content_width=420, content_height=340)
                        if use_adw_dlg
                        else Adw.Window(title=tr("Thêm nhắc việc"), modal=True)
                    )
                    if not use_adw_dlg:
                        dlg.set_transient_for(win)
                        dlg.set_default_size(420, 340)
                    tb = Adw.ToolbarView()
                    tb.add_top_bar(Adw.HeaderBar())
                    sc, bd = _make_scrolled_canvas(max_width=400)
                    grp = _make_group(title="Thông tin nhắc việc")
                    title_e = _make_plain_row(Adw.EntryRow(), "Nội dung")
                    when_e = _make_plain_row(Adw.EntryRow(), "Thời gian")
                    when_e.set_text(tr("sau 30 phút"))
                    cal_sw_row = _make_plain_row(Adw.SwitchRow(), "Thêm vào Lịch NidoOS", "Hiển thị trong ứng dụng Lịch của NidoOS")
                    cal_sw_row.set_active(True)
                    grp.add(title_e)
                    grp.add(when_e)
                    grp.add(cal_sw_row)
                    bd.append(grp)
                    err_l = Gtk.Label(xalign=0.0, wrap=True)
                    err_l.add_css_class("error")
                    err_l.set_visible(False)
                    bd.append(err_l)
                    bbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
                    c_btn = Gtk.Button(label=tr("Hủy"))
                    s_btn = Gtk.Button(label=tr("Lưu"))
                    s_btn.add_css_class("suggested-action")
                    s_btn.add_css_class("pill")
                    c_btn.connect("clicked", lambda _x: dlg.close())

                    def _save_rem(_x: Any) -> None:
                        dt, _ = _lazy_attr("parse_reminder_datetime")(when_e.get_text())
                        if dt is None:
                            err_l.set_text(
                                tr("Hãy nhập dạng: 'sau 30 phút', 'lúc 15:30', 'ngày mai 9h' hoặc 'YYYY-MM-DD HH:MM'.")
                            )
                            err_l.set_visible(True)
                            return
                        res = _lazy_attr("schedule_reminder")(
                            backend.home_dir,
                            title_e.get_text().strip() or tr("Nhắc việc"),
                            dt,
                            add_to_calendar=bool(cal_sw_row.get_active()),
                        )
                        dlg.close()
                        _refresh_automations_ui()
                        fmt_t = res["formattedTime"]
                        _add_toast(toast_overlay, tx(f"Đã hẹn lúc {fmt_t}", f"Scheduled for {fmt_t}"))

                    s_btn.connect("clicked", _save_rem)
                    bbar.append(c_btn)
                    bbar.append(s_btn)
                    bd.append(bbar)
                    tb.set_content(sc)
                    if use_adw_dlg:
                        dlg.set_child(tb)
                        dlg.present(win)
                    else:
                        dlg.set_content(tb)
                        dlg.present()

                def _open_new_automation_dialog(_b: Any) -> None:
                    use_adw_dlg = hasattr(Adw, "Dialog")
                    dlg = (
                        Adw.Dialog(title=tr("Tạo quy trình tự động"), content_width=460, content_height=480)
                        if use_adw_dlg
                        else Adw.Window(title=tr("Tạo quy trình tự động"), modal=True)
                    )
                    if not use_adw_dlg:
                        dlg.set_transient_for(win)
                        dlg.set_default_size(460, 480)
                    tb = Adw.ToolbarView()
                    tb.add_top_bar(Adw.HeaderBar())
                    sc, bd = _make_scrolled_canvas(max_width=440)
                    grp = _make_group(title="Cấu hình quy trình")
                    name_e = _make_plain_row(Adw.EntryRow(), "Tên quy trình")
                    triggers = [
                        ("manual", tr("Chạy thủ công")),
                        ("daily", tr("Hằng ngày")),
                        ("weekly", tr("Hằng tuần")),
                        ("folder", tr("Theo dõi thư mục")),
                    ]
                    trig_row = _make_plain_row(Adw.ComboRow(model=Gtk.StringList.new([t[1] for t in triggers])), "Kích hoạt")
                    time_e = _make_plain_row(Adw.EntryRow(), "Giờ chạy (HH:MM)")
                    time_e.set_text("08:30")
                    time_e.set_visible(False)
                    default_ocr_dir = _lazy_attr("default_ocr_watch_path")(backend.home_dir)
                    watch_e = _make_plain_row(Adw.EntryRow(), "Thư mục theo dõi")
                    watch_e.set_text(default_ocr_dir)
                    watch_e.set_visible(False)
                    prompt_e = _make_plain_row(Adw.EntryRow(), "Yêu cầu xử lý cho AI")
                    outs = [
                        ("notify", tr("Thông báo màn hình")),
                        ("note", tr("Lưu ghi chú (.md)")),
                        ("docx", tr("Xuất Word (.docx)")),
                        ("xlsx", tr("Xuất Excel (.xlsx)")),
                        ("pptx", tr("Xuất Slide (.pptx)")),
                        ("pdf", tr("Xuất PDF (.pdf)")),
                    ]
                    out_row = _make_plain_row(Adw.ComboRow(model=Gtk.StringList.new([o[1] for o in outs])), "Định dạng xuất")

                    def _sync_trig(*_a: Any) -> None:
                        tk = triggers[trig_row.get_selected()][0]
                        time_e.set_visible(tk in {"daily", "weekly"})
                        watch_e.set_visible(tk == "folder")

                    trig_row.connect("notify::selected", _sync_trig)
                    for row_w in (name_e, trig_row, time_e, watch_e, prompt_e, out_row):
                        grp.add(row_w)
                    bd.append(grp)

                    bbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
                    c_btn = Gtk.Button(label=tr("Hủy"))
                    s_btn = Gtk.Button(label=tr("Lưu & Bật"))
                    s_btn.add_css_class("suggested-action")
                    s_btn.add_css_class("pill")
                    c_btn.connect("clicked", lambda _x: dlg.close())

                    def _save_auto(_x: Any) -> None:
                        tk = triggers[trig_row.get_selected()][0]
                        ok_fmt = outs[out_row.get_selected()][0]
                        _lazy_attr("save_automation")(
                            backend.home_dir,
                            {
                                "title": name_e.get_text().strip() or tr("Quy trình mới"),
                                "triggerType": tk,
                                "triggerTime": time_e.get_text().strip() or "08:30",
                                "watchPath": watch_e.get_text().strip() or default_ocr_dir,
                                "prompt": prompt_e.get_text().strip() or name_e.get_text().strip(),
                                "outputMode": ok_fmt,
                                "enabled": True,
                            },
                        )
                        dlg.close()
                        _refresh_automations_ui()
                        _add_toast(toast_overlay, "Đã lưu quy trình tự động.")

                    s_btn.connect("clicked", _save_auto)
                    bbar.append(c_btn)
                    bbar.append(s_btn)
                    bd.append(bbar)
                    tb.set_content(sc)
                    if use_adw_dlg:
                        dlg.set_child(tb)
                        dlg.present(win)
                    else:
                        dlg.set_content(tb)
                        dlg.present()

                add_rem_btn.connect("clicked", _open_new_reminder_dialog)
                add_auto_btn.connect("clicked", _open_new_automation_dialog)
                if managed_locks_init.get("lockAutomations"):
                    add_auto_btn.set_sensitive(False)

                # ================================================================
                # VIEW 3: TRÍ NHỚ CÁ NHÂN (Kho B Non-Secret Preferences)
                # ================================================================
                mem_scroll, mem_canvas = _make_scrolled_canvas(max_width=860)
                mem_editor_w, _refresh_assistant_mem = _build_memory_editor_widget(toast_overlay)
                mem_canvas.append(mem_editor_w)
                sub_stack.add_named(mem_scroll, "memory")

                def _on_submode_toggled(*_a: Any) -> None:
                    is_auto = bool(btn_mode_auto.get_active())
                    is_mem = bool(btn_mode_memory.get_active())
                    target_sub = "automation" if is_auto else ("memory" if is_mem else "chat")
                    sub_stack.set_visible_child_name(target_sub)
                    chat_top_controls.set_visible(target_sub == "chat")
                    auto_top_controls.set_visible(is_auto)
                    pa4_strip_box.set_visible(target_sub == "chat" and bool(pa4_strip_box.get_first_child()))
                    if is_auto:
                        _refresh_automations_ui()
                    elif is_mem:
                        _refresh_assistant_mem()

                btn_mode_chat.connect("toggled", _on_submode_toggled)
                btn_mode_auto.connect("toggled", _on_submode_toggled)
                btn_mode_memory.connect("toggled", _on_submode_toggled)

                def _apply_assistant_tab_widgets(ai_on: bool, agent_ready: bool) -> None:
                    usable = bool(ai_on and agent_ready)
                    gate_group.set_visible(not usable)
                    if not ai_on:
                        gate_row.set_title(tr("Trợ lý AI đang tắt trên NidoOS"))
                        gate_row.set_subtitle(
                            tr("Tính toán, lịch, nhắc việc, ghi chú và mở web vẫn hoạt động bình thường. Bật AI để trò chuyện và tạo tài liệu thông minh.")
                        )
                        gate_btn.set_label(tr("Bật Trợ lý AI"))
                    elif not agent_ready:
                        gate_row.set_title(tr("Chưa đăng nhập tài khoản AI"))
                        gate_row.set_subtitle(
                            tr("Các tiện ích sẵn có vẫn hoạt động bình thường. Đăng nhập Tài khoản Nido, Google, ChatGPT hoặc bật AI ngoại tuyến để dùng Trợ lý AI.")
                        )
                        gate_btn.set_label(tr("Mở Cài đặt"))
                    pill_label, pill_level = backend.get_assistant_source_pill(ai_on=ai_on)
                    pill_detail = backend.get_assistant_source_detail(ai_on=ai_on)
                    source_pill_btn.set_label(pill_label)
                    source_pill_btn.set_tooltip_text(
                        tx(
                            f"{pill_detail} — Bấm để mở Cài đặt AI",
                            f"{pill_detail} — Click to open AI Settings",
                        )
                    )
                    for cls in ("nido-badge-ok", "nido-badge-warn", "nido-badge-muted"):
                        source_pill_btn.remove_css_class(cls)
                    source_pill_btn.add_css_class(f"nido-badge-{pill_level}")

                ui_hooks["apply_assistant_tab"] = _apply_assistant_tab_widgets
                if assistant_tab_state["ai_on"] is not None:
                    _apply_assistant_tab_widgets(
                        bool(assistant_tab_state["ai_on"]),
                        bool(assistant_tab_state["agent_ready"]),
                    )
                else:
                    ai_on_fast = backend.is_ai_enabled()
                    ready_fast = (
                        bool(backend.get_cached_ai_readiness_report()["capabilities"]["nidoagent"].get("ready"))
                        if ai_on_fast
                        else False
                    )
                    _apply_assistant_tab_widgets(ai_on_fast, ready_fast)
                    refresh_readiness_ui(
                        persist_agents=False,
                        ensure_gateway=(not onboarding_mode),
                    )

                agent_clamp = _wrap_clamped(agent_box, max_width=860)
                agent_clamp.set_vexpand(True)
                page_hosts["assistant"].set_child(agent_clamp)
                built_pages.add("assistant")

            def _ensure_onboarding_built() -> None:
                if "onboarding" in built_pages:
                    return
                # --- Dedicated Mandatory AI Onboarding Gate ---
                ob_toolbar = Adw.ToolbarView()
                ob_header = Adw.HeaderBar()
                ob_title = Adw.WindowTitle(
                    title=tr("Thiết lập Trợ lý AI"),
                    subtitle=tr("Bật hoặc tắt AI và kết nối ít nhất 1 tài khoản khi bật"),
                )
                ob_header.set_title_widget(ob_title)
                ob_toolbar.add_top_bar(ob_header)

                ob_toast_overlay = Adw.ToastOverlay()
                ob_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

                ob_banner = Adw.Banner()
                if hasattr(ob_banner, "set_use_markup"):
                    ob_banner.set_use_markup(False)
                ob_banner.set_revealed(False)
                ob_outer.append(ob_banner)

                ob_scroll, ob_page = _make_scrolled_canvas(max_width=760)
                ob_scroll.set_vexpand(True)

                # 3-step visual progress bar aligned inside 760px wizard
                ob_steps_box = Gtk.FlowBox()
                ob_steps_box.set_selection_mode(Gtk.SelectionMode.NONE)
                ob_steps_box.set_column_spacing(8)
                ob_steps_box.set_row_spacing(6)
                ob_steps_box.set_halign(Gtk.Align.CENTER)
                ob_step1 = Gtk.Label(label=tr("1. Bật Trợ lý AI"))
                ob_step2 = Gtk.Label(label=tr("2. Đăng nhập tài khoản"))
                ob_step3 = Gtk.Label(label=tr("3. Sẵn sàng sử dụng"))
                for st_w in (ob_step1, ob_step2, ob_step3):
                    st_w.add_css_class("nido-step-pill")
                    ob_steps_box.append(st_w)
                ob_page.append(ob_steps_box)

                # Compact visual First-Boot desktop preferences strip (Theme, Top Bar, Bottom Bar, SenBoard)
                ob_quick_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                ob_quick_wrap.add_css_class("nido-quick-pick-bar")
                ob_quick_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, homogeneous=True)
                _ob_init_prefs = read_shell_ui_prefs()

                def _make_ob_choices(
                    title_s: str,
                    options: list[tuple[str, str]],
                    initial_key: str,
                    on_pick: Any,
                ) -> Gtk.Box:
                    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                    lbl_t = Gtk.Label(label=tr(title_s), xalign=0.0)
                    lbl_t.add_css_class("dim-label")
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, homogeneous=True)
                    btns: list[tuple[str, Gtk.Button]] = []

                    def _choose(picked_key: str) -> None:
                        for opt_k, opt_b in btns:
                            if opt_k == picked_key:
                                opt_b.add_css_class("nido-cat-pill-active")
                            else:
                                opt_b.remove_css_class("nido-cat-pill-active")
                        on_pick(picked_key)

                    for opt_k, opt_lbl in options:
                        bw = Gtk.Button(label=tr(opt_lbl))
                        bw.add_css_class("nido-cat-pill")
                        if opt_k == initial_key:
                            bw.add_css_class("nido-cat-pill-active")
                        bw.connect("clicked", lambda _b, k=opt_k: _choose(k))
                        row.append(bw)
                        btns.append((opt_k, bw))
                    col.append(lbl_t)
                    col.append(row)
                    return col

                ob_quick_bar.append(
                    _make_ob_choices(
                        "Giao diện",
                        [("prefer-dark", "Tối"), ("default", "Sáng")],
                        "prefer-dark" if _ob_init_prefs["color_scheme"] == "prefer-dark" else "default",
                        lambda val: apply_shell_ui_pref("color_scheme", val),
                    )
                )
                ob_quick_bar.append(
                    _make_ob_choices(
                        "Thanh menu",
                        [("floating-pills", "Nổi"), ("solid", "Liền")],
                        "solid" if _ob_init_prefs["bar_style"] == "solid" else "floating-pills",
                        lambda val: apply_shell_ui_pref("bar-style", val),
                    )
                )
                ob_quick_bar.append(
                    _make_ob_choices(
                        "Thanh tác vụ dưới",
                        [("stage-capsule", "Viên nang"), ("focus-rail", "Dải mảnh"), ("classic-dock", "Dock gọn")],
                        _ob_init_prefs.get("bottom_bar_style", "stage-capsule"),
                        lambda val: apply_shell_ui_pref("bottom-bar-style", val),
                    )
                )
                ob_quick_wrap.append(ob_quick_bar)

                ob_ime_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, homogeneous=True)
                ob_lang_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                ob_lang_lbl = Gtk.Label(label=tr("SenBoard Global Keyboard"), xalign=0.0)
                ob_lang_lbl.add_css_class("dim-label")
                _ob_lang_labels = [f"{name} ({code.upper()})" for code, name in SENBOARD_LANG_OPTIONS]
                ob_lang_dd = Gtk.DropDown(model=Gtk.StringList.new(_ob_lang_labels))
                _init_lang = _ob_init_prefs.get("senboard_lang", "en")
                _init_lang_idx = next(
                    (i for i, (code, _) in enumerate(SENBOARD_LANG_OPTIONS) if code == _init_lang),
                    0,
                )
                ob_lang_dd.set_selected(_init_lang_idx)
                ob_lang_col.append(ob_lang_lbl)
                ob_lang_col.append(ob_lang_dd)
                ob_ime_row.append(ob_lang_col)

                ob_vi_mode_col = _make_ob_choices(
                    "Kiểu gõ tiếng Việt",
                    [("telex", "Telex"), ("vni", "VNI")],
                    "vni" if _ob_init_prefs["senboard_mode"] == "vni" else "telex",
                    lambda val: apply_shell_ui_pref("senboard_mode", val),
                )
                ob_vi_mode_col.set_visible(_init_lang == "vi")
                ob_ime_row.append(ob_vi_mode_col)

                def _on_ob_lang_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
                    idx = dd.get_selected()
                    if 0 <= idx < len(SENBOARD_LANG_OPTIONS):
                        code = SENBOARD_LANG_OPTIONS[idx][0]
                        apply_shell_ui_pref("senboard_lang", code)
                        ob_vi_mode_col.set_visible(code == "vi")

                ob_lang_dd.connect("notify::selected", _on_ob_lang_changed)
                ob_quick_wrap.append(ob_ime_row)
                ob_page.append(ob_quick_wrap)

                # Onboarding Group 0: AI ON / OFF switch
                ob_toggle_group = _make_group(
                    title="Trợ lý AI",
                    description="Bật để dùng trợ lý, hoặc tắt để dùng ngoại tuyến.",
                )
                ob_ai_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Bật Trợ lý AI",
                    "Yêu cầu đăng nhập 1 tài khoản khi bật",
                )
                ob_ai_switch.set_active(True if backend.is_onboarding_required() else backend.is_ai_enabled())
                ob_toggle_group.add(ob_ai_switch)

                # Onboarding Group 1: Mandatory Sign-In (visible when AI ON, 2x2 provider cards)
                ob_accounts_group = _make_group(
                    title="Kết nối tài khoản AI",
                    description=(
                        "Đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý bên dưới."
                    ),
                )
                ob_agent_cards: dict[str, tuple[Any, Gtk.Button, Any]] = {}
                ob_env = backend.load_env_file_only()
                ob_cur_prov = ob_env.get("NIDOAI_PRIMARY_BACKEND", "gemini")
                ob_providers = get_providers()
                ob_prov_idx = next((i for i, (k, _) in enumerate(ob_providers) if k == ob_cur_prov), 0)
                ob_init_report = backend.get_cached_ai_readiness_report()
                ob_init_states_list = list(ob_init_report.get("agents") or [])
                ob_init_states_map = {e["id"]: e for e in ob_init_states_list}
                ob_init_nido = ob_init_report.get("nidoAccount") or backend.get_nido_account_status(
                    refresh_quota=False
                )
                ob_latest_states: list[dict[str, Any]] = list(ob_init_states_list)
                ob_latest_nido: list[dict[str, Any]] = [dict(ob_init_nido)]

                ob_check_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Trạng thái kết nối",
                    "Đang kiểm tra tài khoản đã đăng nhập...",
                )
                ob_check_btn = Gtk.Button(label=tr("Kiểm tra lại"), valign=Gtk.Align.CENTER)
                ob_check_btn.add_css_class("flat")
                ob_check_row.add_suffix(ob_check_btn)
                ob_accounts_group.add(ob_check_row)

                ob_cards_flow = Gtk.FlowBox()
                ob_cards_flow.set_selection_mode(Gtk.SelectionMode.NONE)
                ob_cards_flow.set_min_children_per_line(2)
                ob_cards_flow.set_max_children_per_line(2)
                ob_cards_flow.set_homogeneous(True)
                ob_cards_flow.set_column_spacing(10)
                ob_cards_flow.set_row_spacing(10)
                ob_cards_flow.set_margin_top(6)

                def _on_ob_cards_narrow(is_narrow: bool) -> None:
                    cols = 1 if is_narrow else 2
                    ob_cards_flow.set_min_children_per_line(cols)
                    ob_cards_flow.set_max_children_per_line(cols)

                _register_narrow_listener(_on_ob_cards_narrow)

                def _make_ob_provider_card(title_txt: str, sub_txt: str, btn_lbl: str, ico_name: str) -> tuple[Any, Any, Gtk.Button]:
                    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                    card.add_css_class("nido-app-card")
                    card.set_hexpand(True)
                    h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    ico = Gtk.Image.new_from_icon_name(ico_name)
                    ico.set_pixel_size(18)
                    ico.add_css_class("dim-label")
                    tl = Gtk.Label(label=tr(title_txt), xalign=0.0, hexpand=True)
                    tl.add_css_class("nido-status-title")
                    tl.set_ellipsize(3)
                    tl.set_max_width_chars(24)
                    h.append(ico)
                    h.append(tl)
                    card.append(h)

                    sl = Gtk.Label(label=sub_txt, xalign=0.0, wrap=True, vexpand=True)
                    sl.add_css_class("dim-label")
                    sl.add_css_class("caption")
                    sl.set_max_width_chars(34)
                    if hasattr(sl, "set_lines"):
                        sl.set_lines(2)
                        sl.set_ellipsize(3)
                    sl.set_valign(Gtk.Align.START)
                    card.append(sl)

                    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    btn_row.set_halign(Gtk.Align.START)
                    ab = Gtk.Button(label=btn_lbl)
                    ab.add_css_class("nido-chip-btn")
                    btn_row.append(ab)
                    card.append(btn_row)
                    return card, sl, ab

                ob_nido_card, ob_nido_sub, ob_nido_btn = _make_ob_provider_card(
                    "Tài khoản Nido",
                    _format_nido_account_subtitle(ob_latest_nido[0]),
                    tr("Đăng nhập / Đăng ký"),
                    "avatar-default-symbolic",
                )
                ob_cards_flow.append(ob_nido_card)

                ob_cards_box_row = Gtk.ListBoxRow()
                ob_cards_box_row.set_activatable(False)
                ob_cards_box_row.set_selectable(False)
                ob_cards_host = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                ob_cards_host.set_margin_top(4)
                ob_cards_host.set_margin_bottom(8)
                ob_cards_host.set_margin_start(8)
                ob_cards_host.set_margin_end(8)
                ob_cards_host.append(ob_cards_flow)
                ob_cards_box_row.set_child(ob_cards_host)
                ob_accounts_group.add(ob_cards_box_row)

                # Onboarding Group 2: Optional API Key (collapsed by default inside ExpanderRow)
                ob_apikey_group = _make_group(
                    title="Tùy chọn nâng cao",
                    description="Không bắt buộc nếu bạn đã đăng nhập tài khoản ở trên.",
                )
                ob_apikey_expander = _make_plain_row(
                    Adw.ExpanderRow(),
                    "Khóa kết nối AI cá nhân (tùy chọn)",
                    "Dùng cho đọc ảnh thông minh và dự phòng kết nối",
                )
                ob_apikey_expander.set_expanded(False)
                ob_apikey_group.add(ob_apikey_expander)

                ob_prov_model = Gtk.StringList.new([label for _, label in ob_providers])
                ob_prov_row = _make_plain_row(Adw.ComboRow(model=ob_prov_model), "Nhà cung cấp ưu tiên")
                ob_prov_row.set_selected(ob_prov_idx)
                ob_apikey_expander.add_row(ob_prov_row)

                ob_free_key_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Lấy khóa Google Gemini miễn phí",
                    "Mở Google AI Studio trên trình duyệt nếu bạn muốn tạo khóa dự phòng",
                )
                ob_get_key_btn = Gtk.Button(label=tr("Mở AI Studio"), valign=Gtk.Align.CENTER)
                ob_get_key_btn.connect(
                    "clicked",
                    lambda _b: _add_toast(
                        ob_toast_overlay,
                        "Đã mở Google AI Studio trong trình duyệt."
                        if backend.open_external_url(GEMINI_FREE_KEY_URL)
                        else tx(
                            f"Mở trình duyệt truy cập: {GEMINI_FREE_KEY_URL}",
                            f"Open in browser: {GEMINI_FREE_KEY_URL}",
                        ),
                    ),
                )
                ob_free_key_row.add_suffix(ob_get_key_btn)
                ob_apikey_expander.add_row(ob_free_key_row)

                ob_gemini_row = _make_plain_row(Adw.PasswordEntryRow(), "Khóa Google Gemini")
                ob_gemini_row.set_text(ob_env.get("GEMINI_API_KEY", ""))
                ob_apikey_expander.add_row(ob_gemini_row)

                ob_openai_row = _make_plain_row(Adw.PasswordEntryRow(), "Khóa OpenAI")
                ob_openai_row.set_text(ob_env.get("OPENAI_API_KEY", ""))
                ob_apikey_expander.add_row(ob_openai_row)

                ob_anthropic_row = _make_plain_row(Adw.PasswordEntryRow(), "Khóa Anthropic")
                ob_anthropic_row.set_text(ob_env.get("ANTHROPIC_API_KEY", ""))
                ob_apikey_expander.add_row(ob_anthropic_row)

                # Onboarding Group 3: AI OFF Confirmation (visible when AI OFF)
                ob_off_group = _make_group(
                    title="Chế độ tắt AI",
                    description="Máy chạy gọn nhẹ ở chế độ desktop truyền thống, không khởi chạy dịch vụ AI.",
                )
                ob_off_info_row = _make_plain_row(
                    Adw.ActionRow(),
                    "Bạn có thể bật lại bất cứ lúc nào",
                    "Mở NidoHub để bật AI và đăng nhập tài khoản khi cần dùng.",
                )
                ob_off_group.add(ob_off_info_row)

                # Onboarding Group 3b: Optional desktop Email client (ISO ships Himalaya CLI v2.2.1 only)
                ob_hylki_installed = bool(shutil.which("hylki"))
                ob_email_group = _make_group(
                    title="Ứng dụng thư tùy chọn",
                    description=(
                        "Hệ thống cài sẵn Himalaya CLI v2.2.1. Bạn có thể mở kho ứng dụng để cài Hylki Mail sau khi hoàn tất."
                    ),
                )
                ob_install_hylki_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Mở kho cài Hylki Mail sau khi hoàn tất",
                    "Ứng dụng email giao diện đồ họa gọn nhẹ, tích hợp Trợ lý Nido (tùy chọn).",
                )
                ob_install_hylki_switch.set_active(False)
                ob_email_group.add(ob_install_hylki_switch)
                ob_email_group.set_visible(not ob_hylki_installed)

                # Onboarding Group 4: Privacy & Telemetry Consent (strict opt-in; applies only after clicking Finish)
                ob_tel_init = backend.get_telemetry_status()
                ob_tel_default = (
                    False
                    if not ob_tel_init.get("consentAsked")
                    else bool(ob_tel_init.get("activeStatsEnabled"))
                )
                ob_crash_default = (
                    False
                    if not ob_tel_init.get("consentAsked")
                    else bool(ob_tel_init.get("crashReportsEnabled"))
                )
                ob_privacy_group = _make_group(
                    title="Quyền riêng tư & Cải thiện NidoOS",
                    description=(
                        "Chỉ áp dụng sau khi bạn bấm Hoàn tất. Bạn có thể thay đổi bất cứ lúc nào trong Cài đặt."
                    ),
                )
                ob_stats_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Thống kê thiết bị ẩn danh",
                    "Đếm máy hoạt động hằng ngày bằng mã ngẫu nhiên đổi mỗi tháng, không thu thập dữ liệu cá nhân.",
                )
                ob_stats_switch.set_active(ob_tel_default)
                ob_crash_switch = _make_plain_row(
                    Adw.SwitchRow(),
                    "Tự động gửi báo lỗi ứng dụng NidoOS",
                    "Chỉ gửi chi tiết kỹ thuật đã ẩn thông tin cá nhân khi ứng dụng NidoOS gặp sự cố.",
                )
                ob_crash_switch.set_active(ob_crash_default)
                ob_privacy_group.add(ob_stats_switch)
                ob_privacy_group.add(ob_crash_switch)

                # Pinned Bottom Action Bar for Onboarding
                ob_footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                ob_footer.set_margin_top(10)
                ob_footer.set_margin_bottom(14)
                ob_footer.set_margin_start(20)
                ob_footer.set_margin_end(20)

                ob_gate_lbl = Gtk.Label(xalign=0.0, wrap=True)
                ob_gate_lbl.add_css_class("dim-label")
                ob_footer.append(ob_gate_lbl)

                ob_action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                ob_action_row.set_halign(Gtk.Align.END)
                ob_finish_btn = Gtk.Button(label=tr("Hoàn tất & Bắt đầu dùng NidoOS"))
                ob_finish_btn.add_css_class("suggested-action")
                ob_finish_btn.add_css_class("pill")
                ob_action_row.append(ob_finish_btn)
                ob_footer.append(ob_action_row)
                ob_footer_wrap = _wrap_clamped(ob_footer, max_width=760)
                ob_footer_wrap.add_css_class("nido-footer-bar")

                def _update_onboarding_ui() -> None:
                    ai_on = bool(ob_ai_switch.get_active())
                    nido_now = ob_latest_nido[0]
                    gate = evaluate_ai_onboarding_gate(ai_on, ob_latest_states, nido_account=nido_now)
                    states_map = {e["id"]: e for e in ob_latest_states}

                    ob_accounts_group.set_visible(ai_on)
                    ob_apikey_group.set_visible(ai_on)
                    ob_off_group.set_visible(not ai_on)

                    for st_w in (ob_step1, ob_step2, ob_step3):
                        for cls in ("nido-step-pill-done", "nido-step-pill-active"):
                            st_w.remove_css_class(cls)
                    ob_step1.add_css_class("nido-step-pill-done")
                    if not ai_on:
                        ob_step3.add_css_class("nido-step-pill-active")
                    elif gate["canComplete"]:
                        ob_step2.add_css_class("nido-step-pill-done")
                        ob_step3.add_css_class("nido-step-pill-active")
                    else:
                        ob_step2.add_css_class("nido-step-pill-active")

                    banner_txt = gate["reasonVi"]
                    ob_banner.set_title(
                        banner_txt if hasattr(ob_banner, "set_use_markup") else escape_markup(banner_txt)
                    )
                    ob_banner.set_revealed(ai_on and not gate["canComplete"])
                    ob_gate_lbl.set_text(gate["reasonVi"])
                    ob_check_row.set_subtitle(
                        f"{gate['statusBadge']} — "
                        + (
                            ", ".join(gate["signedInLabels"])
                            if gate["signedInLabels"]
                            else tr("Chưa có tài khoản nào được kết nối.")
                        )
                    )

                    ob_nido_sub.set_text(_format_nido_account_subtitle(nido_now))
                    if nido_now.get("signedIn"):
                        ob_nido_btn.set_label(tr("Đã kết nối ✓"))
                        ob_nido_btn.remove_css_class("suggested-action")
                        ob_nido_btn.set_sensitive(True)
                    else:
                        ob_nido_btn.set_label(tr("Đăng nhập / Đăng ký"))
                        if not gate["canComplete"]:
                            ob_nido_btn.add_css_class("suggested-action")
                        else:
                            ob_nido_btn.remove_css_class("suggested-action")
                        ob_nido_btn.set_sensitive(True)

                    for spec in _lazy_attr("MANAGED_AGENT_SPECS"):
                        if spec.id not in ob_agent_cards:
                            continue
                        st = states_map.get(spec.id, {"installed": False, "signedIn": False})
                        sub_lbl, btn_w, _ = ob_agent_cards[spec.id]
                        sub_lbl.set_text(_format_agent_status_subtitle(spec, st))
                        btn_w.remove_css_class("suggested-action")
                        if st.get("signedIn"):
                            btn_w.set_label(tr("Đã kết nối ✓"))
                            btn_w.set_sensitive(True)
                        elif st.get("installed"):
                            btn_w.set_label(tr("Đăng nhập ngay"))
                            btn_w.set_sensitive(True)
                        else:
                            btn_w.set_label(tr("Kết nối ngay"))
                            btn_w.set_sensitive(True)

                    if not ai_on:
                        ob_finish_btn.set_label(tr("Hoàn tất & Vào màn hình chính"))
                        ob_finish_btn.add_css_class("suggested-action")
                        ob_finish_btn.set_sensitive(True)
                    elif gate["canComplete"]:
                        ob_finish_btn.set_label(tr("Hoàn tất & Bắt đầu dùng NidoOS"))
                        ob_finish_btn.add_css_class("suggested-action")
                        ob_finish_btn.set_sensitive(True)
                        _stop_ob_poll()
                    else:
                        ob_finish_btn.set_label(tr("Hoàn tất (Cần ≥ 1 tài khoản AI)"))
                        ob_finish_btn.remove_css_class("suggested-action")
                        ob_finish_btn.set_sensitive(False)

                ob_poll_in_flight = [False]

                def _refresh_onboarding_accounts(show_toast: bool = False) -> None:
                    if ob_poll_in_flight[0] and not show_toast:
                        return
                    ob_poll_in_flight[0] = True

                    def worker() -> None:
                        try:
                            fresh_states = backend.probe_agent_accounts(persist=True)
                            fresh_nido = backend.get_nido_account_status(refresh_quota=show_toast)

                            def apply() -> bool:
                                ob_latest_states[:] = fresh_states
                                ob_latest_nido[0] = fresh_nido
                                _apply_nido_account_main_ui(fresh_nido)
                                _update_onboarding_ui()
                                if show_toast:
                                    g = evaluate_ai_onboarding_gate(
                                        bool(ob_ai_switch.get_active()),
                                        ob_latest_states,
                                        nido_account=ob_latest_nido[0],
                                    )
                                    _add_toast(
                                        ob_toast_overlay, f"{g['statusBadge']}: {g['reasonVi']}"[:150]
                                    )
                                return False

                            _ui_idle(apply)
                        finally:
                            ob_poll_in_flight[0] = False

                    threading.Thread(target=worker, daemon=True).start()

                def _start_ob_poll() -> None:
                    _stop_ob_poll()
                    ob_poll_ticks[0] = 0

                    def _tick() -> bool:
                        if not onboarding_active[0] or not ob_ai_switch.get_active():
                            ob_poll_source_id[0] = 0
                            return False
                        ob_poll_ticks[0] += 1
                        if ob_poll_ticks[0] > 18:  # Stop after ~3 minutes
                            ob_poll_source_id[0] = 0
                            return False
                        _refresh_onboarding_accounts(show_toast=False)
                        return True

                    ob_poll_source_id[0] = int(GLib.timeout_add_seconds(10, _tick))

                def _on_ob_nido_signed_in(acct_now: dict[str, Any]) -> None:
                    ob_latest_nido[0] = acct_now
                    _apply_nido_account_main_ui(acct_now)
                    if acct_now.get("signedIn"):
                        nido_idx = next((idx for idx, (k, _) in enumerate(get_providers()) if k == "nido"), -1)
                        if nido_idx >= 0:
                            ob_prov_row.set_selected(nido_idx)
                    _update_onboarding_ui()

                def _on_ob_nido_clicked(_b: Gtk.Button) -> None:
                    if ob_latest_nido[0].get("signedIn"):
                        email_txt = str(ob_latest_nido[0].get("email") or "Nido").strip()
                        _add_toast(
                            ob_toast_overlay,
                            tx(
                                f"Tài khoản Nido ({email_txt}) đã đăng nhập sẵn sàng!",
                                f"Nido Account ({email_txt}) is signed in and ready!",
                            ),
                        )
                        return
                    _open_nido_account_dialog(_on_ob_nido_signed_in, ob_toast_overlay)

                ob_nido_btn.connect("clicked", _on_ob_nido_clicked)

                for spec in _lazy_attr("MANAGED_AGENT_SPECS"):
                    st = ob_init_states_map.get(spec.id, {"installed": False, "signedIn": False})
                    ob_card, ob_sub_lbl, ob_btn = _make_ob_provider_card(
                        _format_agent_row_title(spec),
                        _format_agent_status_subtitle(spec, st),
                        tr("Kết nối ngay"),
                        "system-users-symbolic",
                    )

                    def on_ob_agent_clicked(_b: Gtk.Button, pid: str = spec.id) -> None:
                        cur_st = next((x for x in ob_latest_states if x.get("id") == pid), {})
                        if cur_st.get("signedIn"):
                            agent_lbl = REQUIRED_AGENT_LABELS.get(pid, pid)
                            _add_toast(
                                ob_toast_overlay,
                                tx(
                                    f"{agent_lbl} đã đăng nhập sẵn sàng!",
                                    f"{agent_lbl} is signed in and ready!",
                                ),
                            )
                            return
                        _b.set_sensitive(False)
                        _b.set_label(tr("Đang mở đăng nhập..."))

                        def worker() -> None:
                            ok_c, msg_c = backend.connect_agent(pid)
                            fresh = backend.probe_agent_accounts(persist=True)
                            fresh_nido = backend.get_nido_account_status(refresh_quota=False)

                            def done() -> bool:
                                ob_latest_states[:] = fresh
                                ob_latest_nido[0] = fresh_nido
                                _apply_nido_account_main_ui(fresh_nido)
                                _add_toast(ob_toast_overlay, msg_c[:150])
                                _update_onboarding_ui()
                                if ok_c and not evaluate_ai_onboarding_gate(
                                    True,
                                    ob_latest_states,
                                    nido_account=ob_latest_nido[0],
                                )["canComplete"]:
                                    _start_ob_poll()
                                return False

                            _ui_idle(done)

                        threading.Thread(target=worker, daemon=True).start()

                    ob_btn.connect("clicked", on_ob_agent_clicked)
                    ob_cards_flow.append(ob_card)
                    ob_agent_cards[spec.id] = (ob_sub_lbl, ob_btn, spec)

                ob_check_btn.connect("clicked", lambda _b: _refresh_onboarding_accounts(show_toast=True))
                ob_ai_switch.connect("notify::active", lambda *_a: _update_onboarding_ui())

                def on_ob_finish_clicked(_b: Gtk.Button) -> None:
                    ai_on = bool(ob_ai_switch.get_active())
                    stats_on = bool(ob_stats_switch.get_active())
                    crash_on = bool(ob_crash_switch.get_active())
                    sel = ob_prov_row.get_selected()
                    ob_prov_list = get_providers()
                    kind = ob_prov_list[sel][0] if 0 <= sel < len(ob_prov_list) else "gemini"
                    g_key = ob_gemini_row.get_text()
                    o_key = ob_openai_row.get_text()
                    a_key = ob_anthropic_row.get_text()
                    _b.set_sensitive(False)
                    _b.set_label(tr("Đang hoàn tất thiết lập..."))

                    def worker() -> None:
                        fresh = backend.probe_agent_accounts(persist=True) if ai_on else []
                        ok_f, msg_f = backend.complete_ai_onboarding(
                            ai_enabled=ai_on,
                            primary_backend=kind,
                            gemini_key=g_key,
                            openai_key=o_key,
                            anthropic_key=a_key,
                            restart_service=True,
                            verify_live=True,
                            agent_states=fresh,
                        )
                        if ok_f:
                            backend.set_telemetry_preferences(
                                active_stats=stats_on,
                                crash_reports=crash_on,
                                consent_asked=True,
                            )
                            if stats_on:
                                backend.trigger_heartbeat_async()

                        def done() -> bool:
                            if fresh:
                                ob_latest_states[:] = fresh
                            if not ok_f:
                                _add_toast(ob_toast_overlay, msg_f[:160])
                                _update_onboarding_ui()
                                return False
                            _stop_ob_poll()
                            onboarding_active[0] = False
                            open_apps_for_hylki = (not ob_hylki_installed) and bool(ob_install_hylki_switch.get_active())
                            if not ai_on and req_first_login and not open_apps_for_hylki:
                                allow_close[0] = True
                                win.close()
                                return False
                            _ensure_settings_built()
                            if "sync_settings_from_onboarding" in ui_hooks:
                                ui_hooks["sync_settings_from_onboarding"](
                                    ai_on,
                                    ob_gemini_row.get_text().strip(),
                                    ob_openai_row.get_text().strip(),
                                    ob_anthropic_row.get_text().strip(),
                                    ob_prov_row.get_selected(),
                                    stats_on=stats_on,
                                    crash_on=crash_on,
                                )
                            post_ob_page = "apps" if open_apps_for_hylki else ("assistant" if ai_on else "settings")
                            _ensure_page_built(post_ob_page)
                            root_stack.set_visible_child_name("main")
                            stack.set_visible_child_name(post_ob_page)
                            _add_toast(toast_overlay, msg_f[:160])
                            refresh_readiness_ui(persist_agents=False)
                            return False

                        _ui_idle(done)

                    threading.Thread(target=worker, daemon=True).start()

                ob_finish_btn.connect("clicked", on_ob_finish_clicked)

                ob_page.append(ob_toggle_group)
                ob_page.append(ob_accounts_group)
                ob_page.append(ob_apikey_group)
                ob_page.append(ob_off_group)
                ob_page.append(ob_email_group)
                ob_page.append(ob_privacy_group)
                ob_outer.append(ob_scroll)
                ob_toast_overlay.set_child(ob_outer)
                ob_toolbar.set_content(ob_toast_overlay)
                ob_toolbar.add_bottom_bar(ob_footer_wrap)
                _update_onboarding_ui()
                ui_hooks["ob_toast_overlay"] = ob_toast_overlay

                def _update_onboarding_from_readiness(
                    agents_list: list[dict[str, Any]],
                    nido_acct: dict[str, Any],
                ) -> None:
                    ob_latest_states[:] = agents_list
                    ob_latest_nido[0] = nido_acct
                    _update_onboarding_ui()

                ui_hooks["update_onboarding_from_readiness"] = _update_onboarding_from_readiness

                def _on_enter_onboarding(
                    initial_states: list[dict[str, Any]] | None = None,
                    initial_nido: dict[str, Any] | None = None,
                    toast_msg: str | None = None,
                ) -> None:
                    if initial_states is not None:
                        ob_latest_states[:] = initial_states
                    if initial_nido is not None:
                        ob_latest_nido[0] = initial_nido
                    ob_ai_switch.set_active(True)
                    root_stack.set_visible_child_name("onboarding")
                    _update_onboarding_ui()
                    if toast_msg:
                        _add_toast(ob_toast_overlay, toast_msg)
                    _refresh_onboarding_accounts(show_toast=False)

                ui_hooks["on_enter_onboarding"] = _on_enter_onboarding
                onboarding_host.set_child(ob_toolbar)
                built_pages.add("onboarding")

            def _ensure_page_built(page_name: str | None) -> None:
                canonical = resolve_page_name(page_name)
                try:
                    if canonical == "assistant":
                        _ensure_assistant_built()
                    elif canonical == "apps":
                        _ensure_apps_built()
                    elif canonical == "settings":
                        _ensure_settings_built()
                        if ui_hooks.get("refresh_fleet") is not None:
                            ui_hooks["refresh_fleet"]()
                except Exception as exc:
                    traceback.print_exc(file=sys.stderr)
                    built_pages.discard(canonical)
                    host = page_hosts.get(canonical)
                    if host is not None:
                        retry_btn = Gtk.Button(label=tx("Thử lại", "Retry"), halign=Gtk.Align.CENTER)
                        retry_btn.add_css_class("suggested-action")
                        retry_btn.add_css_class("pill")
                        retry_btn.connect("clicked", lambda _b, c=canonical: _ensure_page_built(c))
                        status_page = Adw.StatusPage(
                            icon_name="dialog-error-symbolic",
                            title=tx("Không thể tải trang này", "Could not load this page"),
                            description=str(exc),
                        )
                        status_page.set_child(retry_btn)
                        host.set_child(status_page)

            def _cleanup_active_window_tasks() -> None:
                window_closed[0] = True
                _stop_ob_poll()
                for key in ("agent", "ollama"):
                    h = active_tasks.get(key)
                    if h is not None:
                        try:
                            h.cancel()
                        except Exception:
                            pass
                        active_tasks[key] = None
                store_h = active_tasks.get("store")
                if store_h is not None and getattr(store_h, "safe_to_cancel", False):
                    try:
                        store_h.cancel()
                    except Exception:
                        pass
                if "agent_accounts" in sys.modules:
                    _lazy_attr("cleanup_active_login_processes")()
                self._win = None
                self._reopen_handler = None

            def on_window_close_request(_w: Any) -> bool:
                if allow_close[0]:
                    _cleanup_active_window_tasks()
                    return False

                store_h = active_tasks.get("store")
                if store_h is not None and not getattr(store_h, "safe_to_cancel", True):
                    if hasattr(Adw, "AlertDialog"):
                        dlg_pkg = Adw.AlertDialog(
                            heading=tr("Đang hoàn tất cài đặt"),
                            body=tr(
                                "NidoOS đang hoàn tất cài đặt ứng dụng. Đóng cửa sổ lúc này chỉ ẩn thanh tiến trình; "
                                "quá trình cài đặt vẫn tiếp tục an toàn."
                            ),
                        )
                        dlg_pkg.add_response("wait", tr("Đợi hoàn tất"))
                        dlg_pkg.add_response("close", tr("Đóng cửa sổ"))
                        dlg_pkg.set_default_response("wait")
                        dlg_pkg.set_close_response("wait")

                        def _on_pkg_resp(_d: Any, resp: str) -> None:
                            if resp == "close":
                                allow_close[0] = True
                                win.close()

                        dlg_pkg.connect("response", _on_pkg_resp)
                        dlg_pkg.present(win)
                        return True

                if not onboarding_active[0]:
                    _cleanup_active_window_tasks()
                    return False

                def _confirm_disable_and_exit() -> None:
                    backend.set_ai_enabled(
                        False,
                        restart_service=True,
                        mark_completed=True,
                        signed_in_providers=[],
                    )
                    onboarding_active[0] = False
                    allow_close[0] = True
                    win.close()

                if hasattr(Adw, "AlertDialog"):
                    dlg = Adw.AlertDialog(
                        heading=tr("Chưa hoàn tất thiết lập AI"),
                        body=tr(
                            "Chế độ AI yêu cầu đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý "
                            "(Google/Gemini, ChatGPT, Claude) hoặc chọn Tắt AI trước khi vào màn hình chính."
                        ),
                    )
                    dlg.add_response("stay", tr("Quay lại thiết lập"))
                    dlg.add_response("disable", tr("Tắt AI & Thoát"))
                    dlg.set_default_response("stay")
                    dlg.set_close_response("stay")
                    if hasattr(Adw, "ResponseAppearance"):
                        dlg.set_response_appearance("disable", Adw.ResponseAppearance.DESTRUCTIVE)

                    def _on_dlg_resp(_d: Any, resp: str) -> None:
                        if resp == "disable":
                            _confirm_disable_and_exit()

                    dlg.connect("response", _on_dlg_resp)
                    dlg.present(win)
                else:
                    _add_toast(
                        ui_hooks.get("ob_toast_overlay") or toast_overlay,
                        "Vui lòng đăng nhập ≥ 1 tài khoản AI hoặc gạt công tắc sang TẮT AI rồi bấm Hoàn tất.",
                    )
                return True

            def _handle_reopen(
                req_page: str,
                req_pkg: Path | None,
                req_ob: bool,
                req_focus_fleet_flag: bool = False,
                req_focus_browser_flag: bool = False,
                req_focus_updates_flag: bool = False,
                req_focus_recovery_flag: bool = False,
                req_focus_appearance_flag: bool = False,
            ) -> None:
                if req_ob:
                    _enter_onboarding_view()
                    return
                onboarding_active[0] = False
                root_stack.set_visible_child_name("main")
                if req_pkg is not None:
                    active_package_file[0] = req_pkg
                    if "apps" in built_pages and active_tasks.get("store") is None:
                        built_pages.discard("apps")
                _ensure_page_built(req_page)
                stack.set_visible_child_name(req_page)
                if req_focus_fleet_flag and ui_hooks.get("focus_fleet") is not None:
                    ui_hooks["focus_fleet"]()
                elif req_focus_browser_flag and ui_hooks.get("focus_browser") is not None:
                    ui_hooks["focus_browser"]()
                elif req_focus_updates_flag and ui_hooks.get("focus_updates") is not None:
                    ui_hooks["focus_updates"]()
                elif req_focus_recovery_flag and ui_hooks.get("focus_recovery") is not None:
                    ui_hooks["focus_recovery"]()
                elif req_focus_appearance_flag and ui_hooks.get("focus_appearance") is not None:
                    ui_hooks["focus_appearance"]()

            self._reopen_handler = _handle_reopen
            win.connect("close-request", on_window_close_request)
            stack.connect("notify::visible-child-name", lambda s, _p: _ensure_page_built(s.get_visible_child_name()))

            # Present the native window frame immediately (skeleton) before building heavy tabs
            win.set_content(root_stack)
            win.present()

            def _populate_initial_view() -> bool:
                if req_ob_mode:
                    _ensure_onboarding_built()
                    refresh_readiness_ui(persist_agents=False, ensure_gateway=False)
                else:
                    _ensure_page_built(target_initial_page)
                    if req_focus_fleet and ui_hooks.get("focus_fleet") is not None:
                        ui_hooks["focus_fleet"]()
                    elif req_focus_browser and ui_hooks.get("focus_browser") is not None:
                        ui_hooks["focus_browser"]()
                    elif req_focus_updates and ui_hooks.get("focus_updates") is not None:
                        ui_hooks["focus_updates"]()
                    elif req_focus_recovery and ui_hooks.get("focus_recovery") is not None:
                        ui_hooks["focus_recovery"]()
                    elif req_focus_appearance and ui_hooks.get("focus_appearance") is not None:
                        ui_hooks["focus_appearance"]()
                return False

            GLib.idle_add(_populate_initial_view)

    app = NidoHubApp()
    supports_cmd_line = hasattr(Gio.ApplicationFlags, "HANDLES_COMMAND_LINE") and bool(
        app.get_flags() & Gio.ApplicationFlags.HANDLES_COMMAND_LINE
    )
    run_argv = list(cli_argv) if (cli_argv is not None and supports_cmd_line) else []
    rc = int(app.run(run_argv))
    if getattr(app, "_restart_requested", False):
        target_page = resolve_page_name(getattr(app, "_restart_page", "apps"))
        nido_bin = shutil.which("nido-hub")
        if nido_bin:
            os.execv(nido_bin, [nido_bin, "--page", target_page])
        _restart_entry = Path(__file__).resolve().with_name("app.py")
        if not _restart_entry.is_file():
            _restart_entry = Path(__file__).resolve()
        os.execv(sys.executable, [sys.executable, str(_restart_entry), "--page", target_page])
    return rc


def enable_process_anti_dump(allow_portal: bool = False) -> None:
    """Disable core dumps (and PR_SET_DUMPABLE=0 in headless CLI modes; GUI preserves /proc/pid/root for xdg-desktop-portal while relying on RLIMIT_CORE=0 + kernel.yama.ptrace_scope=2)."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except Exception:
        pass
    if allow_portal:
        return
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6")
        # PR_SET_DUMPABLE = 4 -> 0 blocks non-root ptrace/PTRACE_ATTACH and core dumps
        libc.prctl(4, 0, 0, 0, 0)
    except Exception:
        pass


_CRASH_REPORTING_IN_PROGRESS = False


def install_nido_crash_hook(
    app_name: str = "nido-hub",
    app_version: str = NIDO_HUB_VERSION,
) -> None:
    """Install opt-in unhandled exception reporter delegating to /usr/bin/nido-telemetry."""
    orig_sys_hook = sys.excepthook
    orig_thread_hook = getattr(threading, "excepthook", None)

    def _emit_crash(exc_type: type[BaseException], exc_value: BaseException, exc_tb: Any) -> None:
        global _CRASH_REPORTING_IN_PROGRESS
        if exc_type is KeyboardInterrupt or issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            return
        if _CRASH_REPORTING_IN_PROGRESS:
            return
        tbin = (os.environ.get("NIDO_TELEMETRY_BIN") or "/usr/bin/nido-telemetry").strip()
        if not tbin or not Path(tbin).is_file():
            return
        _CRASH_REPORTING_IN_PROGRESS = True
        try:
            tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            cmd = [sys.executable, tbin] if not os.access(tbin, os.X_OK) else [tbin]
            subprocess.run(
                [
                    *cmd,
                    "report-crash",
                    "--app",
                    app_name,
                    "--app-version",
                    app_version,
                    "--error-type",
                    getattr(exc_type, "__name__", "Error"),
                    "--message",
                    str(exc_value) or getattr(exc_type, "__name__", "Error"),
                    "--stack-stdin",
                ],
                input=tb_text[:16_000],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
        except Exception:
            pass
        finally:
            _CRASH_REPORTING_IN_PROGRESS = False

    def _sys_hook(exc_type: type[BaseException], exc_value: BaseException, exc_tb: Any) -> None:
        _emit_crash(exc_type, exc_value, exc_tb)
        orig_sys_hook(exc_type, exc_value, exc_tb)

    def _thread_hook(args: Any) -> None:
        try:
            _emit_crash(args.exc_type, args.exc_value, args.exc_traceback)
        except Exception:
            pass
        if orig_thread_hook is not None:
            orig_thread_hook(args)

    sys.excepthook = _sys_hook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_hook


def main() -> int:
    args = parse_hub_argv(sys.argv[1:])

    if args.self_test:
        enable_process_anti_dump(allow_portal=False)
        return run_self_test()

    if args.core_json:
        enable_process_anti_dump(allow_portal=False)
        core_argv: list[str] = [args.core_json]
        if args.core_platform:
            core_argv.extend(["--platform", args.core_platform])
        if args.core_home:
            core_argv.extend(["--home", args.core_home])
        if args.core_enabled:
            core_argv.extend(["--enabled", args.core_enabled])
        if args.core_mark_completed:
            core_argv.append("--mark-completed")
        if args.core_restart_service:
            core_argv.append("--restart-service")
        if args.core_panel:
            core_argv.extend(["--panel", args.core_panel])
        if args.core_apps:
            core_argv.extend(["--apps", args.core_apps])
        if args.core_out:
            core_argv.extend(["--out", args.core_out])
        hub_be = None
        if args.core_json == "ai-set" and args.core_platform in (None, "linux"):
            hub_be = NidoHubBackend(
                home_dir=Path(args.core_home).expanduser() if args.core_home else None
            )
        return int(_lazy_attr("run_core_cli")(core_argv, backend=hub_be))

    if args.fire_reminder:
        enable_process_anti_dump(allow_portal=False)
        ok_rem = _lazy_attr("fire_reminder_by_id")(args.fire_reminder)
        return 0 if ok_rem else 1

    if args.run_automation:
        enable_process_anti_dump(allow_portal=False)
        res_auto = _lazy_attr("run_automation_by_id")(args.run_automation)
        return 0 if res_auto.get("ok") else 1

    enable_process_anti_dump(allow_portal=True)
    install_nido_crash_hook()
    backend = NidoHubBackend()
    if args.first_login and not backend.is_onboarding_required():
        return 0

    if not can_launch_gtk():
        return 0

    uri_req = parse_nido_uri(args.package_file)
    if uri_req is not None:
        opened_pkg = None
        start_page = uri_req["page"]
        focus_fleet = bool(uri_req["focus_fleet"])
        focus_browser = bool(uri_req["focus_browser"])
        focus_updates = bool(uri_req.get("focus_updates"))
        focus_recovery = bool(uri_req.get("focus_recovery"))
        focus_appearance = bool(uri_req.get("focus_appearance"))
        open_onboarding = bool(uri_req["onboarding"])
    else:
        opened_pkg = _resolve_opened_package_path(args.package_file)
        start_page = "apps" if opened_pkg is not None else resolve_page_name(args.page)
        focus_fleet = bool(opened_pkg is None and wants_fleet_focus(args.page))
        focus_browser = False
        focus_updates = bool(opened_pkg is None and wants_updates_focus(args.page))
        focus_recovery = bool(opened_pkg is None and wants_recovery_focus(args.page))
        focus_appearance = bool(opened_pkg is None and wants_appearance_focus(args.page))
        open_onboarding = bool(
            opened_pkg is None and (args.onboarding or (args.first_login and backend.is_onboarding_required()))
        )
    return run_gtk_app(
        backend,
        start_page,
        package_file=opened_pkg,
        onboarding_mode=open_onboarding,
        first_login_launch=bool(args.first_login),
        cli_argv=sys.argv,
        focus_fleet=focus_fleet,
        focus_browser=focus_browser,
        focus_updates=focus_updates,
        focus_recovery=focus_recovery,
        focus_appearance=focus_appearance,
    )


if __name__ == "__main__":
    sys.exit(main())
