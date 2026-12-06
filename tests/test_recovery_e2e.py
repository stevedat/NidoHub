#!/usr/bin/env python3
"""End-to-end test suite for Giai doan 2: Nido Recovery CLI, Hub backend, and safety guards."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
RECOVERY_BIN = REPO_ROOT / "packages" / "nido-desktop-settings" / "files" / "usr" / "bin" / "nido-recovery"
HUB_LIB_DIR = REPO_ROOT / "packages" / "nido-hub" / "files" / "usr" / "lib" / "nido-hub"

sys.path.insert(0, str(HUB_LIB_DIR))
import recovery_manager as rm  # noqa: E402


def _run_cli(args: list[str], *, passphrase: str = "") -> tuple[int, dict[str, Any]]:
    cmd = [sys.executable, str(RECOVERY_BIN), *args]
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
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, pass_fds=pass_fds, timeout=60.0)
    finally:
        if r_fd is not None:
            try:
                os.close(r_fd)
            except OSError:
                pass
    payload = json.loads(proc.stdout) if (proc.stdout or "").strip() else {"raw": proc.stderr}
    return proc.returncode, payload


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="nido-recovery-e2e-") as td:
        root = Path(td)
        log_file = root / "recovery.log"

        # 1. Diagnose 4-bucket contract (errors, warnings, passed, notChecked)
        diag_sample = root / "doctor.json"
        diag_sample.write_text(
            json.dumps(
                {
                    "ok": False,
                    "checks": [
                        {"name": "OS Identity", "status": "PASS", "detail": "ok"},
                        {"name": "Swap", "status": "WARN", "detail": "low"},
                        {"name": "Security", "status": "FAIL", "detail": "missing"},
                        {"name": "Hardware Audit", "status": "INFO", "detail": "skipped"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        rc_d, res_d = _run_cli(["diagnose", "--sample-json", str(diag_sample), "--json"])
        assert rc_d == 1 and res_d["ok"] is False
        assert res_d["counts"] == {"errors": 1, "warnings": 1, "passed": 1, "notChecked": 3}, res_d["counts"]

        # 2. Repair-plan & repair-apply guard against removing protected packages
        sim_bad = root / "sim-bad.txt"
        sim_bad.write_text("Conf nidooffice-cli\nRemv nidobox [1.5.17+nido2]\n", encoding="utf-8")
        audit_empty = root / "audit-empty.txt"
        audit_empty.write_text("", encoding="utf-8")
        rc_pbad, res_pbad = _run_cli(["repair-plan", "--sim-output-file", str(sim_bad), "--audit-output-file", str(audit_empty), "--json"])
        assert rc_pbad == 2 and res_pbad["safeToRun"] is False and "nidobox" in res_pbad["blockedProtectedRemovals"], res_pbad
        rc_abad, res_abad = _run_cli(["repair-apply", "--yes", "--log-file", str(log_file), "--sim-output-file", str(sim_bad), "--audit-output-file", str(audit_empty), "--json"])
        assert rc_abad == 2 and res_abad["error"] == "protected_package_removal_blocked"

        sim_ok = root / "sim-ok.txt"
        sim_ok.write_text("Conf nidooffice-cli\nInst libc-extra (1.0)\n", encoding="utf-8")
        rc_pok, res_pok = _run_cli(["repair-plan", "--sim-output-file", str(sim_ok), "--audit-output-file", str(audit_empty), "--json"])
        assert rc_pok == 0 and res_pok["safeToRun"] is True and res_pok["needsAction"] is True
        rc_dry, res_dry = _run_cli(["repair-apply", "--dry-run", "--log-file", str(log_file), "--sim-output-file", str(sim_ok), "--audit-output-file", str(audit_empty), "--json"])
        assert rc_dry == 0 and res_dry["dryRun"] is True

        # 3. Incremental backup + dedup + secret exclusion + insufficient space guard
        home_src = root / "home_src"
        (home_src / "Documents" / "sub").mkdir(parents=True)
        (home_src / "Desktop").mkdir(parents=True)
        (home_src / ".config" / "ubuntu-nido").mkdir(parents=True)
        (home_src / ".config" / "nidobox").mkdir(parents=True)
        (home_src / ".nidoai").mkdir(parents=True)
        (home_src / ".ssh").mkdir(parents=True)
        (home_src / ".gnupg").mkdir(parents=True)
        (home_src / "Documents" / "report.txt").write_text("Quarterly report v1", encoding="utf-8")
        (home_src / "Documents" / "sub" / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        (home_src / "Documents" / "private.pem").write_text("KEY", encoding="utf-8")
        (home_src / ".ssh" / "id_rsa").write_text("SSH_PRIV", encoding="utf-8")
        (home_src / ".gnupg" / "secring.gpg").write_text("GPG_PRIV", encoding="utf-8")
        (home_src / "Desktop" / "shortcut.txt").write_text("On desktop", encoding="utf-8")
        (home_src / ".config" / "nidobox" / "prefs.json").write_text('{"theme":"teal"}', encoding="utf-8")
        (home_src / ".config" / "ubuntu-nido" / "ai-policy.json").write_text('{"schemaVersion":1,"aiEnabled":true}', encoding="utf-8")
        (home_src / ".config" / "ubuntu-nido" / "account-profile.json").write_text('{"email":"demo@nido.test"}', encoding="utf-8")
        (home_src / ".nidoai" / ".env.local").write_text("NIDOAI_ENABLED=1\n", encoding="utf-8")

        dest = root / "dest_bak"
        rc_sp, res_sp = _run_cli(["backup", "--dest", str(dest), "--categories", "documents", "--home", str(home_src), "--max-free-bytes-override", "64", "--log-file", str(log_file), "--json"])
        assert rc_sp == 1 and res_sp["error"] == "insufficient_space"

        rc_np, res_np = _run_cli(["backup", "--dest", str(dest), "--categories", "documents", "--home", str(home_src), "--include-sensitive", "--log-file", str(log_file), "--json"], passphrase="123")
        assert rc_np == 2 and res_np["error"] == "passphrase_required"

        passphrase = "StrongVaultPassword#2026"
        rc_b1, res_b1 = _run_cli(
            ["backup", "--dest", str(dest), "--categories", "documents,desktop,nido_config,app_list", "--home", str(home_src), "--include-sensitive", "--log-file", str(log_file), "--json"],
            passphrase=passphrase,
        )
        assert rc_b1 == 0 and res_b1["ok"] is True and res_b1["vaultIncluded"] is True, res_b1
        snap1 = res_b1["snapshotId"]

        # Modify 1 file & add 1 file -> incremental snapshot #2 reuses unchanged blobs
        (home_src / "Documents" / "report.txt").write_text("Quarterly report v2", encoding="utf-8")
        (home_src / "Documents" / "new_note.txt").write_text("Brand new note", encoding="utf-8")
        rc_b2, res_b2 = _run_cli(
            ["backup", "--dest", str(dest), "--categories", "documents,desktop,nido_config", "--home", str(home_src), "--log-file", str(log_file), "--json"],
        )
        assert rc_b2 == 0 and res_b2["reusedBlobs"] >= 3 and res_b2["newBlobs"] == 2, res_b2
        snap2 = res_b2["snapshotId"]

        # 4. Verify integrity + tampered blob detection + encrypted vault tamper detection
        rc_v1, res_v1 = _run_cli(["backup-verify", "--backup-dir", str(dest / "nido-backup"), "--snapshot", snap1, "--json"], passphrase=passphrase)
        assert rc_v1 == 0 and res_v1["ok"] is True and res_v1["vaultVerified"] is True, res_v1

        rc_vw, res_vw = _run_cli(["backup-verify", "--backup-dir", str(dest / "nido-backup"), "--snapshot", snap1, "--json"], passphrase="WrongPassword!")
        assert rc_vw != 0 and res_vw["vaultError"] == "invalid_passphrase_or_tampered_vault"

        # Tamper 1 byte in encrypted vault on a copied backup dir
        tamper_bak = root / "tamper_bak" / "nido-backup"
        shutil.copytree(dest / "nido-backup", tamper_bak)
        vfile = tamper_bak / "snapshots" / snap1 / "sensitive.vault.enc"
        vbytes = bytearray(vfile.read_bytes())
        vbytes[-1] ^= 0xFF
        vfile.write_bytes(bytes(vbytes))
        rc_vt, res_vt = _run_cli(["backup-verify", "--backup-dir", str(tamper_bak), "--snapshot", snap1, "--json"], passphrase=passphrase)
        assert rc_vt != 0 and res_vt["vaultError"] == "vault_hash_mismatch", res_vt

        # Corrupt 1 blob referenced by snap2 on tamper_bak -> backup-verify catches it deterministically
        snap2_mf = json.loads((tamper_bak / "snapshots" / snap2 / "manifest.json").read_text(encoding="utf-8"))
        target_sha = snap2_mf["files"][0]["sha256"]
        target_blob = tamper_bak / "objects" / target_sha[:2] / target_sha
        target_blob.write_bytes(b"corrupted-zlib-payload")
        rc_cb, res_cb = _run_cli(["backup-verify", "--backup-dir", str(tamper_bak), "--snapshot", snap2, "--json"])
        assert rc_cb != 0 and len(res_cb["corruptedBlobs"]) >= 1, res_cb

        # 5. Path traversal protection on restore
        trav_bak = root / "trav_bak" / "nido-backup"
        shutil.copytree(dest / "nido-backup", trav_bak)
        mf_p = trav_bak / "snapshots" / snap2 / "manifest.json"
        mf_data = json.loads(mf_p.read_text(encoding="utf-8"))
        mf_data["files"][0]["relPath"] = "../../outside.txt"
        mf_p.write_text(json.dumps(mf_data), encoding="utf-8")
        rc_tr, res_tr = _run_cli(
            ["restore", "--backup-dir", str(trav_bak), "--snapshot", snap2, "--target-home", str(root / "home_trav"), "--managed-policy-path", str(root / "no-mpol"), "--ai-disabled-marker", str(root / "no-marker"), "--json"]
        )
        assert rc_tr == 2 and res_tr["error"] == "unsafe_path"

        # 6. Restore + SHA-256 verify on clean personal machine vs locked org machine
        home_clean = root / "home_clean"
        rc_rc, res_rc = _run_cli(
            [
                "restore",
                "--backup-dir", str(dest / "nido-backup"),
                "--snapshot", snap1,
                "--target-home", str(home_clean),
                "--include-sensitive",
                "--verify",
                "--managed-policy-path", str(root / "no-mpol"),
                "--ai-disabled-marker", str(root / "no-marker"),
                "--log-file", str(log_file),
                "--json",
            ],
            passphrase=passphrase,
        )
        assert rc_rc == 0 and res_rc["verifyOk"] is True and res_rc["policyLocked"] is False, res_rc
        assert (home_clean / "Documents" / "report.txt").read_text(encoding="utf-8") == "Quarterly report v1"
        assert (home_clean / ".config" / "nidobox" / "prefs.json").is_file()
        assert (home_clean / ".nidoai" / ".env.local").is_file()
        assert not (home_clean / "Documents" / "private.pem").exists()
        assert not (home_clean / ".ssh").exists()
        assert not (home_clean / ".gnupg").exists()

        # Locked org machine (broken managed policy fail-closed) must protect local ai-policy.json & .env.local
        home_org = root / "home_org"
        (home_org / ".config" / "ubuntu-nido").mkdir(parents=True)
        (home_org / ".nidoai").mkdir(parents=True)
        (home_org / ".config" / "ubuntu-nido" / "ai-policy.json").write_text('{"aiEnabled":false}', encoding="utf-8")
        (home_org / ".nidoai" / ".env.local").write_text("NIDOAI_ENABLED=0\n", encoding="utf-8")
        bad_mpol = root / "bad-managed-policy.json"
        bad_mpol.write_text("{corrupt", encoding="utf-8")
        rc_ro, res_ro = _run_cli(
            [
                "restore",
                "--backup-dir", str(dest / "nido-backup"),
                "--snapshot", snap1,
                "--target-home", str(home_org),
                "--include-sensitive",
                "--verify",
                "--managed-policy-path", str(bad_mpol),
                "--ai-disabled-marker", str(root / "no-marker"),
                "--log-file", str(log_file),
                "--json",
            ],
            passphrase=passphrase,
        )
        assert rc_ro == 0 and res_ro["policyLocked"] is True
        assert ".config/ubuntu-nido/ai-policy.json" in res_ro["skippedPolicyProtected"]
        assert ".nidoai/.env.local" in res_ro["skippedPolicyProtected"]
        assert json.loads((home_org / ".config" / "ubuntu-nido" / "ai-policy.json").read_text())["aiEnabled"] is False
        assert "NIDOAI_ENABLED=0" in (home_org / ".nidoai" / ".env.local").read_text()

        # 7. Hub recovery_manager wrapper integration + history log
        hub_dest = root / "hub_bak"
        hub_res = rm.run_user_backup(
            dest=hub_dest,
            categories=["documents", "nido_config"],
            include_sensitive=True,
            passphrase=passphrase,
            home_dir=home_src,
            log_file=log_file,
            recovery_bin=RECOVERY_BIN,
        )
        assert hub_res["ok"] is True and hub_res["vaultIncluded"] is True
        hub_ver = rm.verify_user_backup(backup_dir=hub_dest, passphrase=passphrase, recovery_bin=RECOVERY_BIN)
        assert hub_ver["ok"] is True and hub_ver["vaultVerified"] is True
        hub_rst = rm.test_restore_backup(
            backup_dir=hub_dest,
            include_sensitive=True,
            passphrase=passphrase,
            verify=True,
            managed_policy_path=root / "no-mpol",
            ai_disabled_marker=root / "no-marker",
            log_file=log_file,
            recovery_bin=RECOVERY_BIN,
        )
        assert hub_rst["ok"] is True and hub_rst["verifyOk"] is True
        hist = rm.load_recovery_history(limit=20, log_file=log_file, recovery_bin=RECOVERY_BIN)
        assert len(hist) >= 5

    print("Nido Recovery E2E passed (diagnose 4-bucket, protected repair block, incremental dedup, OpenSSL vault+HMAC, tamper check, path-traversal guard, org-policy protection & Hub bridge).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
