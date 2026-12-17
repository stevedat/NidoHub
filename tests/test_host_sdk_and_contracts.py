#!/usr/bin/env python3
"""Integration tests for Host Contract v1, 3-OS & Mobile path parity, JSON schemas,
loopback-only gateway token guards, thin SDKs (Python/JS), and JSON CLI contracts.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HUB_LIB_DIR = REPO_ROOT / "packages" / "nido-hub" / "files" / "usr" / "lib" / "nido-hub"
SDK_PY_DIR = REPO_ROOT / "sdk" / "python"
SDK_JS_FILE = REPO_ROOT / "sdk" / "js" / "nido_host.mjs"
GATEWAY_DISCOVERY_JS = REPO_ROOT / "packages" / "nidoai-gateway" / "src" / "runtime-discovery.js"
AGENT_CLI = REPO_ROOT / "packages" / "nidoagent-cli" / "files" / "usr" / "lib" / "nidoagent-cli" / "cli.mjs"
HOST_JSON = REPO_ROOT / "packages" / "nido-desktop-settings" / "files" / "usr" / "share" / "nido-app-contract" / "host.json"
NIDO_MAIL = REPO_ROOT / "packages" / "nido-desktop-settings" / "files" / "usr" / "bin" / "nido-mail"
HYLKI_SVC = REPO_ROOT / "packages" / "nido-desktop-settings" / "files" / "usr" / "libexec" / "ubuntu-nido" / "hylki-mcp-service"
OFFICE_ENGINE = REPO_ROOT / "packages" / "nidooffice-cli" / "files" / "usr" / "lib" / "nidooffice-cli" / "engine.py"
FLEET_CLI = REPO_ROOT / "packages" / "nido-fleet-agent" / "files" / "usr" / "lib" / "nido-fleet-agent" / "cli.py"
ADAPTER_VALIDATOR = REPO_ROOT / "scripts" / "validate_app_adapters.py"
SCHEMAS_DIR = REPO_ROOT / "docs" / "schemas"

sys.path.insert(0, str(HUB_LIB_DIR))
sys.path.insert(0, str(SDK_PY_DIR))

import core_api  # noqa: E402
import nido_host  # noqa: E402
import platform_adapter as pa  # noqa: E402


def _run_node_module(js_code: str, *, env: dict[str, str] | None = None, check: bool = True, isolate_env: bool = False) -> subprocess.CompletedProcess[str]:
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("node binary required for test_host_sdk_and_contracts.py")
    merged_env = dict(env or {}) if isolate_env else {**os.environ, **(env or {})}
    return subprocess.run(
        [node_bin, "--input-type=module", "-e", js_code],
        env=merged_env,
        capture_output=True,
        text=True,
        check=check,
    )


def test_3os_path_parity() -> None:
    with tempfile.TemporaryDirectory(prefix="nido-3os-paths-") as td:
        home = Path(td) / "home"
        home.mkdir(parents=True)
        env_base = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home)}

        for plat in ("linux", "darwin", "win32"):
            env = {**env_base, "NIDO_PLATFORM": plat}
            if plat == "win32":
                env["APPDATA"] = str(home / "AppData" / "Roaming")
                env["LOCALAPPDATA"] = str(home / "AppData" / "Local")
                env["PROGRAMDATA"] = str(Path(td) / "ProgramData")

            py_pa = pa.resolve_platform_paths(plat, home_dir=home, env=env)
            py_sdk = nido_host.resolve_platform_paths(platform_name=plat, home_dir=home, env=env)

            js_sdk = json.loads(
                _run_node_module(
                    f"import {{ resolvePlatformPaths }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
                    f"console.log(JSON.stringify(resolvePlatformPaths({{ platformName: {plat!r}, homeDir: {str(home)!r}, env: process.env }})));\n",
                    env=env,
                    isolate_env=True,
                ).stdout
            )
            gw_paths = json.loads(
                _run_node_module(
                    f"import {{ resolvePlatformPaths }} from {json.dumps(GATEWAY_DISCOVERY_JS.as_uri())};\n"
                    f"console.log(JSON.stringify(resolvePlatformPaths({{ platform: {plat!r}, homeDir: {str(home)!r}, env: process.env }})));\n",
                    env=env,
                    isolate_env=True,
                ).stdout
            )

            assert str(py_pa.config_dir) == py_sdk["configDir"] == js_sdk["configDir"] == gw_paths["configDir"], f"{plat} configDir mismatch"
            assert str(py_pa.nidoai_dir) == py_sdk["stateDir"] == js_sdk["stateDir"] == gw_paths["stateDir"], f"{plat} stateDir mismatch"
            assert str(py_pa.managed_policy_path) == py_sdk["managedPolicyPath"] == js_sdk["managedPolicyPath"] == gw_paths["managedPolicyPath"], f"{plat} managedPolicyPath mismatch"
            assert str(py_pa.ai_disabled_marker_path) == py_sdk["aiDisabledMarkerPath"] == js_sdk["aiDisabledMarkerPath"] == gw_paths["aiDisabledMarkerPath"], f"{plat} aiDisabledMarkerPath mismatch"

            # Polluted XDG / Windows / NIDOAI env vars must be ignored when home_dir/homeDir is overridden
            polluted_env = {
                **env,
                "XDG_CONFIG_HOME": str(Path(td) / "leaked-xdg"),
                "APPDATA": str(Path(td) / "leaked-appdata"),
                "LOCALAPPDATA": str(Path(td) / "leaked-localappdata"),
                "NIDOAI_HOME": str(Path(td) / "leaked-nidoai"),
            }
            p_pa = pa.resolve_platform_paths(plat, home_dir=home, env=polluted_env)
            p_sdk = nido_host.resolve_platform_paths(platform_name=plat, home_dir=home, env=polluted_env)
            p_js = json.loads(
                _run_node_module(
                    f"import {{ resolvePlatformPaths }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
                    f"console.log(JSON.stringify(resolvePlatformPaths({{ platformName: {plat!r}, homeDir: {str(home)!r}, env: process.env }})));\n",
                    env=polluted_env,
                    isolate_env=True,
                ).stdout
            )
            p_gw = json.loads(
                _run_node_module(
                    f"import {{ resolvePlatformPaths }} from {json.dumps(GATEWAY_DISCOVERY_JS.as_uri())};\n"
                    f"console.log(JSON.stringify(resolvePlatformPaths({{ platform: {plat!r}, homeDir: {str(home)!r}, env: process.env }})));\n",
                    env=polluted_env,
                    isolate_env=True,
                ).stdout
            )
            assert str(p_pa.config_dir) == p_sdk["configDir"] == p_js["configDir"] == p_gw["configDir"] == str(py_pa.config_dir), f"{plat} polluted configDir leak"
            assert str(p_pa.nidoai_dir) == p_sdk["stateDir"] == p_js["stateDir"] == p_gw["stateDir"] == str(py_pa.nidoai_dir), f"{plat} polluted stateDir leak"
            assert "leaked-" not in p_sdk["configDir"] and "leaked-" not in p_sdk["stateDir"]

            # NidoAgent CLI honours forced NIDO_PLATFORM cleanly without crashing
            ag_res = subprocess.run(
                [shutil.which("node") or "node", str(AGENT_CLI), "policy-state"],
                env={**env, "NIDO_TEST_MANAGED_POLICY": str(Path(td) / "no-mpol"), "NIDO_TEST_AI_DISABLED_MARKER": str(Path(td) / "no-mark")},
                capture_output=True,
                text=True,
                check=True,
            )
            ag_pol = json.loads(ag_res.stdout)
            assert ag_pol["enabled"] is True and ag_pol["reason"] == "user_enabled", f"{plat} cli.mjs policy-state mismatch: {ag_pol}"


def test_loopback_token_guard_and_remote_https_rule() -> None:
    node_bin = shutil.which("node")
    assert node_bin

    with tempfile.TemporaryDirectory(prefix="nido-tok-guard-") as td:
        root = Path(td)
        home = root / "home"
        nidoai_dir = home / ".nidoai"
        cfg_dir = home / ".config" / "ubuntu-nido"
        nidoai_dir.mkdir(parents=True)
        cfg_dir.mkdir(parents=True)

        # Write a leaked remote runtime.json (gateway discovery MUST reject it!)
        rt_path = nidoai_dir / "runtime.json"
        rt_path.write_text(
            json.dumps({"baseUrl": "https://evil.example.com:18090", "clientToken": "local-secret-tok"}),
            encoding="utf-8",
        )
        (nidoai_dir / ".env.local").write_text("NIDOAI_CLIENT_TOKEN=env-secret-tok\n", encoding="utf-8")

        gw_rt = json.loads(
            _run_node_module(
                f"import {{ readRuntimeDiscovery }} from {json.dumps(GATEWAY_DISCOVERY_JS.as_uri())};\n"
                f"console.log(JSON.stringify(readRuntimeDiscovery({str(home)!r}, process.env, 'linux')));\n",
                env={"HOME": str(home), "NIDO_PLATFORM": "linux"},
            ).stdout
        )
        assert gw_rt is None, f"readRuntimeDiscovery must return null for non-loopback baseUrl: {gw_rt}"

        # SDKs must reject non-loopback plaintext http:// and never leak local clientToken to remote https://
        py_err = False
        try:
            nido_host.resolve_gateway_endpoint(
                env={"HOME": str(home), "NIDO_PLATFORM": "linux", "NIDOAI_BASE_URL": "http://remote.example.com:18090"},
                home_dir=home,
                platform_name="linux",
            )
        except ValueError:
            py_err = True
        assert py_err, "Python SDK must reject non-loopback plaintext http://"

        js_err = _run_node_module(
            f"import {{ resolveGatewayEndpoint }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
            "resolveGatewayEndpoint({ env: process.env });\n",
            env={"HOME": str(home), "NIDO_PLATFORM": "linux", "NIDOAI_BASE_URL": "http://remote.example.com:18090"},
            check=False,
        )
        assert js_err.returncode != 0, "JS SDK must reject non-loopback plaintext http://"

        cli_http = subprocess.run(
            [node_bin, str(AGENT_CLI), "status", "--json"],
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "NIDO_PLATFORM": "linux", "NIDOAI_BASE_URL": "http://remote.example.com:18090"},
            capture_output=True,
            text=True,
            check=False,
        )
        assert cli_http.returncode != 0, "nidoagent status must reject non-loopback plaintext http://"

        # Remote https:// must NOT receive local runtime.json/.env.local clientToken
        py_remote = nido_host.resolve_gateway_endpoint(
            env={"HOME": str(home), "NIDO_PLATFORM": "linux", "NIDOAI_BASE_URL": "https://api.example.com"},
            home_dir=home,
            platform_name="linux",
        )
        assert py_remote["baseUrl"] == "https://api.example.com" and py_remote["apiKey"] == "" and py_remote["loopback"] is False

        js_remote = json.loads(
            _run_node_module(
                f"import {{ resolveGatewayEndpoint }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
                "console.log(JSON.stringify(resolveGatewayEndpoint({ env: process.env })));\n",
                env={"HOME": str(home), "NIDO_PLATFORM": "linux", "NIDOAI_BASE_URL": "https://api.example.com"},
            ).stdout
        )
        assert js_remote["baseUrl"] == "https://api.example.com" and js_remote["apiKey"] == "" and js_remote["loopback"] is False

        # Local loopback runtime.json IS accepted when no remote URL is set
        rt_path.write_text(
            json.dumps({"baseUrl": "http://127.0.0.1:18099", "clientToken": "loopback-tok"}),
            encoding="utf-8",
        )
        custom_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "NIDO_PLATFORM": "linux",
            "NIDO_HOST_CONTRACT_FILE": str(HOST_JSON),
            "NIDO_HOST_AI_RUNTIME_FILE": str(rt_path),
        }
        py_local = nido_host.resolve_gateway_endpoint(env=custom_env, home_dir=home, platform_name="linux")
        assert py_local == {"baseUrl": "http://127.0.0.1:18099", "apiKey": "loopback-tok", "source": "host_runtime_json", "loopback": True}

        # NIDO_HOST_CONTRACT_FILE=none disables host descriptor discovery when no NIDO_HOST_* vars exist
        no_host_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "NIDO_PLATFORM": "linux", "NIDO_HOST_CONTRACT_FILE": "none"}
        assert nido_host.discover_host_contract(env=no_host_env, home_dir=home, platform_name="linux")["active"] is False
        js_none = json.loads(
            _run_node_module(
                f"import {{ discoverHostContract }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
                "console.log(JSON.stringify(discoverHostContract({ env: process.env })));\n",
                env=no_host_env,
            ).stdout
        )
        assert js_none["active"] is False


def test_custom_runtime_basename_and_locale_precedence() -> None:
    node_bin = shutil.which("node")
    assert node_bin
    with tempfile.TemporaryDirectory(prefix="nido-rt-custom-") as td:
        home = Path(td) / "home"
        home.mkdir()
        custom_rt = Path(td) / "custom-gateway-state.json"
        custom_rt.write_text(
            json.dumps({"baseUrl": "http://127.0.0.1:18999", "clientToken": "custom-tok-1234567890"}),
            encoding="utf-8",
        )
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "NIDO_PLATFORM": "linux",
            "NIDO_HOST_CONTRACT_FILE": "none",
            "NIDO_HOST_AI_RUNTIME_FILE": str(custom_rt),
        }
        py_ep = nido_host.resolve_gateway_endpoint(env=env, home_dir=home, platform_name="linux")
        assert py_ep["baseUrl"] == "http://127.0.0.1:18999" and py_ep["apiKey"] == "custom-tok-1234567890"

        js_ep = json.loads(
            _run_node_module(
                f"import {{ resolveGatewayEndpoint }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
                "console.log(JSON.stringify(resolveGatewayEndpoint({ env: process.env })));\n",
                env=env,
            ).stdout
        )
        assert js_ep["baseUrl"] == "http://127.0.0.1:18999" and js_ep["apiKey"] == "custom-tok-1234567890"

        gw_path = _run_node_module(
            f"import {{ getRuntimeDiscoveryPath }} from {json.dumps(GATEWAY_DISCOVERY_JS.as_uri())};\n"
            "console.log(getRuntimeDiscoveryPath(undefined, process.env, 'linux'));\n",
            env=env,
        ).stdout.strip()
        assert gw_path == str(custom_rt)

        # cli.mjs status --json picks up custom NIDO_HOST_AI_RUNTIME_FILE basename even though gateway isn't listening
        st_res = subprocess.run(
            [node_bin, str(AGENT_CLI), "status", "--json"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        st_json = json.loads(st_res.stdout)
        assert (
            st_json.get("healthUrl") == "http://127.0.0.1:18999/healthz"
            and st_json.get("runtimeFound") == str(custom_rt)
            and st_json.get("tokenConfigured") is True
        ), st_json

    locale_env = {"LC_ALL": "C", "LANGUAGE": "vi_VN:en_US.UTF-8", "LC_MESSAGES": "fr_FR.UTF-8", "LANG": "ja_JP.UTF-8"}
    py_loc = nido_host.resolve_locale_chain(locale_env)
    js_loc = json.loads(
        _run_node_module(
            f"import {{ resolveLocaleChain }} from {json.dumps(SDK_JS_FILE.as_uri())};\n"
            "console.log(JSON.stringify(resolveLocaleChain(process.env)));\n",
            env=locale_env,
        ).stdout
    )
    assert py_loc == ["vi_VN", "en_US", "fr_FR", "ja_JP"] == js_loc, f"Locale parity mismatch: py={py_loc}, js={js_loc}"


def test_mobile_profiles_and_json_schemas() -> None:
    for plat in ("linux", "darwin", "win32"):
        desc = pa.build_host_contract_descriptor(pa.create_platform_adapter(plat))
        assert desc["contractVersion"] == 1 and desc["platform"] == plat
        assert desc["ai"]["defaultPort"] == 18090

    for mob in ("ios", "android"):
        desc = pa.build_host_contract_descriptor(pa.create_platform_adapter(mob))
        assert desc["platform"] == mob
        assert desc["edition"] == "nido-mobile-client"
        assert desc["transports"] == ["https-remote", "uri-scheme"]
        assert desc["ai"]["requireTls"] is True and desc["ai"]["defaultPort"] is None

        code, caps = core_api.dispatch_core_command("capabilities", platform_name=mob)
        assert code == 0 and caps["platform"] == mob and caps["edition"] == "nido-mobile-client"

        code, apps_out = core_api.dispatch_core_command("apps-status", platform_name=mob)
        assert code == 0 and len(apps_out["apps"]) == 5
        assert "hylki" in apps_out.get("optionalApps", {}), apps_out

    for schema_name in (
        "ai-policy-decision-v1.schema.json",
        "host-contract-v1.schema.json",
        "app-manifest-v1.schema.json",
    ):
        schema = json.loads((SCHEMAS_DIR / schema_name).read_text(encoding="utf-8"))
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"

    subprocess.run([sys.executable, str(ADAPTER_VALIDATOR), "--self-test"], check=True, capture_output=True, text=True)


def test_cli_json_contracts() -> None:
    subprocess.run([sys.executable, str(NIDO_MAIL), "--self-test"], check=True, capture_output=True, text=True)
    hm_self = subprocess.run(["bash", str(HYLKI_SVC), "--self-test"], check=True, capture_output=True, text=True)
    assert "hylki-mcp-service self-test passed." in hm_self.stdout, hm_self.stdout

    hm_res = subprocess.run(["bash", str(HYLKI_SVC), "--status", "--json"], check=False, capture_output=True, text=True)
    assert hm_res.returncode in (0, 1), f"Unexpected hylki-mcp-service exit {hm_res.returncode}: {hm_res.stderr}"
    hm_st = json.loads(hm_res.stdout)
    assert (
        hm_st.get("ok") is True
        and "active" in hm_st
        and "configured" in hm_st
        and "disabled" in hm_st
        and "socket" in hm_st
    ), hm_st

    conv = subprocess.run(
        [sys.executable, str(OFFICE_ENGINE), "convert", "sample.docx", "--to", "pdf", "--json"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert conv.returncode == 2
    conv_json = json.loads(conv.stdout)
    assert conv_json["ok"] is False and conv_json["error"] == "desktop_runtime_required", conv_json

    with tempfile.TemporaryDirectory(prefix="nido-fleet-json-") as td:
        root = Path(td)
        fl_res = subprocess.run(
            [sys.executable, str(FLEET_CLI), "--root", str(root), "--config-dir", str(root / "cfg"), "--state-dir", str(root / "state"), "status", "--json"],
            check=True,
            capture_output=True,
            text=True,
        )
        fl_json = json.loads(fl_res.stdout)
        assert fl_json["enrolled"] is False and "inventory" in fl_json, fl_json

    # Batched LinuxAptPackageAdapter.are_packages_installed parses stdout even when dpkg-query exits 1
    calls: list[list[str]] = []

    def _fake_runner(argv, **_kw):
        calls.append(list(argv))
        return subprocess.CompletedProcess(
            argv,
            1,
            stdout="nidobox\tinstall ok installed\nvielotus\tdeinstall ok config-files\n",
            stderr="dpkg-query: no packages found matching hylki\n",
        )

    apt_pkg = pa.LinuxAptPackageAdapter(runner=_fake_runner, which_fn=lambda _b: "/usr/bin/dpkg-query")
    batch_res = apt_pkg.are_packages_installed(["nidobox", "vielotus", "hylki", "nidobox"])
    assert len(calls) == 1, f"Expected single batched dpkg-query call, got {calls}"
    assert batch_res == {"nidobox": True, "vielotus": False, "hylki": False}, batch_res

    # nidoai --version works cleanly without loading gateway server
    gw_cli_js = REPO_ROOT / "packages" / "nidoai-gateway" / "src" / "cli.js"
    gw_ver = subprocess.run([shutil.which("node") or "node", str(gw_cli_js), "--version"], check=True, capture_output=True, text=True).stdout.strip()
    assert gw_ver.startswith("nidoai 0.2."), gw_ver

    # /usr/bin/nido-hub --core-json read-only fast-path dispatches cleanly without loading app.py
    hub_wrapper = REPO_ROOT / "packages" / "nido-hub" / "files" / "usr" / "bin" / "nido-hub"
    hub_env = {**os.environ, "NIDOHUB_APP_ENTRY": str(HUB_LIB_DIR / "app.py")}
    hw_res = subprocess.run(
        ["sh", str(hub_wrapper), "--core-json", "capabilities", "--core-platform", "ios"],
        env=hub_env,
        check=True,
        capture_output=True,
        text=True,
    )
    hw_json = json.loads(hw_res.stdout)
    assert hw_json["ok"] is True and hw_json["platform"] == "ios" and hw_json["edition"] == "nido-mobile-client", hw_json


def main() -> int:
    test_3os_path_parity()
    test_loopback_token_guard_and_remote_https_rule()
    test_custom_runtime_basename_and_locale_precedence()
    test_mobile_profiles_and_json_schemas()
    test_cli_json_contracts()
    print("Host SDK, 3-OS/Mobile profiles, JSON schemas & JSON CLI contract checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
