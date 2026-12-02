#!/usr/bin/env python3
"""Bulk User Provisioning CLI & Library (CSV Validation, Idempotent Batch & RFC 2849 LDIF).

Required CSV columns:
    username,full_name,role,class_group,quota_mb,action
    role   : student | teacher | staff | lab_admin
    action : create | update | disable | delete
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import re
import shlex
from pathlib import Path
from typing import Any

REQUIRED_COLUMNS = ("username", "full_name", "role", "class_group", "quota_mb", "action")
VALID_ROLES = frozenset({"student", "teacher", "staff", "lab_admin"})
VALID_ACTIONS = frozenset({"create", "update", "disable", "delete"})
SAFE_USERNAME_RE = re.compile(r"^[a-z][a-z0-9._-]{1,30}$")
SAFE_GROUP_RE = re.compile(r"^[A-Za-z0-9._-]{1,48}$")
RESERVED_ACCOUNTS = frozenset(
    {
        "root",
        "admin",
        "sudo",
        "daemon",
        "bin",
        "sys",
        "sync",
        "nobody",
        "gdm",
        "messagebus",
        "sshd",
    }
)


def validate_and_parse_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse and strictly validate roster CSV content."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("Empty CSV header.")
    missing = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
    if missing:
        raise ValueError(f"Missing required CSV columns: {', '.join(missing)}")

    rows: list[dict[str, Any]] = []
    seen_users: set[str] = set()
    for idx, raw in enumerate(reader, start=2):
        uname = (raw.get("username") or "").strip().lower()
        if not SAFE_USERNAME_RE.match(uname):
            raise ValueError(f"Line {idx}: unsafe username {uname!r} (allowed: ^[a-z][a-z0-9._-]{{1,30}}$)")
        if uname in RESERVED_ACCOUNTS or uname.startswith("systemd-"):
            raise ValueError(f"Line {idx}: reserved system username rejected: {uname!r}")
        if uname in seen_users:
            raise ValueError(f"Line {idx}: duplicate username in CSV: {uname!r}")
        seen_users.add(uname)

        full_name = (raw.get("full_name") or "").strip().replace("\r", " ").replace("\n", " ")
        if not full_name:
            raise ValueError(f"Line {idx}: full_name is required for {uname!r}")

        role = (raw.get("role") or "student").strip().lower()
        if role not in VALID_ROLES:
            raise ValueError(f"Line {idx}: invalid role {role!r} (expected {sorted(VALID_ROLES)})")

        class_group = (raw.get("class_group") or "default").strip()
        if not SAFE_GROUP_RE.match(class_group):
            raise ValueError(f"Line {idx}: unsafe class_group {class_group!r}")

        try:
            quota_mb = int((raw.get("quota_mb") or "0").strip() or "0")
        except ValueError as exc:
            raise ValueError(f"Line {idx}: invalid integer quota_mb") from exc
        if quota_mb < 0 or quota_mb > 1_048_576:
            raise ValueError(f"Line {idx}: quota_mb out of range (0..1048576): {quota_mb}")

        action = (raw.get("action") or "create").strip().lower()
        if action not in VALID_ACTIONS:
            raise ValueError(f"Line {idx}: invalid action {action!r} (expected {sorted(VALID_ACTIONS)})")

        rows.append(
            {
                "username": uname,
                "fullName": full_name,
                "role": role,
                "classGroup": class_group,
                "quotaMb": quota_mb,
                "action": action,
            }
        )
    return rows


def _ldif_attr(name: str, value: str) -> str:
    """Format an RFC 2849 LDIF attribute line safely (base64 when non-ASCII or unsafe lead)."""
    needs_b64 = (
        not value
        or value[0] in (" ", ":", "<")
        or any(ord(ch) < 32 or ord(ch) > 126 for ch in value)
    )
    if needs_b64:
        b64 = base64.b64encode(value.encode("utf-8")).decode("ascii")
        return f"{name}:: {b64}"
    return f"{name}: {value}"


def _escape_dn_value(val: str) -> str:
    """Escape RFC 4514 special characters in a DN RDN value."""
    out = []
    for i, ch in enumerate(val):
        if ch in '\\",=+<>#;' or (i == 0 and ch == " ") or (i == len(val) - 1 and ch == " "):
            out.append("\\" + ch)
        elif ch == "\0":
            out.append("\\00")
        else:
            out.append(ch)
    return "".join(out)


def render_ldif(rows: list[dict[str, Any]], base_dn: str = "dc=school,dc=vn", uid_start: int = 10000) -> str:
    """Render validated roster entries as RFC 2849 LDIF records."""
    base_clean = base_dn.strip()
    blocks: list[str] = ["# NidoOS Fleet Bulk User Provisioning (RFC 2849 LDIF)"]
    groups_seen: set[str] = set()

    for idx, r in enumerate(rows):
        grp = r["classGroup"]
        if grp not in groups_seen:
            groups_seen.add(grp)
            gid = uid_start + idx
            grp_dn = f"cn={_escape_dn_value(grp)},ou=Groups,{base_clean}"
            blocks.append(
                "\n".join(
                    [
                        _ldif_attr("dn", grp_dn),
                        "changetype: add",
                        "objectClass: top",
                        "objectClass: posixGroup",
                        _ldif_attr("cn", grp),
                        f"gidNumber: {gid}",
                    ]
                )
            )

        uname = r["username"]
        uid_num = uid_start + 1000 + idx
        user_dn = f"uid={_escape_dn_value(uname)},ou=People,{base_clean}"
        action = r["action"]
        if action == "delete":
            blocks.append("\n".join([_ldif_attr("dn", user_dn), "changetype: delete"]))
        elif action == "disable":
            blocks.append(
                "\n".join(
                    [
                        _ldif_attr("dn", user_dn),
                        "changetype: modify",
                        "replace: loginShell",
                        "loginShell: /usr/sbin/nologin",
                    ]
                )
            )
        elif action == "update":
            blocks.append(
                "\n".join(
                    [
                        _ldif_attr("dn", user_dn),
                        "changetype: modify",
                        "replace: displayName",
                        _ldif_attr("displayName", r["fullName"]),
                        "-",
                        "replace: departmentNumber",
                        _ldif_attr("departmentNumber", r["classGroup"]),
                    ]
                )
            )
        else:
            blocks.append(
                "\n".join(
                    [
                        _ldif_attr("dn", user_dn),
                        "changetype: add",
                        "objectClass: top",
                        "objectClass: inetOrgPerson",
                        "objectClass: posixAccount",
                        _ldif_attr("uid", uname),
                        _ldif_attr("cn", r["fullName"]),
                        _ldif_attr("sn", r["fullName"].split()[-1]),
                        _ldif_attr("displayName", r["fullName"]),
                        _ldif_attr("departmentNumber", r["classGroup"]),
                        _ldif_attr("employeeType", r["role"]),
                        f"uidNumber: {uid_num}",
                        f"gidNumber: {uid_start}",
                        _ldif_attr("homeDirectory", f"/home/{uname}"),
                        "loginShell: /bin/bash",
                    ]
                )
            )

    return "\n\n".join(blocks) + "\n"


def render_local_batch_script(rows: list[dict[str, Any]]) -> str:
    """Render an idempotent local provisioning bash script (no secrets included)."""
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "# Generated idempotent user provisioning batch",
    ]
    for r in rows:
        u = shlex.quote(r["username"])
        grp = shlex.quote(r["classGroup"])
        fn = shlex.quote(r["fullName"])
        act = r["action"]
        lines.append(f"getent group {grp} >/dev/null 2>&1 || groupadd {grp}")
        if act in {"create", "update"}:
            lines.append(
                f"if ! id -u {u} >/dev/null 2>&1; then useradd -m -s /bin/bash -g {grp} -c {fn} {u}; passwd -l {u}; else usermod -g {grp} -c {fn} {u}; fi"
            )
            if r["quotaMb"] > 0:
                kb = r["quotaMb"] * 1024
                lines.append(f"command -v setquota >/dev/null 2>&1 && setquota -u {u} {kb} {kb} 0 0 / || true")
        elif act == "disable":
            lines.append(f"id -u {u} >/dev/null 2>&1 && usermod -L -s /usr/sbin/nologin {u} || true")
        elif act == "delete":
            lines.append(f"id -u {u} >/dev/null 2>&1 && userdel {u} || true")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="NidoOS Fleet Bulk User Provisioning CLI")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("import-csv", help="Validate CSV and output dry-run JSON, local script, or RFC 2849 LDIF")
    pi.add_argument("--csv", type=Path, required=True)
    pi.add_argument("--mode", choices=("dry-run", "local", "ldif"), default="dry-run")
    pi.add_argument("--base-dn", default="dc=school,dc=vn")
    pi.add_argument("--out", type=Path, default=None)

    args = p.parse_args(argv)
    if args.cmd == "import-csv":
        rows = validate_and_parse_csv(args.csv.read_text(encoding="utf-8"))
        if args.mode == "ldif":
            rendered = render_ldif(rows, base_dn=args.base_dn)
        elif args.mode == "local":
            rendered = render_local_batch_script(rows)
        else:
            rendered = json.dumps({"ok": True, "count": len(rows), "users": rows}, ensure_ascii=False, indent=2) + "\n"

        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered, encoding="utf-8")
            print(json.dumps({"ok": True, "mode": args.mode, "count": len(rows), "out": str(args.out)}))
        else:
            print(rendered, end="")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
