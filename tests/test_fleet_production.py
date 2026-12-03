#!/usr/bin/env python3
"""Comprehensive End-to-End Verification Suite (HTTPS TLS, 0600 Token/Broker, Concurrency, Exam Mode)."""

from __future__ import annotations

import concurrent.futures
import http.server
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "packages/nido-hub/files/usr/lib/nido-hub"))
sys.path.insert(0, str(ROOT_DIR / "packages/nido-fleet-agent/files/usr/lib/nido-fleet-agent"))
sys.path.insert(0, str(ROOT_DIR / "fleet/deploy"))
sys.path.insert(0, str(ROOT_DIR / "fleet/server"))

from agent import FleetAgent, FleetAgentError  # noqa: E402
from auth import hash_token  # noqa: E402
from local_ai_broker import LocalAiBroker  # noqa: E402
from nido_deploy_gen import (  # noqa: E402
    generate_autoinstall,
    generate_clone_and_cache_bundle,
    generate_identity_bundle,
    generate_pxe_bundle,
)
from nido_user_provision import render_ldif, render_local_batch_script, validate_and_parse_csv  # noqa: E402
from server import (  # noqa: E402
    FleetApp,
    ThreadedFleetServer,
    _build_handler_cls,
    init_ca_and_tls,
    is_loopback_host,
    validate_serve_tls_config,
)


def http_json(
    base_url: str,
    method: str,
    path: str,
    body: dict | None = None,
    token: str = "",
    ca_file: str | None = None,
) -> tuple[int, dict, dict[str, str]]:
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{base_url}{path}", data=raw, headers=headers, method=method)
    ctx = ssl.create_default_context(cafile=ca_file) if (base_url.startswith("https://") and ca_file) else None
    try:
        with urllib.request.urlopen(req, timeout=15.0, context=ctx) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, json.loads(resp.read().decode("utf-8")), hdrs
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()}
        return exc.code, json.loads(exc.read().decode("utf-8")), hdrs


def run_suite_1_core_tamper_and_permissions() -> None:
    print("-> Suite 1: Core OS tamper resistance, 0600 token enforcement & HTTPS rejection")
    with tempfile.TemporaryDirectory(prefix="nido-suite1-") as td:
        tmp = Path(td)
        mp_file = tmp / "managed-policy.json"
        mp_file.write_text(
            json.dumps(
                {
                    "managed": True,
                    "orgName": "School Lab",
                    "skipOnboarding": True,
                    "ai": {"mode": "disabled"},
                    "telemetry": {"mode": "disabled"},
                    "network": {"profile": "lab", "allowSshFrom": ["10.10.0.10/32"]},
                    "examMode": {"active": False},
                }
            ),
            encoding="utf-8",
        )
        home_u = tmp / "student-home"
        rt_dir = tmp / "xdg-runtime"
        (home_u / ".config/ubuntu-nido").mkdir(parents=True)
        (home_u / ".nidoai").mkdir(parents=True)
        rt_dir.mkdir(parents=True)
        (home_u / ".config/ubuntu-nido/ai-policy.json").write_text('{"aiEnabled": true}\n', encoding="utf-8")
        (home_u / ".nidoai/.env.local").write_text("NIDOAI_ENABLED=1\nNIDOAI_PRIMARY_BACKEND=gemini\n", encoding="utf-8")

        env = os.environ.copy()
        env["HOME"] = str(home_u)
        env["XDG_CONFIG_HOME"] = str(home_u / ".config")
        env["XDG_RUNTIME_DIR"] = str(rt_dir)
        env["NIDOAI_HOME"] = str(home_u / ".nidoai")
        env["NIDOAI_ENABLED"] = "1"
        env["NIDO_TEST_MANAGED_POLICY"] = str(mp_file)

        # nidoagent-cli stays OFF even with NIDOAI_ENABLED=1 + user ai-policy.json=true
        cli_mjs = ROOT_DIR / "packages/nidoagent-cli/files/usr/lib/nidoagent-cli/cli.mjs"
        res_cli = subprocess.run(["node", str(cli_mjs), "status"], env=env, capture_output=True, text=True, check=True)
        assert json.loads(res_cli.stdout)["aiEnabled"] is False

        # nidoai-gateway/src/config.js rejects 0644 token files and accepts 0600 per-user broker token
        mp_proxy = tmp / "managed-proxy.json"
        bad_tok_file = tmp / "ai-session-bad.token"
        bad_tok_file.write_text("insecure_0644_token\n", encoding="utf-8")
        bad_tok_file.chmod(0o644)
        mp_proxy.write_text(
            json.dumps(
                {
                    "managed": True,
                    "ai": {
                        "mode": "managed-proxy",
                        "proxyUrl": "https://fleet.school.local/v1",
                        "brokerUrl": "http://127.0.0.1:18095/v1",
                        "tokenFile": str(bad_tok_file),
                        "defaultModel": "nido-edu-flash",
                    },
                    "examMode": {"active": False},
                }
            ),
            encoding="utf-8",
        )
        env2 = env.copy()
        env2["NIDO_TEST_MANAGED_POLICY"] = str(mp_proxy)
        cfg_js = ROOT_DIR / "packages/nidoai-gateway/src/config.js"
        res_bad = subprocess.run(
            ["node", "-e", f"import {{ loadConfig }} from {str(cfg_js)!r}; console.log(JSON.stringify(loadConfig({{ env: process.env }})));"],
            env=env2,
            capture_output=True,
            text=True,
            check=True,
        )
        cfg_bad = json.loads(res_bad.stdout)
        assert cfg_bad["backends"]["openai"]["apiKey"] == "" and cfg_bad["backends"]["openai"]["configured"] is False

        # Now provide a 0600 per-user broker token inside XDG_RUNTIME_DIR
        user_brk_tok = rt_dir / "nido-ai-broker.token"
        user_brk_tok.write_text("nidobrk_user_0600_secret\n", encoding="utf-8")
        user_brk_tok.chmod(0o600)
        res_good = subprocess.run(
            ["node", "-e", f"import {{ loadConfig }} from {str(cfg_js)!r}; console.log(JSON.stringify(loadConfig({{ env: process.env }})));"],
            env=env2,
            capture_output=True,
            text=True,
            check=True,
        )
        cfg_good = json.loads(res_good.stdout)
        assert cfg_good["primaryBackend"] == "openai"
        assert cfg_good["backends"]["openai"]["baseUrl"] == "http://127.0.0.1:18095/v1"
        assert cfg_good["backends"]["openai"]["apiKey"] == "nidobrk_user_0600_secret"
        assert cfg_good["backends"]["openai"]["configured"] is True

        # Autoinstall generator rejects http:// by default
        try:
            generate_autoinstall(
                hostname="lab01-pc01",
                admin_user="admin-lab",
                ssh_pubkey="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMockKeyForTestingPurposesOnly1234 admin@lab",
                server_url="http://plain.school.local",
                enroll_token="nidotok_mock",
            )
            raise AssertionError("Expected http:// server_url in generate_autoinstall to raise ValueError")
        except ValueError:
            pass

        # Firewall self-test
        fw = ROOT_DIR / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/configure-firewall"
        assert "passed" in subprocess.run(["bash", str(fw), "--self-test"], capture_output=True, text=True, check=True).stdout

        # Server non-loopback TLS fail-closed guard (unit + CLI subprocess)
        for lo in ("127.0.0.1", "127.0.1.1", "::1", "[::1]", "localhost"):
            assert is_loopback_host(lo) is True, f"Expected loopback for {lo}"
        for non_lo in ("0.0.0.0", "::", "192.168.1.5", "", "fleet.school.local"):
            assert is_loopback_host(non_lo) is False, f"Expected non-loopback for {non_lo}"

        dummy_crt = tmp / "only.crt"
        dummy_key = tmp / "only.key"
        dummy_crt.write_text("crt", encoding="utf-8")
        dummy_key.write_text("key", encoding="utf-8")

        assert validate_serve_tls_config("127.0.0.1", dummy_crt, None)[1] is not None
        assert validate_serve_tls_config("127.0.0.1", None, dummy_key)[1] is not None
        assert validate_serve_tls_config("0.0.0.0", tmp / "missing.crt", dummy_key)[1] is not None
        assert validate_serve_tls_config("0.0.0.0", None, None)[1] is not None
        assert validate_serve_tls_config("127.0.0.1", None, None) == (False, None)
        assert validate_serve_tls_config("::1", None, None) == (False, None)
        assert validate_serve_tls_config("0.0.0.0", None, None, behind_tls_proxy=True) == (False, None)
        assert validate_serve_tls_config("0.0.0.0", None, None, allow_insecure_http=True) == (False, None)
        assert validate_serve_tls_config("0.0.0.0", dummy_crt, dummy_key) == (True, None)

        srv_script = str(ROOT_DIR / "fleet/server/server.py")
        cli_nonlo = subprocess.run(
            [sys.executable, srv_script, "--data-dir", str(tmp / "cli-srv"), "serve", "--host", "0.0.0.0", "--port", "0"],
            check=False,
            capture_output=True,
            text=True,
        )
        assert cli_nonlo.returncode == 2 and "Refusing plaintext HTTP bind" in cli_nonlo.stderr, cli_nonlo.stderr

        cli_partial = subprocess.run(
            [sys.executable, srv_script, "--data-dir", str(tmp / "cli-srv"), "serve", "--host", "127.0.0.1", "--tls-cert", str(dummy_crt)],
            check=False,
            capture_output=True,
            text=True,
        )
        assert cli_partial.returncode == 2 and "--tls-cert and --tls-key" in cli_partial.stderr, cli_partial.stderr

    print("   [PASS] Suite 1")


def run_suite_2_3_4_5_6_tls_and_concurrency() -> None:
    print("-> Suites 2–6: Live HTTPS TLS Server <-> Agent, Broker, Atomic Quota Race, Sysprep, Reset Stress")
    upstream_received: list[dict] = []

    class SlowMockUpstream(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_POST(self):
            ln = int(self.headers.get("Content-Length") or 0)
            req_json = json.loads(self.rfile.read(ln).decode("utf-8"))
            time.sleep(0.12)  # Intentionally slow to expose concurrent quota race conditions if unguarded
            upstream_received.append({"auth": self.headers.get("Authorization") or "", "body": req_json})
            resp = {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "usage": {"prompt_tokens": 20, "completion_tokens": 15, "total_tokens": 35},
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "Gợi ý bước 1."}}],
            }
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    up_srv = ThreadedFleetServer(("127.0.0.1", 0), SlowMockUpstream)
    threading.Thread(target=up_srv.serve_forever, daemon=True).start()
    up_url = f"http://127.0.0.1:{up_srv.server_address[1]}/v1"

    old_up_url = os.environ.get("NIDO_ORG_AI_UPSTREAM_URL")
    old_up_key = os.environ.get("NIDO_ORG_AI_UPSTREAM_KEY")
    os.environ["NIDO_ORG_AI_UPSTREAM_URL"] = up_url
    os.environ["NIDO_ORG_AI_UPSTREAM_KEY"] = "srv_secret_upstream_key_only"

    with tempfile.TemporaryDirectory(prefix="nido-fleet-tls-") as td:
        tmp = Path(td)
        ca_info = init_ca_and_tls(tmp / "ca-out", cn="127.0.0.1", san_ips=["127.0.0.1"])
        ca_crt = ca_info["caCert"]

        app = FleetApp(tmp / "srv-data", allow_insecure_cookie=False, tls_enabled=True, ca_cert_path=Path(ca_crt))
        ids1 = app.db.bootstrap_defaults(org_name="THPT Chuyen A", org_slug="thpt-a", group_name="Phong 01", group_slug="lab-01")
        ids2 = app.db.bootstrap_defaults(org_name="THPT B", org_slug="thpt-b", group_name="Phong B1", group_slug="lab-b1")
        app.create_user(org_id=ids1["orgId"], username="admin_a", display_name="Admin A", role="it_admin", password="StrongPassA!123")
        app.create_user(org_id=ids1["orgId"], username="teacher_a", display_name="Teacher A", role="teacher", password="TeacherPass!123", allowed_group_ids=[ids1["groupId"]])
        app.create_user(org_id=ids2["orgId"], username="admin_b", display_name="Admin B", role="it_admin", password="StrongPassB!123")
        tok_obj = app.create_enrollment_token(org_id=ids1["orgId"], group_id=ids1["groupId"], max_uses=50)

        def _start_tls_server(fleet_app: FleetApp) -> tuple[ThreadedFleetServer, str]:
            s = ThreadedFleetServer(("127.0.0.1", 0), _build_handler_cls(fleet_app))
            sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            sctx.load_cert_chain(certfile=ca_info["serverCert"], keyfile=ca_info["serverKey"])
            s.socket = sctx.wrap_socket(s.socket, server_side=True)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            return s, f"https://127.0.0.1:{s.server_address[1]}"

        srv, base_url = _start_tls_server(app)
        broker1: LocalAiBroker | None = None

        try:
            # Verify Secure + HttpOnly + SameSite=Strict cookie & HSTS on login + DB revocation on logout
            st, r_adma, login_hdrs = http_json(base_url, "POST", "/api/v1/auth/login", {"username": "admin_a", "password": "StrongPassA!123"}, ca_file=ca_crt)
            assert st == 200
            set_cookie = login_hdrs.get("set-cookie") or ""
            assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie and "Secure" in set_cookie, set_cookie
            assert "strict-transport-security" in login_hdrs
            tok_admin_a = r_adma["token"]

            # Test logout revokes session in DB
            st_lo, r_temp, _ = http_json(base_url, "POST", "/api/v1/auth/login", {"username": "admin_a", "password": "StrongPassA!123"}, ca_file=ca_crt)
            assert st_lo == 200 and app.db.query_one("SELECT id FROM sessions WHERE id = ?", (hash_token(r_temp["token"]),)) is not None
            st_lout, _, lout_hdrs = http_json(base_url, "POST", "/api/v1/auth/logout", {}, token=r_temp["token"], ca_file=ca_crt)
            assert st_lout == 200 and "Secure" in (lout_hdrs.get("set-cookie") or "")
            assert app.db.query_one("SELECT id FROM sessions WHERE id = ?", (hash_token(r_temp["token"]),)) is None

            st, r_teach, _ = http_json(base_url, "POST", "/api/v1/auth/login", {"username": "teacher_a", "password": "TeacherPass!123"}, ca_file=ca_crt)
            assert st == 200
            tok_teacher_a = r_teach["token"]

            st, r_admb, _ = http_json(base_url, "POST", "/api/v1/auth/login", {"username": "admin_b", "password": "StrongPassB!123"}, ca_file=ca_crt)
            assert st == 200
            tok_admin_b = r_admb["token"]

            # Cross-tenant RBAC isolation
            st_iso, _, _ = http_json(base_url, "POST", f"/api/v1/groups/{ids1['groupId']}/exam-mode", {"active": True}, token=tok_admin_b, ca_file=ca_crt)
            assert st_iso == 403

            # Verify CA download, Quick-Invite export compatibility, User RBAC CRUD & Change-Password APIs
            ctx_ca_dl = ssl.create_default_context(cafile=ca_crt)
            with urllib.request.urlopen(f"{base_url}/api/v1/ca.crt", context=ctx_ca_dl, timeout=5) as ca_resp:
                ca_pem_dl = ca_resp.read().decode("utf-8")
            assert "-----BEGIN CERTIFICATE-----" in ca_pem_dl

            st_me, me_data, _ = http_json(base_url, "GET", "/api/v1/auth/me", token=tok_admin_a, ca_file=ca_crt)
            assert st_me == 200 and me_data["hasCaCert"] is True

            st_qt, qt_data, _ = http_json(base_url, "POST", "/api/v1/enrollment-tokens", {"groupId": ids1["groupId"], "label": "quick"}, token=tok_admin_a, ca_file=ca_crt)
            assert st_qt == 201 and qt_data["inviteUri"].startswith("nidofleet://enroll?") and "caPem" in qt_data["quickConfig"]
            from managed_policy import parse_fleet_quick_config as _parse_qc
            ok_qj, _, parsed_qj = _parse_qc(json.dumps(qt_data["quickConfig"]))
            ok_qu, _, parsed_qu = _parse_qc(qt_data["inviteUri"])
            assert ok_qj and ok_qu and parsed_qj["token"] == qt_data["token"] and parsed_qu["token"] == qt_data["token"]

            st_cu, cu_data, _ = http_json(base_url, "POST", "/api/v1/users", {"username": "teacher_extra", "displayName": "GV Phu", "role": "teacher", "password": "NewPass!1234", "allowedGroupIds": [ids1["groupId"]]}, token=tok_admin_a, ca_file=ca_crt)
            assert st_cu == 201
            st_ul, ul_data, _ = http_json(base_url, "GET", "/api/v1/users", token=tok_admin_a, ca_file=ca_crt)
            assert st_ul == 200 and any(u["username"] == "teacher_extra" for u in ul_data["users"]) and all("password_hash" not in u for u in ul_data["users"])
            st_cp, _, _ = http_json(base_url, "POST", "/api/v1/auth/change-password", {"currentPassword": "NewPass!1234", "newPassword": "UpdatedPass!1234"}, token=http_json(base_url, "POST", "/api/v1/auth/login", {"username": "teacher_extra", "password": "NewPass!1234"}, ca_file=ca_crt)[1]["token"], ca_file=ca_crt)
            assert st_cp == 200
            st_du, _, _ = http_json(base_url, "DELETE", f"/api/v1/users/{cu_data['user']['id']}", token=tok_admin_a, ca_file=ca_crt)
            assert st_du == 200

            # Configure managed-proxy with strict caps (maxPromptChars=120, hourlyDeviceQuota=2, dailyTokenQuota=300)
            st, _, _ = http_json(
                base_url,
                "PUT",
                f"/api/v1/groups/{ids1['groupId']}/policy",
                {
                    "policy": {
                        "ai": {
                            "mode": "managed-proxy",
                            "proxyUrl": f"{base_url}/v1",
                            "tokenFile": "/run/ubuntu-nido/fleet/ai-session.token",
                            "defaultModel": "nido-edu-flash",
                            "maxPromptChars": 120,
                            "maxCompletionTokens": 128,
                            "perMinuteDeviceQuota": 10,
                            "hourlyDeviceQuota": 2,
                            "dailyDeviceQuota": 20,
                            "dailyTokenQuota": 500,
                            "dailyCostMicroUsdQuota": 100000,
                            "systemPrompt": "Sư phạm NidoOS",
                            "blockedTerms": ["dap_an_de_thi"],
                        }
                    }
                },
                token=tok_admin_a,
                ca_file=ca_crt,
            )
            assert st == 200

            # Two cloned VMs post-sysprep enrolling strictly over HTTPS (no --allow-insecure-http!)
            root_pc1 = tmp / "pc1-root"
            root_pc2 = tmp / "pc2-root"
            for rdir, mid in ((root_pc1, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"), (root_pc2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")):
                (rdir / "etc/ubuntu-nido/fleet").mkdir(parents=True)
                (rdir / "etc/machine-id").write_text(mid + "\n", encoding="utf-8")
                (rdir / "etc/ssh").mkdir(parents=True)
                (rdir / "etc/ssh/ssh_host_ed25519_key").write_text("old-host-key\n", encoding="utf-8")
                subprocess.run(["bash", str(ROOT_DIR / "packages/nido-fleet-agent/files/usr/sbin/nido-sysprep"), "--root", str(rdir), "--force"], check=True)
                (rdir / "etc/machine-id").chmod(0o644)
                (rdir / "etc/machine-id").write_text(mid + "\n", encoding="utf-8")

            agent1 = FleetAgent(root_dir=root_pc1, dry_run=True, allow_insecure_http=False)
            agent2 = FleetAgent(root_dir=root_pc2, dry_run=True, allow_insecure_http=False)

            # Reject plaintext HTTP enroll
            try:
                agent1.enroll("http://127.0.0.1:9", tok_obj["token"])
                raise AssertionError("Plaintext HTTP enrollment should be rejected")
            except FleetAgentError:
                pass

            e1 = agent1.enroll(base_url, tok_obj["token"], hostname="lab01-pc01", ca_file=ca_crt)
            e2 = agent2.enroll(base_url, tok_obj["token"], hostname="lab01-pc02", ca_file=ca_crt)
            assert e1["device"]["deviceId"] != e2["device"]["deviceId"]

            # Verify root-only 0600 device token inside 0700 dir and no legacy 0644 token
            ftok1 = root_pc1 / "run/ubuntu-nido/fleet/ai-session.token"
            assert ftok1.is_file() and (ftok1.stat().st_mode & 0o777) == 0o600
            assert (ftok1.parent.stat().st_mode & 0o777) == 0o700
            assert not (root_pc1 / "run/ubuntu-nido/ai-session.token").exists()

            # Test live LocalAiBroker (0600 per-user token, rejects unauthorized 401, forwards authorized over HTTPS CA)
            import shutil
            import uuid
            short_sock = Path(f"/tmp/nido-brk-{uuid.uuid4().hex[:10]}.sock")
            broker1 = LocalAiBroker(
                root_dir=root_pc1,
                upstream_proxy_url=f"{base_url}/v1",
                ctl_socket_path=short_sock,
                ca_file=ca_crt,
                allow_insecure_http=False,
                port=0,
            )
            brk_port = broker1.start()
            brk_url = f"http://127.0.0.1:{brk_port}"
            user_tok, user_tok_path = broker1.provision_user_token(uid=1000, username="hocsinh", runtime_dir=root_pc1 / "run/user/1000")
            assert (user_tok_path.stat().st_mode & 0o777) == 0o600
            assert short_sock.exists() and (short_sock.stat().st_mode & 0o777) == 0o600

            # Test PAM hook instantaneous open_session -> 0600 token -> 200 -> close_session -> 401
            hook_bin = ROOT_DIR / "packages/nido-fleet-agent/files/usr/libexec/nido-fleet/nido-broker-session-hook"
            rdir_1001 = root_pc1 / "run/user/1001"
            rdir_1001.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [sys.executable, str(hook_bin), "--socket", str(short_sock), "--action", "open_session", "--user", "hocsinh2", "--uid", "1001", "--runtime-dir", str(rdir_1001)],
                check=True,
            )
            tok_1001_path = rdir_1001 / "nido-ai-broker.token"
            assert tok_1001_path.is_file() and (tok_1001_path.stat().st_mode & 0o777) == 0o600
            tok_1001 = tok_1001_path.read_text(encoding="utf-8").strip()
            st_1001_ok, _, _ = http_json(brk_url, "GET", "/v1/models", token=tok_1001)
            assert st_1001_ok == 200, f"Expected 200 for PAM open_session token, got {st_1001_ok}"
            subprocess.run(
                [sys.executable, str(hook_bin), "--socket", str(short_sock), "--action", "close_session", "--user", "hocsinh2", "--uid", "1001", "--runtime-dir", str(rdir_1001)],
                check=True,
            )
            assert not tok_1001_path.exists()
            st_1001_rev, _, _ = http_json(brk_url, "GET", "/v1/models", token=tok_1001)
            assert st_1001_rev == 401, f"Expected 401 after PAM close_session, got {st_1001_rev}"

            # Test /run/user watcher auto-provisioning & directory-removal revocation
            rdir_2002 = root_pc1 / "run/user/2002"
            rdir_2002.mkdir(parents=True, exist_ok=True)
            tok_2002_path = rdir_2002 / "nido-ai-broker.token"
            deadline = time.time() + 1.5
            while time.time() < deadline and not tok_2002_path.is_file():
                time.sleep(0.05)
            assert tok_2002_path.is_file() and (tok_2002_path.stat().st_mode & 0o777) == 0o600
            tok_2002 = tok_2002_path.read_text(encoding="utf-8").strip()
            st_2002_ok, _, _ = http_json(brk_url, "GET", "/v1/models", token=tok_2002)
            assert st_2002_ok == 200
            shutil.rmtree(rdir_2002)
            deadline2 = time.time() + 1.5
            st_2002_rev = 200
            while time.time() < deadline2:
                st_2002_rev, _, _ = http_json(brk_url, "GET", "/v1/models", token=tok_2002)
                if st_2002_rev == 401:
                    break
                time.sleep(0.05)
            assert st_2002_rev == 401, f"Expected watcher to revoke vanished UID token, got {st_2002_rev}"

            # Fail-safe PAM check: missing socket MUST exit 0 and never block login
            subprocess.run(
                [sys.executable, str(hook_bin), "--socket", "/tmp/nonexistent-nido-brk.sock", "--action", "open_session", "--user", "hocsinh"],
                check=True,
            )

            st_unauth, _, _ = http_json(brk_url, "POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "hi"}]}, token="wrong_tok")
            assert st_unauth == 401

            # Oversized prompt rejected 413 before touching upstream
            st_big, pay_big, _ = http_json(brk_url, "POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "A" * 200}]}, token=user_tok)
            assert st_big == 413 and pay_big["error"]["code"] == "payload_too_large"

            # Concurrency Race Test on PC1: 5 parallel threads hit hourlyDeviceQuota=2 simultaneously!
            def _fire_chat(i: int) -> tuple[int, dict]:
                st_c, p_c, _ = http_json(brk_url, "POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": f"Hỏi đồng thời {i}"}]}, token=user_tok)
                return st_c, p_c

            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                race_results = list(pool.map(_fire_chat, range(5)))
            statuses = sorted(r[0] for r in race_results)
            assert statuses == [200, 200, 429, 429, 429], f"Atomic quota race failed! statuses={statuses}"
            assert upstream_received[-1]["auth"] == "Bearer srv_secret_upstream_key_only"

            # Verify PC2's direct HTTPS token & LocalAiBroker both support OpenAI stream=true SSE framing (for nidoai-gateway)
            dev2_tok = (root_pc2 / "run/ubuntu-nido/fleet/ai-session.token").read_text(encoding="utf-8").strip()
            sse_req_srv = urllib.request.Request(
                f"{base_url}/v1/chat/completions",
                data=json.dumps({"messages": [{"role": "user", "content": "Stream direct"}], "stream": True}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {dev2_tok}"},
                method="POST",
            )
            with urllib.request.urlopen(sse_req_srv, timeout=15.0, context=ssl.create_default_context(cafile=ca_crt)) as r_sse:
                assert r_sse.status == 200
                assert "text/event-stream" in (r_sse.headers.get("Content-Type") or "").lower()
                sse_body = r_sse.read().decode("utf-8")
                assert "chat.completion.chunk" in sse_body and "finish_reason" in sse_body and "data: [DONE]" in sse_body

            broker2 = LocalAiBroker(root_dir=root_pc2, upstream_proxy_url=f"{base_url}/v1", ctl_socket_path=Path(f"/tmp/nido-brk2-{uuid.uuid4().hex[:8]}.sock"), ca_file=ca_crt, port=0)
            try:
                brk2_port = broker2.start()
                u2_tok, _ = broker2.provision_user_token(uid=1002, username="hs2", runtime_dir=root_pc2 / "run/user/1002")
                sse_req_brk = urllib.request.Request(
                    f"http://127.0.0.1:{brk2_port}/v1/chat/completions",
                    data=json.dumps({"messages": [{"role": "user", "content": "Stream broker"}], "stream": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {u2_tok}"},
                    method="POST",
                )
                with urllib.request.urlopen(sse_req_brk, timeout=15.0) as r_bsse:
                    assert r_bsse.status == 200
                    assert "text/event-stream" in (r_bsse.headers.get("Content-Type") or "").lower()
                    bsse_body = r_bsse.read().decode("utf-8")
                    assert "chat.completion.chunk" in bsse_body and '"stop"' in bsse_body and "data: [DONE]" in bsse_body
            finally:
                broker2.stop()

            st_pc2_blk, _, _ = http_json(base_url, "POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "dap_an_de_thi"}]}, token=dev2_tok, ca_file=ca_crt)
            assert st_pc2_blk == 403

            st_ex, r_ex, _ = http_json(base_url, "POST", f"/api/v1/groups/{ids1['groupId']}/exam-mode", {"active": True, "reason": "Thi"}, token=tok_teacher_a, ca_file=ca_crt)
            assert st_ex == 200 and r_ex["examModeActive"] is True

            # Both direct Org Proxy AND LocalAiBroker immediately block (403)
            st_ex_direct, pay_ex_d, _ = http_json(base_url, "POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "Hỏi khi thi"}]}, token=dev2_tok, ca_file=ca_crt)
            assert st_ex_direct == 403 and pay_ex_d["error"]["code"] == "exam_mode_active"

            # Agent1 syncs over HTTPS -> wipes device token, writes ai-disabled, locks USB
            sync1 = agent1.sync_once(apply_packages=False)
            assert sync1["applied"]["examModeActive"] is True
            assert (root_pc1 / "etc/ubuntu-nido/ai-disabled").is_file()
            assert not ftok1.exists()
            assert not (root_pc1 / "run/user/1000/nido-ai-broker.token").exists()

            st_ex_brk, _, _ = http_json(brk_url, "POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "Hỏi qua broker"}]}, token=user_tok)
            assert st_ex_brk in (401, 403), f"Expected broker to block (401 revoked or 403 exam_mode), got {st_ex_brk}"

            # Offline resilience test -> stop HTTPS server -> cached policy holds -> restart HTTPS server -> unlocks cleanly
            srv.shutdown()
            srv.server_close()
            try:
                agent1.sync_once(apply_packages=False)
                raise AssertionError("Expected error while offline")
            except FleetAgentError:
                pass
            assert agent1.ensure_cached_policy_applied() is True

            srv2, base_url2 = _start_tls_server(FleetApp(tmp / "srv-data", allow_insecure_cookie=False, tls_enabled=True))
            dev_cfg1 = json.loads(agent1.device_json_path.read_text(encoding="utf-8"))
            dev_cfg1["serverUrl"] = base_url2
            agent1.device_json_path.write_text(json.dumps(dev_cfg1), encoding="utf-8")
            st_off, _, _ = http_json(base_url2, "POST", f"/api/v1/groups/{ids1['groupId']}/exam-mode", {"active": False}, token=tok_teacher_a, ca_file=ca_crt)
            assert st_off == 200
            sync_restore = agent1.sync_once(apply_packages=False)
            assert sync_restore["applied"]["examModeActive"] is False
            assert not (root_pc1 / "etc/ubuntu-nido/ai-disabled").exists()
            assert ftok1.is_file() and (ftok1.stat().st_mode & 0o777) == 0o600

            # Staged Update Rings + CSV/LDIF
            st_rl, rl_res, _ = http_json(base_url2, "POST", "/api/v1/rollouts", {"groupId": ids1["groupId"], "name": "Test Rollout", "packages": ["nido-hub"]}, token=tok_admin_a, ca_file=ca_crt)
            assert st_rl == 201 and rl_res["currentRing"] == "canary"
            st_adv, adv_res, _ = http_json(base_url2, "POST", f"/api/v1/rollouts/{rl_res['rolloutId']}/advance", {}, token=tok_admin_a, ca_file=ca_crt)
            assert st_adv == 200 and adv_res["currentRing"] == "lab"

            st_rl2, rl2_res, _ = http_json(base_url2, "POST", "/api/v1/rollouts", {"groupId": ids1["groupId"], "name": "Bad", "packages": ["x"], "failureThreshold": 0.2}, token=tok_admin_a, ca_file=ca_crt)
            assert st_rl2 == 201
            st_halt, halt_res, _ = http_json(base_url2, "POST", f"/api/v1/rollouts/{rl2_res['rolloutId']}/advance", {"simulatedFailed": 1}, token=tok_admin_a, ca_file=ca_crt)
            assert st_halt == 409 and halt_res["status"] == "halted"

            csv_txt = "username,full_name,role,class_group,quota_mb,action\nhs01,Nguyễn Văn An,student,10A1,2048,create\ngv01,Trần Thị Bình,teacher,ToanTin,5120,create\n"
            st_csv, csv_res, _ = http_json(base_url2, "POST", "/api/v1/roster/import-csv", {"csvText": csv_txt}, token=tok_admin_a, ca_file=ca_crt)
            assert st_csv == 200 and csv_res["imported"] == 2
            parsed_csv = validate_and_parse_csv(csv_txt)
            assert "changetype: add" in render_ldif(parsed_csv)
            assert "useradd -m -s /bin/bash" in render_local_batch_script(parsed_csv)

            # Mass deploy generators with HTTPS default
            yaml_out = generate_autoinstall(
                hostname="lab01-pc01",
                admin_user="admin-lab",
                ssh_pubkey="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMockKeyForTestingPurposesOnly1234 admin@lab",
                server_url="https://fleet.school.local",
                enroll_token="nidotok_mock_123",
                group_hint="lab-01",
                allow_ssh_from=["10.10.0.0/24"],
            )
            assert "autoinstall:" in yaml_out and "allow-pw: false" in yaml_out
            mac_csv = tmp / "macs.csv"
            mac_csv.write_text("mac,hostname,group\n00:11:22:33:44:55,lab01-pc01,lab-01\n", encoding="utf-8")
            pxe_res = generate_pxe_bundle(
                out_dir=tmp / "pxe-out",
                server_ip="192.168.10.2",
                subnet_cidr="192.168.10.0/24",
                iso_http_url="http://192.168.10.2:8088/nidoos.iso",
                autoinstall_template_kwargs={
                    "hostname": "lab01-pc01",
                    "admin_user": "admin-lab",
                    "ssh_pubkey": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMockKeyForTestingPurposesOnly1234 admin@lab",
                    "server_url": "https://fleet.school.local",
                    "enroll_token": "nidotok_mock_123",
                    "group_hint": "lab-01",
                },
                mac_csv_path=mac_csv,
            )
            assert (Path(pxe_res["outDir"]) / "http/hosts/00-11-22-33-44-55/user-data").is_file()
            assert Path(generate_clone_and_cache_bundle(out_dir=tmp / "clone-out")["acngConf"]).is_file()
            assert (Path(generate_identity_bundle(out_dir=tmp / "id-out")["modeBDir"]) / "sssd.conf").is_file()

            # Test public-status.json metadata (zero secrets), sync.log, probe_fleet_server & error recording
            pub_st1 = root_pc1 / "var/lib/nido-fleet/public-status.json"
            assert pub_st1.is_file() and (pub_st1.stat().st_mode & 0o777) == 0o644
            pub_txt1 = pub_st1.read_text(encoding="utf-8")
            assert "lab01-pc01" in pub_txt1 and "PRIVATE KEY" not in pub_txt1 and tok_obj["token"] not in pub_txt1
            pub_obj1 = json.loads(pub_txt1)
            assert pub_obj1["lastSyncOk"] is True and pub_obj1["lastError"] == ""
            sync_log1 = root_pc1 / "var/log/nido-fleet/sync.log"
            assert sync_log1.is_file() and (sync_log1.stat().st_mode & 0o777) == 0o644
            log_txt1 = sync_log1.read_text(encoding="utf-8")
            assert "SYNC OK" in log_txt1 and tok_obj["token"] not in log_txt1

            sys.path.insert(0, str(ROOT_DIR / "packages/nido-hub/files/usr/lib/nido-hub"))
            from managed_policy import probe_fleet_server as _probe_fleet_srv

            ok_prb, _msg_prb, data_prb = _probe_fleet_srv(base_url2, ca_file_path=str(ca_crt))
            assert ok_prb is True and data_prb.get("service") == "nido-fleet-server"
            ok_prb_no_ca, msg_prb_no_ca, _ = _probe_fleet_srv(base_url2)
            assert ok_prb_no_ca is False and ("SSL" in msg_prb_no_ca or "CA" in msg_prb_no_ca)

            # Re-enroll PC2 cleanly using CLI `--token-stdin`, then test `unenroll` + helper dry-run
            pc2_un = subprocess.run(
                [sys.executable, str(ROOT_DIR / "packages/nido-fleet-agent/files/usr/lib/nido-fleet-agent/cli.py"), "--root", str(root_pc2), "--dry-run", "unenroll"],
                check=True,
                capture_output=True,
                text=True,
            )
            assert json.loads(pc2_un.stdout)["unenrolled"] is True
            st_ddel, _, _ = http_json(base_url2, "DELETE", f"/api/v1/devices/{e2['device']['deviceId']}", token=tok_admin_a, ca_file=ca_crt)
            assert st_ddel == 200
            assert not (root_pc2 / "etc/ubuntu-nido/fleet/device.json").exists()
            assert not (root_pc2 / "etc/ubuntu-nido/managed-policy.json").exists()
            assert not (root_pc2 / "var/lib/nido-fleet/public-status.json").exists()
            assert not (root_pc2 / "var/log/nido-fleet/sync.log").exists()

            pc2_re = subprocess.run(
                [sys.executable, str(ROOT_DIR / "packages/nido-fleet-agent/files/usr/lib/nido-fleet-agent/cli.py"), "--root", str(root_pc2), "--dry-run", "enroll", "--server", base_url2, "--token-stdin", "--ca-file", ca_crt, "--hostname", "lab01-pc02-stdin"],
                input=tok_obj["token"] + "\n",
                check=True,
                capture_output=True,
                text=True,
            )
            assert json.loads(pc2_re.stdout)["ok"] is True
            assert (root_pc2 / "var/lib/nido-fleet/public-status.json").is_file()

            srv2.shutdown()
            srv2.server_close()

            # Sync against stopped srv2 must persist sanitized error diagnostics for NidoHub UI
            try:
                agent2.sync_once(apply_packages=False)
                raise AssertionError("Expected sync failure against stopped server")
            except FleetAgentError:
                pass
            pub_err2 = json.loads((root_pc2 / "var/lib/nido-fleet/public-status.json").read_text(encoding="utf-8"))
            assert pub_err2["lastSyncOk"] is False and pub_err2["lastError"] != ""
            assert "ERROR:" in (root_pc2 / "var/log/nido-fleet/sync.log").read_text(encoding="utf-8")

            # 20-cycle boot-time nido-session-reset stress test
            rst_root = tmp / "reset-root"
            golden = rst_root / "var/lib/nido-edu/skel-golden"
            golden.mkdir(parents=True)
            (golden / ".config/ubuntu-nido").mkdir(parents=True)
            (golden / ".config/ubuntu-nido/senboard.conf").write_text("engine=vielotus\n", encoding="utf-8")
            stu_home = rst_root / "home/hocsinh"
            stu_home.mkdir(parents=True)
            (stu_home / "NopBai").mkdir()
            (stu_home / "NopBai/baitap.docx").write_text("keep-me", encoding="utf-8")
            rst_bin = ROOT_DIR / "packages/nido-fleet-agent/files/usr/libexec/nido-fleet/nido-session-reset"
            for cyc in range(20):
                (stu_home / f"junk_{cyc}.txt").write_text("trash", encoding="utf-8")
                (stu_home / ".config/ubuntu-nido").mkdir(parents=True, exist_ok=True)
                (stu_home / ".config/ubuntu-nido/senboard.conf").write_text("tampered", encoding="utf-8")
                subprocess.run([sys.executable, str(rst_bin), "--root", str(rst_root), "--users", "hocsinh", "--preserve", "NopBai", "--force"], check=True, capture_output=True)
                assert not (stu_home / f"junk_{cyc}.txt").exists()
                assert (stu_home / ".config/ubuntu-nido/senboard.conf").read_text(encoding="utf-8") == "engine=vielotus\n"
                assert (stu_home / "NopBai/baitap.docx").read_text(encoding="utf-8") == "keep-me"
            assert len((rst_root / "var/log/nido-fleet/session-reset.log").read_text(encoding="utf-8").strip().splitlines()) == 20
        finally:
            if broker1 is not None:
                broker1.stop()
            for s_obj in (srv,):
                try:
                    s_obj.shutdown()
                    s_obj.server_close()
                except Exception:
                    pass
            up_srv.shutdown()
            up_srv.server_close()
            if old_up_url is None:
                os.environ.pop("NIDO_ORG_AI_UPSTREAM_URL", None)
            else:
                os.environ["NIDO_ORG_AI_UPSTREAM_URL"] = old_up_url
            if old_up_key is None:
                os.environ.pop("NIDO_ORG_AI_UPSTREAM_KEY", None)
            else:
                os.environ["NIDO_ORG_AI_UPSTREAM_KEY"] = old_up_key

    print("   [PASS] Suites 2–6")


def run_suite_7_browser_policies() -> None:
    print("7. Testing Firefox & Chromium managed browser policies (Standard + Exam Mode)...")
    sys.path.insert(0, str(ROOT_DIR / "packages/nido-fleet-agent/files/usr/lib/nido-fleet-agent"))
    from policy_applier import PolicyApplier

    with tempfile.TemporaryDirectory(prefix="nido-browser-pol-") as tmp_str:
        root = Path(tmp_str)
        applier = PolicyApplier(root_dir=root, dry_run=True)

        # Standard mode: ImportEnterpriseRoots + telemetry off, devtools allowed
        res_std = applier.apply(
            {
                "managed": True,
                "ai": {"mode": "user-managed"},
                "examMode": {"active": False},
                "network": {"profile": "standard"},
            },
            apply_packages=False,
        )
        assert res_std["ok"] is True
        ff_std = json.loads((root / "etc/firefox/policies/policies.json").read_text(encoding="utf-8"))["policies"]
        assert ff_std["Certificates"]["ImportEnterpriseRoots"] is True
        assert ff_std["DisableTelemetry"] is True
        assert "DisableDeveloperTools" not in ff_std
        ch_std = json.loads((root / "etc/chromium/policies/managed/nido-fleet.json").read_text(encoding="utf-8"))
        assert ch_std["MetricsReportingEnabled"] is False
        assert "DeveloperToolsAvailability" not in ch_std

        # Base policy merge + AMO-signed XPI force_installed auto-detection
        import zipfile
        bc_dir = root / "usr/share/nido-browser-companion"
        bc_dir.mkdir(parents=True, exist_ok=True)
        (bc_dir / "firefox-policy-base.json").write_text(
            json.dumps(
                {
                    "policies": {
                        "GenerativeAI": {"Enabled": False, "Chatbot": False},
                        "DontCheckDefaultBrowser": True,
                    }
                }
            ),
            encoding="utf-8",
        )
        with zipfile.ZipFile(bc_dir / "browser-companion@nido-holdings.com.xpi", "w") as zf:
            zf.writestr("manifest.json", "{}")
            zf.writestr("META-INF/mozilla.rsa", b"sig")

        res_merged = applier.apply(
            {
                "managed": True,
                "ai": {"mode": "user-managed"},
                "examMode": {"active": False},
                "network": {"profile": "standard"},
            },
            apply_packages=False,
        )
        assert res_merged["ok"] is True
        ff_merged = json.loads((root / "etc/firefox/policies/policies.json").read_text(encoding="utf-8"))["policies"]
        assert ff_merged["GenerativeAI"]["Enabled"] is False
        assert ff_merged["DontCheckDefaultBrowser"] is True
        assert ff_merged["ExtensionSettings"]["browser-companion@nido-holdings.com"]["installation_mode"] == "force_installed"

        # Exam Mode: DevTools/Private/Extensions locked + domain allowlist enforced + companion force_installed
        res_exam = applier.apply(
            {
                "managed": True,
                "ai": {"mode": "managed-proxy"},
                "examMode": {"active": True, "reason": "Final Exam"},
                "network": {"profile": "exam", "examAllowDomains": ["exam.truong.edu.vn"]},
            },
            apply_packages=False,
        )
        assert res_exam["ok"] is True and res_exam["examModeActive"] is True
        ff_exam = json.loads((root / "etc/firefox/policies/policies.json").read_text(encoding="utf-8"))["policies"]
        assert ff_exam["DisableDeveloperTools"] is True
        assert ff_exam["DisablePrivateBrowsing"] is True
        assert ff_exam["ExtensionSettings"]["*"]["installation_mode"] == "blocked"
        assert ff_exam["ExtensionSettings"]["browser-companion@nido-holdings.com"]["installation_mode"] == "force_installed"
        assert ff_exam["WebsiteFilter"]["Exceptions"] == ["*://exam.truong.edu.vn/*"]
        ch_exam = json.loads((root / "etc/chromium/policies/managed/nido-fleet.json").read_text(encoding="utf-8"))
        assert ch_exam["DeveloperToolsAvailability"] == 2
        assert ch_exam["IncognitoModeAvailability"] == 1
        assert ch_exam["URLBlocklist"] == ["*"]
        assert ch_exam["URLAllowlist"] == ["exam.truong.edu.vn"]
    print("   [PASS] Suite 7 (Browser Policies)")


def main() -> int:
    run_suite_1_core_tamper_and_permissions()
    run_suite_2_3_4_5_6_tls_and_concurrency()
    run_suite_7_browser_policies()
    print("✅ All 7 Hardened Fleet & Lab Pre-Pilot Verification Suites Passed (HTTPS TLS + 0600 Broker + Browser Policies)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
