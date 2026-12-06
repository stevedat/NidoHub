#!/usr/bin/env python3
"""Cross-platform Nido Core decoupling, headless Core JSON API & 3-OS Platform Adapter verification."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_HUB_DIR = ROOT_DIR / "packages/nido-hub/files/usr/lib/nido-hub"

FORBIDDEN_BACKEND_LITERALS = (
    "systemctl",
    "dpkg-query",
    "apt-get",
    "pkexec",
    "gnome-control-center",
    "xdg-open",
    "/usr/libexec/nido-hub/nido-pkg-helper",
)


def _load_hub_modules():
    hub_dir = Path(os.environ.get("NIDO_TEST_HUB_DIR", str(DEFAULT_HUB_DIR))).resolve()
    if str(hub_dir) not in sys.path:
        sys.path.insert(0, str(hub_dir))
    import app as app_mod
    import agent_accounts as acct_mod
    import core_api as core_mod
    import managed_policy as mpol_mod
    import platform_adapter as pa_mod

    return hub_dir, app_mod, acct_mod, core_mod, mpol_mod, pa_mod


def test_ast_decoupling_in_app_py() -> None:
    app_src_path = Path(os.environ.get("NIDO_TEST_APP_SOURCE", str(DEFAULT_HUB_DIR / "app.py")))
    if not app_src_path.is_file():
        return
    src = app_src_path.read_text(encoding="utf-8")
    # Skip AST literal check only when pointing at Stage-1 hardened single-line wrapper inside extracted .deb
    if "import base64 as _b,zlib as _z" in src[:200] or "_app_native" in src[:200]:
        return

    tree = ast.parse(src, filename=str(app_src_path))
    backend_cls = next(
        (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "NidoHubBackend"),
        None,
    )
    assert backend_cls is not None, "Missing class NidoHubBackend in app.py"

    backend_literals = {
        node.value
        for node in ast.walk(backend_cls)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    for forbidden in FORBIDDEN_BACKEND_LITERALS:
        for lit in backend_literals:
            assert forbidden not in lit, (
                f"Direct OS coupling literal {forbidden!r} found inside NidoHubBackend: {lit!r}"
            )

    # Whole-file AST check: zero direct "xdg-open" literals anywhere in app.py (including GTK UI action cards)
    file_literals = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    for lit in file_literals:
        assert "xdg-open" not in lit, f"Direct 'xdg-open' literal found in app.py: {lit!r}"

    # Pure Nido Core modules (`core_engine.py`, `core_api.py`) must NEVER import `app` or `gi`,
    # and must NEVER embed hardcoded Linux OS coupling literals.
    hub_dir = app_src_path.parent
    for core_name in ("core_engine.py", "core_api.py"):
        core_path = hub_dir / core_name
        if not core_path.is_file():
            continue
        core_src = core_path.read_text(encoding="utf-8")
        if "import base64 as _b,zlib as _z" in core_src[:200] or "_native" in core_src[:200]:
            continue
        ctree = ast.parse(core_src, filename=str(core_path))
        c_lits = {
            n.value
            for n in ast.walk(ctree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        }
        for forbidden in FORBIDDEN_BACKEND_LITERALS:
            for lit in c_lits:
                assert forbidden not in lit, (
                    f"Direct OS coupling literal {forbidden!r} found inside {core_name}: {lit!r}"
                )
        for node in ast.walk(ctree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name not in ("app", "gi") and not alias.name.startswith("gi."), (
                        f"Forbidden GTK/app import {alias.name!r} in {core_name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                mod_name = node.module or ""
                assert mod_name not in ("app", "gi") and not mod_name.startswith("gi."), (
                    f"Forbidden GTK/app import from {mod_name!r} in {core_name}"
                )
        assert "import_module(\"app\")" not in core_src and "import_module('app')" not in core_src, (
            f"{core_name} must not dynamically import app.py"
        )


def test_platform_paths_and_host_contract() -> None:
    _, _, _, _, _, pa = _load_hub_modules()

    with tempfile.TemporaryDirectory(prefix="nido-suite-paths-") as td:
        home = Path(td) / "home"
        lx = pa.create_platform_adapter("linux", home_dir=home)
        mac = pa.create_platform_adapter("darwin", home_dir=home)
        win = pa.create_platform_adapter("win32", home_dir=home)

        assert lx.platform_id == "linux" and lx.edition == "nidoos-distro"
        assert lx.paths.config_dir == home / ".config/ubuntu-nido"
        assert lx.paths.nidoai_dir == home / ".nidoai"
        assert lx.paths.ai_disabled_marker_path == Path("/etc/ubuntu-nido/ai-disabled")
        assert lx.capabilities["systemPackages"] is True
        assert lx.capabilities["nativeGui"] == "gtk4-libadwaita"

        assert mac.platform_id == "darwin" and mac.edition == "nido-suite-standalone"
        assert mac.paths.config_dir == home / "Library/Application Support/NidoSuite"
        assert mac.paths.nidoai_dir == home / "Library/Application Support/NidoAI"
        assert mac.paths.cache_dir == home / "Library/Caches/NidoSuite"
        assert mac.paths.ai_disabled_marker_path == Path("/Library/Application Support/NidoSuite/ai-disabled")
        assert mac.capabilities["systemPackages"] is False
        assert mac.capabilities["aiGateway"] is True
        assert mac.capabilities["nativeGui"] == "pending-macos-shell"

        assert win.platform_id == "win32" and win.edition == "nido-suite-standalone"
        assert win.paths.config_dir == home / "AppData/Roaming/NidoSuite"
        assert win.paths.nidoai_dir == home / "AppData/Local/NidoAI"
        assert win.paths.ai_disabled_marker_path.name == "ai-disabled"
        assert win.capabilities["systemPackages"] is False
        assert win.capabilities["aiGateway"] is True
        assert win.capabilities["nativeGui"] == "pending-windows-shell"

        mac_desc = pa.build_host_contract_descriptor(mac)
        assert mac_desc["contractVersion"] == 1
        assert mac_desc["platform"] == "darwin"
        assert mac_desc["edition"] == "nido-suite-standalone"
        assert mac_desc["ai"]["policyFile"] == str(mac.paths.config_dir / "ai-policy.json")


def test_managed_policy_three_os_and_sibling_marker() -> None:
    _, app_mod, _, _, mpol, pa = _load_hub_modules()

    assert mpol.default_managed_policy_path("linux") == Path("/etc/ubuntu-nido/managed-policy.json")
    assert mpol.default_managed_policy_path("darwin") == Path(
        "/Library/Application Support/NidoSuite/managed-policy.json"
    )
    assert mpol.default_managed_policy_path("win32", proc_env={"PROGRAMDATA": "D:/ProgramData"}) == Path(
        "D:/ProgramData/NidoSuite/managed-policy.json"
    )
    assert mpol.default_ai_disabled_marker_path("darwin") == Path(
        "/Library/Application Support/NidoSuite/ai-disabled"
    )

    with tempfile.TemporaryDirectory(prefix="nido-suite-mpol-") as td:
        root = Path(td)
        home = root / "mac_home"
        org_dir = root / "org"
        org_dir.mkdir(parents=True)
        mpol_file = org_dir / "managed-policy.json"
        marker_file = org_dir / "ai-disabled"
        marker_file.write_text("locked-by-it\n", encoding="utf-8")

        mac_adapter = pa.create_platform_adapter(
            "darwin",
            home_dir=home,
            managed_policy_path=mpol_file,
            service_adapter=pa.NoopServiceAdapter(),
        )
        assert mac_adapter.paths.ai_disabled_marker_path == marker_file
        be = app_mod.NidoHubBackend(
            managed_policy_path=mpol_file,
            platform_adapter=mac_adapter,
        )
        pol = be.load_ai_policy()
        assert pol["aiEnabled"] is False and pol["policyReason"] == "ai_disabled_marker" and pol["managedLocked"] is True


def test_headless_backend_across_macos_and_windows() -> None:
    _, app_mod, _, _, _, pa = _load_hub_modules()

    with tempfile.TemporaryDirectory(prefix="nido-suite-backend-") as td:
        root = Path(td)

        # 1. macOS Nido Suite standalone backend
        mac_home = root / "mac_home"
        mac_apps = root / "Applications"
        (mac_apps / "NidoOffice.app").mkdir(parents=True)
        mac_noop = pa.NoopServiceAdapter()
        mac_adapter = pa.create_platform_adapter(
            "darwin",
            home_dir=mac_home,
            service_adapter=mac_noop,
            package_adapter=pa.MacOSBundlePackageAdapter(home_dir=mac_home, applications_dirs=(mac_apps,)),
        )
        mac_backend = app_mod.NidoHubBackend(platform_adapter=mac_adapter)
        assert mac_backend.get_platform_capabilities()["edition"] == "nido-suite-standalone"
        assert mac_backend.is_package_installed("nidooffice-desktop") is True
        assert mac_backend.is_package_installed("nidobox") is False

        mac_backend.set_ai_enabled(True, mark_completed=True, signed_in_providers=["agy"])
        assert mac_backend.is_ai_enabled() is True
        assert (mac_home / "Library/Application Support/NidoSuite/ai-policy.json").is_file()
        assert (mac_home / "Library/Application Support/NidoAI/.env.local").is_file()
        assert any(call[0] == "apply_gateway_state" and call[1]["active"] is True for call in mac_noop.calls)

        # Fail-closed managed policy works identically on non-Linux
        mac_mpol = mac_home / "managed-policy.json"
        mac_mpol.write_text('{"managed": true, "ai": {"mode": "disabled"}}\n', encoding="utf-8")
        mac_locked_backend = app_mod.NidoHubBackend(
            platform_adapter=mac_adapter,
            managed_policy_path=mac_mpol,
        )
        assert mac_locked_backend.is_ai_enabled() is False

        # Linux-only admin ops gracefully gate instead of crashing or spawning pkexec
        ok_pkg, msg_pkg = mac_backend.install_packages(["vim"])
        ok_prt, msg_prt, _ = mac_backend.configure_printer("HP", "ipp://127.0.0.1", "driver")
        ok_drv, msg_drv, _ = mac_backend.install_hardware_drivers()
        ok_flt, msg_flt = mac_backend._run_fleet_pkg_helper(["fleet-sync"])
        assert not ok_pkg and msg_pkg
        assert not ok_prt and msg_prt
        assert not ok_drv and msg_drv
        assert not ok_flt and msg_flt

        # 2. Windows Nido Suite standalone backend
        win_home = root / "win_home"
        win_prog = root / "ProgramFiles/NidoSuite"
        (win_prog / "NidoBox").mkdir(parents=True)
        win_noop = pa.NoopServiceAdapter()
        win_adapter = pa.create_platform_adapter(
            "win32",
            home_dir=win_home,
            service_adapter=win_noop,
            package_adapter=pa.WindowsSuitePackageAdapter(home_dir=win_home, install_roots=(win_prog,)),
        )
        win_backend = app_mod.NidoHubBackend(platform_adapter=win_adapter)
        assert win_backend.is_package_installed("nidobox") is True
        assert win_backend.is_package_installed("nidocut") is False
        win_backend.set_ai_enabled(False, mark_completed=True)
        assert win_backend.is_ai_enabled() is False
        assert (win_home / "AppData/Roaming/NidoSuite/ai-policy.json").is_file()
        assert any(call[0] == "apply_gateway_state" and call[1]["active"] is False for call in win_noop.calls)


def test_settings_panel_url_and_local_path_adapters() -> None:
    _, app_mod, _, _, _, pa = _load_hub_modules()

    mac_desk = pa.MacOSDesktopAdapter(which_fn=lambda name: "/usr/bin/open" if name == "open" else None)
    win_desk = pa.WindowsDesktopAdapter()
    lx_desk = pa.LinuxGnomeDesktopAdapter(which_fn=lambda name: f"/usr/bin/{name}")

    assert lx_desk.build_settings_panel_argv("network") == ["/usr/bin/gnome-control-center", "network"]
    assert mac_desk.build_settings_panel_argv("network") == [
        "/usr/bin/open",
        "x-apple.systempreferences:com.apple.Network-Settings.extension",
    ]
    assert win_desk.build_settings_panel_argv("network") == ["cmd", "/c", "start", "", "ms-settings:network"]

    for desk in (lx_desk, mac_desk, win_desk):
        try:
            desk.build_settings_panel_argv("../../evil")
            raise AssertionError("Expected ValueError on disallowed settings panel")
        except ValueError:
            pass

    assert win_desk.open_external_url("javascript:alert(1)") is False
    captured: list[list[str]] = []
    assert win_desk.open_external_url("https://nido-holdings.com", spawn_fn=lambda argv: captured.append(argv) or True)
    assert captured == [["cmd", "/c", "start", "", "https://nido-holdings.com"]]

    # open_local_path parity & Windows injection guard
    captured_paths: list[list[str]] = []
    assert win_desk.open_local_path("C:\\Users\\Alice\\note.txt&calc") is False
    assert win_desk.open_local_path("C:\\Users\\Alice\\note.txt", spawn_fn=lambda argv: captured_paths.append(argv) or True)
    assert captured_paths == [["cmd", "/c", "start", "", "C:\\Users\\Alice\\note.txt"]]
    assert mac_desk.open_local_path("/tmp/demo.txt", spawn_fn=lambda argv: captured_paths.append(argv) or True)
    assert captured_paths[-1] == ["/usr/bin/open", "/tmp/demo.txt"]

    # Verify app.py build_settings_panel_argv delegates cleanly for all 3 OSes
    assert app_mod.build_settings_panel_argv("printers", platform_name="win32") == [
        "cmd",
        "/c",
        "start",
        "",
        "ms-settings:printers",
    ]


def test_secret_store_three_os_parity() -> None:
    _, _, acct_mod, _, _, _ = _load_hub_modules()

    with tempfile.TemporaryDirectory(prefix="nido-suite-sec-") as td:
        root = Path(td)
        recorded: list[tuple[list[str], str | None]] = []
        dpapi_dir = root / "LocalAppData/NidoAI/secrets"

        def win_runner(argv: list[str], stdin_text: str | None, timeout: float):
            recorded.append((list(argv), stdin_text))
            if argv[0] == "which":
                return acct_mod.CommandResult(0, "pwsh\n" if argv[1] == "pwsh" else "", "")
            script = argv[-1]
            blob_file = dpapi_dir / "OPENAI_API_KEY.dpapi"
            if "ProtectedData]::Protect" in script:
                assert stdin_text == "sk-test-secret\n"
                blob_file.parent.mkdir(parents=True, exist_ok=True)
                blob_file.write_bytes(b"dpapi:" + stdin_text.strip().encode("utf-8"))
                return acct_mod.CommandResult(0, "", "")
            if "ProtectedData]::Unprotect" in script:
                if blob_file.is_file():
                    raw = blob_file.read_bytes().decode("utf-8")
                    return acct_mod.CommandResult(0, raw.split(":", 1)[1] + "\n", "")
                return acct_mod.CommandResult(1, "", "missing")
            return acct_mod.CommandResult(0, "", "")

        win_store = acct_mod.NidoSecretStore(
            platform="win32",
            env={"LOCALAPPDATA": str(root / "LocalAppData")},
            runner=win_runner,
        )
        assert win_store.detect_mode() == "windows-dpapi"
        assert win_store.mode_label_vi() == "Windows Credential Store"
        assert win_store.set_secret("OPENAI_API_KEY", "sk-test-secret") is True
        # Secret MUST never appear in argv
        assert all("sk-test-secret" not in arg for argv, _ in recorded for arg in argv)
        assert win_store.get_secret("OPENAI_API_KEY") == "sk-test-secret"
        assert win_store.clear_secret("OPENAI_API_KEY") is True
        assert win_store.get_secret("OPENAI_API_KEY") is None


def test_core_json_api_and_cli_subprocess() -> None:
    hub_dir, _, _, core_mod, _, _ = _load_hub_modules()
    subprocess.run([sys.executable, str(hub_dir / "core_api.py"), "--self-test"], check=True)
    assert core_mod.run_self_test() == 0

    app_entry = Path(os.environ.get("NIDO_TEST_APP_SOURCE", str(hub_dir / "app.py")))
    with tempfile.TemporaryDirectory(prefix="nido-core-cli-") as td:
        win_home = Path(td) / "win_home"
        res_mac = subprocess.run(
            [sys.executable, str(app_entry), "--core-json", "capabilities", "--core-platform", "darwin"],
            capture_output=True,
            text=True,
            check=True,
        )
        mac_json = json.loads(res_mac.stdout)
        assert mac_json["apiVersion"] == 1
        assert mac_json["platform"] == "darwin"
        assert mac_json["edition"] == "nido-suite-standalone"
        assert mac_json["secretStoreMode"] != "[REDACTED]"

        res_win = subprocess.run(
            [
                sys.executable,
                str(app_entry),
                "--core-json",
                "suite-health",
                "--core-platform",
                "win32",
                "--core-home",
                str(win_home),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        win_json = json.loads(res_win.stdout)
        assert win_json["apiVersion"] == 1
        assert win_json["hostContract"]["platform"] == "win32"
        assert win_json["capabilities"]["systemPackages"] is False

        host_out = Path(td) / "exported-host.json"
        res_exp = subprocess.run(
            [
                sys.executable,
                str(app_entry),
                "--core-json",
                "host-contract-export",
                "--core-platform",
                "darwin",
                "--core-out",
                str(host_out),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        exp_json = json.loads(res_exp.stdout)
        assert exp_json["ok"] is True and host_out.is_file()
        assert json.loads(host_out.read_text(encoding="utf-8"))["edition"] == "nido-suite-standalone"


def test_assistant_tools_launcher_decoupled() -> None:
    hub_dir, _, _, _, _, _ = _load_hub_modules()
    if str(hub_dir) not in sys.path:
        sys.path.insert(0, str(hub_dir))
    import assistant_tools as at_mod

    ok_bad_url, _ = at_mod.open_web_url("javascript:alert(1)")
    assert ok_bad_url is False
    prev_flag = os.environ.get("NIDO_TEST_NO_GUI_OPEN")
    os.environ["NIDO_TEST_NO_GUI_OPEN"] = "1"
    try:
        assert at_mod.open_path_in_files("/tmp") is False
        assert at_mod.open_in_nidooffice("/tmp/demo.docx") is False
    finally:
        if prev_flag is None:
            os.environ.pop("NIDO_TEST_NO_GUI_OPEN", None)
        else:
            os.environ["NIDO_TEST_NO_GUI_OPEN"] = prev_flag


def main() -> int:
    test_ast_decoupling_in_app_py()
    test_platform_paths_and_host_contract()
    test_managed_policy_three_os_and_sibling_marker()
    test_headless_backend_across_macos_and_windows()
    test_settings_panel_url_and_local_path_adapters()
    test_secret_store_three_os_parity()
    test_core_json_api_and_cli_subprocess()
    test_assistant_tools_launcher_decoupled()
    print("tests/test_cross_platform_core.py: ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
