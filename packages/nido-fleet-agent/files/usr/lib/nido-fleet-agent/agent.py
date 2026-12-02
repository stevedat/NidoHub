"""Pull-based NidoOS Fleet Endpoint Agent with Ed25519 signed policy verification."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import random
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from crypto_utils import (
    canonical_json_bytes,
    compute_machine_id_hash,
    generate_ed25519_keypair,
    sign_bytes,
    verify_signature,
)
from inventory import collect_inventory
from local_ai_broker import LocalAiBroker
from policy_applier import PolicyApplier, atomic_write_text

ALLOWLISTED_COMMANDS = frozenset(
    {
        "apply_policy",
        "exam_mode",
        "apt_upgrade",
        "reboot",
        "shutdown",
        "session_reset_now",
        "sync_users",
    }
)

_SENSITIVE_TOKEN_RE = re.compile(
    r"(?:nidotok_[A-Za-z0-9._-]+|Bearer\s+[A-Za-z0-9._~+/=-]+|(?:enrollToken|aiSessionToken|sessionToken|token)[\"']?\s*[:=]\s*[\"']?[^\"'\s,}]+)",
    re.IGNORECASE,
)


def _sanitize_public_error(msg: str) -> str:
    """Collapse whitespace, mask secret tokens, and cap diagnostic message length."""
    clean = " ".join(str(msg or "").split())
    clean = _SENSITIVE_TOKEN_RE.sub("[redacted]", clean)
    return clean[:220]


class FleetAgentError(RuntimeError):
    """Raised when enrollment, verification, or server communication fails."""


class FleetAgent:
    """Endpoint daemon & CLI backend for NidoOS Fleet management."""

    def __init__(
        self,
        config_dir: Path | None = None,
        state_dir: Path | None = None,
        root_dir: Path = Path("/"),
        dry_run: bool = False,
        allow_insecure_http: bool = False,
    ) -> None:
        self.root = Path(root_dir)
        self.config_dir = Path(config_dir) if config_dir else (self.root / "etc/ubuntu-nido/fleet")
        self.state_dir = Path(state_dir) if state_dir else (self.root / "var/lib/nido-fleet")
        self.dry_run = dry_run
        self.allow_insecure_http = bool(allow_insecure_http)
        self.applier = PolicyApplier(root_dir=self.root, dry_run=dry_run)
        self.broker: LocalAiBroker | None = None

    def _validate_server_url(self, url: str) -> str:
        base = url.strip().rstrip("/")
        if base.startswith("https://"):
            return base
        if base.startswith("http://"):
            if self.allow_insecure_http:
                return base
            raise FleetAgentError(
                f"Plaintext http:// is forbidden in production ({base}); use https:// or pass --allow-insecure-http for development."
            )
        raise FleetAgentError(f"Invalid server URL (must use https://): {url}")

    def start_local_broker(self, port: int = 18095) -> int:
        if self.broker is None:
            ca_file = None
            upstream = ""
            if self.is_enrolled():
                dev = self.load_device_config()
                ca_file = str(dev.get("caFile") or "") or None
                upstream = f"{str(dev['serverUrl']).rstrip('/')}/v1"
            self.broker = LocalAiBroker(
                root_dir=self.root,
                upstream_proxy_url=upstream,
                ca_file=ca_file,
                allow_insecure_http=self.allow_insecure_http,
                port=port,
            )
        return self.broker.start()

    def stop_local_broker(self) -> None:
        if self.broker is not None:
            self.broker.stop()
            self.broker = None

    @property
    def device_json_path(self) -> Path:
        return self.config_dir / "device.json"

    @property
    def priv_key_path(self) -> Path:
        return self.config_dir / "device.key"

    @property
    def pub_key_path(self) -> Path:
        return self.config_dir / "device.pub"

    @property
    def cached_policy_path(self) -> Path:
        return self.state_dir / "last-verified-policy.json"

    def is_enrolled(self) -> bool:
        return self.device_json_path.is_file() and self.priv_key_path.is_file()

    def load_device_config(self) -> dict[str, Any]:
        if not self.device_json_path.is_file():
            raise FleetAgentError("Device is not enrolled with a NidoOS Fleet Server.")
        return json.loads(self.device_json_path.read_text(encoding="utf-8"))

    def _ssl_context(self, ca_file: str | None) -> ssl.SSLContext | None:
        if ca_file and Path(ca_file).is_file():
            ctx = ssl.create_default_context(cafile=ca_file)
            return ctx
        return None

    def _http_post(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
        ca_file: str | None = None,
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        self._validate_server_url(url)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        req_headers = {"Content-Type": "application/json", **(headers or {})}
        req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
        ctx = self._ssl_context(ca_file) if url.startswith("https://") else None
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise FleetAgentError(f"HTTP {exc.code} from {url}: {err_body}") from exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise FleetAgentError(f"Connection failed to {url}: {exc}") from exc

    def _signed_headers(self, method: str, req_path: str, body: bytes, device_id: str) -> dict[str, str]:
        ts = str(int(time.time()))
        nonce = secrets.token_hex(16)
        body_hash = hashlib.sha256(body).hexdigest()
        signing_str = f"{method.upper()}\n{req_path}\n{ts}\n{nonce}\n{body_hash}".encode("utf-8")
        sig = sign_bytes(self.priv_key_path, signing_str)
        return {
            "X-Nido-Device-Id": device_id,
            "X-Nido-Timestamp": ts,
            "X-Nido-Nonce": nonce,
            "X-Nido-Signature": sig,
        }

    def verify_and_apply_bundle(
        self,
        bundle: dict[str, Any],
        server_pub_pem: str,
        session_token: str = "",
        apply_packages: bool = True,
    ) -> dict[str, Any]:
        """Verify Ed25519 signature over policy bundle before saving or applying."""
        if not isinstance(bundle, dict) or not isinstance(bundle.get("payload"), dict):
            raise FleetAgentError("Missing policy bundle payload from server.")
        payload = bundle["payload"]
        sig_b64 = str(bundle.get("signature") or "").strip()
        if not verify_signature(server_pub_pem, canonical_json_bytes(payload), sig_b64):
            raise FleetAgentError("Policy bundle Ed25519 signature verification FAILED — refusing untrusted policy.")

        self.state_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self.cached_policy_path,
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
            mode=0o600,
        )
        res = self.applier.apply(payload, session_token=session_token, apply_packages=apply_packages)
        if self.broker is not None:
            proxy_url = str((payload.get("ai") or {}).get("proxyUrl") or "")
            if proxy_url:
                ca_f = None
                if self.is_enrolled():
                    ca_f = str(self.load_device_config().get("caFile") or "") or None
                self.broker.update_upstream(proxy_url, ca_file=ca_f, allow_insecure_http=self.allow_insecure_http)
            if res.get("examModeActive") or res.get("aiMode") != "managed-proxy":
                self.broker.revoke_all_user_tokens()
            elif not self.dry_run:
                self.broker.sync_logged_in_users()
        return res

    def enroll(
        self,
        server_url: str,
        enroll_token: str,
        group_hint: str = "",
        hostname: str | None = None,
        ca_file: str | None = None,
        apply_packages: bool = False,
    ) -> dict[str, Any]:
        """Enroll endpoint with Fleet Server using single-use or multi-use enrollment token."""
        base = self._validate_server_url(server_url)

        self.config_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.config_dir, 0o700)
        _, pub_pem = generate_ed25519_keypair(self.priv_key_path, self.pub_key_path)

        inv = collect_inventory(self.root)
        req_payload = {
            "enrollToken": enroll_token.strip(),
            "hostname": hostname or inv["hostname"] or socket.gethostname(),
            "arch": inv["arch"],
            "osVersion": inv["osVersion"],
            "machineIdHash": compute_machine_id_hash(self.root / "etc/machine-id"),
            "publicKeyPem": pub_pem,
            "groupHint": group_hint.strip(),
        }
        resp = self._http_post(f"{base}/api/v1/agent/enroll", req_payload, ca_file=ca_file)
        if not resp.get("ok"):
            raise FleetAgentError(f"Enrollment rejected: {resp}")

        dev_cfg = {
            "schemaVersion": 1,
            "deviceId": resp["deviceId"],
            "orgId": resp["orgId"],
            "groupId": resp["groupId"],
            "hostname": resp.get("hostname") or req_payload["hostname"],
            "serverUrl": base,
            "allowInsecureHttp": bool(self.allow_insecure_http and base.startswith("http://")),
            "serverPubKeyPem": resp["serverPubKeyPem"],
            "caFile": ca_file or "",
            "enrolledAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        atomic_write_text(self.device_json_path, json.dumps(dev_cfg, indent=2) + "\n", mode=0o600)

        apply_res: dict[str, Any] = {}
        if isinstance(resp.get("policyBundle"), dict):
            apply_res = self.verify_and_apply_bundle(
                resp["policyBundle"],
                dev_cfg["serverPubKeyPem"],
                session_token=str(resp.get("aiSessionToken") or ""),
                apply_packages=apply_packages,
            )

        self._write_public_status(
            dev_cfg=dev_cfg,
            policy_rev=int(apply_res.get("policyRevision") or 0),
            last_synced_at=dev_cfg["enrolledAt"],
            last_sync_ok=True,
            last_error="",
            last_error_at="",
        )
        self._append_public_sync_log(
            "INFO",
            f"ENROLL OK device={dev_cfg['deviceId']} rev={int(apply_res.get('policyRevision') or 0)}",
        )
        return {"ok": True, "device": dev_cfg, "applied": apply_res}

    def _append_public_sync_log(self, level: str, message: str) -> None:
        """Append a bounded non-sensitive entry to /var/log/nido-fleet/sync.log (mode 0644)."""
        log_path = self.root / "var/log/nido-fleet/sync.log"
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"[{ts}] {str(level or 'INFO').upper()}: {_sanitize_public_error(message)}"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            lines = (
                log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if log_path.is_file()
                else []
            )
            lines.append(line)
            lines = lines[-100:]
            atomic_write_text(log_path, "\n".join(lines) + "\n", mode=0o644)
        except OSError:
            pass

    def _write_public_status(
        self,
        *,
        dev_cfg: dict[str, Any],
        policy_rev: int = 0,
        last_synced_at: str = "",
        last_sync_ok: bool = True,
        last_error: str = "",
        last_error_at: str = "",
    ) -> None:
        """Write strictly non-sensitive enrollment metadata (mode 0644) for unprivileged UI status."""
        payload = {
            "schemaVersion": 1,
            "enrolled": True,
            "deviceId": str(dev_cfg.get("deviceId") or ""),
            "hostname": str(dev_cfg.get("hostname") or ""),
            "serverUrl": str(dev_cfg.get("serverUrl") or ""),
            "orgId": str(dev_cfg.get("orgId") or ""),
            "groupId": str(dev_cfg.get("groupId") or ""),
            "policyRevision": int(policy_rev or 0),
            "enrolledAt": str(dev_cfg.get("enrolledAt") or ""),
            "lastSyncedAt": last_synced_at or datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "lastSyncOk": bool(last_sync_ok),
            "lastError": _sanitize_public_error(last_error) if last_error else "",
            "lastErrorAt": str(last_error_at or ""),
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        atomic_write_text(self.state_dir / "public-status.json", text, mode=0o644)
        atomic_write_text(self.root / "run/ubuntu-nido/fleet-status.json", text, mode=0o644)

    def _record_sync_error(self, err_msg: str) -> None:
        """Persist sanitized sync error to public-status.json and sync.log for UI diagnostics."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        clean_err = _sanitize_public_error(err_msg)
        self._append_public_sync_log("ERROR", clean_err)
        if not self.is_enrolled():
            return
        try:
            dev_cfg = self.load_device_config()
        except Exception:
            return
        prev_synced = str(dev_cfg.get("enrolledAt") or "")
        prev_rev = 0
        pub_file = self.state_dir / "public-status.json"
        if pub_file.is_file():
            try:
                prev = json.loads(pub_file.read_text(encoding="utf-8"))
                if isinstance(prev, dict):
                    prev_synced = str(prev.get("lastSyncedAt") or prev_synced)
                    prev_rev = int(prev.get("policyRevision") or 0)
            except (OSError, ValueError):
                pass
        try:
            self._write_public_status(
                dev_cfg=dev_cfg,
                policy_rev=prev_rev,
                last_synced_at=prev_synced,
                last_sync_ok=False,
                last_error=clean_err,
                last_error_at=now_iso,
            )
        except OSError:
            pass

    def unenroll(self) -> dict[str, Any]:
        """Leave Fleet Server cleanly and revert root-managed policies & locks."""
        self.stop_local_broker()
        if not self.dry_run and self.root == Path("/") and shutil.which("systemctl") and Path("/run/systemd/system").is_dir():
            for unit in ("nido-fleet-agent.service", "nido-session-reset.service", "nido-fleet-firstboot.service"):
                self.applier._run(["systemctl", "disable", "--now", unit])

        files_to_remove = (
            self.config_dir / "device.json",
            self.config_dir / "device.key",
            self.config_dir / "device.pub",
            self.config_dir / "ca.crt",
            self.config_dir / "pending-enroll.json",
            self.root / "etc/ubuntu-nido/managed-policy.json",
            self.root / "etc/ubuntu-nido/ai-disabled",
            self.root / "etc/dconf/db/local.d/50-nido-managed",
            self.root / "etc/dconf/db/local.d/locks/50-nido-managed",
            self.root / "etc/udev/rules.d/90-nido-usb-policy.rules",
            self.root / "etc/apt/apt.conf.d/60-nido-fleet-proxy",
            self.cached_policy_path,
            self.state_dir / "public-status.json",
            self.root / "var/log/nido-fleet/sync.log",
            self.root / "run/ubuntu-nido/fleet-status.json",
            self.root / "run/ubuntu-nido/ai-session.token",
            self.root / "run/ubuntu-nido/fleet/ai-session.token",
            self.root / "run/ubuntu-nido/fleet/broker-ctl.sock",
        )
        for p in files_to_remove:
            try:
                if p.exists() or p.is_symlink():
                    p.unlink()
            except OSError:
                pass

        run_user_dir = self.root / "run/user"
        if run_user_dir.is_dir():
            for brk_tok in run_user_dir.glob("*/nido-ai-broker.token"):
                try:
                    brk_tok.unlink()
                except OSError:
                    pass

        if shutil.which("dconf"):
            self.applier._run(["dconf", "update"])
        if shutil.which("udevadm") and (self.root != Path("/") or (self.root / "run/udev/control").exists()):
            self.applier._run(["udevadm", "control", "--reload-rules"])

        fw_script = self.root / "usr/libexec/ubuntu-nido/configure-firewall"
        if not fw_script.exists() and self.root != Path("/"):
            fw_script = Path("/usr/libexec/ubuntu-nido/configure-firewall")
        if fw_script.exists() and not self.dry_run:
            self.applier._run([str(fw_script), "--force", "--profile", "standard"])

        return {"ok": True, "unenrolled": True}

    def sync_once(self, apply_packages: bool = True) -> dict[str, Any]:
        """Run one pull sync cycle: send signed inventory, verify/apply policy, run commands."""
        dev = self.load_device_config()
        try:
            base = self._validate_server_url(str(dev["serverUrl"]))
            device_id = str(dev["deviceId"])
            ca_file = str(dev.get("caFile") or "") or None
            req_path = "/api/v1/agent/sync"

            inv = collect_inventory(self.root)
            inv["deviceId"] = device_id
            body = json.dumps(inv, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            headers = self._signed_headers("POST", req_path, body, device_id)
            resp = self._http_post(f"{base}{req_path}", inv, headers=headers, ca_file=ca_file)

            apply_res: dict[str, Any] = {}
            if isinstance(resp.get("policyBundle"), dict):
                apply_res = self.verify_and_apply_bundle(
                    resp["policyBundle"],
                    str(dev["serverPubKeyPem"]),
                    session_token=str(resp.get("aiSessionToken") or ""),
                    apply_packages=apply_packages,
                )

            cmd_results: list[dict[str, Any]] = []
            for cmd in resp.get("pendingCommands") or []:
                if not isinstance(cmd, dict):
                    continue
                res = self._execute_allowlisted_command(cmd)
                cmd_results.append(res)
                res_path = "/api/v1/agent/command-result"
                res_body = json.dumps(res, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                res_headers = self._signed_headers("POST", res_path, res_body, device_id)
                try:
                    self._http_post(f"{base}{res_path}", res, headers=res_headers, ca_file=ca_file)
                except FleetAgentError:
                    pass

            synced_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
            pub_rev = int(apply_res.get("policyRevision") or 0)
            if not pub_rev and self.cached_policy_path.is_file():
                try:
                    cached = json.loads(self.cached_policy_path.read_text(encoding="utf-8"))
                    pub_rev = int((cached.get("payload") or {}).get("policyRevision") or 0)
                except Exception:
                    pass
            self._write_public_status(
                dev_cfg=dev,
                policy_rev=pub_rev,
                last_synced_at=synced_ts,
                last_sync_ok=True,
                last_error="",
                last_error_at="",
            )
            self._append_public_sync_log("INFO", f"SYNC OK rev={pub_rev} cmds={len(cmd_results)}")
        except FleetAgentError as exc:
            self._record_sync_error(str(exc))
            raise

        return {
            "ok": True,
            "deviceId": device_id,
            "applied": apply_res,
            "commandsExecuted": cmd_results,
            "syncedAt": synced_ts,
        }

    def _execute_allowlisted_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        cmd_id = str(cmd.get("id") or "")
        kind = str(cmd.get("kind") or "").strip()
        args = cmd.get("args") if isinstance(cmd.get("args"), dict) else {}

        if kind not in ALLOWLISTED_COMMANDS:
            return {"commandId": cmd_id, "ok": False, "output": f"rejected non-allowlisted command: {kind}"}

        if kind in {"apply_policy", "exam_mode"}:
            return {"commandId": cmd_id, "ok": True, "output": f"{kind} applied via verified policy bundle"}

        if self.dry_run:
            return {"commandId": cmd_id, "ok": True, "output": f"[DRY-RUN] executed allowlisted {kind}"}

        if kind == "apt_upgrade":
            pkgs = [str(p).strip() for p in (args.get("packages") or []) if str(p).strip()]
            errs = self.applier._sync_packages(pkgs, []) if pkgs else []
            if not pkgs:
                rc_u, _, err_u = self.applier._run(["apt-get", "update"])
                if rc_u != 0:
                    errs.append(err_u.strip())
                else:
                    rc_g, _, err_g = self.applier._run(
                        ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "upgrade", "-y"]
                    )
                    if rc_g != 0:
                        errs.append(err_g.strip())
            return {
                "commandId": cmd_id,
                "ok": len(errs) == 0,
                "output": "ok" if not errs else "; ".join(errs),
            }

        if kind == "session_reset_now":
            reset_bin = Path("/usr/libexec/nido-fleet/nido-session-reset")
            if reset_bin.exists():
                proc = subprocess.run(
                    [sys_executable(), str(reset_bin), "--root", str(self.root)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                return {
                    "commandId": cmd_id,
                    "ok": proc.returncode == 0,
                    "output": (proc.stdout or proc.stderr or "").strip()[:500],
                }
            return {"commandId": cmd_id, "ok": False, "output": "nido-session-reset not found"}

        if kind == "reboot":
            self.applier._run(["systemctl", "reboot"])
            return {"commandId": cmd_id, "ok": True, "output": "reboot scheduled"}

        if kind == "shutdown":
            self.applier._run(["systemctl", "poweroff"])
            return {"commandId": cmd_id, "ok": True, "output": "shutdown scheduled"}

        return {"commandId": cmd_id, "ok": True, "output": f"{kind} acknowledged"}

    def ensure_cached_policy_applied(self) -> bool:
        """Apply last verified cached policy when booting offline without server reachability."""
        if not self.is_enrolled() or not self.cached_policy_path.is_file():
            return False
        dev = self.load_device_config()
        bundle = json.loads(self.cached_policy_path.read_text(encoding="utf-8"))
        self.verify_and_apply_bundle(bundle, str(dev["serverPubKeyPem"]), apply_packages=False)
        return True

    def run_daemon(
        self,
        poll_interval: int = 30,
        max_iterations: int | None = None,
    ) -> int:
        """Run pull loop indefinitely (or up to max_iterations) with offline backoff."""
        self.ensure_cached_policy_applied()
        if not self.dry_run:
            try:
                self.start_local_broker()
            except OSError:
                pass
        if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGUSR1"):
            def _handle_sigusr1(_signum: int, _frame: Any) -> None:
                if self.broker is not None:
                    self.broker.sync_logged_in_users()
            try:
                signal.signal(signal.SIGUSR1, _handle_sigusr1)
            except ValueError:
                pass
        count = 0
        backoff = max(5, poll_interval)
        try:
            while max_iterations is None or count < max_iterations:
                count += 1
                try:
                    self.sync_once(apply_packages=True)
                    backoff = max(5, poll_interval)
                except FleetAgentError:
                    backoff = min(300, max(backoff * 2, poll_interval))
                if max_iterations is not None and count >= max_iterations:
                    break
                jitter = random.uniform(0.0, min(5.0, backoff * 0.2))
                time.sleep(backoff + jitter)
        finally:
            self.stop_local_broker()
        return 0


def sys_executable() -> str:
    return shutil.which("python3") or "/usr/bin/python3"
