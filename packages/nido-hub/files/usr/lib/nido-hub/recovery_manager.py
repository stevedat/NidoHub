"""Thin NidoHub bridge to standalone `/usr/bin/nido-recovery` diagnostics & backup engine."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from i18n import tx


def _default_user_log_file() -> Path:
    state_base = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state"))
    return state_base / "nido-recovery" / "repair.log"


def resolve_recovery_bin(explicit: Path | str | None = None) -> Path | None:
    if explicit is not None:
        p = Path(explicit)
        return p if p.is_file() else None
    env_bin = (os.environ.get("NIDO_RECOVERY_BIN") or "").strip()
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return p
    here = Path(__file__).resolve()
    cands: list[Path] = [
        Path(shutil.which("nido-recovery") or "/nonexistent"),
    ]
    if len(here.parents) > 2:
        cands.append(here.parents[2] / "bin" / "nido-recovery")
    cands.append(Path("/usr/bin/nido-recovery"))
    for parent in here.parents:
        cands.append(parent / "nido-desktop-settings" / "files" / "usr" / "bin" / "nido-recovery")
        cands.append(parent / "packages" / "nido-desktop-settings" / "files" / "usr" / "bin" / "nido-recovery")
    for cand in cands:
        if cand.is_file():
            return cand
    return None


def _run_recovery_cmd(
    args: list[str],
    *,
    passphrase: str = "",
    recovery_bin: Path | str | None = None,
    timeout: float = 90.0,
) -> tuple[int, dict[str, Any]]:
    bin_path = resolve_recovery_bin(recovery_bin)
    if bin_path is None:
        return 127, {
            "ok": False,
            "error": "missing_recovery_tool",
            "message": tx(
                "Chưa tìm thấy công cụ kiểm tra và khôi phục trên máy.",
                "System check and recovery tool was not found.",
            ),
        }

    cmd = [sys.executable, str(bin_path), *args]
    pass_fds: tuple[int, ...] = ()
    r_fd: int | None = None
    if passphrase:
        r_fd, w_fd = os.pipe()
        os.set_inheritable(r_fd, True)
        os.write(w_fd, (passphrase + "\n").encode("utf-8"))
        os.close(w_fd)
        cmd.extend(["--passphrase-fd", str(r_fd)])
        pass_fds = (r_fd,)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            pass_fds=pass_fds,
            timeout=timeout,
        )
    finally:
        if r_fd is not None:
            try:
                os.close(r_fd)
            except OSError:
                pass

    raw = (proc.stdout or "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return proc.returncode, parsed
        except ValueError:
            pass
    err_txt = (proc.stderr or raw or f"exit {proc.returncode}").strip()[:240]
    return proc.returncode, {"ok": proc.returncode == 0, "message": err_txt}


def run_machine_diagnose(
    *,
    online: bool = False,
    recovery_bin: Path | str | None = None,
    sample_json: Path | None = None,
) -> dict[str, Any]:
    args = ["diagnose", "--json"]
    if online:
        args.append("--online")
    if sample_json is not None:
        args.extend(["--sample-json", str(sample_json)])
    _rc, data = _run_recovery_cmd(args, recovery_bin=recovery_bin, timeout=60.0)
    return data


def preview_repair_plan(
    *,
    recovery_bin: Path | str | None = None,
    sim_output_file: Path | None = None,
    audit_output_file: Path | None = None,
) -> dict[str, Any]:
    args = ["repair-plan", "--json"]
    if sim_output_file is not None:
        args.extend(["--sim-output-file", str(sim_output_file)])
    if audit_output_file is not None:
        args.extend(["--audit-output-file", str(audit_output_file)])
    _rc, data = _run_recovery_cmd(args, recovery_bin=recovery_bin, timeout=45.0)
    return data


def record_recovery_event(
    action: str,
    ok: bool,
    summary: str,
    *,
    details: dict[str, Any] | None = None,
    log_file: Path | None = None,
) -> None:
    target = log_file or _default_user_log_file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestampUtc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "action": str(action),
            "ok": bool(ok),
            "summary": str(summary),
            "details": details or {},
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def load_recovery_history(
    *,
    limit: int = 12,
    log_file: Path | None = None,
    recovery_bin: Path | str | None = None,
) -> list[dict[str, Any]]:
    target = log_file or _default_user_log_file()
    rc, data = _run_recovery_cmd(
        ["history", "--log-file", str(target), "--limit", str(max(1, limit)), "--json"],
        recovery_bin=recovery_bin,
        timeout=15.0,
    )
    if rc == 0 and isinstance(data.get("entries"), list):
        return list(data["entries"])
    return []


def run_user_backup(
    *,
    dest: Path,
    categories: list[str],
    include_sensitive: bool = False,
    encrypt_all: bool = False,
    passphrase: str = "",
    dry_run: bool = False,
    home_dir: Path | None = None,
    log_file: Path | None = None,
    recovery_bin: Path | str | None = None,
) -> dict[str, Any]:
    cats_csv = ",".join(c.strip() for c in categories if c.strip()) or "documents,nido_config,app_list"
    args = [
        "backup",
        "--dest",
        str(dest),
        "--categories",
        cats_csv,
        "--home",
        str(home_dir or Path.home()),
        "--log-file",
        str(log_file or _default_user_log_file()),
        "--json",
    ]
    if include_sensitive:
        args.append("--include-sensitive")
    if encrypt_all:
        args.append("--encrypt-all")
    if dry_run:
        args.append("--dry-run")
    _rc, data = _run_recovery_cmd(
        args,
        passphrase=passphrase if (include_sensitive or encrypt_all or passphrase) else "",
        recovery_bin=recovery_bin,
        timeout=300.0,
    )
    return data


def verify_user_backup(
    *,
    backup_dir: Path,
    passphrase: str = "",
    recovery_bin: Path | str | None = None,
) -> dict[str, Any]:
    args = ["backup-verify", "--backup-dir", str(backup_dir), "--snapshot", "latest", "--json"]
    _rc, data = _run_recovery_cmd(args, passphrase=passphrase, recovery_bin=recovery_bin, timeout=120.0)
    return data


def test_restore_backup(
    *,
    backup_dir: Path,
    include_sensitive: bool = False,
    passphrase: str = "",
    dry_run: bool = False,
    verify: bool = True,
    conflict_mode: str = "error",
    overwrite: bool = False,
    target_home: Path | None = None,
    managed_policy_path: Path | None = None,
    ai_disabled_marker: Path | None = None,
    log_file: Path | None = None,
    recovery_bin: Path | str | None = None,
) -> dict[str, Any]:
    def _exec(dst: Path) -> dict[str, Any]:
        args = [
            "restore",
            "--backup-dir",
            str(backup_dir),
            "--snapshot",
            "latest",
            "--target-home",
            str(dst),
            "--conflict-mode",
            "overwrite" if overwrite else conflict_mode,
            "--log-file",
            str(log_file or _default_user_log_file()),
            "--json",
        ]
        if include_sensitive:
            args.append("--include-sensitive")
        if dry_run:
            args.append("--dry-run")
        if verify and not dry_run:
            args.append("--verify")
        if managed_policy_path is not None:
            args.extend(["--managed-policy-path", str(managed_policy_path)])
        if ai_disabled_marker is not None:
            args.extend(["--ai-disabled-marker", str(ai_disabled_marker)])
        _rc, data = _run_recovery_cmd(
            args,
            passphrase=passphrase,
            recovery_bin=recovery_bin,
            timeout=300.0,
        )
        return data

    if target_home is not None:
        return _exec(target_home)
    with tempfile.TemporaryDirectory(prefix="nido-restore-test-") as td:
        return _exec(Path(td))
