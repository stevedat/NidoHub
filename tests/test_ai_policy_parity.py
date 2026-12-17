#!/usr/bin/env python3
"""Cross-runtime AI Policy Contract parity & live-gateway transition verifier.

Verifies identical decision output across:
1. NidoHub Python (`managed_policy.evaluate_ai_policy_state` + `NidoHubBackend.is_ai_enabled`)
2. NidoAI Gateway Node.js (`cli.mjs policy-state` + live `startGatewayServer`)
3. NidoOS Host Bridge (`nido-host-bridge ai-state` + `wake-ai`)
4. Nido Calm Shell (`aiStateModel.js`)
5. NidoAgent CLI (`packages/nidoagent-cli/files/usr/lib/nidoagent-cli/cli.mjs policy-state`)
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_PATH = REPO_ROOT / "tests" / "fixtures" / "ai_policy_cases.json"
HUB_LIB_DIR = REPO_ROOT / "packages" / "nido-hub" / "files" / "usr" / "lib" / "nido-hub"
DEFAULT_GATEWAY_SRC = REPO_ROOT / "packages" / "nidoai-gateway" / "src"
AGENT_CLI = REPO_ROOT / "packages" / "nidoagent-cli" / "files" / "usr" / "lib" / "nidoagent-cli" / "cli.mjs"
HOST_BRIDGE = REPO_ROOT / "packages" / "nido-desktop-settings" / "files" / "usr" / "libexec" / "ubuntu-nido" / "nido-host-bridge"
SHELL_AI_MODEL = (
    REPO_ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "usr"
    / "share"
    / "gnome-shell"
    / "extensions"
    / "nido-shell@nidoholdings.com"
    / "aiStateModel.js"
)

sys.path.insert(0, str(HUB_LIB_DIR))
import managed_policy as mp  # noqa: E402
from app import NidoHubBackend  # noqa: E402

NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
COMPARE_FIELDS = ("enabled", "mode", "reason", "source", "locked", "managed", "policyError")


@contextlib.contextmanager
def _resolve_gateway_paths():
    env_dir = (os.environ.get("NIDO_TEST_GATEWAY_DIR") or "").strip()
    if env_dir:
        src_dir = Path(env_dir).resolve()
        yield src_dir / "cli.mjs", src_dir / "config.js", src_dir / "gateway" / "server.js"
        return

    with tempfile.TemporaryDirectory(prefix="nido-gw-esm-") as td:
        stage_root = Path(td)
        shutil.copytree(DEFAULT_GATEWAY_SRC, stage_root / "src")
        (stage_root / "package.json").write_text(
            json.dumps({"name": "nidoai-gateway", "version": "0.2.16", "type": "module"}),
            encoding="utf-8",
        )
        src_dir = stage_root / "src"
        yield src_dir / "cli.mjs", src_dir / "config.js", src_dir / "gateway" / "server.js"


def _http_json(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=raw, method=method, headers=headers or {})
    try:
        with NO_PROXY_OPENER.open(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        text = err.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(text)
        except ValueError:
            payload = {"raw": text}
        return err.code, payload


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _run_fixture_case(case: dict[str, Any], node_bin: str, gateway_cli: Path) -> None:
    cid = case["id"]
    with tempfile.TemporaryDirectory(prefix=f"nido-ai-pol-{cid}-") as td:
        root = Path(td)
        home = root / "home"
        cfg_dir = home / ".config" / "ubuntu-nido"
        nidoai_dir = home / ".nidoai"
        sys_dir = root / "sys"
        home.mkdir(parents=True)
        cfg_dir.mkdir(parents=True)
        nidoai_dir.mkdir(parents=True)
        sys_dir.mkdir(parents=True)

        marker_path = sys_dir / "ai-disabled"
        if case.get("markerExists"):
            marker_path.write_text("1\n", encoding="utf-8")

        mpol_path = sys_dir / "managed-policy.json"
        if case.get("managedPolicyDir"):
            mpol_path.mkdir()
        elif "managedPolicyRaw" in case:
            mpol_path.write_text(str(case["managedPolicyRaw"]), encoding="utf-8")
        elif case.get("managedPolicy") is not None:
            mpol_path.write_text(json.dumps(case["managedPolicy"]), encoding="utf-8")

        upol_path = cfg_dir / "ai-policy.json"
        if case.get("userPolicy") is not None:
            upol_path.write_text(json.dumps(case["userPolicy"]), encoding="utf-8")

        env_file = nidoai_dir / ".env.local"
        if case.get("envLocal") is not None:
            env_file.write_text(str(case["envLocal"]), encoding="utf-8")

        proc_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "NIDOAI_HOME": str(nidoai_dir),
            "NIDO_TEST_MANAGED_POLICY": str(mpol_path),
            "NIDO_TEST_AI_DISABLED_MARKER": str(marker_path),
            "NIDOAI_NO_SYSTEMD_WAKE": "1",
        }
        proc_env.pop("NIDOAI_ENABLED", None)
        for k, v in (case.get("processEnv") or {}).items():
            proc_env[str(k)] = str(v)

        expected = case["expected"]

        # 1. Python runtime
        py_state = mp.evaluate_ai_policy_state(
            managed_policy_path=mpol_path,
            ai_disabled_marker=marker_path,
            user_policy_path=upol_path,
            env_file_path=env_file,
            proc_env=proc_env,
        )
        # Note: NidoHubBackend uses global os.environ if not overridden, so skip process_env-specific test for NidoHubBackend
        if not case.get("processEnv") and not case.get("markerExists"):
            hb = NidoHubBackend(
                home_dir=home,
                catalog_path=root / "no-catalog.json",
                managed_policy_path=mpol_path,
            )
            assert hb.is_ai_enabled() is expected["enabled"], f"{cid}: NidoHubBackend.is_ai_enabled() mismatch"

        # 2. Node.js gateway CLI runtime
        node_res = subprocess.run(
            [node_bin, str(gateway_cli), "policy-state"],
            env=proc_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert node_res.returncode == 0, f"{cid}: node policy-state failed: {node_res.stderr}"
        node_state = json.loads(node_res.stdout)

        # 3. Host Bridge runtime
        br_res = subprocess.run(
            ["bash", str(HOST_BRIDGE), "ai-state"],
            env=proc_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert br_res.returncode == 0, f"{cid}: nido-host-bridge ai-state failed: {br_res.stderr}"
        br_state = json.loads(br_res.stdout)

        # 4. GNOME Shell presentation model (aiStateModel.js)
        ui_res = subprocess.run(
            [
                node_bin,
                "--input-type=module",
                "-e",
                (
                    f"import {{ mapAiStateToUi }} from {json.dumps(SHELL_AI_MODEL.as_uri())};\n"
                    "const st = JSON.parse(process.env.BRIDGE_JSON);\n"
                    "console.log(JSON.stringify(mapAiStateToUi(st, true)));\n"
                ),
            ],
            env={**proc_env, "BRIDGE_JSON": json.dumps(br_state)},
            capture_output=True,
            text=True,
            check=True,
        )
        shell_ui = json.loads(ui_res.stdout)
        assert shell_ui["checked"] is expected["enabled"], f"{cid} [shell] checked mismatch: {shell_ui}"
        assert shell_ui["reactive"] is (not expected["locked"]), f"{cid} [shell] reactive mismatch: {shell_ui}"
        assert str(shell_ui.get("subtitle") or "").strip(), f"{cid} [shell] empty subtitle: {shell_ui}"

        # 5. NidoAgent CLI runtime (`cli.mjs policy-state`)
        agent_res = subprocess.run(
            [node_bin, str(AGENT_CLI), "policy-state"],
            env=proc_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert agent_res.returncode == 0, f"{cid}: nidoagent policy-state failed: {agent_res.stderr}"
        agent_state = json.loads(agent_res.stdout)

        for field in COMPARE_FIELDS:
            exp_val = expected[field]
            assert py_state[field] == exp_val, f"{cid} [python] {field}: got {py_state[field]!r}, expected {exp_val!r}"
            assert node_state[field] == exp_val, f"{cid} [node] {field}: got {node_state[field]!r}, expected {exp_val!r}"
            assert br_state[field] == exp_val, f"{cid} [bridge] {field}: got {br_state[field]!r}, expected {exp_val!r}"
            assert agent_state[field] == exp_val, f"{cid} [agent-cli] {field}: got {agent_state[field]!r}, expected {exp_val!r}"

        if not expected["enabled"]:
            assert str(py_state.get("remediation") or "").strip(), f"{cid}: missing remediation in python"
            assert str(node_state.get("remediation") or "").strip(), f"{cid}: missing remediation in node"
            assert str(br_state.get("remediation") or "").strip(), f"{cid}: missing remediation in bridge"
            assert str(agent_state.get("remediation") or "").strip(), f"{cid}: missing remediation in agent-cli"

            wake_res = subprocess.run(
                ["bash", str(HOST_BRIDGE), "wake-ai"],
                env=proc_env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert wake_res.returncode != 0, f"{cid}: wake-ai unexpectedly succeeded when disabled"
            wake_json = json.loads(wake_res.stdout)
            assert wake_json["ok"] is False and wake_json["reason"] == expected["reason"], f"{cid}: wake-ai mismatch {wake_json}"


def _run_chmod000_test(node_bin: str, gateway_cli: Path) -> None:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return
    with tempfile.TemporaryDirectory(prefix="nido-ai-pol-chmod0-") as td:
        root = Path(td)
        home = root / "home"
        home.mkdir()
        (home / ".nidoai").mkdir()
        (home / ".config" / "ubuntu-nido").mkdir(parents=True)
        mpol_path = root / "managed-policy.json"
        mpol_path.write_text('{"schemaVersion":1,"managed":false}\n', encoding="utf-8")
        mpol_path.chmod(0o000)
        try:
            proc_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "NIDOAI_HOME": str(home / ".nidoai"),
                "NIDO_TEST_MANAGED_POLICY": str(mpol_path),
                "NIDO_TEST_AI_DISABLED_MARKER": str(root / "no-marker"),
            }
            py_s = mp.evaluate_ai_policy_state(managed_policy_path=mpol_path, ai_disabled_marker=root / "no-marker", proc_env=proc_env)
            node_s = json.loads(subprocess.run([node_bin, str(gateway_cli), "policy-state"], env=proc_env, capture_output=True, text=True, check=True).stdout)
            br_s = json.loads(subprocess.run(["bash", str(HOST_BRIDGE), "ai-state"], env=proc_env, capture_output=True, text=True, check=True).stdout)
            ag_s = json.loads(subprocess.run([node_bin, str(AGENT_CLI), "policy-state"], env=proc_env, capture_output=True, text=True, check=True).stdout)
            for label, st in (("python", py_s), ("node", node_s), ("bridge", br_s), ("agent-cli", ag_s)):
                assert st["enabled"] is False and st["reason"] == "unreadable_managed_policy", f"chmod000 [{label}]: {st}"
        finally:
            mpol_path.chmod(0o644)


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        return

    def do_POST(self) -> None:
        if self.path.endswith("/chat/completions"):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            chunk1 = {
                "id": "chatcmpl-mock",
                "object": "chat.completion.chunk",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": "MOCK_OK"},
                        "finish_reason": None,
                    }
                ],
            }
            chunk2 = {
                "id": "chatcmpl-mock",
                "object": "chat.completion.chunk",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "delta": {},
                        "finish_reason": "stop",
                    }
                ],
            }
            raw = (
                f"data: {json.dumps(chunk1)}\n\n"
                f"data: {json.dumps(chunk2)}\n\n"
                "data: [DONE]\n\n"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.end_headers()


def _run_live_gateway_transition_test(node_bin: str, gateway_cfg_js: Path, gateway_server_js: Path) -> None:
    mock_srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
    mock_thread = threading.Thread(target=mock_srv.serve_forever, daemon=True)
    mock_thread.start()
    mock_port = mock_srv.server_address[1]

    gw_proc: subprocess.Popen[str] | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="nido-gw-live-pol-") as td:
            root = Path(td)
            home = root / "home"
            cfg_dir = home / ".config" / "ubuntu-nido"
            nidoai_dir = home / ".nidoai"
            sys_dir = root / "sys"
            home.mkdir(parents=True)
            cfg_dir.mkdir(parents=True)
            nidoai_dir.mkdir(parents=True)
            sys_dir.mkdir(parents=True)

            gw_port = _find_free_port()
            client_token = "nidoai_test_token_0123456789abcdef0123456789"
            mpol_path = sys_dir / "managed-policy.json"
            marker_path = sys_dir / "ai-disabled"

            (cfg_dir / "ai-policy.json").write_text(json.dumps({"schemaVersion": 1, "aiEnabled": True}), encoding="utf-8")
            env_local = nidoai_dir / ".env.local"
            env_local.write_text(
                "\n".join(
                    [
                        "NIDOAI_ENABLED=1",
                        "NIDOAI_PRIMARY_BACKEND=openai",
                        f"NIDOAI_OPENAI_BASE_URL=http://127.0.0.1:{mock_port}/v1",
                        "OPENAI_API_KEY=mock-openai-key-000",
                        "NIDOAI_OPENAI_MODEL=gpt-4o-mini",
                        f"NIDOAI_CLIENT_TOKEN={client_token}",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            env_local.chmod(0o600)

            gw_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "NIDOAI_HOME": str(nidoai_dir),
                "NIDOAI_SECRET_STORE": "file",
                "NIDOAI_PORT": str(gw_port),
                "NIDO_TEST_MANAGED_POLICY": str(mpol_path),
                "NIDO_TEST_AI_DISABLED_MARKER": str(marker_path),
                "NIDOAI_NO_SYSTEMD_WAKE": "1",
                "NO_PROXY": "127.0.0.1,localhost",
            }
            runner_js = (
                f"import {{ loadConfig }} from {json.dumps(gateway_cfg_js.as_uri())};\n"
                f"import {{ startGatewayServer }} from {json.dumps(gateway_server_js.as_uri())};\n"
                "const cfg = loadConfig({ cwd: process.env.NIDOAI_HOME, useSecretStore: false });\n"
                "await startGatewayServer(cfg, { silent: true, enableWebUi: false, writeRuntimeDiscovery: true, stateDir: process.env.NIDOAI_HOME });\n"
            )
            gw_proc = subprocess.Popen(
                [node_bin, "--input-type=module", "-e", runner_js],
                env=gw_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

            base_url = f"http://127.0.0.1:{gw_port}"
            deadline = time.monotonic() + 10.0
            ready = False
            while time.monotonic() < deadline:
                if gw_proc.poll() is not None:
                    out, err = gw_proc.communicate(timeout=1.0)
                    raise AssertionError(f"Gateway exited prematurely: {out}\n{err}")
                try:
                    st, h = _http_json(f"{base_url}/healthz")
                    if st == 200 and h.get("aiEnabled") is True:
                        ready = True
                        break
                except Exception:
                    pass
                time.sleep(0.15)
            assert ready, "Gateway did not become ready in time"

            auth_hdr = {"Authorization": f"Bearer {client_token}", "Content-Type": "application/json"}
            chat_body = {"model": "openai/gpt-4o-mini", "messages": [{"role": "user", "content": "ping"}]}

            # a) Initially allowed -> 200 MOCK_OK
            st_ok, res_ok = _http_json(f"{base_url}/v1/chat/completions", method="POST", headers=auth_hdr, body=chat_body)
            assert st_ok == 200 and res_ok["choices"][0]["message"]["content"] == "MOCK_OK", (st_ok, res_ok)

            # b) Live switch to Exam Mode -> immediately blocked (403) without gateway restart
            mpol_path.write_text(json.dumps({"schemaVersion": 1, "managed": True, "examMode": {"active": True}}), encoding="utf-8")
            st_hz, hz_exam = _http_json(f"{base_url}/healthz")
            assert st_hz == 200 and hz_exam["status"] == "disabled" and hz_exam["aiEnabled"] is False and hz_exam["aiPolicy"]["reason"] == "exam_mode", hz_exam
            st_chat_ex, res_chat_ex = _http_json(f"{base_url}/v1/chat/completions", method="POST", headers=auth_hdr, body=chat_body)
            assert st_chat_ex == 403 and res_chat_ex["error"]["code"] == "ai_disabled_by_policy" and res_chat_ex["error"]["reason"] == "exam_mode", (st_chat_ex, res_chat_ex)
            st_mod_ex, _ = _http_json(f"{base_url}/v1/models", headers={"Authorization": f"Bearer {client_token}"})
            assert st_mod_ex == 403, st_mod_ex
            wake_ex = subprocess.run(["bash", str(HOST_BRIDGE), "wake-ai"], env=gw_env, capture_output=True, text=True, check=False)
            assert wake_ex.returncode != 0 and json.loads(wake_ex.stdout)["reason"] == "exam_mode", wake_ex.stdout

            # c) Corrupt managed-policy.json live -> fail-closed 403
            mpol_path.write_text("{corrupt-json", encoding="utf-8")
            st_bad, res_bad = _http_json(f"{base_url}/v1/chat/completions", method="POST", headers=auth_hdr, body=chat_body)
            assert st_bad == 403 and res_bad["error"]["reason"] == "malformed_managed_policy", (st_bad, res_bad)

            # d) Switch to org_policy_disabled -> 403
            mpol_path.write_text(json.dumps({"schemaVersion": 1, "managed": True, "ai": {"mode": "disabled"}}), encoding="utf-8")
            st_org, res_org = _http_json(f"{base_url}/v1/chat/completions", method="POST", headers=auth_hdr, body=chat_body)
            assert st_org == 403 and res_org["error"]["reason"] == "org_policy_disabled", (st_org, res_org)

            # e) Remove managed-policy.json and create ai-disabled marker -> 403 ai_disabled_marker
            mpol_path.unlink()
            marker_path.write_text("1\n", encoding="utf-8")
            st_mk, res_mk = _http_json(f"{base_url}/v1/chat/completions", method="POST", headers=auth_hdr, body=chat_body)
            assert st_mk == 403 and res_mk["error"]["reason"] == "ai_disabled_marker", (st_mk, res_mk)

            # f) Remove marker -> recovers automatically without restart
            marker_path.unlink()
            st_hz_rec, hz_rec = _http_json(f"{base_url}/healthz")
            assert st_hz_rec == 200 and hz_rec["status"] == "ok" and hz_rec["aiEnabled"] is True, hz_rec
            st_rec, res_rec = _http_json(f"{base_url}/v1/chat/completions", method="POST", headers=auth_hdr, body=chat_body)
            assert st_rec == 200 and res_rec["choices"][0]["message"]["content"] == "MOCK_OK", (st_rec, res_rec)
            wake_rec = subprocess.run(["bash", str(HOST_BRIDGE), "wake-ai"], env=gw_env, capture_output=True, text=True, check=False)
            assert wake_rec.returncode == 0 and json.loads(wake_rec.stdout).get("ok") is True, (wake_rec.returncode, wake_rec.stdout)
    finally:
        if gw_proc is not None and gw_proc.poll() is None:
            gw_proc.terminate()
            try:
                gw_proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                gw_proc.kill()
        mock_srv.shutdown()
        mock_srv.server_close()


def _map_shell_ui(node_bin: str, state: dict[str, Any]) -> dict[str, Any]:
    res = subprocess.run(
        [
            node_bin,
            "--input-type=module",
            "-e",
            (
                f"import {{ mapAiStateToUi }} from {json.dumps(SHELL_AI_MODEL.as_uri())};\n"
                "console.log(JSON.stringify(mapAiStateToUi(JSON.parse(process.env.BRIDGE_JSON), true)));\n"
            ),
        ],
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "BRIDGE_JSON": json.dumps(state)},
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def _run_ai_set_parity_tests(node_bin: str, gateway_cli: Path) -> None:
    """Verify ai-set through nido-host-bridge enforces Core/Hub parity & locks."""
    with tempfile.TemporaryDirectory(prefix="nido-ai-set-par-") as td:
        root = Path(td)
        home = root / "home"
        cfg_dir = home / ".config" / "ubuntu-nido"
        nidoai_dir = home / ".nidoai"
        sys_dir = root / "sys"
        home.mkdir(parents=True)
        cfg_dir.mkdir(parents=True)
        nidoai_dir.mkdir(parents=True)
        sys_dir.mkdir(parents=True)

        # Build a real nido-hub CLI wrapper so parity also verifies `--core-json ai-set --core-enabled`
        hub_wrapper = root / "nido-hub-wrapper"
        hub_wrapper.write_text(
            f"#!/usr/bin/env bash\nexec {json.dumps(sys.executable)} {json.dumps(str(HUB_LIB_DIR / 'app.py'))} \"$@\"\n",
            encoding="utf-8",
        )
        hub_wrapper.chmod(0o755)

        mpol_path = sys_dir / "managed-policy.json"
        marker_path = sys_dir / "ai-disabled"
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "NIDOAI_HOME": str(nidoai_dir),
            "NIDO_TEST_MANAGED_POLICY": str(mpol_path),
            "NIDO_TEST_AI_DISABLED_MARKER": str(marker_path),
            "NIDO_HOST_HUB_BIN": str(hub_wrapper),
            "NIDOAI_NO_SYSTEMD_WAKE": "1",
        }

        # 1. Personal mode: toggle OFF and ON through Host Bridge -> Core/Python/Node/Shell agree
        res_off = subprocess.run(["bash", str(HOST_BRIDGE), "ai-set", "false"], env=env, capture_output=True, text=True, check=False)
        assert res_off.returncode == 0, res_off.stderr or res_off.stdout
        d_off = json.loads(res_off.stdout)
        assert d_off["ok"] is True and d_off["aiEnabled"] is False and d_off["state"]["reason"] == "user_policy_disabled", d_off
        node_off = json.loads(subprocess.run([node_bin, str(gateway_cli), "policy-state"], env=env, capture_output=True, text=True, check=True).stdout)
        assert node_off["enabled"] is False and node_off["reason"] == "user_policy_disabled", node_off
        assert _map_shell_ui(node_bin, d_off["state"])["checked"] is False

        res_on = subprocess.run(["bash", str(HOST_BRIDGE), "ai-set", "true"], env=env, capture_output=True, text=True, check=False)
        assert res_on.returncode == 0, res_on.stderr or res_on.stdout
        d_on = json.loads(res_on.stdout)
        assert d_on["ok"] is True and d_on["aiEnabled"] is True, d_on
        node_on = json.loads(subprocess.run([node_bin, str(gateway_cli), "policy-state"], env=env, capture_output=True, text=True, check=True).stdout)
        assert node_on["enabled"] is True, node_on
        assert _map_shell_ui(node_bin, d_on["state"])["checked"] is True

        # 2. managed-proxy WITHOUT hubLocks.lockAiSettings -> still locked ON everywhere (cannot toggle false)
        mpol_path.write_text(
            json.dumps({"schemaVersion": 1, "managed": True, "ai": {"mode": "managed-proxy", "proxyUrl": "https://fleet.local/v1"}}),
            encoding="utf-8",
        )
        res_mp = subprocess.run(["bash", str(HOST_BRIDGE), "ai-set", "false"], env=env, capture_output=True, text=True, check=False)
        assert res_mp.returncode == 2, (res_mp.returncode, res_mp.stdout, res_mp.stderr)
        d_mp = json.loads(res_mp.stdout)
        assert d_mp["ok"] is False and d_mp["error"] == "ai_policy_locked" and d_mp["aiEnabled"] is True and d_mp["state"]["locked"] is True, d_mp
        ui_mp = _map_shell_ui(node_bin, d_mp["state"])
        assert ui_mp["checked"] is True and ui_mp["reactive"] is False and ui_mp["dotState"] == "managed", ui_mp

        # 3. Exam Mode & corrupt managed policy -> fail closed, cannot toggle true
        mpol_path.write_text(json.dumps({"schemaVersion": 1, "managed": True, "examMode": {"active": True}}), encoding="utf-8")
        res_ex = subprocess.run(["bash", str(HOST_BRIDGE), "ai-set", "true"], env=env, capture_output=True, text=True, check=False)
        assert res_ex.returncode == 2
        d_ex = json.loads(res_ex.stdout)
        assert d_ex["ok"] is False and d_ex["error"] == "ai_policy_locked" and d_ex["aiEnabled"] is False, d_ex
        ui_ex = _map_shell_ui(node_bin, d_ex["state"])
        assert ui_ex["checked"] is False and ui_ex["reactive"] is False and ui_ex["subtitle"] == "Chế độ thi", ui_ex

        mpol_path.write_text("{broken-json", encoding="utf-8")
        res_bad = subprocess.run(["bash", str(HOST_BRIDGE), "ai-set", "true"], env=env, capture_output=True, text=True, check=False)
        assert res_bad.returncode == 2
        d_bad = json.loads(res_bad.stdout)
        assert d_bad["ok"] is False and d_bad["aiEnabled"] is False and d_bad["state"]["locked"] is True, d_bad


def main() -> int:
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("node is required for cross-runtime AI policy parity test")

    fixtures = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
    cases = fixtures.get("cases", [])
    assert len(cases) >= 10, f"Expected fixture cases, got {len(cases)}"
    with _resolve_gateway_paths() as (gateway_cli, gateway_cfg_js, gateway_server_js):
        for case in cases:
            _run_fixture_case(case, node_bin, gateway_cli)

        _run_chmod000_test(node_bin, gateway_cli)
        _run_ai_set_parity_tests(node_bin, gateway_cli)
        _run_live_gateway_transition_test(node_bin, gateway_cfg_js, gateway_server_js)

    chmod_note = " + chmod 000" if (not hasattr(os, "geteuid") or os.geteuid() != 0) else ""
    print(
        f"Cross-runtime AI Policy parity passed cleanly ({len(cases)} shared fixtures{chmod_note} + ai-set + live-gateway 6-stage transition across Python, Node.js, Host Bridge, Shell UI, and NidoAgent CLI)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
