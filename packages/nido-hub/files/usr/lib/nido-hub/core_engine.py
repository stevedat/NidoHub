#!/usr/bin/env python3
"""Standalone, zero-GTK Nido Core backend engine shared by NidoOS and Nido Suite.

Encapsulates AI policy evaluation/persistence, client token & environment file
management, Nido Account orchestration, platform path resolution, and OS capability
gating via `platform_adapter.py` without importing `app.py` or GTK4/Libadwaita.
"""

from __future__ import annotations

import datetime
import importlib
import json
import os
import secrets
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from i18n import tr
from managed_policy import (
    effective_ai_state,
    effective_hub_locks,
    evaluate_ai_policy_state,
    is_exam_mode_active,
    load_managed_policy as _load_managed_policy_fn,
)
from platform_adapter import create_platform_adapter


def _spawn_detached_process(argv: list[str]) -> bool:
    """Spawn a detached external process and reap it in a daemon thread."""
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


class NidoCoreEngine:
    """Cross-platform, headless Nido Core engine decoupled from GTK4 and app.py."""

    def __init__(
        self,
        home_dir: Path | None = None,
        catalog_path: Path | None = None,
        secret_store: Any = None,
        managed_policy_path: Path | None = None,
        platform_adapter: Any = None,
    ) -> None:
        self._is_custom_home = home_dir is not None
        if platform_adapter is not None:
            self._platform_adapter = platform_adapter
        else:
            platform_hint = (os.environ.get("NIDO_HUB_PLATFORM") or "linux").strip() or "linux"
            self._platform_adapter = create_platform_adapter(
                platform_name=platform_hint,
                home_dir=home_dir,
                catalog_path=catalog_path,
                managed_policy_path=managed_policy_path,
            )
        paths = self._platform_adapter.paths
        self.home_dir = paths.home_dir
        self.nidoai_dir = paths.nidoai_dir
        self.config_dir = paths.config_dir
        self.catalog_path = catalog_path or paths.catalog_path
        self._managed_policy_path = (
            managed_policy_path
            if managed_policy_path is not None
            else (paths.managed_policy_path if self._platform_adapter.platform_id != "linux" else None)
        )
        self._ai_disabled_marker_path: Path | None = (
            paths.ai_disabled_marker_path if self._platform_adapter.platform_id != "linux" else None
        )
        self._secret_store = secret_store
        self._nido_account: Any = None

    @property
    def platform_adapter(self) -> Any:
        return self._platform_adapter

    def get_platform_capabilities(self) -> dict[str, Any]:
        return dict(getattr(self._platform_adapter, "capabilities", {}))

    @property
    def secret_store(self) -> Any:
        if self._secret_store is None:
            store_cls = importlib.import_module("agent_accounts").NidoSecretStore
            if self._is_custom_home:
                self._secret_store = store_cls(env={"NIDOAI_SECRET_STORE": "file"})
            else:
                self._secret_store = store_cls(platform=getattr(self._platform_adapter, "platform_id", None))
        return self._secret_store

    @secret_store.setter
    def secret_store(self, value: Any) -> None:
        self._secret_store = value

    @property
    def nido_account(self) -> Any:
        if self._nido_account is None:
            acct_cls = importlib.import_module("nido_account").NidoAccountManager
            self._nido_account = acct_cls(
                home_dir=self.home_dir,
                nidoai_dir=self.nidoai_dir,
                config_dir=self.config_dir,
                secret_store=self.secret_store,
            )
        return self._nido_account

    @nido_account.setter
    def nido_account(self, value: Any) -> None:
        self._nido_account = value

    @property
    def env_file(self) -> Path:
        return self.nidoai_dir / ".env.local"

    @property
    def welcome_done_file(self) -> Path:
        return self.config_dir / "welcome-done"

    @property
    def ai_policy_file(self) -> Path:
        return self.config_dir / "ai-policy.json"

    def load_managed_policy(self) -> dict[str, Any]:
        return _load_managed_policy_fn(
            self._managed_policy_path,
            ai_disabled_marker=self._ai_disabled_marker_path,
            platform_name=getattr(self._platform_adapter, "platform_id", None),
        )

    def get_hub_locks(self) -> dict[str, bool]:
        return effective_hub_locks(self.load_managed_policy())

    def load_ai_policy(self) -> dict[str, Any]:
        mpol = self.load_managed_policy()
        state = evaluate_ai_policy_state(
            managed_policy_path=self._managed_policy_path,
            ai_disabled_marker=self._ai_disabled_marker_path,
            user_policy_path=self.ai_policy_file,
            env_file_path=self.env_file,
            platform_name=getattr(self._platform_adapter, "platform_id", None),
        )
        exam_active = is_exam_mode_active(mpol)

        base: dict[str, Any]
        if self.ai_policy_file.is_file():
            try:
                raw = json.loads(self.ai_policy_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    base = {
                        "schemaVersion": 1,
                        "setupCompleted": bool(raw.get("setupCompleted", False)),
                        "aiEnabled": bool(state["enabled"]),
                        "signedInProviders": list(raw.get("signedInProviders") or []),
                        "updatedAt": str(raw.get("updatedAt") or ""),
                    }
                else:
                    base = {}
            except (OSError, ValueError):
                base = {}
        else:
            base = {}

        if not base:
            base = {
                "schemaVersion": 1,
                "setupCompleted": self.welcome_done_file.is_file(),
                "aiEnabled": bool(state["enabled"]),
                "signedInProviders": [],
                "updatedAt": "",
            }

        base["policyReason"] = state["reason"]
        base["policySource"] = state["source"]
        base["policyError"] = state["policyError"]
        base["policyRemediation"] = state["remediation"]

        if mpol.get("managed") or state.get("managed"):
            if mpol.get("skipOnboarding") and not state.get("policyError"):
                base["setupCompleted"] = True
            base["aiEnabled"] = bool(state["enabled"])
            base["managed"] = True
            base["managedLocked"] = bool(state["locked"])
            base["managedAiMode"] = str(state["mode"])
            base["examModeActive"] = exam_active
            base["orgName"] = str(mpol.get("orgName") or "")
            base["fleetGroup"] = str(mpol.get("fleetGroup") or "")
        return base

    def is_ai_enabled(self) -> bool:
        return bool(self.load_ai_policy().get("aiEnabled", True))

    def is_onboarding_required(self) -> bool:
        pol = self.load_ai_policy()
        if pol.get("managed") and self.load_managed_policy().get("skipOnboarding"):
            return False
        return not bool(pol.get("setupCompleted", False))

    def _write_ai_policy(
        self,
        setup_completed: bool,
        ai_enabled: bool,
        signed_in_providers: list[str] | None = None,
    ) -> dict[str, Any]:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        payload = {
            "schemaVersion": 1,
            "setupCompleted": bool(setup_completed),
            "aiEnabled": bool(ai_enabled),
            "signedInProviders": list(signed_in_providers or []),
            "updatedAt": now_iso,
        }
        fd, tmp_name = tempfile.mkstemp(dir=str(self.config_dir), prefix=".ai-policy.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, self.ai_policy_file)
            os.chmod(self.ai_policy_file, 0o600)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return payload

    def _on_gateway_activated(self, restart_service: bool) -> None:
        """Subclass hook triggered after enabling/starting the AI gateway."""

    def _on_gateway_deactivated(self, restart_service: bool) -> None:
        """Subclass hook triggered before stopping/disabling the AI gateway."""

    def _apply_gateway_service_state(self, active: bool, restart_service: bool = True) -> None:
        if not active:
            runtime_file = self.nidoai_dir / "runtime.json"
            if runtime_file.exists():
                try:
                    runtime_file.unlink()
                except OSError:
                    pass
        if active:
            self._platform_adapter.services.apply_gateway_state(active=True, restart_service=restart_service)
            self._on_gateway_activated(restart_service)
        else:
            self._on_gateway_deactivated(restart_service)
            self._platform_adapter.services.apply_gateway_state(active=False, restart_service=restart_service)

    def set_ai_enabled(
        self,
        enabled: bool,
        restart_service: bool = True,
        mark_completed: bool = False,
        signed_in_providers: list[str] | None = None,
    ) -> str:
        policy_state = evaluate_ai_policy_state(
            managed_policy_path=self._managed_policy_path,
            ai_disabled_marker=self._ai_disabled_marker_path,
            user_policy_path=self.ai_policy_file,
            env_file_path=self.env_file,
            platform_name=getattr(self._platform_adapter, "platform_id", None),
        )
        mpol = self.load_managed_policy()
        forced_ai, ai_mode, _ = effective_ai_state(mpol)
        if policy_state.get("reason") == "ai_disabled_marker" and enabled:
            return tr("Quản trị viên đã khóa Trợ lý AI qua hệ thống (/etc/ubuntu-nido/ai-disabled).")
        if mpol.get("_policyError") and enabled:
            return tr("Tệp chính sách quản trị bị lỗi hoặc không đọc được — AI bị khóa tắt an toàn (chạy nido-doctor để kiểm tra).")
        if is_exam_mode_active(mpol) and enabled:
            return tr("Chế độ Thi đang bật — quản trị viên đã khóa Trợ lý AI.")
        if forced_ai is False and enabled:
            return tr("Chính sách tổ chức/trường học đang tắt Trợ lý AI trên máy này.")
        if forced_ai is True and not enabled:
            return tr("Chế độ AI đang được tổ chức quản lý (managed-proxy) — không thể tắt cục bộ.")
        if (
            (self.get_hub_locks().get("lockAiSettings") or policy_state.get("locked"))
            and forced_ai is not None
            and bool(enabled) != bool(forced_ai)
        ):
            return tr("Cấu hình Trợ lý AI đang được quản trị bởi tổ chức.")
        cur = self.load_ai_policy()
        env = self.load_env_file_only()
        if enabled and len(env.get("NIDOAI_CLIENT_TOKEN", "")) < 16:
            env["NIDOAI_CLIENT_TOKEN"] = f"nidoai_{secrets.token_hex(24)}"
        env["NIDOAI_ENABLED"] = "1" if enabled else "0"
        self._write_env_file(env)

        completed = bool(mark_completed or cur.get("setupCompleted", False))
        providers = (
            list(signed_in_providers)
            if signed_in_providers is not None
            else list(cur.get("signedInProviders") or [])
        )
        self._write_ai_policy(completed, enabled, providers)
        if completed:
            self.welcome_done_file.write_text(
                datetime.datetime.now(datetime.timezone.utc).isoformat() + "\n",
                encoding="utf-8",
            )

        self._apply_gateway_service_state(enabled, restart_service=restart_service)

        if enabled:
            return tr("Đã BẬT chế độ AI trên NidoOS.")
        return tr("Đã TẮT chế độ AI trên NidoOS (có thể bật lại bất cứ lúc nào trong NidoHub).")

    def load_env_file_only(self) -> dict[str, str]:
        if not self.env_file.is_file():
            return {}
        data: dict[str, str] = {}
        for raw in self.env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip().strip("'\"")
        return data

    def load_env(self) -> dict[str, str]:
        data = self.load_env_file_only()
        if self.secret_store.is_keyring_active:
            provider_keys = importlib.import_module("agent_accounts").PROVIDER_API_SECRET_KEYS
            for secret_key in provider_keys:
                val = self.secret_store.get_secret(secret_key)
                if val:
                    data[secret_key] = val
        return data

    def _write_env_file(self, env: dict[str, str]) -> None:
        self.nidoai_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.nidoai_dir, 0o700)
        lines = [f"{k}={v}" for k, v in sorted(env.items())]
        fd, tmp_name = tempfile.mkstemp(dir=str(self.nidoai_dir), prefix=".env.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, self.env_file)
            os.chmod(self.env_file, 0o600)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    def ensure_gateway_ready(self, start_service: bool = True) -> None:
        if not self.is_ai_enabled():
            return
        env = self.load_env_file_only()
        if len(env.get("NIDOAI_CLIENT_TOKEN", "")) < 16:
            env["NIDOAI_CLIENT_TOKEN"] = f"nidoai_{secrets.token_hex(24)}"
            self._write_env_file(env)

        if not start_service:
            return

        port = os.environ.get("NIDOAI_PORT") or env.get("NIDOAI_PORT") or "18090"
        url = f"http://127.0.0.1:{port}/healthz"
        import urllib.request

        def _probe_health() -> bool:
            try:
                with urllib.request.urlopen(url, timeout=1.5):
                    return True
            except Exception:
                return False

        if _probe_health():
            return
        self._platform_adapter.services.wake_gateway(port=str(port), health_probe_fn=_probe_health)

    def get_nido_account_status(self, refresh_quota: bool = False) -> dict[str, Any]:
        return self.nido_account.get_status(refresh_quota=refresh_quota)

    def open_external_url(self, url: str) -> bool:
        return bool(self._platform_adapter.desktop.open_external_url(url, spawn_fn=_spawn_detached_process))

    def open_local_path(self, path_str: str) -> bool:
        return bool(self._platform_adapter.desktop.open_local_path(path_str, spawn_fn=_spawn_detached_process))

    def is_package_installed(self, pkg_name: str) -> bool:
        return bool(self._platform_adapter.packages.is_package_installed(pkg_name))

    def are_packages_installed(self, pkg_names: list[str] | tuple[str, ...]) -> dict[str, bool]:
        return dict(self._platform_adapter.packages.are_packages_installed(pkg_names))
