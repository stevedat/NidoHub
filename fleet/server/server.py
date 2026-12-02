#!/usr/bin/env python3
"""NidoOS Fleet & Lab Control Server, RBAC Web Console & Centralized AI Proxy."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import http.cookies
import http.server
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

_THIS_DIR = Path(__file__).resolve().parent
_DEPLOY_DIR = _THIS_DIR.parent / "deploy"
for p in (str(_THIS_DIR), str(_DEPLOY_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from ai_proxy import OrgAiProxy  # noqa: E402
from auth import (  # noqa: E402
    NonceGuard,
    ServerSigner,
    VALID_ROLES,
    can_access_group,
    can_access_org,
    hash_password,
    hash_token,
    verify_device_ed25519_signature,
    verify_password,
)
from db import FleetDB, default_group_policy, now_iso  # noqa: E402
from nido_deploy_gen import generate_autoinstall  # noqa: E402
from nido_user_provision import render_ldif, validate_and_parse_csv  # noqa: E402

MAX_JSON_BODY = 2 * 1024 * 1024
ALLOWED_DEVICE_COMMANDS = frozenset(
    {"apply_policy", "exam_mode", "apt_upgrade", "reboot", "shutdown", "session_reset_now", "sync_users"}
)


def _chat_completion_to_sse(payload: dict[str, Any]) -> bytes:
    """Convert a chat.completion payload into OpenAI SSE chunks + terminal [DONE]."""
    comp_id = str(payload.get("id") or f"chatcmpl-nido-{int(time.time())}")
    created = int(payload.get("created") or int(time.time()))
    model = str(payload.get("model") or "nido-edu-default")
    choices = payload.get("choices") if isinstance(payload.get("choices"), list) else []
    content = ""
    finish_reason = "stop"
    if choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") if isinstance(choices[0].get("message"), dict) else {}
        content = str(msg.get("content") or "")
        finish_reason = str(choices[0].get("finish_reason") or "stop")
    chunk1 = {
        "id": comp_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}],
    }
    chunk2: dict[str, Any] = {
        "id": comp_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
    }
    if isinstance(payload.get("usage"), dict):
        chunk2["usage"] = payload["usage"]
    lines = [
        f"data: {json.dumps(chunk1, ensure_ascii=False)}\n\n",
        f"data: {json.dumps(chunk2, ensure_ascii=False)}\n\n",
        "data: [DONE]\n\n",
    ]
    return "".join(lines).encode("utf-8")


def is_loopback_host(host: str) -> bool:
    """Return True if host binds exclusively to loopback ('localhost', 127.0.0.0/8, ::1)."""
    raw = str(host or "").strip().strip("[]").lower()
    if raw == "localhost":
        return True
    if not raw:
        return False
    try:
        return bool(ipaddress.ip_address(raw).is_loopback)
    except ValueError:
        return False


def validate_serve_tls_config(
    host: str,
    tls_cert: Path | None,
    tls_key: Path | None,
    *,
    behind_tls_proxy: bool = False,
    allow_insecure_http: bool = False,
) -> tuple[bool, str | None]:
    """Enforce fail-closed TLS policy: no partial cert pairs and no non-loopback plaintext HTTP."""
    if bool(tls_cert) != bool(tls_key):
        return (False, "Both --tls-cert and --tls-key must be provided together.")
    if tls_cert is not None and tls_key is not None:
        if not Path(tls_cert).is_file():
            return (False, f"TLS certificate file not found: {tls_cert}")
        if not Path(tls_key).is_file():
            return (False, f"TLS private key file not found: {tls_key}")
        return (True, None)
    if is_loopback_host(host) or behind_tls_proxy or allow_insecure_http:
        return (False, None)
    return (
        False,
        f"Refusing plaintext HTTP bind on non-loopback host '{host}'. "
        "Pass --tls-cert and --tls-key (run 'init-ca' first), "
        "--behind-tls-proxy (or NIDO_FLEET_BEHIND_TLS_PROXY=1 behind Caddy/Nginx TLS), "
        "or --allow-insecure-http (dev only).",
    )


class FleetApp:
    """Core business logic and HTTP routing for NidoOS Fleet Server."""

    def __init__(
        self,
        data_dir: Path,
        *,
        allow_insecure_cookie: bool = False,
        tls_enabled: bool = False,
        behind_tls_proxy: bool = False,
        ca_cert_path: Path | None = None,
        public_url: str = "",
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = FleetDB(self.data_dir / "fleet.db")
        self.signer = ServerSigner(self.data_dir)
        self.nonce_guard = NonceGuard()
        self.ai_proxy = OrgAiProxy(self.db, self.signer)
        self.web_index_path = _THIS_DIR / "web" / "index.html"
        self.allow_insecure_cookie = bool(allow_insecure_cookie)
        self.tls_enabled = bool(tls_enabled)
        self.behind_tls_proxy = bool(behind_tls_proxy)
        self.ca_cert_path = Path(ca_cert_path) if ca_cert_path else None
        self.public_url = str(public_url or "").strip().rstrip("/")

    def get_ca_pem(self) -> str:
        """Return internal Root CA PEM text if configured or stored under data_dir."""
        candidates = []
        if self.ca_cert_path is not None:
            candidates.append(self.ca_cert_path)
        candidates.append(self.data_dir / "tls" / "ca.crt")
        for cand in candidates:
            if cand.is_file():
                try:
                    raw = cand.read_text(encoding="utf-8", errors="replace").strip()
                except OSError:
                    continue
                if "-----BEGIN CERTIFICATE-----" in raw and "-----END CERTIFICATE-----" in raw:
                    return raw
        return ""

    def build_quick_invite(
        self,
        *,
        token: str,
        group_slug: str,
        request_host: str = "",
    ) -> tuple[dict[str, str], str]:
        """Build NidoHub-compatible quickConfig JSON and nidofleet://enroll URI."""
        if self.public_url.startswith("https://"):
            srv_url = self.public_url
        elif request_host.strip():
            srv_url = f"https://{request_host.strip()}"
        else:
            srv_url = "https://fleet.school.local:18443"
        quick_cfg: dict[str, str] = {
            "serverUrl": srv_url,
            "enrollToken": token,
            "groupHint": group_slug,
        }
        ca_pem = self.get_ca_pem()
        if ca_pem:
            quick_cfg["caPem"] = ca_pem
        invite_uri = "nidofleet://enroll?" + urlencode(
            {
                "server": srv_url,
                "token": token,
                "group": group_slug,
            }
        )
        return quick_cfg, invite_uri

    def issue_group_bundle(self, grp: dict[str, Any]) -> dict[str, Any]:
        pol = json.loads(grp["policy_json"])
        pol["policyRevision"] = int(grp["policy_revision"])
        pol["examMode"] = {
            "active": bool(grp["exam_mode_active"]),
            "reason": str(grp.get("exam_reason") or ""),
            "updatedAt": str(grp.get("updated_at") or now_iso()),
        }
        return self.signer.sign_policy_bundle(pol)

    def create_user(
        self,
        *,
        org_id: str,
        username: str,
        display_name: str,
        role: str,
        password: str,
        allowed_group_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if role not in VALID_ROLES:
            raise ValueError(f"Invalid role: {role}")
        uid = f"usr_{uuid.uuid4().hex[:10]}"
        ts = now_iso()
        with self.db.tx() as conn:
            conn.execute(
                """
                INSERT INTO users (id, org_id, username, display_name, role, allowed_group_ids_json, password_hash, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    uid,
                    org_id,
                    username.strip().lower(),
                    display_name.strip(),
                    role,
                    json.dumps(allowed_group_ids or []),
                    hash_password(password),
                    ts,
                ),
            )
        return {"id": uid, "orgId": org_id, "username": username.strip().lower(), "role": role}

    def create_enrollment_token(
        self,
        *,
        org_id: str,
        group_id: str,
        label: str = "default",
        max_uses: int = 100,
        ttl_hours: int = 168,
    ) -> dict[str, Any]:
        raw_tok = f"nidotok_{secrets.token_urlsafe(24)}"
        tid = f"tok_{uuid.uuid4().hex[:10]}"
        exp = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=ttl_hours)).isoformat()
        with self.db.tx() as conn:
            conn.execute(
                """
                INSERT INTO enrollment_tokens (id, org_id, group_id, token_hash, token_prefix, label, max_uses, uses_count, expires_at, revoked, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?)
                """,
                (tid, org_id, group_id, hash_token(raw_tok), raw_tok[:16], label, max_uses, exp, now_iso()),
            )
        return {"id": tid, "token": raw_tok, "prefix": raw_tok[:16], "groupId": group_id, "expiresAt": exp}

    def resolve_actor(self, headers: dict[str, str]) -> dict[str, Any] | None:
        sid = ""
        auth_h = headers.get("Authorization") or ""
        if auth_h.lower().startswith("bearer "):
            sid = auth_h[7:].strip()
        if not sid and headers.get("Cookie"):
            c = http.cookies.SimpleCookie()
            try:
                c.load(headers["Cookie"])
                if "nido_fleet_session" in c:
                    sid = c["nido_fleet_session"].value
            except Exception:
                pass
        if not sid:
            return None
        sess = self.db.query_one("SELECT * FROM sessions WHERE id = ?", (hash_token(sid),))
        if not sess or sess["expires_at"] < now_iso():
            return None
        usr = self.db.query_one("SELECT * FROM users WHERE id = ? AND active = 1", (sess["user_id"],))
        if not usr:
            return None
        usr["allowed_group_ids"] = json.loads(usr["allowed_group_ids_json"] or "[]")
        return usr

    def verify_device_auth(self, method: str, req_path: str, raw_body: bytes, headers: dict[str, str]) -> dict[str, Any] | None:
        dev_id = (headers.get("X-Nido-Device-Id") or "").strip()
        ts_raw = (headers.get("X-Nido-Timestamp") or "").strip()
        nonce = (headers.get("X-Nido-Nonce") or "").strip()
        sig = (headers.get("X-Nido-Signature") or "").strip()
        if not dev_id or not ts_raw or not nonce or not sig:
            return None
        try:
            ts = int(ts_raw)
        except ValueError:
            return None
        if not self.nonce_guard.check_and_record(f"{dev_id}:{nonce}", ts):
            return None
        dev = self.db.query_one("SELECT * FROM devices WHERE id = ?", (dev_id,))
        if not dev:
            return None
        body_hash = hashlib.sha256(raw_body).hexdigest()
        signing_str = f"{method.upper()}\n{req_path}\n{ts}\n{nonce}\n{body_hash}".encode("utf-8")
        if not verify_device_ed25519_signature(dev["public_key_pem"], signing_str, sig):
            return None
        return dev


def _build_handler_cls(app: FleetApp) -> type[http.server.BaseHTTPRequestHandler]:
    class FleetHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(
            self,
            status: int,
            payload: dict[str, Any],
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            if app.tls_enabled or (
                app.behind_tls_proxy and str(self.headers.get("X-Forwarded-Proto") or "").lower() == "https"
            ):
                self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _send_text(
            self,
            status: int,
            content_type: str,
            text: str,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            raw = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _send_sse(self, status: int, sse_bytes: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(sse_bytes)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-cache")
            if app.tls_enabled or (
                app.behind_tls_proxy and str(self.headers.get("X-Forwarded-Proto") or "").lower() == "https"
            ):
                self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            self.end_headers()
            self.wfile.write(sse_bytes)

        def _read_body(self) -> tuple[bytes, dict[str, Any]]:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_JSON_BODY:
                raise ValueError("Payload too large")
            raw = self.rfile.read(length) if length > 0 else b""
            if not raw:
                return raw, {}
            return raw, json.loads(raw.decode("utf-8"))

        def _req_headers_dict(self) -> dict[str, str]:
            return {k: v for k, v in self.headers.items()}

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/healthz":
                return self._send_json(200, {"ok": True, "service": "nido-fleet-server", "keyId": app.signer.key_id})

            if path == "/api/v1/ca.crt":
                ca_pem = app.get_ca_pem()
                if not ca_pem:
                    return self._send_json(404, {"ok": False, "error": "ca_cert_not_configured"})
                return self._send_text(
                    200,
                    "application/x-pem-file; charset=utf-8",
                    ca_pem + "\n",
                    extra_headers={"Content-Disposition": 'attachment; filename="nido-fleet-ca.crt"'},
                )

            if path == "/" or path == "/index.html":
                if app.web_index_path.is_file():
                    return self._send_text(200, "text/html; charset=utf-8", app.web_index_path.read_text(encoding="utf-8"))
                return self._send_text(404, "text/plain", "Console missing")

            if path == "/v1/models":
                st, pay = app.ai_proxy.handle_models(self.headers.get("Authorization") or "")
                return self._send_json(st, pay)

            actor = app.resolve_actor(self._req_headers_dict())
            if not actor:
                return self._send_json(401, {"ok": False, "error": "unauthorized"})

            if path == "/api/v1/auth/me":
                return self._send_json(
                    200,
                    {
                        "ok": True,
                        "hasCaCert": bool(app.get_ca_pem()),
                        "publicUrl": app.public_url,
                        "user": {
                            "id": actor["id"],
                            "orgId": actor["org_id"],
                            "username": actor["username"],
                            "displayName": actor["display_name"],
                            "role": actor["role"],
                            "allowedGroupIds": actor["allowed_group_ids"],
                        },
                    },
                )

            if path == "/api/v1/users":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                urows = app.db.query_all(
                    "SELECT id, org_id, username, display_name, role, allowed_group_ids_json, active, created_at FROM users WHERE org_id = ? ORDER BY created_at",
                    (org_filter,),
                )
                for u in urows:
                    u["allowedGroupIds"] = json.loads(u.pop("allowed_group_ids_json") or "[]")
                    u["active"] = bool(u["active"])
                return self._send_json(200, {"ok": True, "users": urows})

            if path == "/api/v1/orgs":
                if actor["role"] == "super_admin":
                    orgs = app.db.query_all("SELECT * FROM organizations ORDER BY created_at")
                else:
                    orgs = app.db.query_all("SELECT * FROM organizations WHERE id = ?", (actor["org_id"],))
                return self._send_json(200, {"ok": True, "orgs": orgs})

            if path == "/api/v1/groups":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                rows = app.db.query_all("SELECT * FROM groups WHERE org_id = ? ORDER BY name", (org_filter,))
                if actor["role"] == "teacher":
                    allowed = set(actor["allowed_group_ids"])
                    rows = [r for r in rows if r["id"] in allowed]
                for r in rows:
                    r["policy"] = json.loads(r.pop("policy_json"))
                    r["examModeActive"] = bool(r.pop("exam_mode_active"))
                return self._send_json(200, {"ok": True, "groups": rows})

            if path.startswith("/api/v1/groups/") and path.endswith("/policy"):
                gid = path.split("/")[4]
                grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (gid,))
                if not grp:
                    return self._send_json(404, {"ok": False, "error": "not_found"})
                if not can_access_group(actor, grp["org_id"], gid, write=False):
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                return self._send_json(200, {"ok": True, "group": grp["name"], "policy": json.loads(grp["policy_json"]), "revision": grp["policy_revision"], "examModeActive": bool(grp["exam_mode_active"])})

            if path == "/api/v1/devices":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                devs = app.db.query_all("SELECT * FROM devices WHERE org_id = ? ORDER BY hostname", (org_filter,))
                if actor["role"] == "teacher":
                    allowed = set(actor["allowed_group_ids"])
                    devs = [d for d in devs if d["group_id"] in allowed]
                gid_q = (qs.get("groupId") or [""])[0]
                if gid_q:
                    devs = [d for d in devs if d["group_id"] == gid_q]
                for d in devs:
                    d["packages"] = json.loads(d.pop("packages_json") or "{}")
                    d["inventory"] = json.loads(d.pop("inventory_json") or "{}")
                    d["complianceOk"] = bool(d.pop("compliance_ok"))
                    d["examModeApplied"] = bool(d.pop("exam_mode_applied"))
                return self._send_json(200, {"ok": True, "devices": devs})

            if path == "/api/v1/enrollment-tokens":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                toks = app.db.query_all(
                    "SELECT id, org_id, group_id, token_prefix, label, max_uses, uses_count, expires_at, revoked, created_at FROM enrollment_tokens WHERE org_id = ? ORDER BY created_at DESC",
                    (org_filter,),
                )
                return self._send_json(200, {"ok": True, "tokens": toks})

            if path == "/api/v1/rollouts":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                rls = app.db.query_all("SELECT * FROM rollouts WHERE org_id = ? ORDER BY created_at DESC", (org_filter,))
                for r in rls:
                    r["packages"] = json.loads(r.pop("packages_json") or "[]")
                return self._send_json(200, {"ok": True, "rollouts": rls})

            if path == "/api/v1/roster":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter) or actor["role"] not in {"super_admin", "it_admin", "auditor"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                users_r = app.db.query_all("SELECT * FROM roster_users WHERE org_id = ? ORDER BY class_group, username", (org_filter,))
                return self._send_json(200, {"ok": True, "roster": users_r})

            if path == "/api/v1/roster/export-ldif":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter) or actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                base_dn = (qs.get("baseDn") or ["dc=school,dc=vn"])[0]
                users_r = app.db.query_all("SELECT * FROM roster_users WHERE org_id = ? ORDER BY class_group, username", (org_filter,))
                rows_fmt = [
                    {
                        "username": u["username"],
                        "fullName": u["full_name"],
                        "role": u["role"],
                        "classGroup": u["class_group"],
                        "quotaMb": u["quota_mb"],
                        "action": u["action"],
                    }
                    for u in users_r
                ]
                return self._send_text(200, "text/plain; charset=utf-8", render_ldif(rows_fmt, base_dn=base_dn))

            if path == "/api/v1/ai/usage":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                logs = app.db.query_all(
                    "SELECT * FROM ai_usage_logs WHERE org_id = ? ORDER BY created_at DESC LIMIT 200",
                    (org_filter,),
                )
                return self._send_json(200, {"ok": True, "usage": logs})

            if path == "/api/v1/audit-logs":
                org_filter = (qs.get("orgId") or [actor["org_id"]])[0]
                if not can_access_org(actor, org_filter):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                logs = app.db.query_all(
                    "SELECT * FROM audit_logs WHERE org_id = ? ORDER BY created_at DESC LIMIT 200",
                    (org_filter,),
                )
                return self._send_json(200, {"ok": True, "auditLogs": logs})

            return self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            self._handle_write("POST")

        def do_PUT(self) -> None:
            self._handle_write("PUT")

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            actor = app.resolve_actor(self._req_headers_dict())
            if not actor:
                return self._send_json(401, {"ok": False, "error": "unauthorized"})
            if path.startswith("/api/v1/enrollment-tokens/"):
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                tid = path.rsplit("/", 1)[-1]
                tok = app.db.query_one("SELECT * FROM enrollment_tokens WHERE id = ?", (tid,))
                if not tok or not can_access_org(actor, tok["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "not_found"})
                with app.db.tx() as conn:
                    conn.execute("UPDATE enrollment_tokens SET revoked = 1 WHERE id = ?", (tid,))
                app.db.record_audit(org_id=tok["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="revoke_token", target=tid)
                return self._send_json(200, {"ok": True})
            if path.startswith("/api/v1/devices/"):
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                did = path.rsplit("/", 1)[-1]
                dev = app.db.query_one("SELECT * FROM devices WHERE id = ?", (did,))
                if not dev or not can_access_org(actor, dev["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "not_found"})
                with app.db.tx() as conn:
                    conn.execute("DELETE FROM devices WHERE id = ?", (did,))
                app.db.record_audit(org_id=dev["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="delete_device", target=did, details={"hostname": dev["hostname"]})
                return self._send_json(200, {"ok": True, "deleted": did})
            if path.startswith("/api/v1/users/"):
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                uid = path.rsplit("/", 1)[-1]
                if uid == actor["id"]:
                    return self._send_json(400, {"ok": False, "error": "cannot_delete_self"})
                target = app.db.query_one("SELECT * FROM users WHERE id = ?", (uid,))
                if not target or not can_access_org(actor, target["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "not_found"})
                if target["role"] == "super_admin" and actor["role"] != "super_admin":
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                with app.db.tx() as conn:
                    conn.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
                    conn.execute("DELETE FROM users WHERE id = ?", (uid,))
                app.db.record_audit(org_id=target["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="delete_user", target=uid, details={"username": target["username"]})
                return self._send_json(200, {"ok": True, "deleted": uid})
            return self._send_json(404, {"ok": False, "error": "not_found"})

        def _handle_write(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                raw_body, body = self._read_body()
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception:
                return self._send_json(400, {"ok": False, "error": "invalid_json"})

            # --- AI Proxy Endpoint (device session token auth) ---
            if path == "/v1/chat/completions" and method == "POST":
                st, pay = app.ai_proxy.handle_chat_completions(
                    self.headers.get("Authorization") or "",
                    body,
                    local_user=str(self.headers.get("X-Nido-Local-User") or "")[:64],
                )
                if st == 200 and bool(body.get("stream")) and isinstance(pay, dict) and isinstance(pay.get("choices"), list):
                    return self._send_sse(200, _chat_completion_to_sse(pay))
                return self._send_json(st, pay)

            # --- Endpoint Agent Enrollment ---
            if path == "/api/v1/agent/enroll" and method == "POST":
                raw_tok = str(body.get("enrollToken") or "").strip()
                pub_pem = str(body.get("publicKeyPem") or "").strip()
                hostname = str(body.get("hostname") or "").strip() or f"nido-{secrets.token_hex(3)}"
                if not raw_tok or not pub_pem:
                    return self._send_json(400, {"ok": False, "error": "enrollToken and publicKeyPem required"})
                tok = app.db.query_one("SELECT * FROM enrollment_tokens WHERE token_hash = ?", (hash_token(raw_tok),))
                if not tok or tok["revoked"] or tok["expires_at"] < now_iso() or tok["uses_count"] >= tok["max_uses"]:
                    return self._send_json(403, {"ok": False, "error": "invalid_or_expired_enroll_token"})

                grp_id = tok["group_id"]
                grp_hint = str(body.get("groupHint") or "").strip()
                if grp_hint:
                    alt = app.db.query_one("SELECT * FROM groups WHERE org_id = ? AND (slug = ? OR id = ?)", (tok["org_id"], grp_hint, grp_hint))
                    if alt:
                        grp_id = alt["id"]
                grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (grp_id,))
                if not grp:
                    return self._send_json(404, {"ok": False, "error": "group_not_found"})

                dev_id = f"dev_{uuid.uuid4().hex[:12]}"
                ts = now_iso()
                with app.db.tx() as conn:
                    conn.execute("UPDATE enrollment_tokens SET uses_count = uses_count + 1 WHERE id = ?", (tok["id"],))
                    conn.execute(
                        """
                        INSERT INTO devices (id, org_id, group_id, hostname, arch, os_version, machine_id_hash, public_key_pem, ring, last_seen_at, enrolled_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            dev_id,
                            tok["org_id"],
                            grp["id"],
                            hostname,
                            str(body.get("arch") or ""),
                            str(body.get("osVersion") or ""),
                            str(body.get("machineIdHash") or ""),
                            pub_pem,
                            grp["ring"],
                            ts,
                            ts,
                        ),
                    )
                bundle = app.issue_group_bundle(grp)
                ai_tok = ""
                if not grp["exam_mode_active"] and (bundle["payload"].get("ai") or {}).get("mode") == "managed-proxy":
                    ai_tok = app.signer.issue_ai_session_token(
                        org_id=tok["org_id"],
                        group_id=grp["id"],
                        device_id=dev_id,
                        policy_rev=int(grp["policy_revision"]),
                    )
                app.db.record_audit(org_id=tok["org_id"], actor_user_id=dev_id, actor_name=hostname, action="device_enroll", target=dev_id)
                return self._send_json(
                    200,
                    {
                        "ok": True,
                        "deviceId": dev_id,
                        "orgId": tok["org_id"],
                        "groupId": grp["id"],
                        "hostname": hostname,
                        "serverPubKeyPem": app.signer.pub_pem,
                        "policyBundle": bundle,
                        "aiSessionToken": ai_tok,
                    },
                )

            # --- Endpoint Agent Pull Sync ---
            if path == "/api/v1/agent/sync" and method == "POST":
                dev = app.verify_device_auth("POST", path, raw_body, self._req_headers_dict())
                if not dev:
                    return self._send_json(401, {"ok": False, "error": "invalid_device_signature"})
                with app.db.tx() as conn:
                    conn.execute(
                        """
                        UPDATE devices SET
                            hostname = ?, arch = ?, os_version = ?, machine_id_hash = ?,
                            policy_revision_applied = ?, exam_mode_applied = ?, compliance_ok = ?,
                            cpu_cores = ?, ram_total_mb = ?, ram_available_mb = ?,
                            disk_total_gb = ?, disk_free_gb = ?, uptime_sec = ?,
                            packages_json = ?, inventory_json = ?, last_seen_at = ?
                        WHERE id = ?
                        """,
                        (
                            str(body.get("hostname") or dev["hostname"]),
                            str(body.get("arch") or dev["arch"]),
                            str(body.get("osVersion") or dev["os_version"]),
                            str(body.get("machineIdHash") or dev["machine_id_hash"]),
                            int(body.get("policyRevision") or 0),
                            1 if body.get("examModeActive") else 0,
                            1 if body.get("complianceOk", True) else 0,
                            int(body.get("cpuCores") or 0),
                            int(body.get("ramTotalMb") or 0),
                            int(body.get("ramAvailableMb") or 0),
                            float(body.get("diskTotalGb") or 0),
                            float(body.get("diskFreeGb") or 0),
                            int(body.get("uptimeSec") or 0),
                            json.dumps(body.get("packages") or {}),
                            raw_body.decode("utf-8"),
                            now_iso(),
                            dev["id"],
                        ),
                    )
                grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (dev["group_id"],))
                assert grp is not None
                bundle = app.issue_group_bundle(grp)
                ai_tok = ""
                if not grp["exam_mode_active"] and (bundle["payload"].get("ai") or {}).get("mode") == "managed-proxy":
                    ai_tok = app.signer.issue_ai_session_token(
                        org_id=dev["org_id"],
                        group_id=grp["id"],
                        device_id=dev["id"],
                        policy_rev=int(grp["policy_revision"]),
                    )
                cmds = app.db.query_all(
                    "SELECT id, kind, args_json FROM commands WHERE device_id = ? AND status = 'pending' ORDER BY created_at ASC",
                    (dev["id"],),
                )
                pending = [{"id": c["id"], "kind": c["kind"], "args": json.loads(c["args_json"] or "{}")} for c in cmds]
                return self._send_json(200, {"ok": True, "policyBundle": bundle, "aiSessionToken": ai_tok, "pendingCommands": pending})

            if path == "/api/v1/agent/command-result" and method == "POST":
                dev = app.verify_device_auth("POST", path, raw_body, self._req_headers_dict())
                if not dev:
                    return self._send_json(401, {"ok": False, "error": "invalid_device_signature"})
                cid = str(body.get("commandId") or "").strip()
                ok_cmd = bool(body.get("ok", False))
                out_txt = str(body.get("output") or "")[:1000]
                st_cmd = "succeeded" if ok_cmd else "failed"
                with app.db.tx() as conn:
                    conn.execute(
                        "UPDATE commands SET status = ?, output = ?, completed_at = ? WHERE id = ? AND device_id = ?",
                        (st_cmd, out_txt, now_iso(), cid, dev["id"]),
                    )
                return self._send_json(200, {"ok": True})

            # --- Human Web Console Auth ---
            if path == "/api/v1/auth/login" and method == "POST":
                uname = str(body.get("username") or "").strip().lower()
                pw = str(body.get("password") or "")
                usr = app.db.query_one("SELECT * FROM users WHERE username = ? AND active = 1", (uname,))
                if not usr or not verify_password(pw, usr["password_hash"]):
                    return self._send_json(401, {"ok": False, "error": "invalid_credentials"})
                raw_sid = f"nidosid_{secrets.token_urlsafe(32)}"
                exp = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=12)).isoformat()
                with app.db.tx() as conn:
                    conn.execute(
                        "INSERT INTO sessions (id, user_id, org_id, role, expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (hash_token(raw_sid), usr["id"], usr["org_id"], usr["role"], exp, now_iso()),
                    )
                sec_attr = "" if app.allow_insecure_cookie else "; Secure"
                cookie_hdr = f"nido_fleet_session={raw_sid}; HttpOnly; SameSite=Strict{sec_attr}; Path=/; Max-Age=43200"
                return self._send_json(
                    200,
                    {
                        "ok": True,
                        "token": raw_sid,
                        "user": {
                            "id": usr["id"],
                            "orgId": usr["org_id"],
                            "username": usr["username"],
                            "displayName": usr["display_name"],
                            "role": usr["role"],
                            "allowedGroupIds": json.loads(usr["allowed_group_ids_json"] or "[]"),
                        },
                    },
                    extra_headers={"Set-Cookie": cookie_hdr},
                )

            if path == "/api/v1/auth/logout" and method == "POST":
                sid_out = ""
                auth_out = self.headers.get("Authorization") or ""
                if auth_out.lower().startswith("bearer "):
                    sid_out = auth_out[7:].strip()
                elif self.headers.get("Cookie"):
                    ck = http.cookies.SimpleCookie()
                    try:
                        ck.load(self.headers["Cookie"])
                        if "nido_fleet_session" in ck:
                            sid_out = ck["nido_fleet_session"].value
                    except Exception:
                        pass
                if sid_out:
                    with app.db.tx() as conn:
                        conn.execute("DELETE FROM sessions WHERE id = ?", (hash_token(sid_out),))
                sec_attr = "" if app.allow_insecure_cookie else "; Secure"
                return self._send_json(
                    200,
                    {"ok": True},
                    extra_headers={"Set-Cookie": f"nido_fleet_session=; HttpOnly; SameSite=Strict{sec_attr}; Path=/; Max-Age=0"},
                )

            actor = app.resolve_actor(self._req_headers_dict())
            if not actor:
                return self._send_json(401, {"ok": False, "error": "unauthorized"})

            if path == "/api/v1/auth/change-password" and method == "POST":
                cur_pw = str(body.get("currentPassword") or "")
                new_pw = str(body.get("newPassword") or "")
                if len(new_pw) < 8:
                    return self._send_json(400, {"ok": False, "error": "Mật khẩu mới tối thiểu 8 ký tự."})
                usr_row = app.db.query_one("SELECT * FROM users WHERE id = ?", (actor["id"],))
                if not usr_row or not verify_password(cur_pw, usr_row["password_hash"]):
                    return self._send_json(403, {"ok": False, "error": "Mật khẩu hiện tại không đúng."})
                with app.db.tx() as conn:
                    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_pw), actor["id"]))
                app.db.record_audit(org_id=actor["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="change_password", target=actor["id"])
                return self._send_json(200, {"ok": True})

            if path == "/api/v1/users" and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                org_id = str(body.get("orgId") or actor["org_id"])
                if not can_access_org(actor, org_id):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                uname = str(body.get("username") or "").strip().lower()
                dname = str(body.get("displayName") or uname).strip()
                role = str(body.get("role") or "teacher").strip()
                pw = str(body.get("password") or "")
                gids = [str(g).strip() for g in (body.get("allowedGroupIds") or []) if str(g).strip()]
                if not re.fullmatch(r"[a-zA-Z0-9._-]{3,32}", uname):
                    return self._send_json(400, {"ok": False, "error": "Tên đăng nhập chỉ gồm chữ, số, ., _, - (3-32 ký tự)."})
                if role not in VALID_ROLES:
                    return self._send_json(400, {"ok": False, "error": "invalid_role"})
                if role == "super_admin" and actor["role"] != "super_admin":
                    return self._send_json(403, {"ok": False, "error": "super_admin_required"})
                if len(pw) < 8:
                    return self._send_json(400, {"ok": False, "error": "Mật khẩu tối thiểu 8 ký tự."})
                if app.db.query_one("SELECT id FROM users WHERE username = ?", (uname,)):
                    return self._send_json(409, {"ok": False, "error": "Tên đăng nhập đã tồn tại."})
                created_u = app.create_user(
                    org_id=org_id,
                    username=uname,
                    display_name=dname,
                    role=role,
                    password=pw,
                    allowed_group_ids=gids,
                )
                app.db.record_audit(org_id=org_id, actor_user_id=actor["id"], actor_name=actor["username"], action="create_user", target=created_u["id"], details={"username": uname, "role": role})
                return self._send_json(201, {"ok": True, "user": created_u})

            # --- Orgs & Groups ---
            if path == "/api/v1/orgs" and method == "POST":
                if actor["role"] != "super_admin":
                    return self._send_json(403, {"ok": False, "error": "super_admin_required"})
                name = str(body.get("name") or "").strip()
                slug = str(body.get("slug") or "").strip().lower()
                if not name or not slug:
                    return self._send_json(400, {"ok": False, "error": "name and slug required"})
                res = app.db.bootstrap_defaults(org_name=name, org_slug=slug, deployment_mode="multi-tenant")
                return self._send_json(201, {"ok": True, **res})

            if path == "/api/v1/groups" and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                org_id = str(body.get("orgId") or actor["org_id"])
                if not can_access_org(actor, org_id):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                name = str(body.get("name") or "").strip()
                raw_slug = str(body.get("slug") or "").strip().lower()
                if not raw_slug and name:
                    raw_slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
                slug = raw_slug
                ring = str(body.get("ring") or "lab").strip().lower()
                if ring not in {"canary", "lab", "all"}:
                    ring = "lab"
                if not name or not slug:
                    return self._send_json(400, {"ok": False, "error": "name and slug required"})
                if app.db.query_one("SELECT id FROM groups WHERE org_id = ? AND slug = ?", (org_id, slug)):
                    return self._send_json(409, {"ok": False, "error": "group_slug_exists"})
                org_row = app.db.query_one("SELECT * FROM organizations WHERE id = ?", (org_id,))
                site_row = app.db.query_one("SELECT * FROM sites WHERE org_id = ? LIMIT 1", (org_id,))
                gid = f"grp_{uuid.uuid4().hex[:10]}"
                pol = default_group_policy(org_id, org_row["name"] if org_row else org_id, site_row["id"] if site_row else "", slug)
                with app.db.tx() as conn:
                    conn.execute(
                        "INSERT INTO groups (id, org_id, site_id, name, slug, ring, policy_json, policy_revision, exam_mode_active, exam_reason, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0, '', ?)",
                        (gid, org_id, site_row["id"] if site_row else None, name, slug, ring, json.dumps(pol, ensure_ascii=False), now_iso()),
                    )
                app.db.record_audit(org_id=org_id, actor_user_id=actor["id"], actor_name=actor["username"], action="create_group", target=gid)
                return self._send_json(201, {"ok": True, "groupId": gid, "slug": slug})

            # --- Policy Update ---
            if path.startswith("/api/v1/groups/") and path.endswith("/policy") and method == "PUT":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                gid = path.split("/")[4]
                grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (gid,))
                if not grp or not can_access_org(actor, grp["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "not_found"})
                cur_pol = json.loads(grp["policy_json"])
                incoming = body.get("policy") if isinstance(body.get("policy"), dict) else body
                merged = dict(cur_pol, **incoming)
                new_rev = int(grp["policy_revision"]) + 1
                merged["policyRevision"] = new_rev
                merged["updatedAt"] = now_iso()
                with app.db.tx() as conn:
                    conn.execute(
                        "UPDATE groups SET policy_json = ?, policy_revision = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(merged, ensure_ascii=False), new_rev, now_iso(), gid),
                    )
                app.db.record_audit(org_id=grp["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="update_policy", target=gid, details={"revision": new_rev})
                return self._send_json(200, {"ok": True, "revision": new_rev, "policy": merged})

            # --- Teacher/Admin Exam Mode, AI Toggle, Group Action ---
            if path.startswith("/api/v1/groups/") and method == "POST":
                parts = path.split("/")
                if len(parts) == 6 and parts[5] in {"exam-mode", "ai-toggle", "action"}:
                    gid = parts[4]
                    sub_action = parts[5]
                    grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (gid,))
                    if not grp:
                        return self._send_json(404, {"ok": False, "error": "not_found"})
                    if not can_access_group(actor, grp["org_id"], gid, write=True):
                        return self._send_json(403, {"ok": False, "error": "forbidden_group"})

                    if sub_action == "exam-mode":
                        active = bool(body.get("active", False))
                        reason = str(body.get("reason") or ("Exam Mode enabled" if active else "")).strip()
                        cur_pol = json.loads(grp["policy_json"])
                        if isinstance(body.get("examAllowTcp"), list):
                            cur_pol.setdefault("network", {})["examAllowTcp"] = body["examAllowTcp"]
                        new_rev = int(grp["policy_revision"]) + 1
                        cur_pol["policyRevision"] = new_rev
                        cur_pol["updatedAt"] = now_iso()
                        ts = now_iso()
                        with app.db.tx() as conn:
                            conn.execute(
                                "UPDATE groups SET policy_json = ?, policy_revision = ?, exam_mode_active = ?, exam_reason = ?, updated_at = ? WHERE id = ?",
                                (json.dumps(cur_pol, ensure_ascii=False), new_rev, 1 if active else 0, reason, ts, gid),
                            )
                            devs = conn.execute("SELECT id FROM devices WHERE group_id = ?", (gid,)).fetchall()
                            for d in devs:
                                conn.execute(
                                    "INSERT INTO commands (id, org_id, device_id, kind, args_json, status, created_by, created_at) VALUES (?, ?, ?, 'exam_mode', ?, 'pending', ?, ?)",
                                    (f"cmd_{uuid.uuid4().hex[:12]}", grp["org_id"], d["id"], json.dumps({"active": active}), actor["username"], ts),
                                )
                        app.db.record_audit(org_id=grp["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="exam_mode", target=gid, details={"active": active, "reason": reason, "revision": new_rev})
                        return self._send_json(200, {"ok": True, "examModeActive": active, "revision": new_rev})

                    if sub_action == "ai-toggle":
                        mode = str(body.get("mode") or ("managed-proxy" if body.get("enabled", True) else "disabled")).strip()
                        if mode not in {"disabled", "managed-proxy", "user-managed"}:
                            return self._send_json(400, {"ok": False, "error": "invalid_ai_mode"})
                        cur_pol = json.loads(grp["policy_json"])
                        cur_pol.setdefault("ai", {})["mode"] = mode
                        if body.get("proxyUrl"):
                            cur_pol["ai"]["proxyUrl"] = str(body["proxyUrl"]).strip()
                        new_rev = int(grp["policy_revision"]) + 1
                        cur_pol["policyRevision"] = new_rev
                        with app.db.tx() as conn:
                            conn.execute(
                                "UPDATE groups SET policy_json = ?, policy_revision = ?, updated_at = ? WHERE id = ?",
                                (json.dumps(cur_pol, ensure_ascii=False), new_rev, now_iso(), gid),
                            )
                        app.db.record_audit(org_id=grp["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action="ai_toggle", target=gid, details={"mode": mode, "revision": new_rev})
                        return self._send_json(200, {"ok": True, "aiMode": mode, "revision": new_rev})

                    if sub_action == "action":
                        kind = str(body.get("kind") or "").strip()
                        if kind not in ALLOWED_DEVICE_COMMANDS:
                            return self._send_json(400, {"ok": False, "error": f"disallowed command: {kind}"})
                        if kind == "apt_upgrade" and actor["role"] not in {"super_admin", "it_admin"}:
                            return self._send_json(403, {"ok": False, "error": "it_admin_required_for_apt"})
                        ts = now_iso()
                        count = 0
                        with app.db.tx() as conn:
                            devs = conn.execute("SELECT id FROM devices WHERE group_id = ?", (gid,)).fetchall()
                            for d in devs:
                                conn.execute(
                                    "INSERT INTO commands (id, org_id, device_id, kind, args_json, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
                                    (f"cmd_{uuid.uuid4().hex[:12]}", grp["org_id"], d["id"], kind, json.dumps(body.get("args") or {}), actor["username"], ts),
                                )
                                count += 1
                        app.db.record_audit(org_id=grp["org_id"], actor_user_id=actor["id"], actor_name=actor["username"], action=f"group_{kind}", target=gid, details={"devices": count})
                        return self._send_json(200, {"ok": True, "queued": count})

            # --- Individual Device Command ---
            if path.startswith("/api/v1/devices/") and path.endswith("/command") and method == "POST":
                did = path.split("/")[4]
                dev = app.db.query_one("SELECT * FROM devices WHERE id = ?", (did,))
                if not dev:
                    return self._send_json(404, {"ok": False, "error": "not_found"})
                if not can_access_group(actor, dev["org_id"], dev["group_id"], write=True):
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                kind = str(body.get("kind") or "").strip()
                if kind not in ALLOWED_DEVICE_COMMANDS:
                    return self._send_json(400, {"ok": False, "error": "disallowed command"})
                cid = f"cmd_{uuid.uuid4().hex[:12]}"
                with app.db.tx() as conn:
                    conn.execute(
                        "INSERT INTO commands (id, org_id, device_id, kind, args_json, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
                        (cid, dev["org_id"], did, kind, json.dumps(body.get("args") or {}), actor["username"], now_iso()),
                    )
                return self._send_json(201, {"ok": True, "commandId": cid})

            # --- Enrollment Tokens ---
            if path == "/api/v1/enrollment-tokens" and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                gid = str(body.get("groupId") or "")
                grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (gid,))
                if not grp or not can_access_org(actor, grp["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "group_not_found"})
                tok = app.create_enrollment_token(
                    org_id=grp["org_id"],
                    group_id=gid,
                    label=str(body.get("label") or "lab-token"),
                    max_uses=int(body.get("maxUses") or 100),
                    ttl_hours=int(body.get("ttlHours") or 168),
                )
                quick_cfg, invite_uri = app.build_quick_invite(
                    token=tok["token"],
                    group_slug=grp["slug"],
                    request_host=str(self.headers.get("Host") or ""),
                )
                return self._send_json(
                    201,
                    {
                        "ok": True,
                        **tok,
                        "groupSlug": grp["slug"],
                        "groupName": grp["name"],
                        "quickConfig": quick_cfg,
                        "inviteUri": invite_uri,
                    },
                )

            # --- Staged Update Rings (canary -> lab -> all) ---
            if path == "/api/v1/rollouts" and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                gid = str(body.get("groupId") or "")
                grp = app.db.query_one("SELECT * FROM groups WHERE id = ?", (gid,))
                if not grp or not can_access_org(actor, grp["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "group_not_found"})
                pkgs = [str(p).strip() for p in (body.get("packages") or []) if str(p).strip()]
                rid = f"rlt_{uuid.uuid4().hex[:10]}"
                ts = now_iso()
                canary_devs = app.db.query_all("SELECT id FROM devices WHERE group_id = ? AND ring = 'canary'", (gid,))
                if not canary_devs:
                    canary_devs = app.db.query_all("SELECT id FROM devices WHERE group_id = ? ORDER BY hostname LIMIT 2", (gid,))
                with app.db.tx() as conn:
                    conn.execute(
                        "INSERT INTO rollouts (id, org_id, group_id, name, packages_json, current_ring, status, failure_threshold, canary_count, canary_failed, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'canary', 'running', ?, ?, 0, '', ?, ?)",
                        (rid, grp["org_id"], gid, str(body.get("name") or "Update Rollout"), json.dumps(pkgs), float(body.get("failureThreshold") or 0.25), len(canary_devs), ts, ts),
                    )
                    for d in canary_devs:
                        conn.execute(
                            "INSERT INTO commands (id, org_id, device_id, kind, args_json, status, created_by, created_at) VALUES (?, ?, ?, 'apt_upgrade', ?, 'pending', ?, ?)",
                            (f"cmd_{uuid.uuid4().hex[:12]}", grp["org_id"], d["id"], json.dumps({"packages": pkgs, "rolloutId": rid}), actor["username"], ts),
                        )
                return self._send_json(201, {"ok": True, "rolloutId": rid, "currentRing": "canary", "queuedDevices": len(canary_devs)})

            if path.startswith("/api/v1/rollouts/") and path.endswith("/advance") and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                rid = path.split("/")[4]
                rl = app.db.query_one("SELECT * FROM rollouts WHERE id = ?", (rid,))
                if not rl or not can_access_org(actor, rl["org_id"]):
                    return self._send_json(404, {"ok": False, "error": "not_found"})

                # Check real command failures from current ring before advancing
                failed_cnt_row = app.db.query_one(
                    "SELECT COUNT(*) AS cnt FROM commands WHERE org_id = ? AND kind = 'apt_upgrade' AND status = 'failed' AND args_json LIKE ?",
                    (rl["org_id"], f'%"rolloutId": "{rid}"%'),
                )
                failed_cnt = int(failed_cnt_row["cnt"]) if failed_cnt_row else int(body.get("simulatedFailed") or 0)
                total_cnt = max(1, int(rl["canary_count"]))
                if body.get("simulatedFailed") is not None:
                    failed_cnt = max(failed_cnt, int(body["simulatedFailed"]))

                fail_rate = failed_cnt / total_cnt
                if fail_rate > float(rl["failure_threshold"]):
                    with app.db.tx() as conn:
                        conn.execute(
                            "UPDATE rollouts SET status = 'halted', canary_failed = ?, notes = ?, updated_at = ? WHERE id = ?",
                            (failed_cnt, f"Auto-halted: failure rate {fail_rate:.2f} > {rl['failure_threshold']}", now_iso(), rid),
                        )
                    return self._send_json(409, {"ok": False, "status": "halted", "failureRate": fail_rate, "reason": "threshold_exceeded"})

                next_ring = "lab" if rl["current_ring"] == "canary" else ("all" if rl["current_ring"] == "lab" else "completed")
                next_status = "completed" if next_ring == "completed" else "running"
                with app.db.tx() as conn:
                    conn.execute(
                        "UPDATE rollouts SET current_ring = ?, status = ?, updated_at = ? WHERE id = ?",
                        (next_ring, next_status, now_iso(), rid),
                    )
                return self._send_json(200, {"ok": True, "currentRing": next_ring, "status": next_status})

            # --- CSV User Roster Import ---
            if path == "/api/v1/roster/import-csv" and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                org_id = str(body.get("orgId") or actor["org_id"])
                if not can_access_org(actor, org_id):
                    return self._send_json(403, {"ok": False, "error": "forbidden_org"})
                csv_text = str(body.get("csvText") or "")
                try:
                    rows = validate_and_parse_csv(csv_text)
                except ValueError as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)})
                ts = now_iso()
                with app.db.tx() as conn:
                    for r in rows:
                        conn.execute(
                            """
                            INSERT INTO roster_users (id, org_id, username, full_name, role, class_group, quota_mb, action, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(org_id, username) DO UPDATE SET
                                full_name = excluded.full_name,
                                role = excluded.role,
                                class_group = excluded.class_group,
                                quota_mb = excluded.quota_mb,
                                action = excluded.action,
                                updated_at = excluded.updated_at
                            """,
                            (f"rst_{uuid.uuid4().hex[:10]}", org_id, r["username"], r["fullName"], r["role"], r["classGroup"], r["quotaMb"], r["action"], ts),
                        )
                app.db.record_audit(org_id=org_id, actor_user_id=actor["id"], actor_name=actor["username"], action="roster_import_csv", target=org_id, details={"count": len(rows)})
                return self._send_json(200, {"ok": True, "imported": len(rows), "users": rows})

            # --- Generate Autoinstall YAML ---
            if path == "/api/v1/deploy/autoinstall" and method == "POST":
                if actor["role"] not in {"super_admin", "it_admin"}:
                    return self._send_json(403, {"ok": False, "error": "forbidden"})
                try:
                    yaml_txt = generate_autoinstall(
                        hostname=str(body.get("hostname") or "lab01-pc01"),
                        admin_user=str(body.get("adminUser") or "admin-lab"),
                        ssh_pubkey=str(body.get("sshPubkey") or ""),
                        server_url=str(body.get("serverUrl") or "https://fleet.school.local"),
                        enroll_token=str(body.get("enrollToken") or ""),
                        group_hint=str(body.get("groupSlug") or "lab-01"),
                        student_user=str(body.get("studentUser") or "hocsinh"),
                        apt_cache_url=str(body.get("aptCacheUrl") or ""),
                        allow_ssh_from=body.get("allowSshFrom") or [],
                    )
                    return self._send_json(200, {"ok": True, "yaml": yaml_txt})
                except ValueError as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)})

            return self._send_json(404, {"ok": False, "error": "not_found"})

    return FleetHandler


class ThreadedFleetServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _detect_lan_ipv4_addresses() -> list[str]:
    """Best-effort detection of non-loopback local IPv4 addresses for TLS SAN."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip_s = s.getsockname()[0]
            if ip_s and not ip_s.startswith("127."):
                ips.append(ip_s)
    except OSError:
        pass
    try:
        for res in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_s = str(res[4][0])
            if ip_s and not ip_s.startswith("127.") and ip_s not in ips:
                ips.append(ip_s)
    except OSError:
        pass
    return ips


def init_ca_and_tls(
    out_dir: Path,
    cn: str = "fleet.school.local",
    san_ips: list[str] | None = None,
    auto_lan_ip: bool = False,
) -> dict[str, str]:
    """Generate an internal Root CA and TLS server certificate outside the repo."""
    if not shutil.which("openssl"):
        raise RuntimeError("openssl binary is required for init-ca")
    out_dir.mkdir(parents=True, exist_ok=True)
    ca_key = out_dir / "ca.key"
    ca_crt = out_dir / "ca.crt"
    srv_key = out_dir / "server.key"
    srv_csr = out_dir / "server.csr"
    srv_crt = out_dir / "server.crt"
    ext_cfg = out_dir / "san.ext"

    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-new",
            "-nodes",
            "-newkey",
            "rsa:2048",
            "-keyout",
            str(ca_key),
            "-out",
            str(ca_crt),
            "-days",
            "1825",
            "-subj",
            "/CN=NidoOS Fleet Internal CA",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
            "-addext",
            "subjectKeyIdentifier=hash",
        ],
        check=True,
        capture_output=True,
    )
    os.chmod(ca_key, 0o600)
    unique_ips: list[str] = ["127.0.0.1"]
    cand_ips = list(san_ips or []) + (_detect_lan_ipv4_addresses() if auto_lan_ip else [])
    for raw_ip in cand_ips:
        clean_ip = str(raw_ip or "").strip()
        if not clean_ip:
            continue
        try:
            ipaddress.ip_address(clean_ip)
        except ValueError:
            continue
        if clean_ip not in unique_ips:
            unique_ips.append(clean_ip)

    san_parts = [f"DNS:{cn}", "DNS:localhost"] + [f"IP:{ip_s}" for ip_s in unique_ips]
    ext_cfg.write_text(
        f"subjectAltName={','.join(san_parts)}\n"
        "basicConstraints=CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\n"
        "subjectKeyIdentifier=hash\n"
        "authorityKeyIdentifier=keyid,issuer\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["openssl", "req", "-new", "-nodes", "-newkey", "rsa:2048", "-keyout", str(srv_key), "-out", str(srv_csr), "-subj", f"/CN={cn}"],
        check=True,
        capture_output=True,
    )
    os.chmod(srv_key, 0o600)
    subprocess.run(
        ["openssl", "x509", "-req", "-in", str(srv_csr), "-CA", str(ca_crt), "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(srv_crt), "-days", "825", "-extfile", str(ext_cfg)],
        check=True,
        capture_output=True,
    )
    srv_csr.unlink(missing_ok=True)
    ext_cfg.unlink(missing_ok=True)
    return {"caCert": str(ca_crt), "serverCert": str(srv_crt), "serverKey": str(srv_key)}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="NidoOS Fleet & Lab Control Server CLI")
    p.add_argument("--data-dir", type=Path, default=Path(os.environ.get("NIDO_FLEET_DATA_DIR", "/var/lib/nido-fleet-server")))
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init-db", help="Initialize DB, default org/group, and initial IT Admin account")
    pi.add_argument("--org-name", default="Trường THPT NidoOS")
    pi.add_argument("--org-slug", default="thpt-nido")
    pi.add_argument("--admin-user", default="admin")
    pi.add_argument("--admin-password", default="")
    pi.add_argument("--role", default="it_admin", choices=sorted(VALID_ROLES))

    pu = sub.add_parser("create-user", help="Create IT Admin / Teacher / Auditor account")
    pu.add_argument("--org-id", required=True)
    pu.add_argument("--username", required=True)
    pu.add_argument("--display-name", required=True)
    pu.add_argument("--role", required=True, choices=sorted(VALID_ROLES))
    pu.add_argument("--password", required=True)
    pu.add_argument("--groups", default="", help="Comma-separated group IDs (for teacher scope)")

    pt = sub.add_parser("create-token", help="Create enrollment token for a group")
    pt.add_argument("--org-id", required=True)
    pt.add_argument("--group-id", required=True)
    pt.add_argument("--label", default="lab-rollout")
    pt.add_argument("--max-uses", type=int, default=100)

    pc = sub.add_parser("init-ca", help="Generate internal CA and TLS certificate outside repo")
    pc.add_argument("--out-dir", type=Path, required=True)
    pc.add_argument("--cn", default="fleet.school.local")
    pc.add_argument("--san-ip", default="", help="Comma-separated extra IPv4/IPv6 SANs for server certificate")
    pc.add_argument("--auto-lan-ip", action="store_true", help="Include detected local LAN IPv4 addresses in TLS SAN")

    ps = sub.add_parser("serve", help="Run HTTPS/HTTP Fleet Server & AI Proxy")
    ps.add_argument("--host", default="127.0.0.1")
    ps.add_argument("--port", type=int, default=18443)
    ps.add_argument("--tls-cert", type=Path, default=None, help="TLS server certificate PEM")
    ps.add_argument("--tls-key", type=Path, default=None, help="TLS server private key PEM")
    ps.add_argument("--ca-cert", type=Path, default=None, help="Internal CA certificate PEM to serve via /api/v1/ca.crt and quickConfig")
    ps.add_argument("--public-url", default=os.environ.get("NIDO_FLEET_PUBLIC_URL", ""), help="Public HTTPS base URL for client invite configs")
    ps.add_argument(
        "--behind-tls-proxy",
        action="store_true",
        default=os.environ.get("NIDO_FLEET_BEHIND_TLS_PROXY", "").strip().lower() in ("1", "true", "yes"),
        help="Allow non-loopback HTTP only behind a trusted local/container TLS proxy (Caddy/Nginx)",
    )
    ps.add_argument("--allow-insecure-http", action="store_true", help="Dev only: allow plaintext HTTP on non-loopback interfaces")
    ps.add_argument("--allow-insecure-cookie", action="store_true", help="Dev only: omit Secure attribute on session cookies")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "init-ca":
        extra_ips = [s.strip() for s in str(args.san_ip or "").split(",") if s.strip()]
        res = init_ca_and_tls(args.out_dir, cn=args.cn, san_ips=extra_ips, auto_lan_ip=bool(args.auto_lan_ip))
        print(json.dumps({"ok": True, **res}, indent=2))
        return 0

    behind_tls_proxy = bool(getattr(args, "behind_tls_proxy", False))
    if args.cmd == "serve":
        tls_enabled, tls_err = validate_serve_tls_config(
            args.host,
            args.tls_cert,
            args.tls_key,
            behind_tls_proxy=behind_tls_proxy,
            allow_insecure_http=bool(args.allow_insecure_http),
        )
        if tls_err is not None:
            print(f"ERROR: {tls_err}", file=sys.stderr)
            return 2
    else:
        tls_enabled = bool(getattr(args, "tls_cert", None) and getattr(args, "tls_key", None))

    ca_arg = getattr(args, "ca_cert", None)
    if ca_arg is None and os.environ.get("NIDO_FLEET_CA_CERT"):
        ca_arg = Path(os.environ["NIDO_FLEET_CA_CERT"])
    if ca_arg is None and getattr(args, "tls_cert", None) is not None:
        sibling_ca = Path(args.tls_cert).parent / "ca.crt"
        if sibling_ca.is_file():
            ca_arg = sibling_ca
    app = FleetApp(
        args.data_dir,
        allow_insecure_cookie=bool(getattr(args, "allow_insecure_cookie", False)),
        tls_enabled=tls_enabled,
        behind_tls_proxy=behind_tls_proxy,
        ca_cert_path=ca_arg,
        public_url=str(getattr(args, "public_url", "") or ""),
    )
    if args.cmd == "init-db":
        ids = app.db.bootstrap_defaults(org_name=args.org_name, org_slug=args.org_slug)
        pw = args.admin_password or secrets.token_urlsafe(12)
        if not app.db.query_one("SELECT id FROM users WHERE username = ?", (args.admin_user,)):
            app.create_user(org_id=ids["orgId"], username=args.admin_user, display_name="Quản trị hệ thống", role=args.role, password=pw)
        print(json.dumps({"ok": True, **ids, "adminUser": args.admin_user, "initialPassword": pw if not args.admin_password else "(set)"}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "create-user":
        gids = [g.strip() for g in args.groups.split(",") if g.strip()]
        res = app.create_user(org_id=args.org_id, username=args.username, display_name=args.display_name, role=args.role, password=args.password, allowed_group_ids=gids)
        print(json.dumps({"ok": True, **res}, indent=2))
        return 0

    if args.cmd == "create-token":
        tok = app.create_enrollment_token(org_id=args.org_id, group_id=args.group_id, label=args.label, max_uses=args.max_uses)
        print(json.dumps({"ok": True, **tok}, indent=2))
        return 0

    if args.cmd == "serve":
        srv = ThreadedFleetServer((args.host, args.port), _build_handler_cls(app))
        scheme = "http"
        if args.tls_cert and args.tls_key:
            ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_ctx.load_cert_chain(certfile=str(args.tls_cert), keyfile=str(args.tls_key))
            srv.socket = ssl_ctx.wrap_socket(srv.socket, server_side=True)
            scheme = "https"
        print(f"NidoOS Fleet Server listening on {scheme}://{args.host}:{srv.server_address[1]} (data={args.data_dir})", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
