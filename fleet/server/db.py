"""SQLite (WAL + FK) storage backend for NidoOS Multi-Tenant & On-Prem Fleet Server."""

from __future__ import annotations

import datetime
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS organizations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    deployment_mode TEXT NOT NULL DEFAULT 'on-prem',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sites (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS groups (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    site_id TEXT REFERENCES sites(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    ring TEXT NOT NULL DEFAULT 'lab',
    policy_json TEXT NOT NULL,
    policy_revision INTEGER NOT NULL DEFAULT 1,
    exam_mode_active INTEGER NOT NULL DEFAULT 0,
    exam_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(org_id, slug)
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL, -- super_admin | it_admin | teacher | auditor
    allowed_group_ids_json TEXT NOT NULL DEFAULT '[]',
    password_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    org_id TEXT NOT NULL,
    role TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS enrollment_tokens (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    group_id TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    token_prefix TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    max_uses INTEGER NOT NULL DEFAULT 100,
    uses_count INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    group_id TEXT NOT NULL REFERENCES groups(id) ON DELETE RESTRICT,
    hostname TEXT NOT NULL,
    arch TEXT NOT NULL DEFAULT '',
    os_version TEXT NOT NULL DEFAULT '',
    machine_id_hash TEXT NOT NULL DEFAULT '',
    public_key_pem TEXT NOT NULL,
    policy_revision_applied INTEGER NOT NULL DEFAULT 0,
    exam_mode_applied INTEGER NOT NULL DEFAULT 0,
    compliance_ok INTEGER NOT NULL DEFAULT 1,
    cpu_cores INTEGER NOT NULL DEFAULT 0,
    ram_total_mb INTEGER NOT NULL DEFAULT 0,
    ram_available_mb INTEGER NOT NULL DEFAULT 0,
    disk_total_gb REAL NOT NULL DEFAULT 0,
    disk_free_gb REAL NOT NULL DEFAULT 0,
    uptime_sec INTEGER NOT NULL DEFAULT 0,
    packages_json TEXT NOT NULL DEFAULT '{}',
    inventory_json TEXT NOT NULL DEFAULT '{}',
    ring TEXT NOT NULL DEFAULT 'lab',
    last_seen_at TEXT NOT NULL,
    enrolled_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS commands (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    args_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending', -- pending | succeeded | failed
    output TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    completed_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS rollouts (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    group_id TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    packages_json TEXT NOT NULL,
    current_ring TEXT NOT NULL DEFAULT 'canary', -- canary | lab | all
    status TEXT NOT NULL DEFAULT 'running', -- running | halted | completed
    failure_threshold REAL NOT NULL DEFAULT 0.25,
    canary_count INTEGER NOT NULL DEFAULT 0,
    canary_failed INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roster_users (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL,
    class_group TEXT NOT NULL,
    quota_mb INTEGER NOT NULL DEFAULT 0,
    action TEXT NOT NULL DEFAULT 'create',
    updated_at TEXT NOT NULL,
    UNIQUE(org_id, username)
);

CREATE TABLE IF NOT EXISTS ai_usage_logs (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    local_user TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL,
    status TEXT NOT NULL,
    prompt_chars INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    reserved_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_microusd INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    actor_user_id TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def default_group_policy(org_id: str, org_name: str, site_id: str, group_slug: str) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "managed": True,
        "orgId": org_id,
        "orgName": org_name,
        "siteId": site_id,
        "fleetGroup": group_slug,
        "policyRevision": 1,
        "skipOnboarding": True,
        "ai": {
            "mode": "disabled",
            "proxyUrl": "",
            "tokenFile": "/run/ubuntu-nido/fleet/ai-session.token",
            "defaultModel": "nido-edu-default",
            "maxPromptChars": 16000,
            "maxCompletionTokens": 1024,
            "perMinuteDeviceQuota": 10,
            "hourlyDeviceQuota": 25,
            "dailyDeviceQuota": 100,
            "dailyTokenQuota": 200000,
            "dailyCostMicroUsdQuota": 500000,
            "systemPrompt": "Bạn là trợ lý sư phạm NidoOS cho phòng máy học sinh: hướng dẫn từng bước ngắn gọn, không làm hộ bài kiểm tra.",
            "blockedTerms": [],
        },
        "hubLocks": {
            "lockAiSettings": True,
            "lockAppStore": True,
            "lockAutomations": True,
            "lockTelemetry": True,
        },
        "telemetry": {"mode": "disabled"},
        "network": {
            "profile": "lab",
            "allowSshFrom": [],
            "examAllowTcp": [],
            "examAllowUdp": [],
        },
        "usbStorage": "read-only",
        "dconf": {"lockDesktop": True, "labLite": True},
        "sessionReset": {
            "enabled": True,
            "mode": "boot",
            "users": ["hocsinh"],
            "preserveDirs": [],
            "goldenDir": "/var/lib/nido-edu/skel-golden",
        },
        "examMode": {"active": False, "reason": "", "updatedAt": now_iso()},
        "apt": {"cacheUrl": "", "ensurePresent": [], "ensureAbsent": []},
        "updatedAt": now_iso(),
    }


class FleetDB:
    """Thread-safe SQLite repository wrapper (one short-lived connection per operation)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(SCHEMA_SQL)
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(ai_usage_logs)").fetchall()}
            migrations = {
                "local_user": "TEXT NOT NULL DEFAULT ''",
                "prompt_tokens": "INTEGER NOT NULL DEFAULT 0",
                "completion_tokens": "INTEGER NOT NULL DEFAULT 0",
                "total_tokens": "INTEGER NOT NULL DEFAULT 0",
                "reserved_tokens": "INTEGER NOT NULL DEFAULT 0",
                "estimated_cost_microusd": "INTEGER NOT NULL DEFAULT 0",
            }
            for col_name, col_def in migrations.items():
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE ai_usage_logs ADD COLUMN {col_name} {col_def}")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_usage_device_time ON ai_usage_logs(device_id, created_at)"
            )
        finally:
            conn.close()

    def bootstrap_defaults(
        self,
        *,
        org_name: str = "Trường THPT NidoOS",
        org_slug: str = "thpt-nido",
        group_name: str = "Phòng Tin học 01",
        group_slug: str = "lab-01",
        deployment_mode: str = "on-prem",
    ) -> dict[str, str]:
        """Idempotently ensure default organization, site, and lab group exist."""
        existing = self.query_one("SELECT id FROM organizations WHERE slug = ?", (org_slug,))
        if existing:
            grp = self.query_one("SELECT id FROM groups WHERE org_id = ? LIMIT 1", (existing["id"],))
            site = self.query_one("SELECT id FROM sites WHERE org_id = ? LIMIT 1", (existing["id"],))
            return {
                "orgId": existing["id"],
                "siteId": site["id"] if site else "",
                "groupId": grp["id"] if grp else "",
            }

        org_id = f"org_{uuid.uuid4().hex[:10]}"
        site_id = f"site_{uuid.uuid4().hex[:10]}"
        grp_id = f"grp_{uuid.uuid4().hex[:10]}"
        ts = now_iso()
        pol = default_group_policy(org_id, org_name, site_id, group_slug)
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO organizations (id, name, slug, deployment_mode, created_at) VALUES (?, ?, ?, ?, ?)",
                (org_id, org_name, org_slug, deployment_mode, ts),
            )
            conn.execute(
                "INSERT INTO sites (id, org_id, name, created_at) VALUES (?, ?, ?, ?)",
                (site_id, org_id, "Cơ sở chính", ts),
            )
            conn.execute(
                """
                INSERT INTO groups (id, org_id, site_id, name, slug, ring, policy_json, policy_revision, exam_mode_active, exam_reason, updated_at)
                VALUES (?, ?, ?, ?, ?, 'lab', ?, 1, 0, '', ?)
                """,
                (grp_id, org_id, site_id, group_name, group_slug, json.dumps(pol, ensure_ascii=False), ts),
            )
        return {"orgId": org_id, "siteId": site_id, "groupId": grp_id}

    def record_audit(
        self,
        *,
        org_id: str,
        actor_user_id: str,
        actor_name: str,
        action: str,
        target: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.tx() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (id, org_id, actor_user_id, actor_name, action, target, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"aud_{uuid.uuid4().hex[:12]}",
                    org_id,
                    actor_user_id,
                    actor_name,
                    action,
                    target,
                    json.dumps(details or {}, ensure_ascii=False),
                    now_iso(),
                ),
            )
