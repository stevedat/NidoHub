"""System-wide root-managed policy reader for NidoOS Fleet & Lab deployments.

All root-managed policy files MUST reside under `/etc/ubuntu-nido/` (which is
already whitelisted in `nidoai-gateway`'s AppArmor profile) and be owned by root
(`0644`) so unprivileged desktop users / students cannot tamper with them.

Fail-Closed Rule:
    If `/etc/ubuntu-nido/managed-policy.json` exists on disk, the test override
    environment variable `NIDO_TEST_MANAGED_POLICY` is IGNORED completely so an
    unprivileged process cannot spoof or bypass organization policy.
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from i18n import tx

SYSTEM_MANAGED_POLICY_PATH = Path("/etc/ubuntu-nido/managed-policy.json")
AI_DISABLED_MARKER = Path("/etc/ubuntu-nido/ai-disabled")
DEFAULT_SESSION_TOKEN_PATH = Path("/run/ubuntu-nido/ai-session.token")
ENV_TEST_MANAGED_POLICY = "NIDO_TEST_MANAGED_POLICY"

DEFAULT_POLICY_SCHEMA: dict[str, Any] = {
    "schemaVersion": 1,
    "managed": False,
    "orgId": "",
    "orgName": "",
    "siteId": "",
    "fleetGroup": "",
    "policyRevision": 0,
    "skipOnboarding": False,
    "ai": {
        "mode": "user-managed",  # user-managed | disabled | managed-proxy
        "proxyUrl": "",
        "tokenFile": str(DEFAULT_SESSION_TOKEN_PATH),
        "defaultModel": "",
        "dailyDeviceQuota": 0,
        "hourlyDeviceQuota": 0,
        "systemPrompt": "",
    },
    "hubLocks": {
        "lockAiSettings": False,
        "lockAppStore": False,
        "lockAutomations": False,
        "lockTelemetry": False,
    },
    "telemetry": {
        "mode": "user-managed",  # user-managed | disabled
    },
    "network": {
        "profile": "standard",  # standard | lab | exam
        "allowSshFrom": [],
        "examAllowTcp": [],
        "examAllowUdp": [],
    },
    "usbStorage": "allow",  # allow | read-only | block
    "sessionReset": {
        "enabled": False,
        "mode": "boot",
        "users": ["hocsinh"],
        "preserveDirs": [],
        "goldenDir": "/var/lib/nido-edu/skel-golden",
    },
    "examMode": {
        "active": False,
        "reason": "",
        "updatedAt": "",
    },
    "apt": {
        "cacheUrl": "",
        "ensurePresent": [],
        "ensureAbsent": [],
    },
    "updatedAt": "",
}


def resolve_managed_policy_path(explicit: Path | str | None = None) -> Path:
    """Resolve the managed policy path obeying the fail-closed override rule."""
    if explicit is not None:
        return Path(explicit)
    if SYSTEM_MANAGED_POLICY_PATH.exists():
        return SYSTEM_MANAGED_POLICY_PATH
    env_override = (os.environ.get(ENV_TEST_MANAGED_POLICY) or "").strip()
    if env_override:
        return Path(env_override)
    return SYSTEM_MANAGED_POLICY_PATH


def _deep_merge_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    ai_raw = raw.get("ai") if isinstance(raw.get("ai"), dict) else {}
    locks_raw = raw.get("hubLocks") if isinstance(raw.get("hubLocks"), dict) else {}
    tel_raw = raw.get("telemetry") if isinstance(raw.get("telemetry"), dict) else {}
    net_raw = raw.get("network") if isinstance(raw.get("network"), dict) else {}
    reset_raw = raw.get("sessionReset") if isinstance(raw.get("sessionReset"), dict) else {}
    exam_raw = raw.get("examMode") if isinstance(raw.get("examMode"), dict) else {}
    apt_raw = raw.get("apt") if isinstance(raw.get("apt"), dict) else {}

    def _str_list(val: Any, fallback: list[str] | None = None) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        return list(fallback or [])

    ai_mode = str(ai_raw.get("mode") or "user-managed").strip().lower()
    if ai_mode not in {"user-managed", "disabled", "managed-proxy"}:
        ai_mode = "user-managed"

    tel_mode = str(tel_raw.get("mode") or "user-managed").strip().lower()
    if tel_mode not in {"user-managed", "disabled"}:
        tel_mode = "user-managed"

    net_profile = str(net_raw.get("profile") or "standard").strip().lower()
    if net_profile not in {"standard", "lab", "exam"}:
        net_profile = "standard"

    usb_mode = str(raw.get("usbStorage") or "allow").strip().lower()
    if usb_mode not in {"allow", "read-only", "block"}:
        usb_mode = "allow"

    rev_raw = raw.get("policyRevision", 0)
    try:
        policy_rev = int(rev_raw)
    except (TypeError, ValueError):
        policy_rev = 0

    return {
        "schemaVersion": int(raw.get("schemaVersion") or 1),
        "managed": bool(raw.get("managed", False)),
        "orgId": str(raw.get("orgId") or "").strip(),
        "orgName": str(raw.get("orgName") or "").strip(),
        "siteId": str(raw.get("siteId") or "").strip(),
        "fleetGroup": str(raw.get("fleetGroup") or "").strip(),
        "policyRevision": policy_rev,
        "skipOnboarding": bool(raw.get("skipOnboarding", False)),
        "ai": {
            "mode": ai_mode,
            "proxyUrl": str(ai_raw.get("proxyUrl") or "").strip(),
            "tokenFile": str(ai_raw.get("tokenFile") or str(DEFAULT_SESSION_TOKEN_PATH)).strip(),
            "defaultModel": str(ai_raw.get("defaultModel") or "").strip(),
            "dailyDeviceQuota": int(ai_raw.get("dailyDeviceQuota") or 0),
            "hourlyDeviceQuota": int(ai_raw.get("hourlyDeviceQuota") or 0),
            "systemPrompt": str(ai_raw.get("systemPrompt") or ""),
        },
        "hubLocks": {
            "lockAiSettings": bool(locks_raw.get("lockAiSettings", False)),
            "lockAppStore": bool(locks_raw.get("lockAppStore", False)),
            "lockAutomations": bool(locks_raw.get("lockAutomations", False)),
            "lockTelemetry": bool(locks_raw.get("lockTelemetry", False)),
        },
        "telemetry": {
            "mode": tel_mode,
        },
        "network": {
            "profile": net_profile,
            "allowSshFrom": _str_list(net_raw.get("allowSshFrom")),
            "examAllowTcp": _str_list(net_raw.get("examAllowTcp")),
            "examAllowUdp": _str_list(net_raw.get("examAllowUdp")),
        },
        "usbStorage": usb_mode,
        "sessionReset": {
            "enabled": bool(reset_raw.get("enabled", False)),
            "mode": str(reset_raw.get("mode") or "boot").strip(),
            "users": _str_list(reset_raw.get("users"), ["hocsinh"]),
            "preserveDirs": _str_list(reset_raw.get("preserveDirs")),
            "goldenDir": str(reset_raw.get("goldenDir") or "/var/lib/nido-edu/skel-golden").strip(),
        },
        "examMode": {
            "active": bool(exam_raw.get("active", False)),
            "reason": str(exam_raw.get("reason") or "").strip(),
            "updatedAt": str(exam_raw.get("updatedAt") or "").strip(),
        },
        "apt": {
            "cacheUrl": str(apt_raw.get("cacheUrl") or "").strip(),
            "ensurePresent": _str_list(apt_raw.get("ensurePresent")),
            "ensureAbsent": _str_list(apt_raw.get("ensureAbsent")),
        },
        "updatedAt": str(raw.get("updatedAt") or "").strip(),
    }


def load_managed_policy(
    explicit: Path | str | None = None,
    ai_disabled_marker: Path | None = None,
) -> dict[str, Any]:
    """Load and normalize the root-managed policy.

    Returns defaults with `managed=False` on personal/unmanaged installs.
    """
    path = resolve_managed_policy_path(explicit)
    marker = ai_disabled_marker or AI_DISABLED_MARKER
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                pol = _deep_merge_defaults(raw)
                pol["_sourcePath"] = str(path)
                pol["_markerAiDisabled"] = marker.exists()
                return pol
        except (OSError, ValueError):
            pass

    pol = _deep_merge_defaults({})
    pol["_sourcePath"] = ""
    pol["_markerAiDisabled"] = marker.exists()
    if pol["_markerAiDisabled"]:
        pol["managed"] = True
        pol["ai"]["mode"] = "disabled"
        pol["hubLocks"]["lockAiSettings"] = True
    return pol


def is_exam_mode_active(policy: dict[str, Any]) -> bool:
    """Return True if root-enforced Exam Mode is active."""
    exam = policy.get("examMode")
    return isinstance(exam, dict) and bool(exam.get("active", False))


def effective_ai_state(policy: dict[str, Any]) -> tuple[bool | None, str, dict[str, Any]]:
    """Compute effective AI enforcement state: (forced_enabled, mode, ai_cfg).

    Returns:
        forced_enabled:
            - `False` when AI is locked OFF by Exam Mode, ai-disabled marker, or policy.
            - `True` when `managed` is True and `ai.mode == "managed-proxy"`.
            - `None` when user-managed (fall back to user `~/.config/ubuntu-nido/ai-policy.json`).
        mode: `"disabled" | "managed-proxy" | "user-managed"`
        ai_cfg: Normalized `ai` dictionary.
    """
    ai_cfg = dict(policy.get("ai") or {})
    if policy.get("_markerAiDisabled"):
        return False, "disabled", ai_cfg
    if is_exam_mode_active(policy):
        return False, "disabled", ai_cfg
    if not policy.get("managed"):
        return None, "user-managed", ai_cfg
    mode = str(ai_cfg.get("mode") or "user-managed")
    if mode == "disabled":
        return False, "disabled", ai_cfg
    if mode == "managed-proxy":
        return True, "managed-proxy", ai_cfg
    return None, "user-managed", ai_cfg


def effective_hub_locks(policy: dict[str, Any]) -> dict[str, bool]:
    """Compute effective NidoHub UI lock flags including Exam Mode hard overrides."""
    locks = dict(policy.get("hubLocks") or {})
    exam = is_exam_mode_active(policy)
    tel_disabled = is_telemetry_locked_off(policy)
    ai_forced, ai_mode, _ = effective_ai_state(policy)
    return {
        "lockAiSettings": bool(locks.get("lockAiSettings") or exam or (ai_forced is not None and ai_mode in {"disabled", "managed-proxy"})),
        "lockAppStore": bool(locks.get("lockAppStore") or exam),
        "lockAutomations": bool(locks.get("lockAutomations") or exam or ai_forced is False),
        "lockTelemetry": bool(locks.get("lockTelemetry") or tel_disabled or exam),
    }


def is_telemetry_locked_off(policy: dict[str, Any]) -> bool:
    """Return True if organization policy locks telemetry OFF."""
    if not policy.get("managed"):
        return False
    tel = policy.get("telemetry") or {}
    return str(tel.get("mode") or "user-managed") == "disabled"


def effective_network_profile(policy: dict[str, Any]) -> str:
    """Return `exam` whenever examMode.active is True, else policy network profile."""
    if is_exam_mode_active(policy):
        return "exam"
    net = policy.get("network") or {}
    prof = str(net.get("profile") or "standard").strip().lower()
    return prof if prof in {"standard", "lab", "exam"} else "standard"


def effective_usb_storage(policy: dict[str, Any]) -> str:
    """Return `block` whenever examMode.active is True, else policy usbStorage."""
    if is_exam_mode_active(policy):
        return "block"
    mode = str(policy.get("usbStorage") or "allow").strip().lower()
    return mode if mode in {"allow", "read-only", "block"} else "allow"


def load_fleet_ui_status(
    *,
    managed_policy_path: Path | str | None = None,
    public_status_path: Path | str | None = None,
    runtime_status_path: Path | str | None = None,
    fleet_bin: Path | str | None = None,
    check_services: bool = True,
) -> dict[str, Any]:
    """Build unified read-only Fleet status summary for NidoHub GUI (never exposes keys/tokens)."""
    bin_resolved = str(fleet_bin) if fleet_bin else (shutil.which("nido-fleet") or "/usr/bin/nido-fleet")
    installed = bool(bin_resolved and Path(bin_resolved).is_file())

    pol = load_managed_policy(managed_policy_path)
    pub_candidates = [
        Path(runtime_status_path) if runtime_status_path else Path("/run/ubuntu-nido/fleet-status.json"),
        Path(public_status_path) if public_status_path else Path("/var/lib/nido-fleet/public-status.json"),
    ]
    pub: dict[str, Any] = {}
    for cand in pub_candidates:
        if cand.is_file():
            try:
                parsed = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    pub = parsed
                    break
            except (OSError, ValueError):
                pass

    managed = bool(pol.get("managed", False))
    enrolled = bool(pub.get("enrolled") or managed)
    exam_active = is_exam_mode_active(pol)
    _ai_forced, ai_mode, ai_cfg = effective_ai_state(pol)
    locks = effective_hub_locks(pol)
    net_profile = effective_network_profile(pol)
    usb_mode = effective_usb_storage(pol)

    service_active = False
    if check_services and installed and shutil.which("systemctl") and Path("/run/systemd/system").is_dir():
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", "--quiet", "nido-fleet-agent.service"],
                capture_output=True,
                timeout=1.5,
                check=False,
            )
            service_active = proc.returncode == 0
        except Exception:
            service_active = False

    xdg_rt = (os.environ.get("XDG_RUNTIME_DIR") or "").strip()
    broker_paths = []
    if xdg_rt:
        broker_paths.append(Path(xdg_rt) / "nido-ai-broker.token")
    if hasattr(os, "getuid"):
        broker_paths.append(Path(f"/run/user/{os.getuid()}/nido-ai-broker.token"))
    broker_ready = any(p.is_file() for p in broker_paths)

    sr = pol.get("sessionReset") if isinstance(pol.get("sessionReset"), dict) else {}
    sr_users = [str(u).strip() for u in (sr.get("users") or []) if str(u).strip()]

    return {
        "installed": installed,
        "enrolled": enrolled,
        "managed": managed,
        "serviceActive": service_active,
        "brokerReady": broker_ready,
        "orgName": str(pol.get("orgName") or pub.get("orgId") or "").strip(),
        "fleetGroup": str(pol.get("fleetGroup") or pub.get("groupId") or "").strip(),
        "deviceId": str(pub.get("deviceId") or "").strip(),
        "hostname": str(pub.get("hostname") or "").strip(),
        "serverUrl": str(pub.get("serverUrl") or "").strip(),
        "policyRevision": int(pol.get("policyRevision") or pub.get("policyRevision") or 0),
        "lastSyncedAt": str(pub.get("lastSyncedAt") or pol.get("updatedAt") or "").strip(),
        "lastSyncOk": bool(pub.get("lastSyncOk", True)),
        "lastError": str(pub.get("lastError") or "").strip(),
        "lastErrorAt": str(pub.get("lastErrorAt") or "").strip(),
        "examModeActive": exam_active,
        "examReason": str((pol.get("examMode") or {}).get("reason") or "").strip(),
        "aiMode": ai_mode,
        "aiModel": str(ai_cfg.get("defaultModel") or "").strip(),
        "networkProfile": net_profile,
        "usbStorage": usb_mode,
        "sessionResetEnabled": bool(sr.get("enabled", False)),
        "sessionResetUsers": sr_users,
        "hubLocks": locks,
    }


def format_fleet_timestamp(raw_iso: str) -> str:
    """Format an ISO-8601 UTC timestamp to compact local HH:MM DD/MM/YYYY."""
    val = str(raw_iso or "").strip()
    if not val:
        return ""
    try:
        if val.endswith("Z"):
            val = val[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        local_dt = dt.astimezone()
        return local_dt.strftime("%H:%M %d/%m/%Y")
    except ValueError:
        return ""


def _validate_pem_cert_text(pem_text: str) -> tuple[bool, str]:
    clean = str(pem_text or "").strip()
    if not clean:
        return False, tx("Chứng chỉ CA nội bộ bị trống.", "Internal CA certificate is empty.")
    if len(clean.encode("utf-8", errors="ignore")) > 65536 or "\x00" in clean:
        return False, tx("Tệp chứng chỉ quá lớn hoặc không đúng định dạng.", "Certificate file is too large or malformed.")
    if "-----BEGIN CERTIFICATE-----" not in clean or "-----END CERTIFICATE-----" not in clean:
        return False, tx("Chứng chỉ nội bộ không đúng định dạng PEM.", "Internal certificate is not in valid PEM format.")
    return True, clean


def parse_fleet_quick_config(raw_text: str) -> tuple[bool, str, dict[str, str]]:
    """Parse Fleet quick-invite JSON, nidofleet://enroll URI, or base64 invite payload."""
    raw = str(raw_text or "").strip()
    if not raw:
        return False, tx("Chưa có dữ liệu cấu hình kết nối nhanh.", "No quick-connect configuration provided."), {}

    data: dict[str, Any] | None = None
    if raw.lower().startswith("nidofleet://"):
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
        data = {k: vals[0] for k, vals in qs.items() if vals}
    elif raw.startswith("nidofleet:"):
        b64_part = raw.split(":", 1)[1].strip()
        try:
            pad = "=" * (-len(b64_part) % 4)
            decoded = base64.urlsafe_b64decode(b64_part + pad).decode("utf-8")
            obj = json.loads(decoded)
            if isinstance(obj, dict):
                data = obj
        except Exception:
            return False, tx("Mã mời nidofleet không hợp lệ hoặc bị hỏng.", "Invalid or corrupted nidofleet invite code."), {}
    else:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                data = obj
        except Exception:
            return (
                False,
                tx(
                    "Cấu hình kết nối nhanh không hợp lệ — hãy chọn tệp cấu hình hoặc dán liên kết mời từ bộ phận IT.",
                    "Invalid quick configuration — choose a configuration file or paste an invite link from your IT team.",
                ),
                {},
            )

    if not data:
        return False, tx("Không đọc được dữ liệu cấu hình từ mã mời.", "Could not read configuration data from the invite."), {}

    srv = str(data.get("server") or data.get("serverUrl") or data.get("url") or "").strip().rstrip("/")
    parsed_srv = urllib.parse.urlparse(srv)
    if not srv.startswith("https://") or not parsed_srv.netloc or any(c.isspace() for c in srv):
        return False, tx("Cấu hình bắt buộc phải có địa chỉ máy chủ HTTPS hợp lệ.", "Configuration must include a valid HTTPS server URL."), {}

    tok = str(data.get("token") or data.get("enrollToken") or "").strip()
    if any(c.isspace() for c in tok):
        return False, tx("Mã kích hoạt thiết bị trong cấu hình không được chứa khoảng trắng.", "Device enrollment token must not contain spaces."), {}

    grp = str(data.get("group") or data.get("fleetGroup") or data.get("groupHint") or "").strip()
    host = str(data.get("hostname") or data.get("deviceName") or "").strip()
    ca_pem_raw = str(data.get("caPem") or data.get("caCert") or data.get("caCertificate") or "").strip()
    ca_file_raw = str(data.get("caFile") or data.get("caPath") or "").strip()

    ca_pem_clean = ""
    if ca_pem_raw:
        ok_pem, pem_res = _validate_pem_cert_text(ca_pem_raw)
        if not ok_pem:
            return False, pem_res, {}
        ca_pem_clean = pem_res

    return (
        True,
        tx("Đã nhập cấu hình kết nối máy chủ tổ chức.", "Imported organization server configuration."),
        {
            "server": srv,
            "token": tok,
            "group": grp,
            "hostname": host,
            "caPem": ca_pem_clean,
            "caFile": ca_file_raw,
        },
    )


def probe_fleet_server(
    server_url: str,
    *,
    ca_file_path: str = "",
    ca_pem: str = "",
    timeout: float = 6.0,
) -> tuple[bool, str, dict[str, Any]]:
    """Probe Fleet Server HTTPS + CA trust + /healthz endpoint before admin enrollment."""
    srv = str(server_url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(srv)
    if not srv.startswith("https://") or not parsed.netloc or any(c.isspace() for c in srv):
        return False, tx("Địa chỉ máy chủ tổ chức bắt buộc phải dùng kết nối HTTPS hợp lệ.", "Organization server URL must use valid HTTPS."), {}

    try:
        ctx = ssl.create_default_context()
        if str(ca_pem or "").strip():
            ok_pem, pem_res = _validate_pem_cert_text(ca_pem)
            if not ok_pem:
                return False, pem_res, {}
            ctx.load_verify_locations(cadata=pem_res)
        elif str(ca_file_path or "").strip():
            ca_p = Path(str(ca_file_path).strip())
            if not ca_p.is_file():
                return False, tx("Không tìm thấy tệp chứng chỉ CA nội bộ đã chọn.", "Selected internal CA certificate file not found."), {}
            raw_pem = ca_p.read_text(encoding="utf-8", errors="replace")
            ok_pem, pem_res = _validate_pem_cert_text(raw_pem)
            if not ok_pem:
                return False, pem_res, {}
            ctx.load_verify_locations(cafile=str(ca_p))
    except ssl.SSLError as exc:
        return False, tx(f"Chứng chỉ CA nội bộ không hợp lệ: {exc}", f"Invalid internal CA certificate: {exc}"), {}
    except OSError as exc:
        return False, tx(f"Không đọc được tệp chứng chỉ CA nội bộ: {exc}", f"Could not read internal CA certificate file: {exc}"), {}

    req = urllib.request.Request(
        f"{srv}/healthz",
        headers={"User-Agent": "NidoHub-Fleet/1.0"},
        method="GET",
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw_body = resp.read(32768).decode("utf-8", errors="replace")
            elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
            data = json.loads(raw_body) if raw_body.strip() else {}
            if not isinstance(data, dict) or not data.get("ok"):
                return False, tx("Máy chủ phản hồi nhưng không đúng chuẩn NidoOS Fleet Server (/healthz).", "Server responded but did not match NidoOS Fleet Server (/healthz)."), {}
            key_id = str(data.get("keyId") or "").strip()
            detail_parts = [f"{elapsed_ms} ms"]
            if key_id:
                detail_parts.append(tx(f"khóa {key_id[:8]}", f"key {key_id[:8]}"))
            return True, tx(
                f"Kết nối HTTPS thành công tới NidoOS Fleet Server ({' · '.join(detail_parts)}).",
                f"HTTPS connection to NidoOS Fleet Server succeeded ({' · '.join(detail_parts)}).",
            ), data
    except urllib.error.HTTPError as exc:
        return False, tx(f"Máy chủ trả về mã lỗi HTTP {exc.code}.", f"Server returned HTTP error {exc.code}."), {}
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
            return False, tx("Chứng chỉ SSL chưa được tin cậy — hãy chọn tệp chứng chỉ CA nội bộ.", "SSL certificate is untrusted — select an internal CA certificate file."), {}
        if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower():
            return False, tx("Hết thời gian chờ kết nối tới máy chủ (vui lòng kiểm tra IP/cổng).", "Connection to server timed out (check IP/port)."), {}
        return False, tx(f"Không kết nối được tới máy chủ: {reason}", f"Could not connect to server: {reason}"), {}
    except (TimeoutError, OSError, ValueError) as exc:
        return False, tx(f"Không kết nối được tới máy chủ: {exc}", f"Could not connect to server: {exc}"), {}


def read_fleet_sync_logs(
    *,
    log_path: Path | str | None = None,
    max_lines: int = 80,
    include_journal: bool = True,
) -> str:
    """Read rolling non-sensitive agent sync log and optional systemd journal tail."""
    lines_out: list[str] = []
    lp = Path(log_path) if log_path else Path("/var/log/nido-fleet/sync.log")
    if lp.is_file():
        try:
            raw_lines = lp.read_text(encoding="utf-8", errors="replace").splitlines()
            lines_out.extend(raw_lines[-max_lines:])
        except OSError:
            pass

    if include_journal and len(lines_out) < 20 and shutil.which("journalctl"):
        try:
            proc = subprocess.run(
                ["journalctl", "-u", "nido-fleet-agent.service", "-n", "40", "--no-pager", "-o", "short-iso"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            jtxt = (proc.stdout or "").strip()
            if jtxt and "-- No entries --" not in jtxt:
                if lines_out:
                    lines_out.append("")
                    lines_out.append(tx("--- Nhật ký dịch vụ NidoOS ---", "--- NidoOS Service Log ---"))
                lines_out.extend(jtxt.splitlines()[-40:])
        except Exception:
            pass

    text = "\n".join(lines_out).strip()
    return text or tx("Chưa có nhật ký đồng bộ nào trên thiết bị này.", "No organization sync logs recorded on this device yet.")
