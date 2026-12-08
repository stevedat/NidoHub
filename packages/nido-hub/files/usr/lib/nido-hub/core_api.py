#!/usr/bin/env python3
"""Headless versioned Nido Core JSON API (`apiVersion: 1`) for NidoOS and Nido Suite.

Zero GTK4/Adwaita dependency: allows native macOS, Windows, or headless Linux
shells and tests to query capabilities, AI policy state, Nido Account status,
Suite app availability, Host Contract descriptors, and settings panel plans.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from agent_accounts import NidoSecretStore  # noqa: E402
from core_engine import NidoCoreEngine  # noqa: E402
from managed_policy import evaluate_ai_policy_state  # noqa: E402
from platform_adapter import (  # noqa: E402
    build_host_contract_descriptor,
    create_platform_adapter,
)

CORE_API_VERSION = 1
CORE_API_COMMANDS = (
    "capabilities",
    "host-contract",
    "host-contract-export",
    "ai-status",
    "ai-set",
    "account-status",
    "apps-status",
    "settings-panel-plan",
    "suite-health",
)
DEFAULT_SUITE_APP_IDS = (
    "nidooffice-desktop",
    "nidobox",
    "nidocut",
    "nidoagent-desktop",
    "vielotus",
)
OPTIONAL_SUITE_APP_IDS = ("hylki",)

_NON_SECRET_METADATA_KEYS = frozenset({"secretStoreMode", "secretStoreLabel", "tokenFile"})
_SENSITIVE_KEY_RE = re.compile(
    r"(token|secret|password|apikey|api_key|client_token|refresh_token|access_token)",
    re.IGNORECASE,
)
_SENSITIVE_VALUE_RE = re.compile(r"^(?:sk-|AIza|nidoai_)[A-Za-z0-9._-]{8,}$")


def redact_secrets(obj: Any) -> Any:
    """Recursively mask any credential keys or secret-like values in API JSON output."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and k not in _NON_SECRET_METADATA_KEYS and _SENSITIVE_KEY_RE.search(k):
                cleaned[k] = "[REDACTED]" if v else v
            else:
                cleaned[k] = redact_secrets(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_secrets(item) for item in obj]
    if isinstance(obj, tuple):
        return [redact_secrets(item) for item in obj]
    if isinstance(obj, str) and _SENSITIVE_VALUE_RE.match(obj.strip()):
        return "[REDACTED]"
    return obj


def _build_backend(
    *,
    platform_name: str | None = None,
    home_dir: Path | None = None,
    managed_policy_path: Path | None = None,
) -> NidoCoreEngine:
    adapter = create_platform_adapter(
        platform_name=platform_name or "linux",
        home_dir=home_dir,
        managed_policy_path=managed_policy_path,
    )
    return NidoCoreEngine(
        managed_policy_path=managed_policy_path,
        platform_adapter=adapter,
    )


def _atomic_write_json(path: Path, payload: dict[str, Any], mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _format_paths_dict(paths: Any) -> dict[str, str]:
    return {
        "platformId": str(paths.platform_id),
        "homeDir": str(paths.home_dir),
        "configDir": str(paths.config_dir),
        "nidoaiDir": str(paths.nidoai_dir),
        "cacheDir": str(paths.cache_dir),
        "managedPolicyPath": str(paths.managed_policy_path),
        "aiDisabledMarkerPath": str(paths.ai_disabled_marker_path),
        "catalogPath": str(paths.catalog_path),
    }


def dispatch_core_command(
    command: str,
    *,
    backend: Any | None = None,
    platform_name: str | None = None,
    home_dir: Path | None = None,
    managed_policy_path: Path | None = None,
    enabled: bool | None = None,
    mark_completed: bool = False,
    panel: str | None = None,
    app_ids: list[str] | None = None,
    out_path: Path | None = None,
    restart_service: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Execute one versioned headless Nido Core command and return (exit_code, redacted_payload)."""
    if command not in CORE_API_COMMANDS:
        return 2, {
            "apiVersion": CORE_API_VERSION,
            "ok": False,
            "command": command,
            "error": "unknown_command",
            "allowedCommands": list(CORE_API_COMMANDS),
        }

    be = backend or _build_backend(
        platform_name=platform_name,
        home_dir=home_dir,
        managed_policy_path=managed_policy_path,
    )
    adapter = be.platform_adapter
    store = be.secret_store

    rc = 0
    payload: dict[str, Any] = {
        "apiVersion": CORE_API_VERSION,
        "ok": True,
        "command": command,
        "platform": adapter.platform_id,
        "edition": adapter.edition,
    }

    if command == "capabilities":
        payload.update(
            {
                "capabilities": dict(adapter.capabilities),
                "paths": _format_paths_dict(adapter.paths),
                "serviceManager": adapter.services.service_manager_name,
                "packageManager": adapter.packages.backend_name,
                "secretStoreMode": store.detect_mode(),
                "secretStoreLabel": store.mode_label_vi(),
            }
        )
    elif command == "host-contract":
        payload["descriptor"] = build_host_contract_descriptor(adapter)
    elif command == "host-contract-export":
        if out_path is None or not str(out_path).strip():
            return 2, {
                "apiVersion": CORE_API_VERSION,
                "ok": False,
                "command": command,
                "error": "missing_out_path",
                "message": "Pass --out <path> for host-contract-export.",
            }
        resolved_out = Path(out_path).expanduser().resolve()
        descriptor = build_host_contract_descriptor(adapter)
        _atomic_write_json(resolved_out, descriptor, mode=0o644)
        payload["writtenTo"] = str(resolved_out)
        payload["descriptor"] = descriptor
    elif command == "ai-status":
        payload.update(
            {
                "policy": be.load_ai_policy(),
                "state": evaluate_ai_policy_state(
                    managed_policy_path=be._managed_policy_path,
                    ai_disabled_marker=be._ai_disabled_marker_path,
                    user_policy_path=be.ai_policy_file,
                    env_file_path=be.env_file,
                    platform_name=adapter.platform_id,
                ),
                "onboardingRequired": be.is_onboarding_required(),
                "secretStoreMode": store.detect_mode(),
            }
        )
    elif command == "ai-set":
        if enabled is None:
            return 2, {
                "apiVersion": CORE_API_VERSION,
                "ok": False,
                "command": command,
                "error": "missing_enabled_flag",
                "message": "Pass --enabled true|false for ai-set.",
            }
        msg = be.set_ai_enabled(
            bool(enabled),
            restart_service=bool(restart_service),
            mark_completed=bool(mark_completed),
        )
        actual_state = evaluate_ai_policy_state(
            managed_policy_path=be._managed_policy_path,
            ai_disabled_marker=be._ai_disabled_marker_path,
            user_policy_path=be.ai_policy_file,
            env_file_path=be.env_file,
            platform_name=adapter.platform_id,
        )
        actual_enabled = bool(actual_state.get("enabled"))
        locked_rejected = (actual_enabled != bool(enabled)) or (
            bool(actual_state.get("locked")) and bool(enabled) != actual_enabled
        )
        rc = 2 if locked_rejected else 0
        payload.update(
            {
                "ok": not locked_rejected,
                "requestedEnabled": bool(enabled),
                "aiEnabled": actual_enabled,
                "state": actual_state,
                "policy": be.load_ai_policy(),
                "message": msg,
            }
        )
        if locked_rejected:
            payload["error"] = "ai_policy_locked"
    elif command == "account-status":
        payload["account"] = be.get_nido_account_status(refresh_quota=False)
    elif command == "apps-status":
        targets = [x.strip() for x in (app_ids or list(DEFAULT_SUITE_APP_IDS)) if x and x.strip()]
        opt_targets = [x for x in OPTIONAL_SUITE_APP_IDS if x not in targets]
        combined = targets + opt_targets
        batch_fn = getattr(be, "are_packages_installed", None)
        statuses = batch_fn(combined) if callable(batch_fn) else {pkg_id: bool(be.is_package_installed(pkg_id)) for pkg_id in combined}
        payload.update(
            {
                "packageManager": adapter.packages.backend_name,
                "apps": {pkg_id: bool(statuses.get(pkg_id, False)) for pkg_id in targets},
                "optionalApps": {pkg_id: bool(statuses.get(pkg_id, False)) for pkg_id in opt_targets},
            }
        )
    elif command == "settings-panel-plan":
        target_panel = (panel or "").strip()
        if not target_panel:
            return 2, {
                "apiVersion": CORE_API_VERSION,
                "ok": False,
                "command": command,
                "error": "missing_panel",
                "message": "Pass --panel <panel_id> for settings-panel-plan.",
            }
        try:
            argv = adapter.desktop.build_settings_panel_argv(target_panel)
            payload.update({"panel": target_panel, "argv": argv})
        except (ValueError, FileNotFoundError) as exc:
            rc = 2
            payload.update(
                {
                    "ok": False,
                    "panel": target_panel,
                    "error": "settings_panel_unavailable",
                    "message": str(exc),
                }
            )
    elif command == "suite-health":
        targets = [x.strip() for x in (app_ids or list(DEFAULT_SUITE_APP_IDS)) if x and x.strip()]
        batch_fn = getattr(be, "are_packages_installed", None)
        statuses = batch_fn(targets) if callable(batch_fn) else {pkg_id: bool(be.is_package_installed(pkg_id)) for pkg_id in targets}
        payload.update(
            {
                "capabilities": dict(adapter.capabilities),
                "paths": _format_paths_dict(adapter.paths),
                "secretStoreMode": store.detect_mode(),
                "ai": be.load_ai_policy(),
                "onboardingRequired": be.is_onboarding_required(),
                "apps": {pkg_id: bool(statuses.get(pkg_id, False)) for pkg_id in targets},
                "hostContract": build_host_contract_descriptor(adapter),
            }
        )

    return rc, redact_secrets(payload)


def _parse_bool_flag(raw: str | None) -> bool | None:
    if raw is None:
        return None
    low = raw.strip().lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"Invalid boolean flag value: {raw!r}")


def build_core_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nido-core-api",
        description="Headless Nido Core JSON API (v1) for NidoOS and Nido Suite",
    )
    parser.add_argument("command", nargs="?", default=None, choices=CORE_API_COMMANDS)
    parser.add_argument("--platform", choices=("linux", "darwin", "win32", "ios", "android"), default=None)
    parser.add_argument("--home", type=Path, default=None)
    parser.add_argument("--managed-policy", type=Path, default=None)
    parser.add_argument("--enabled", choices=("true", "false"), default=None)
    parser.add_argument("--mark-completed", action="store_true")
    parser.add_argument("--restart-service", action="store_true")
    parser.add_argument("--panel", default=None)
    parser.add_argument("--apps", default=None, help="Comma-separated app IDs")
    parser.add_argument("--out", type=Path, default=None, help="Output file path for host-contract-export")
    parser.add_argument("--self-test", action="store_true")
    return parser


def run_core_cli(argv: list[str] | None = None, *, backend: Any | None = None) -> int:
    parser = build_core_arg_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not args.command:
        parser.print_help()
        return 2
    apps = [x.strip() for x in args.apps.split(",")] if args.apps else None
    rc, data = dispatch_core_command(
        args.command,
        backend=backend,
        platform_name=args.platform,
        home_dir=args.home,
        managed_policy_path=args.managed_policy,
        enabled=_parse_bool_flag(args.enabled),
        mark_completed=bool(args.mark_completed),
        panel=args.panel,
        app_ids=apps,
        out_path=args.out,
        restart_service=bool(args.restart_service),
    )
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return rc


def run_self_test() -> int:
    # 1. Verify redact_secrets masks credentials cleanly
    leaky = {
        "apiKey": "abc-live-1234",
        "nested": {"clientToken": "nidoai_0123456789abcdef", "safeLabel": "NidoSuite"},
        "values": ["sk-test0123456789", "ok"],
    }
    red = redact_secrets(leaky)
    assert red["apiKey"] == "[REDACTED]"
    assert red["nested"]["clientToken"] == "[REDACTED]"
    assert red["nested"]["safeLabel"] == "NidoSuite"
    assert red["values"] == ["[REDACTED]", "ok"]

    # 2. Exercise all commands cleanly across linux, darwin, and win32
    from platform_adapter import MacOSBundlePackageAdapter, NoopServiceAdapter, WindowsSuitePackageAdapter

    with tempfile.TemporaryDirectory(prefix="nido-core-api-selftest-") as td:
        root = Path(td)
        for pid in ("linux", "darwin", "win32"):
            home = root / f"home_{pid}"
            noop_svc = NoopServiceAdapter()
            pkg_adapter = None
            if pid == "darwin":
                app_dir = root / "mac_apps"
                (app_dir / "NidoOffice.app").mkdir(parents=True, exist_ok=True)
                pkg_adapter = MacOSBundlePackageAdapter(home_dir=home, applications_dirs=(app_dir,))
            elif pid == "win32":
                win_dir = root / "win_apps"
                (win_dir / "NidoBox").mkdir(parents=True, exist_ok=True)
                pkg_adapter = WindowsSuitePackageAdapter(home_dir=home, install_roots=(win_dir,))

            adapter = create_platform_adapter(
                pid,
                home_dir=home,
                service_adapter=noop_svc,
                package_adapter=pkg_adapter,
            )
            be = NidoCoreEngine(
                secret_store=NidoSecretStore(platform=pid, env={"NIDOAI_SECRET_STORE": "file"}),
                platform_adapter=adapter,
            )

            rc, cap = dispatch_core_command("capabilities", backend=be)
            assert rc == 0 and cap["apiVersion"] == CORE_API_VERSION and cap["platform"] == pid
            assert cap["secretStoreMode"] != "[REDACTED]" and cap["secretStoreLabel"] != "[REDACTED]"

            rc, hc = dispatch_core_command("host-contract", backend=be)
            assert rc == 0 and hc["descriptor"]["contractVersion"] == 1

            exported_path = root / f"host_{pid}.json"
            rc, ex = dispatch_core_command("host-contract-export", backend=be, out_path=exported_path)
            assert rc == 0 and exported_path.is_file()
            assert json.loads(exported_path.read_text(encoding="utf-8"))["platform"] == pid

            rc, on_res = dispatch_core_command("ai-set", backend=be, enabled=True, mark_completed=True)
            assert rc == 0 and on_res["aiEnabled"] is True

            rc, st = dispatch_core_command("ai-status", backend=be)
            assert rc == 0 and st["policy"]["aiEnabled"] is True and st["onboardingRequired"] is False

            rc, ac = dispatch_core_command("account-status", backend=be)
            assert rc == 0 and "account" in ac

            rc, ap = dispatch_core_command("apps-status", backend=be)
            assert rc == 0 and "apps" in ap
            if pid == "darwin":
                assert ap["apps"]["nidooffice-desktop"] is True
            elif pid == "win32":
                assert ap["apps"]["nidobox"] is True

            if pid in ("darwin", "win32"):
                rc, pn = dispatch_core_command("settings-panel-plan", backend=be, panel="network")
                assert rc == 0 and pn["panel"] == "network" and len(pn["argv"]) >= 2

            rc, sh = dispatch_core_command("suite-health", backend=be)
            assert rc == 0 and sh["hostContract"]["platform"] == pid

        # 3. Verify fail-closed locked org policy rejects ai-set --enabled true on non-Linux
        locked_home = root / "locked_mac"
        mpol_file = locked_home / "managed-policy.json"
        mpol_file.parent.mkdir(parents=True, exist_ok=True)
        mpol_file.write_text('{"managed": true, "ai": {"mode": "disabled"}}\n', encoding="utf-8")
        locked_be = _build_backend(
            platform_name="darwin",
            home_dir=locked_home,
            managed_policy_path=mpol_file,
        )
        rc, locked_res = dispatch_core_command("ai-set", backend=locked_be, enabled=True)
        assert rc == 2 and locked_res["ok"] is False and locked_res["error"] == "ai_policy_locked"

    if __name__ == "__main__":
        assert "app" not in sys.modules and "gi" not in sys.modules, "core_api must never import app or gi"
    print("core_api --self-test: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_core_cli())
