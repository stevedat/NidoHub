"""Authentication, Ed25519 policy/device crypto, rotating AI tokens & RBAC guards."""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

PBKDF2_ITERATIONS = 310_000
VALID_ROLES = frozenset({"super_admin", "it_admin", "teacher", "auditor"})
REPLAY_WINDOW_SEC = 300


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${base64.b64encode(salt).decode('ascii')}${base64.b64encode(dk).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iters_s, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(dk_b64.encode("ascii"))
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class ServerSigner:
    """Manages Ed25519 policy signing keypair & HMAC-SHA256 rotating AI session secret."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.priv_path = self.data_dir / "server_signing.key"
        self.pub_path = self.data_dir / "server_signing.pub"
        self.hmac_path = self.data_dir / "ai_hmac.secret"
        self._ensure_keys()

    def _ensure_keys(self) -> None:
        if not self.priv_path.is_file() or not self.pub_path.is_file():
            fd, tmp_priv = tempfile.mkstemp(prefix=".srvkey.", dir=str(self.data_dir))
            os.close(fd)
            try:
                subprocess.run(
                    ["openssl", "genpkey", "-algorithm", "ED25519", "-out", tmp_priv],
                    check=True,
                    capture_output=True,
                )
                os.chmod(tmp_priv, 0o600)
                os.replace(tmp_priv, self.priv_path)
            finally:
                if os.path.exists(tmp_priv):
                    os.unlink(tmp_priv)

            subprocess.run(
                ["openssl", "pkey", "-in", str(self.priv_path), "-pubout", "-out", str(self.pub_path)],
                check=True,
                capture_output=True,
            )
            os.chmod(self.pub_path, 0o644)

        self.pub_pem = self.pub_path.read_text(encoding="utf-8")
        self.key_id = hashlib.sha256(self.pub_pem.encode("utf-8")).hexdigest()[:16]

        if not self.hmac_path.is_file():
            fd, tmp_h = tempfile.mkstemp(prefix=".hmac.", dir=str(self.data_dir))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(secrets.token_hex(32) + "\n")
                os.chmod(tmp_h, 0o600)
                os.replace(tmp_h, self.hmac_path)
            finally:
                if os.path.exists(tmp_h):
                    os.unlink(tmp_h)
        self._hmac_key = self.hmac_path.read_text(encoding="utf-8").strip().encode("utf-8")

    def sign_policy_bundle(self, policy_payload: dict[str, Any]) -> dict[str, Any]:
        msg = canonical_json_bytes(policy_payload)
        with tempfile.TemporaryDirectory(prefix="nido-srv-sign-") as td:
            td_p = Path(td)
            m_f = td_p / "m.bin"
            s_f = td_p / "s.bin"
            m_f.write_bytes(msg)
            subprocess.run(
                [
                    "openssl",
                    "pkeyutl",
                    "-sign",
                    "-inkey",
                    str(self.priv_path),
                    "-rawin",
                    "-in",
                    str(m_f),
                    "-out",
                    str(s_f),
                ],
                check=True,
                capture_output=True,
            )
            sig_b64 = base64.b64encode(s_f.read_bytes()).decode("ascii")
        return {
            "schemaVersion": 1,
            "keyId": self.key_id,
            "signedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "payload": policy_payload,
            "signature": sig_b64,
        }

    def issue_ai_session_token(
        self,
        *,
        org_id: str,
        group_id: str,
        device_id: str,
        policy_rev: int,
        ttl_sec: int = 3600,
    ) -> str:
        claims = {
            "org_id": org_id,
            "group_id": group_id,
            "device_id": device_id,
            "policy_rev": int(policy_rev),
            "exp": int(time.time()) + ttl_sec,
        }
        payload_b64 = base64.urlsafe_b64encode(canonical_json_bytes(claims)).decode("ascii").rstrip("=")
        sig = hmac.new(self._hmac_key, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"nidoai_sess_{payload_b64}.{sig}"

    def verify_ai_session_token(self, token: str) -> dict[str, Any] | None:
        raw = token.strip()
        if not raw.startswith("nidoai_sess_") or "." not in raw:
            return None
        body = raw[len("nidoai_sess_") :]
        payload_b64, sig_hex = body.rsplit(".", 1)
        expected = hmac.new(self._hmac_key, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig_hex, expected):
            return None
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        try:
            claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        except Exception:
            return None
        if int(claims.get("exp") or 0) < int(time.time()):
            return None
        return claims


def verify_device_ed25519_signature(pub_pem: str, data: bytes, sig_b64: str) -> bool:
    if not pub_pem or not sig_b64:
        return False
    try:
        sig_raw = base64.b64decode(sig_b64.encode("ascii"), validate=True)
    except Exception:
        return False
    with tempfile.TemporaryDirectory(prefix="nido-dev-ver-") as td:
        td_p = Path(td)
        p_f = td_p / "pub.pem"
        m_f = td_p / "msg.bin"
        s_f = td_p / "sig.bin"
        p_f.write_text(pub_pem, encoding="utf-8")
        m_f.write_bytes(data)
        s_f.write_bytes(sig_raw)
        proc = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                str(p_f),
                "-rawin",
                "-in",
                str(m_f),
                "-sigfile",
                str(s_f),
            ],
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0


class NonceGuard:
    """Thread-safe bounded replay-protection cache."""

    def __init__(self, max_entries: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._seen: dict[str, int] = {}
        self._max = max_entries

    def check_and_record(self, key: str, ts: int) -> bool:
        now = int(time.time())
        if abs(now - ts) > REPLAY_WINDOW_SEC:
            return False
        with self._lock:
            if len(self._seen) >= self._max:
                cutoff = now - REPLAY_WINDOW_SEC
                self._seen = {k: v for k, v in self._seen.items() if v >= cutoff}
            if key in self._seen:
                return False
            self._seen[key] = now
            return True


def can_access_org(actor: dict[str, Any], org_id: str) -> bool:
    if actor["role"] == "super_admin":
        return True
    return actor["org_id"] == org_id


def can_access_group(actor: dict[str, Any], org_id: str, group_id: str, *, write: bool = False) -> bool:
    if not can_access_org(actor, org_id):
        return False
    role = actor["role"]
    if role in {"super_admin", "it_admin"}:
        return True
    if role == "auditor":
        return not write
    if role == "teacher":
        allowed = actor.get("allowed_group_ids") or []
        return group_id in allowed
    return False
