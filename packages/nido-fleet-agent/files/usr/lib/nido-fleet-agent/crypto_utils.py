"""Cryptographic helpers for NidoOS Fleet Agent (Ed25519 via OpenSSL CLI + SHA-256)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize any JSON-serializable structure deterministically for signing."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def generate_ed25519_keypair(priv_path: Path, pub_path: Path) -> tuple[str, str]:
    """Generate an Ed25519 keypair with 0600 private key and 0644 public key permissions."""
    priv_path.parent.mkdir(parents=True, exist_ok=True)
    pub_path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_priv = tempfile.mkstemp(prefix=".key.", dir=str(priv_path.parent))
    os.close(fd)
    try:
        os.chmod(tmp_priv, 0o600)
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "ED25519", "-out", tmp_priv],
            check=True,
            capture_output=True,
        )
        os.chmod(tmp_priv, 0o600)
        os.replace(tmp_priv, priv_path)
        os.chmod(priv_path, 0o600)
    finally:
        if os.path.exists(tmp_priv):
            os.unlink(tmp_priv)

    fd_pub, tmp_pub = tempfile.mkstemp(prefix=".pub.", dir=str(pub_path.parent))
    os.close(fd_pub)
    try:
        subprocess.run(
            ["openssl", "pkey", "-in", str(priv_path), "-pubout", "-out", tmp_pub],
            check=True,
            capture_output=True,
        )
        os.chmod(tmp_pub, 0o644)
        os.replace(tmp_pub, pub_path)
        os.chmod(pub_path, 0o644)
    finally:
        if os.path.exists(tmp_pub):
            os.unlink(tmp_pub)

    return priv_path.read_text(encoding="utf-8"), pub_path.read_text(encoding="utf-8")


def sign_bytes(priv_path: Path, data: bytes) -> str:
    """Sign raw bytes with an Ed25519 private key PEM and return base64 signature."""
    with tempfile.TemporaryDirectory(prefix="nido-sign-") as td:
        msg_file = Path(td) / "msg.bin"
        sig_file = Path(td) / "sig.bin"
        msg_file.write_bytes(data)
        subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-sign",
                "-inkey",
                str(priv_path),
                "-rawin",
                "-in",
                str(msg_file),
                "-out",
                str(sig_file),
            ],
            check=True,
            capture_output=True,
        )
        return base64.b64encode(sig_file.read_bytes()).decode("ascii")


def verify_signature(pub_pem: str, data: bytes, sig_b64: str) -> bool:
    """Verify a base64 Ed25519 signature using a PEM public key string."""
    if not pub_pem or not sig_b64:
        return False
    try:
        sig_raw = base64.b64decode(sig_b64.encode("ascii"), validate=True)
    except Exception:
        return False
    with tempfile.TemporaryDirectory(prefix="nido-verify-") as td:
        td_path = Path(td)
        pub_file = td_path / "pub.pem"
        msg_file = td_path / "msg.bin"
        sig_file = td_path / "sig.bin"
        pub_file.write_text(pub_pem, encoding="utf-8")
        msg_file.write_bytes(data)
        sig_file.write_bytes(sig_raw)
        proc = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                str(pub_file),
                "-rawin",
                "-in",
                str(msg_file),
                "-sigfile",
                str(sig_file),
            ],
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0


def compute_machine_id_hash(machine_id_path: Path = Path("/etc/machine-id")) -> str:
    """Return a privacy-preserving SHA-256 fingerprint of machine-id."""
    raw = ""
    if machine_id_path.is_file():
        try:
            raw = machine_id_path.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            raw = ""
    if not raw:
        raw = f"uninitialized:{os.uname().nodename}"
    return hashlib.sha256(f"nidoos-fleet-v1:{raw}".encode("utf-8")).hexdigest()
