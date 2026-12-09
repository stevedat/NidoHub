#!/usr/bin/env python3
"""Thin, zero-dependency Host Contract v1 SDK for Python Nido apps.

Implements strict Host Discovery precedence (APP_INTEGRATION_CONTRACT.md):
  1. Explicit `NIDO_HOST_*` environment variables
  2. Declarative host descriptor `${NIDO_HOST_CONTRACT_FILE:-/usr/share/nido-app-contract/host.json}`
     (explicitly disabled when NIDO_HOST_CONTRACT_FILE is none / "" / 0 / false)
  3. Generic OS fallback (`linux`, `darwin`, `win32`, `ios`, `android`)
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any, Mapping

_DEFAULT_HOST_JSON = Path("/usr/share/nido-app-contract/host.json")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def normalize_platform(platform_name: str | None = None, *, env: Mapping[str, str] | None = None) -> str:
    env_map = env if env is not None else os.environ
    raw = (platform_name or env_map.get("NIDO_PLATFORM") or os.sys.platform or "linux").strip().lower()
    if raw.startswith("linux"):
        return "linux"
    if raw in ("darwin", "macos", "osx"):
        return "darwin"
    if raw.startswith("win"):
        return "win32"
    if raw in ("ios", "iphoneos", "ipados"):
        return "ios"
    if raw == "android":
        return "android"
    return "linux"


def is_loopback_url(raw_url: str | None) -> bool:
    if not raw_url or not isinstance(raw_url, str):
        return False
    try:
        parsed = urllib.parse.urlparse(raw_url.strip())
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    return host in _LOOPBACK_HOSTS


def is_allowed_gateway_url(raw_url: str | None) -> bool:
    if not raw_url or not isinstance(raw_url, str):
        return False
    try:
        parsed = urllib.parse.urlparse(raw_url.strip())
    except ValueError:
        return False
    if parsed.scheme == "https":
        return bool(parsed.netloc)
    return is_loopback_url(raw_url)


def resolve_locale_chain(env: Mapping[str, str] | None = None) -> list[str]:
    """Return POSIX locale candidates in strict GNU gettext precedence: LC_ALL -> LANGUAGE -> LC_MESSAGES -> LANG."""
    env_map = env if env is not None else os.environ
    out: list[str] = []
    for key in ("LC_ALL", "LANGUAGE", "LC_MESSAGES", "LANG"):
        val = (env_map.get(key) or "").strip()
        if not val:
            continue
        parts = val.split(":") if key == "LANGUAGE" else [val]
        for part in parts:
            cleaned = part.split(".", 1)[0].split("@", 1)[0].strip()
            if cleaned and cleaned not in ("C", "POSIX") and cleaned not in out:
                out.append(cleaned)
    return out


def _expand_home(raw_path: str, home_dir: Path) -> str:
    txt = (raw_path or "").strip()
    if not txt:
        return ""
    if txt == "~":
        return str(home_dir)
    if txt.startswith("~/") or txt.startswith("~\\"):
        return str(home_dir / txt[2:])
    return txt


def resolve_platform_paths(
    *,
    platform_name: str | None = None,
    home_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    env_map = env if env is not None else os.environ
    explicit_plat = (platform_name or env_map.get("NIDO_PLATFORM") or "").strip()
    pid = normalize_platform(explicit_plat or None, env=env_map)
    home = home_dir or Path(env_map.get("HOME") or str(Path.home()))

    if pid == "darwin":
        app_support = home / "Library" / "Application Support"
        cfg_dir = app_support / "NidoSuite"
        state_dir = app_support / "NidoAI"
        xdg_cfg = (env_map.get("XDG_CONFIG_HOME") or "").strip()
        legacy_state = home / ".nidoai"
        if not explicit_plat and home_dir is None and (xdg_cfg or (legacy_state.exists() and not state_dir.exists())):
            cfg_dir = (Path(xdg_cfg) if xdg_cfg else home / ".config") / "ubuntu-nido"
            state_dir = legacy_state
        mpol = Path("/Library/Application Support/NidoSuite/managed-policy.json")
        marker = Path("/Library/Application Support/NidoSuite/ai-disabled")
    elif pid == "win32":
        appdata = (
            (home / "AppData" / "Roaming")
            if home_dir is not None
            else Path(env_map.get("APPDATA") or str(home / "AppData" / "Roaming"))
        )
        localappdata = (
            (home / "AppData" / "Local")
            if home_dir is not None
            else Path(env_map.get("LOCALAPPDATA") or str(home / "AppData" / "Local"))
        )
        progdata = Path((env_map.get("PROGRAMDATA") or "C:/ProgramData").strip() or "C:/ProgramData")
        cfg_dir = appdata / "NidoSuite"
        state_dir = localappdata / "NidoAI"
        mpol = progdata / "NidoSuite" / "managed-policy.json"
        marker = progdata / "NidoSuite" / "ai-disabled"
    elif pid == "ios":
        base = home / "Library" / "Application Support" / "NidoMobile"
        cfg_dir = base
        state_dir = base / "AI"
        mpol = base / "managed-policy.json"
        marker = base / "ai-disabled"
    elif pid == "android":
        base = home / "files" / "nido-mobile"
        cfg_dir = base
        state_dir = base / "ai"
        mpol = base / "managed-policy.json"
        marker = base / "ai-disabled"
    else:
        xdg_cfg = "" if home_dir is not None else (env_map.get("XDG_CONFIG_HOME") or "").strip()
        cfg_dir = (Path(xdg_cfg) if xdg_cfg else home / ".config") / "ubuntu-nido"
        state_dir = home / ".nidoai"
        mpol = Path("/etc/ubuntu-nido/managed-policy.json")
        marker = Path("/etc/ubuntu-nido/ai-disabled")

    nidoai_home = (env_map.get("NIDOAI_HOME") or "").strip()
    if nidoai_home and home_dir is None:
        state_dir = Path(nidoai_home)

    return {
        "platform": pid,
        "homeDir": str(home),
        "configDir": str(cfg_dir),
        "stateDir": str(state_dir),
        "managedPolicyPath": str(mpol),
        "aiDisabledMarkerPath": str(marker),
    }


def _read_host_descriptor(env_map: Mapping[str, str], pid: str) -> dict[str, Any] | None:
    if "NIDO_HOST_CONTRACT_FILE" in env_map:
        raw = (env_map.get("NIDO_HOST_CONTRACT_FILE") or "").strip()
        if not raw or raw.lower() in {"none", "0", "false"}:
            return None
        cand = Path(raw)
    elif pid == "linux":
        cand = _DEFAULT_HOST_JSON
    else:
        return None
    if not cand.is_file():
        return None
    try:
        parsed = json.loads(cand.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except (OSError, ValueError):
        return None


def _cmd_from_env_or_desc(env_val: str | None, desc_val: Any) -> list[str]:
    if env_val and env_val.strip():
        return shlex.split(env_val.strip())
    if isinstance(desc_val, list):
        return [str(x) for x in desc_val if str(x).strip()]
    return []


def discover_host_contract(
    *,
    env: Mapping[str, str] | None = None,
    home_dir: Path | None = None,
    platform_name: str | None = None,
) -> dict[str, Any]:
    env_map = env if env is not None else os.environ
    paths = resolve_platform_paths(platform_name=platform_name, home_dir=home_dir, env=env_map)
    pid = paths["platform"]
    home = Path(paths["homeDir"])
    desc = _read_host_descriptor(env_map, pid)
    has_host_env = any(k.startswith("NIDO_HOST_") and k != "NIDO_HOST_CONTRACT_FILE" and env_map.get(k) for k in env_map)
    active = bool(desc is not None or has_host_env)

    ai_desc = desc.get("ai") if isinstance(desc, dict) and isinstance(desc.get("ai"), dict) else {}
    bridge_bin = (env_map.get("NIDO_HOST_BRIDGE_BIN") or "").strip() or (
        str(desc.get("bridgeBin") or "").strip() if isinstance(desc, dict) else ""
    )

    state_cmd = _cmd_from_env_or_desc(None, ai_desc.get("stateCommand"))
    set_cmd = _cmd_from_env_or_desc(None, ai_desc.get("setCommand"))
    if not state_cmd and bridge_bin:
        state_cmd = [bridge_bin, "ai-state"]
    if not set_cmd and bridge_bin:
        set_cmd = [bridge_bin, "ai-set"]

    return {
        "contractVersion": 1,
        "active": active,
        "platform": pid,
        "hostName": (env_map.get("NIDO_HOST_NAME") or (desc or {}).get("hostName") or "AI Assistant").strip(),
        "hostUiName": (env_map.get("NIDO_HOST_UI_NAME") or (desc or {}).get("hostUiName") or "").strip(),
        "bridgeBin": bridge_bin,
        "policyFile": _expand_home(
            (env_map.get("NIDO_HOST_AI_POLICY_FILE") or str(ai_desc.get("policyFile") or "")).strip(), home
        )
        or str(Path(paths["configDir"]) / "ai-policy.json"),
        "envFile": _expand_home(
            (env_map.get("NIDO_HOST_AI_ENV_FILE") or str(ai_desc.get("envFile") or "")).strip(), home
        )
        or str(Path(paths["stateDir"]) / ".env.local"),
        "runtimeFile": _expand_home(
            (env_map.get("NIDO_HOST_AI_RUNTIME_FILE") or str(ai_desc.get("runtimeFile") or "")).strip(), home
        )
        or str(Path(paths["stateDir"]) / "runtime.json"),
        "stateCommand": state_cmd,
        "setCommand": set_cmd,
        "wakeCommand": _cmd_from_env_or_desc(env_map.get("NIDO_HOST_AI_WAKE_CMD"), ai_desc.get("wakeCommand")),
        "settingsCommand": _cmd_from_env_or_desc(env_map.get("NIDO_HOST_AI_SETTINGS_CMD"), ai_desc.get("settingsCommand")),
    }


def resolve_gateway_endpoint(
    *,
    env: Mapping[str, str] | None = None,
    home_dir: Path | None = None,
    platform_name: str | None = None,
) -> dict[str, Any]:
    """Resolve OpenAI-compatible AI endpoint safely without leaking local clientToken to remote hosts."""
    env_map = env if env is not None else os.environ
    explicit_url = (env_map.get("OPENAI_BASE_URL") or env_map.get("NIDOAI_BASE_URL") or "").strip()
    explicit_key = (env_map.get("OPENAI_API_KEY") or env_map.get("NIDOAI_CLIENT_TOKEN") or "").strip()

    if explicit_url:
        if not is_allowed_gateway_url(explicit_url):
            raise ValueError(f"Blocked insecure non-loopback HTTP AI endpoint: {explicit_url!r}")
        if not is_loopback_url(explicit_url):
            # Never read or attach local ~/.nidoai/runtime.json clientToken for remote hosts
            return {
                "baseUrl": explicit_url.rstrip("/"),
                "apiKey": explicit_key,
                "source": "explicit_remote_env",
                "loopback": False,
            }
        return {
            "baseUrl": explicit_url.rstrip("/"),
            "apiKey": explicit_key,
            "source": "explicit_loopback_env",
            "loopback": True,
        }

    host = discover_host_contract(env=env_map, home_dir=home_dir, platform_name=platform_name)
    if not host["active"]:
        return {
            "baseUrl": "",
            "apiKey": "",
            "source": "none",
            "loopback": False,
        }

    rt_path = Path(host["runtimeFile"])
    if rt_path.is_file():
        try:
            rt = json.loads(rt_path.read_text(encoding="utf-8"))
            rt_url = str(rt.get("baseUrl") or "").strip()
            rt_tok = str(rt.get("clientToken") or "").strip()
            if is_loopback_url(rt_url):
                return {
                    "baseUrl": rt_url.rstrip("/"),
                    "apiKey": explicit_key or rt_tok,
                    "source": "host_runtime_json",
                    "loopback": True,
                }
        except (OSError, ValueError):
            pass

    return {
        "baseUrl": "",
        "apiKey": explicit_key,
        "source": "host_offline",
        "loopback": False,
    }


def _run_json_cmd(argv: list[str], *, env: Mapping[str, str] | None = None, timeout: float = 5.0) -> dict[str, Any]:
    if not argv:
        return {"ok": False, "enabled": False, "locked": True, "reason": "bridge_unavailable"}
    res = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=dict(env) if env is not None else None,
        check=False,
    )
    raw = (res.stdout or "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {
        "ok": res.returncode == 0,
        "enabled": False,
        "locked": True,
        "reason": "bridge_unavailable",
        "error": (res.stderr or "").strip(),
    }


def query_ai_state(*, env: Mapping[str, str] | None = None, home_dir: Path | None = None) -> dict[str, Any]:
    host = discover_host_contract(env=env, home_dir=home_dir)
    return _run_json_cmd(host["stateCommand"], env=env)


def set_ai_enabled(enabled: bool, *, env: Mapping[str, str] | None = None, home_dir: Path | None = None) -> dict[str, Any]:
    host = discover_host_contract(env=env, home_dir=home_dir)
    if not host["setCommand"]:
        return {"ok": False, "enabled": False, "locked": True, "reason": "bridge_unavailable"}
    return _run_json_cmd([*host["setCommand"], "true" if enabled else "false"], env=env)


def wake_ai(*, env: Mapping[str, str] | None = None, home_dir: Path | None = None) -> dict[str, Any]:
    host = discover_host_contract(env=env, home_dir=home_dir)
    return _run_json_cmd(host["wakeCommand"], env=env, timeout=10.0)
