#!/usr/bin/env python3
"""Cross-platform adapter layer decoupling Nido Core / NidoHub from OS plumbing.

Supports three target platforms cleanly behind unified service, package, path,
and desktop integration boundaries:
- `linux`  (`nidoos-distro`)         : systemd --user, APT/dpkg + Polkit helper, GNOME Settings
- `darwin` (`nido-suite-standalone`) : launchd agent, .app bundle probing, macOS System Settings
- `win32`  (`nido-suite-standalone`) : Windows user task/process, Suite folders, ms-settings URIs
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from i18n import tr, tx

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

MACOS_BUNDLE_MAP: dict[str, str] = {
    "nido-hub": "NidoHub.app",
    "nidooffice-desktop": "NidoOffice.app",
    "nidooffice-cli": "NidoOffice.app",
    "nidobox": "NidoBox.app",
    "nidocut": "NidoCut.app",
    "nidoagent-desktop": "NidoAgent.app",
    "vielotus": "SenBoard.app",
}

WINDOWS_SUITE_FOLDER_MAP: dict[str, str] = {
    "nido-hub": "NidoHub",
    "nidooffice-desktop": "NidoOffice",
    "nidooffice-cli": "NidoOffice",
    "nidobox": "NidoBox",
    "nidocut": "NidoCut",
    "nidoagent-desktop": "NidoAgent",
    "vielotus": "SenBoard",
}

MACOS_SETTINGS_PANEL_URIS: dict[str, str] = {
    "wifi": "x-apple.systempreferences:com.apple.wifi-settings-extension",
    "network": "x-apple.systempreferences:com.apple.Network-Settings.extension",
    "bluetooth": "x-apple.systempreferences:com.apple.BluetoothSettings",
    "sound": "x-apple.systempreferences:com.apple.Sound-Settings.extension",
    "display": "x-apple.systempreferences:com.apple.Displays-Settings.extension",
    "power": "x-apple.systempreferences:com.apple.Battery-Settings.extension",
    "printers": "x-apple.systempreferences:com.apple.Print-Scan-Settings.extension",
    "online-accounts": "x-apple.systempreferences:com.apple.Internet-Accounts-Settings.extension",
    "users": "x-apple.systempreferences:com.apple.Users-Groups-Settings.extension",
    "system": "x-apple.systempreferences:com.apple.SystemProfiler.AboutExtension",
    "about": "x-apple.systempreferences:com.apple.SystemProfiler.AboutExtension",
}

WINDOWS_SETTINGS_PANEL_URIS: dict[str, str] = {
    "wifi": "ms-settings:network-wifi",
    "network": "ms-settings:network",
    "bluetooth": "ms-settings:bluetooth",
    "sound": "ms-settings:sound",
    "display": "ms-settings:display",
    "power": "ms-settings:powersleep",
    "printers": "ms-settings:printers",
    "online-accounts": "ms-settings:emailandaccounts",
    "users": "ms-settings:otherusers",
    "system": "ms-settings:system",
    "about": "ms-settings:about",
}


def normalize_platform_id(platform_name: str | None = None) -> str:
    raw = (platform_name or sys.platform or "linux").strip().lower()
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


@dataclass(frozen=True)
class PlatformPaths:
    platform_id: str
    home_dir: Path
    config_dir: Path
    nidoai_dir: Path
    cache_dir: Path
    managed_policy_path: Path
    ai_disabled_marker_path: Path
    catalog_path: Path


def resolve_platform_paths(
    platform_name: str | None = None,
    *,
    home_dir: Path | None = None,
    env: dict[str, str] | None = None,
    catalog_path: Path | None = None,
    managed_policy_path: Path | None = None,
) -> PlatformPaths:
    pid = normalize_platform_id(platform_name)
    environ = env if env is not None else os.environ
    is_custom_home = home_dir is not None
    resolved_home = home_dir or Path(environ.get("HOME") or str(Path.home()))

    if pid == "darwin":
        app_support = resolved_home / "Library" / "Application Support"
        cfg_dir = app_support / "NidoSuite"
        nidoai_dir = (
            (app_support / "NidoAI")
            if is_custom_home
            else Path(environ.get("NIDOAI_HOME") or str(app_support / "NidoAI"))
        )
        cache_dir = resolved_home / "Library" / "Caches" / "NidoSuite"
        default_mpol = Path("/Library/Application Support/NidoSuite/managed-policy.json")
        default_cat = cfg_dir / "catalog.json"
    elif pid == "win32":
        appdata = (
            (resolved_home / "AppData" / "Roaming")
            if is_custom_home
            else Path(environ.get("APPDATA") or str(resolved_home / "AppData" / "Roaming"))
        )
        localappdata = (
            (resolved_home / "AppData" / "Local")
            if is_custom_home
            else Path(environ.get("LOCALAPPDATA") or str(resolved_home / "AppData" / "Local"))
        )
        progdata = Path(environ.get("PROGRAMDATA") or "C:/ProgramData")
        cfg_dir = appdata / "NidoSuite"
        nidoai_dir = (
            (localappdata / "NidoAI")
            if is_custom_home
            else Path(environ.get("NIDOAI_HOME") or str(localappdata / "NidoAI"))
        )
        cache_dir = localappdata / "NidoSuite" / "Cache"
        default_mpol = progdata / "NidoSuite" / "managed-policy.json"
        default_cat = cfg_dir / "catalog.json"
    elif pid == "ios":
        app_support = resolved_home / "Library" / "Application Support" / "NidoMobile"
        cfg_dir = app_support
        nidoai_dir = app_support / "AI"
        cache_dir = resolved_home / "Library" / "Caches" / "NidoMobile"
        default_mpol = app_support / "managed-policy.json"
        default_cat = app_support / "catalog.json"
    elif pid == "android":
        app_files = resolved_home / "files" / "nido-mobile"
        cfg_dir = app_files
        nidoai_dir = app_files / "ai"
        cache_dir = resolved_home / "cache" / "nido-mobile"
        default_mpol = app_files / "managed-policy.json"
        default_cat = app_files / "catalog.json"
    else:
        if is_custom_home:
            cfg_dir = resolved_home / ".config" / "ubuntu-nido"
            nidoai_dir = resolved_home / ".nidoai"
            cache_dir = resolved_home / ".cache" / "ubuntu-nido"
        else:
            cfg_base = Path(environ.get("XDG_CONFIG_HOME") or str(resolved_home / ".config"))
            cache_base = Path(environ.get("XDG_CACHE_HOME") or str(resolved_home / ".cache"))
            cfg_dir = cfg_base / "ubuntu-nido"
            nidoai_dir = Path(environ.get("NIDOAI_HOME") or str(resolved_home / ".nidoai"))
            cache_dir = cache_base / "ubuntu-nido"
        default_mpol = Path("/etc/ubuntu-nido/managed-policy.json")
        default_cat = Path(environ.get("NIDOHUB_CATALOG") or "/etc/nido-hub/catalog.json")

    resolved_mpol = managed_policy_path or default_mpol
    return PlatformPaths(
        platform_id=pid,
        home_dir=resolved_home,
        config_dir=cfg_dir,
        nidoai_dir=nidoai_dir,
        cache_dir=cache_dir,
        managed_policy_path=resolved_mpol,
        ai_disabled_marker_path=resolved_mpol.parent / "ai-disabled",
        catalog_path=catalog_path or default_cat,
    )


def _default_spawn(argv: list[str]) -> bool:
    try:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


class ServiceManagerAdapter:
    service_manager_name = "abstract"

    def apply_gateway_state(self, *, active: bool, restart_service: bool = True) -> bool:
        return False

    def wake_gateway(self, *, port: str, health_probe_fn: Callable[[], bool] | None = None) -> bool:
        return False

    def stop_local_runtime(self, runtime_name: str, *, home_dir: Path | None = None) -> bool:
        return False


class NoopServiceAdapter(ServiceManagerAdapter):
    service_manager_name = "noop"

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def apply_gateway_state(self, *, active: bool, restart_service: bool = True) -> bool:
        self.calls.append(("apply_gateway_state", {"active": active, "restart_service": restart_service}))
        return True

    def wake_gateway(self, *, port: str, health_probe_fn: Callable[[], bool] | None = None) -> bool:
        self.calls.append(("wake_gateway", {"port": port}))
        return bool(health_probe_fn()) if health_probe_fn else False

    def stop_local_runtime(self, runtime_name: str, *, home_dir: Path | None = None) -> bool:
        self.calls.append(("stop_local_runtime", {"runtime_name": runtime_name}))
        return False


class LinuxSystemdServiceAdapter(ServiceManagerAdapter):
    service_manager_name = "systemd-user"

    def __init__(
        self,
        *,
        runner: Callable[..., subprocess.CompletedProcess[Any]] | None = None,
        which_fn: Callable[[str], str | None] | None = None,
    ) -> None:
        self._runner = runner or subprocess.run
        self._which = which_fn or shutil.which

    def _run_systemctl(self, args: list[str], *, timeout: float = 8.0) -> int:
        if not self._which("systemctl"):
            return 127
        try:
            res = self._runner(
                ["systemctl", "--user", *args],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
            )
            return int(getattr(res, "returncode", 1))
        except Exception:
            return 1

    def apply_gateway_state(self, *, active: bool, restart_service: bool = True) -> bool:
        if not restart_service or not self._which("systemctl"):
            return False
        if active:
            self._run_systemctl(["unmask", "nidoai-gateway.socket", "nidoai-gateway.service"])
            self._run_systemctl(["disable", "nidoai-gateway.service"])
            self._run_systemctl(["enable", "--now", "nidoai-gateway.socket"])
            rc = self._run_systemctl(["restart", "nidoai-gateway.service"])
            if rc != 0:
                self._run_systemctl(["start", "nidoai-gateway.service"])
        else:
            self._run_systemctl(["disable", "--now", "nidoai-gateway.socket", "nidoai-gateway.service"])
            self._run_systemctl(["stop", "nidoai-gateway.socket", "nidoai-gateway.service"])
            self._run_systemctl(["mask", "nidoai-gateway.socket"])
            self._run_systemctl(["disable", "--now", "ollama.service"])
            self._run_systemctl(["stop", "ollama.service"])
        return True

    def wake_gateway(self, *, port: str, health_probe_fn: Callable[[], bool] | None = None) -> bool:
        if not self._which("systemctl"):
            return False
        self._run_systemctl(["unmask", "nidoai-gateway.socket"])
        self._run_systemctl(["start", "nidoai-gateway.socket"])
        self._run_systemctl(["start", "nidoai-gateway.service"])
        if health_probe_fn is not None:
            for _ in range(6):
                if health_probe_fn():
                    return True
                time.sleep(0.25)
            return False
        url = f"http://127.0.0.1:{port}/healthz"
        import urllib.request

        for _ in range(6):
            try:
                with urllib.request.urlopen(url, timeout=0.4):
                    return True
            except Exception:
                time.sleep(0.25)
        return False

    def stop_local_runtime(self, runtime_name: str, *, home_dir: Path | None = None) -> bool:
        if runtime_name != "ollama":
            return False
        if not home_dir or not self._which("systemctl"):
            return False
        user_unit = home_dir / ".config" / "systemd" / "user" / "ollama.service"
        if not user_unit.is_file():
            return False
        return self._run_systemctl(["stop", "ollama.service"]) == 0


class MacOSLaunchdServiceAdapter(ServiceManagerAdapter):
    service_manager_name = "launchd"

    def __init__(
        self,
        *,
        home_dir: Path | None = None,
        runner: Callable[..., Any] | None = None,
        which_fn: Callable[[str], str | None] | None = None,
    ) -> None:
        self._home_dir = home_dir or Path.home()
        self._runner = runner or subprocess.run
        self._which = which_fn or shutil.which

    @property
    def plist_path(self) -> Path:
        return self._home_dir / "Library" / "LaunchAgents" / "com.nidoholdings.nidoai-gateway.plist"

    def apply_gateway_state(self, *, active: bool, restart_service: bool = True) -> bool:
        if not restart_service or not self._which("launchctl") or not self.plist_path.is_file():
            return False
        domain = f"gui/{os.getuid()}" if hasattr(os, "getuid") else "gui/501"
        args = (
            ["launchctl", "bootstrap", domain, str(self.plist_path)]
            if active
            else ["launchctl", "bootout", domain, str(self.plist_path)]
        )
        try:
            res = self._runner(args, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            return int(getattr(res, "returncode", 1)) == 0
        except Exception:
            return False

    def wake_gateway(self, *, port: str, health_probe_fn: Callable[[], bool] | None = None) -> bool:
        if self.apply_gateway_state(active=True, restart_service=True) and health_probe_fn:
            return bool(health_probe_fn())
        return False

    def stop_local_runtime(self, runtime_name: str, *, home_dir: Path | None = None) -> bool:
        return False


class WindowsServiceAdapter(ServiceManagerAdapter):
    service_manager_name = "windows-task"

    def apply_gateway_state(self, *, active: bool, restart_service: bool = True) -> bool:
        return False

    def wake_gateway(self, *, port: str, health_probe_fn: Callable[[], bool] | None = None) -> bool:
        return bool(health_probe_fn()) if health_probe_fn else False

    def stop_local_runtime(self, runtime_name: str, *, home_dir: Path | None = None) -> bool:
        return False


class PackageManagerAdapter:
    backend_name = "abstract"

    def is_package_installed(self, pkg_name: str) -> bool:
        return False

    def are_packages_installed(self, pkg_names: list[str] | tuple[str, ...]) -> dict[str, bool]:
        return {str(p): bool(self.is_package_installed(str(p))) for p in pkg_names}

    def run_privileged_helper(
        self,
        subcmd: list[str],
        *,
        lang: str = "vi",
        stdin_text: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[bool, str]:
        return False, tx(
            "Tính năng quản trị hệ điều hành chỉ áp dụng trên NidoOS.",
            "OS management features are only available on NidoOS.",
        )


class LinuxAptPackageAdapter(PackageManagerAdapter):
    backend_name = "apt-dpkg"

    def __init__(
        self,
        *,
        helper_path: Path = Path("/usr/libexec/nido-hub/nido-pkg-helper"),
        runner: Callable[..., subprocess.CompletedProcess[Any]] | None = None,
        which_fn: Callable[[str], str | None] | None = None,
    ) -> None:
        self._helper_path = helper_path
        self._runner = runner or subprocess.run
        self._which = which_fn or shutil.which

    def is_package_installed(self, pkg_name: str) -> bool:
        dpkg_query = self._which("dpkg-query")
        if not dpkg_query:
            return False
        res = self._runner(
            [dpkg_query, "-W", "-f=${Status}", pkg_name],
            check=False,
            capture_output=True,
            text=True,
        )
        return res.returncode == 0 and "install ok installed" in (res.stdout or "")

    def are_packages_installed(self, pkg_names: list[str] | tuple[str, ...]) -> dict[str, bool]:
        ordered: list[str] = []
        seen: set[str] = set()
        for raw in pkg_names:
            name = str(raw).strip()
            if name and name not in seen:
                seen.add(name)
                ordered.append(name)
        if not ordered:
            return {}
        if len(ordered) == 1:
            return {ordered[0]: self.is_package_installed(ordered[0])}
        dpkg_query = self._which("dpkg-query")
        if not dpkg_query:
            return {name: False for name in ordered}
        result = {name: False for name in ordered}
        try:
            res = self._runner(
                [dpkg_query, "-W", "-f=${Package}\t${Status}\n", *ordered],
                check=False,
                capture_output=True,
                text=True,
            )
            # dpkg-query exits 1 when any requested package is missing while still emitting stdout for installed ones.
            for line in (res.stdout or "").splitlines():
                if "\t" not in line:
                    continue
                pkg_id, status = line.split("\t", 1)
                pkg_id = pkg_id.strip()
                if pkg_id in result:
                    result[pkg_id] = "install ok installed" in status
        except Exception:
            return {name: False for name in ordered}
        return result

    def run_privileged_helper(
        self,
        subcmd: list[str],
        *,
        lang: str = "vi",
        stdin_text: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[bool, str]:
        if not self._helper_path.is_file():
            return False, tr("Không tìm thấy trình hỗ trợ quản trị hệ thống.")
        argv = [str(self._helper_path), "--lang", lang, *subcmd]
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            pkexec_bin = self._which("pkexec")
            if not pkexec_bin:
                return False, tr("Cần quyền quản trị viên để thực hiện tác vụ này.")
            argv = [pkexec_bin, *argv]
        try:
            proc = self._runner(
                argv,
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, tr("Tác vụ quản trị mất quá nhiều thời gian — vui lòng kiểm tra lại kết nối máy chủ.")
        except Exception as exc:
            return False, tx(f"Không thể thực thi tác vụ quản trị: {exc}", f"Failed to run management task: {exc}")

        last_done = ""
        for line in (proc.stdout or "").splitlines():
            if line.startswith("NIDO_PROGRESS:"):
                parts = line.split(":", 4)
                if len(parts) == 5 and parts[4].strip():
                    last_done = parts[4].strip()
        if proc.returncode == 0:
            return True, last_done or tr("Đã hoàn tất tác vụ quản trị.")
        if proc.returncode in (126, 127):
            return False, tr("Đã hủy xác thực quyền quản trị.")
        err_msg = (proc.stderr or proc.stdout or "").strip()
        return False, (err_msg.splitlines()[-1][:180] if err_msg else tr("Không thể hoàn tất tác vụ quản trị."))


class MacOSBundlePackageAdapter(PackageManagerAdapter):
    backend_name = "macos-app-bundle"

    def __init__(
        self,
        *,
        home_dir: Path | None = None,
        applications_dirs: tuple[Path, ...] | None = None,
    ) -> None:
        resolved_home = home_dir or Path.home()
        self._app_dirs = applications_dirs or (
            Path("/Applications"),
            resolved_home / "Applications",
        )

    def is_package_installed(self, pkg_name: str) -> bool:
        bundle_name = MACOS_BUNDLE_MAP.get(pkg_name)
        if not bundle_name:
            return False
        return any((base / bundle_name).exists() for base in self._app_dirs)


class WindowsSuitePackageAdapter(PackageManagerAdapter):
    backend_name = "windows-suite"

    def __init__(
        self,
        *,
        home_dir: Path | None = None,
        env: dict[str, str] | None = None,
        install_roots: tuple[Path, ...] | None = None,
    ) -> None:
        resolved_home = home_dir or Path.home()
        environ = env if env is not None else os.environ
        prog_files = Path(environ.get("ProgramFiles") or environ.get("PROGRAMFILES") or "C:/Program Files") / "NidoSuite"
        local_prog = Path(environ.get("LOCALAPPDATA") or str(resolved_home / "AppData/Local")) / "Programs" / "NidoSuite"
        self._roots = install_roots or (prog_files, local_prog)

    def is_package_installed(self, pkg_name: str) -> bool:
        folder_name = WINDOWS_SUITE_FOLDER_MAP.get(pkg_name)
        if not folder_name:
            return False
        return any((root / folder_name).exists() for root in self._roots)


class MobileServiceAdapter(ServiceManagerAdapter):
    service_manager_name = "mobile-os-lifecycle"


class MobilePackageAdapter(PackageManagerAdapter):
    def __init__(self, platform_id: str) -> None:
        self.backend_name = "ios-app-store" if platform_id == "ios" else "android-play-store"


class DesktopIntegrationAdapter:
    platform_id = "abstract"

    def open_external_url(self, url: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        return False

    def open_local_path(self, path_str: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        return False

    def build_settings_panel_argv(self, panel: str) -> list[str]:
        raise NotImplementedError

    def launch_settings_panel(
        self,
        panel: str,
        *,
        spawn_fn: Callable[[list[str]], bool] | None = None,
    ) -> tuple[bool, str]:
        launcher = spawn_fn or _default_spawn
        try:
            argv = self.build_settings_panel_argv(panel)
            if launcher(argv):
                return True, tx("Đã mở Cài đặt hệ thống NidoOS.", "Opened NidoOS System Settings.")
            return False, tr("Không thể mở Cài đặt hệ thống NidoOS.")
        except Exception as exc:
            return False, str(exc)


class LinuxGnomeDesktopAdapter(DesktopIntegrationAdapter):
    platform_id = "linux"

    def __init__(self, *, which_fn: Callable[[str], str | None] | None = None) -> None:
        self._which = which_fn or shutil.which

    def open_external_url(self, url: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        launcher = spawn_fn or _default_spawn
        opener = self._which("xdg-open") or self._which("open")
        if not opener:
            return False
        return launcher([opener, url])

    def open_local_path(self, path_str: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        cleaned = (path_str or "").strip()
        if not cleaned:
            return False
        launcher = spawn_fn or _default_spawn
        opener = self._which("xdg-open") or self._which("open")
        if not opener:
            return False
        return launcher([opener, cleaned])

    def build_settings_panel_argv(self, panel: str) -> list[str]:
        if panel not in ALLOWED_SETTINGS_PANELS:
            raise ValueError(f"Unsupported settings panel: {panel!r}")
        gcc = self._which("gnome-control-center")
        if not gcc:
            raise FileNotFoundError(tr("Không tìm thấy Cài đặt hệ thống NidoOS."))
        return [gcc, panel]


class MacOSDesktopAdapter(DesktopIntegrationAdapter):
    platform_id = "darwin"

    def __init__(self, *, which_fn: Callable[[str], str | None] | None = None) -> None:
        self._which = which_fn or shutil.which

    def open_external_url(self, url: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        launcher = spawn_fn or _default_spawn
        opener = self._which("open") or "/usr/bin/open"
        return launcher([opener, url])

    def open_local_path(self, path_str: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        cleaned = (path_str or "").strip()
        if not cleaned:
            return False
        launcher = spawn_fn or _default_spawn
        opener = self._which("open") or "/usr/bin/open"
        return launcher([opener, cleaned])

    def build_settings_panel_argv(self, panel: str) -> list[str]:
        if panel not in ALLOWED_SETTINGS_PANELS:
            raise ValueError(f"Unsupported settings panel: {panel!r}")
        opener = self._which("open") or "/usr/bin/open"
        uri = MACOS_SETTINGS_PANEL_URIS[panel]
        return [opener, uri]


class WindowsDesktopAdapter(DesktopIntegrationAdapter):
    platform_id = "win32"

    @staticmethod
    def _is_safe_http_url(url: str) -> bool:
        try:
            parsed = urllib.parse.urlparse((url or "").strip())
            return parsed.scheme in ("http", "https") and bool(parsed.netloc)
        except Exception:
            return False

    def open_external_url(self, url: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        if not self._is_safe_http_url(url):
            return False
        launcher = spawn_fn or _default_spawn
        return launcher(["cmd", "/c", "start", "", url])

    def open_local_path(self, path_str: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        cleaned = (path_str or "").strip()
        if not cleaned or cleaned.lower().startswith(("javascript:", "vbscript:")):
            return False
        if any(ch in cleaned for ch in ("&", "|", ";", "\n", "\r")):
            return False
        launcher = spawn_fn or _default_spawn
        return launcher(["cmd", "/c", "start", "", cleaned])

    def build_settings_panel_argv(self, panel: str) -> list[str]:
        if panel not in ALLOWED_SETTINGS_PANELS:
            raise ValueError(f"Unsupported settings panel: {panel!r}")
        return ["cmd", "/c", "start", "", WINDOWS_SETTINGS_PANEL_URIS[panel]]


class MobileDesktopAdapter(DesktopIntegrationAdapter):
    def __init__(self, platform_id: str) -> None:
        self.platform_id = platform_id

    @staticmethod
    def _is_safe_mobile_url(url: str) -> bool:
        try:
            parsed = urllib.parse.urlparse((url or "").strip())
            if parsed.scheme == "https" and bool(parsed.netloc):
                return True
            return parsed.scheme in {"nido", "nidohub", "nidooffice", "nidobox", "nidocut", "hylki"}
        except Exception:
            return False

    def open_external_url(self, url: str, *, spawn_fn: Callable[[list[str]], bool] | None = None) -> bool:
        return self._is_safe_mobile_url(url)

    def build_settings_panel_argv(self, panel: str) -> list[str]:
        raise FileNotFoundError(f"Mobile shell manages settings natively ({self.platform_id}: {panel})")


@dataclass
class PlatformAdapter:
    platform_id: str
    edition: str
    paths: PlatformPaths
    services: ServiceManagerAdapter
    packages: PackageManagerAdapter
    desktop: DesktopIntegrationAdapter
    capabilities: dict[str, Any] = field(default_factory=dict)


def build_platform_capabilities(platform_id: str) -> dict[str, Any]:
    if platform_id == "linux":
        return {
            "platform": "linux",
            "edition": "nidoos-distro",
            "systemPackages": True,
            "drivers": True,
            "printers": True,
            "fleetPrivilegeBridge": True,
            "osRecovery": True,
            "aiGateway": True,
            "nidoAccount": True,
            "localSubprocess": True,
            "localGateway": True,
            "remoteAiGateway": True,
            "transports": ["http-loopback", "uds", "cli-json", "mcp-unix", "uri-scheme"],
            "nativeGui": "gtk4-libadwaita",
        }
    if platform_id == "darwin":
        return {
            "platform": "darwin",
            "edition": "nido-suite-standalone",
            "systemPackages": False,
            "drivers": False,
            "printers": False,
            "fleetPrivilegeBridge": False,
            "osRecovery": False,
            "aiGateway": True,
            "nidoAccount": True,
            "localSubprocess": True,
            "localGateway": True,
            "remoteAiGateway": True,
            "transports": ["http-loopback", "cli-json", "uri-scheme"],
            "nativeGui": "pending-macos-shell",
        }
    if platform_id == "ios":
        return {
            "platform": "ios",
            "edition": "nido-mobile-client",
            "systemPackages": False,
            "drivers": False,
            "printers": False,
            "fleetPrivilegeBridge": False,
            "osRecovery": False,
            "aiGateway": False,
            "nidoAccount": True,
            "localSubprocess": False,
            "localGateway": False,
            "remoteAiGateway": True,
            "transports": ["https-remote", "uri-scheme"],
            "secretStoreMode": "ios-keychain",
            "nativeGui": "pending-ios-shell",
        }
    if platform_id == "android":
        return {
            "platform": "android",
            "edition": "nido-mobile-client",
            "systemPackages": False,
            "drivers": False,
            "printers": False,
            "fleetPrivilegeBridge": False,
            "osRecovery": False,
            "aiGateway": False,
            "nidoAccount": True,
            "localSubprocess": False,
            "localGateway": False,
            "remoteAiGateway": True,
            "transports": ["https-remote", "uri-scheme"],
            "secretStoreMode": "android-keystore",
            "nativeGui": "pending-android-shell",
        }
    return {
        "platform": "win32",
        "edition": "nido-suite-standalone",
        "systemPackages": False,
        "drivers": False,
        "printers": False,
        "fleetPrivilegeBridge": False,
        "osRecovery": False,
        "aiGateway": True,
        "nidoAccount": True,
        "localSubprocess": True,
        "localGateway": True,
        "remoteAiGateway": True,
        "transports": ["http-loopback", "cli-json", "uri-scheme"],
        "nativeGui": "pending-windows-shell",
    }


def create_platform_adapter(
    platform_name: str | None = None,
    *,
    home_dir: Path | None = None,
    env: dict[str, str] | None = None,
    catalog_path: Path | None = None,
    managed_policy_path: Path | None = None,
    service_adapter: ServiceManagerAdapter | None = None,
    package_adapter: PackageManagerAdapter | None = None,
    desktop_adapter: DesktopIntegrationAdapter | None = None,
) -> PlatformAdapter:
    pid = normalize_platform_id(platform_name)
    paths = resolve_platform_paths(
        pid,
        home_dir=home_dir,
        env=env,
        catalog_path=catalog_path,
        managed_policy_path=managed_policy_path,
    )
    caps = build_platform_capabilities(pid)
    if pid == "darwin":
        svc = service_adapter or MacOSLaunchdServiceAdapter(home_dir=paths.home_dir)
        pkg = package_adapter or MacOSBundlePackageAdapter(home_dir=paths.home_dir)
        desk = desktop_adapter or MacOSDesktopAdapter()
    elif pid == "win32":
        svc = service_adapter or WindowsServiceAdapter()
        pkg = package_adapter or WindowsSuitePackageAdapter(home_dir=paths.home_dir, env=env)
        desk = desktop_adapter or WindowsDesktopAdapter()
    elif pid in ("ios", "android"):
        svc = service_adapter or MobileServiceAdapter()
        pkg = package_adapter or MobilePackageAdapter(pid)
        desk = desktop_adapter or MobileDesktopAdapter(pid)
    else:
        svc = service_adapter or LinuxSystemdServiceAdapter()
        pkg = package_adapter or LinuxAptPackageAdapter()
        desk = desktop_adapter or LinuxGnomeDesktopAdapter()

    return PlatformAdapter(
        platform_id=pid,
        edition=str(caps["edition"]),
        paths=paths,
        services=svc,
        packages=pkg,
        desktop=desk,
        capabilities=caps,
    )


def build_host_contract_descriptor(adapter: PlatformAdapter) -> dict[str, Any]:
    """Build a NidoOS / Nido Suite / Nido Mobile Host Contract v1 descriptor for the target platform."""
    pid = adapter.platform_id
    is_linux = pid == "linux"
    is_mobile = pid in ("ios", "android")
    transports = list(adapter.capabilities.get("transports") or [])
    if is_mobile:
        return {
            "contractVersion": 1,
            "platform": pid,
            "edition": adapter.edition,
            "hostName": "Nido Mobile",
            "hostUiName": "Nido",
            "serviceManager": adapter.services.service_manager_name,
            "packageManager": adapter.packages.backend_name,
            "transports": transports,
            "ai": {
                "transport": "https-remote",
                "requireTls": True,
                "policyFile": str(adapter.paths.config_dir / "ai-policy.json"),
                "envFile": str(adapter.paths.nidoai_dir / ".env.local"),
                "runtimeFile": str(adapter.paths.nidoai_dir / "runtime.json"),
                "managedPolicyFile": str(adapter.paths.managed_policy_path),
                "defaultPort": None,
            },
            "capabilities": dict(adapter.capabilities),
        }

    descriptor: dict[str, Any] = {
        "contractVersion": 1,
        "platform": pid,
        "edition": adapter.edition,
        "hostName": "NidoOS" if is_linux else "Nido Suite",
        "hostUiName": "NidoHub" if is_linux else "NidoHub Suite",
        "serviceManager": adapter.services.service_manager_name,
        "packageManager": adapter.packages.backend_name,
        "transports": transports,
        "ai": {
            "policyFile": str(adapter.paths.config_dir / "ai-policy.json"),
            "envFile": str(adapter.paths.nidoai_dir / ".env.local"),
            "runtimeFile": str(adapter.paths.nidoai_dir / "runtime.json"),
            "managedPolicyFile": str(adapter.paths.managed_policy_path),
            "defaultPort": 18090,
        },
        "capabilities": dict(adapter.capabilities),
    }
    if is_linux:
        bridge = "/usr/libexec/ubuntu-nido/nido-host-bridge"
        descriptor["bridgeBin"] = bridge
        descriptor["ai"].update(
            {
                "stateCommand": [bridge, "ai-state"],
                "setCommand": [bridge, "ai-set"],
                "wakeCommand": [bridge, "wake-ai"],
                "settingsCommand": [bridge, "open-ai-settings"],
            }
        )
        descriptor["updates"] = {
            "statusFile": str(adapter.paths.cache_dir / "update-status.json"),
            "openCommand": [bridge, "open-updates", "{app}"],
        }
        descriptor["telemetry"] = {
            "crashHookCommand": [bridge, "report-crash"],
        }
        descriptor["apps"] = {
            "nidobox": {
                "trayBin": "/usr/libexec/ubuntu-nido/nidobox-tray",
                "trayDbusName": "com.nidoholdings.NidoBoxTray",
                "statusCommand": ["/usr/libexec/ubuntu-nido/nidobox-tray", "--status-json"],
                "actionCommand": ["/usr/libexec/ubuntu-nido/nidobox-tray", "--action", "{action}"],
                "uriHandler": "/usr/libexec/ubuntu-nido/nido-box-uri-open",
            },
            "email": {
                "mcpBridgeBin": "/usr/libexec/ubuntu-nido/hylki-mcp-service",
                "cliBin": "/usr/bin/nido-mail",
                "socket": "$XDG_RUNTIME_DIR/hylki/mcp.sock",
            },
        }
    return descriptor
