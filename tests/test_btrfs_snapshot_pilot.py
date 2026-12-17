#!/usr/bin/env python3
"""End-to-end verification of Stage 3 experimental Btrfs snapshot & rollback pilot."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT_BIN = ROOT_DIR / "packages/nido-desktop-settings/files/usr/bin/nido-snapshot"
DEFAULT_HOOK_BIN = ROOT_DIR / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-apt-pre-snapshot"
DEFAULT_APT_CONF = ROOT_DIR / "packages/nido-desktop-settings/files/etc/apt/apt.conf.d/80-nidoos-btrfs-snapshot"
DEFAULT_CONF_EXAMPLE = ROOT_DIR / "packages/nido-desktop-settings/files/etc/ubuntu-nido/snapshot.conf.example"


def load_snapshot_module(bin_path: Path):
    loader = importlib.machinery.SourceFileLoader("nido_snapshot", str(bin_path))
    spec = importlib.util.spec_from_loader("nido_snapshot", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["nido_snapshot"] = mod
    loader.exec_module(mod)
    return mod


def _make_mock_apt(script_path: Path, apt_lists_dir: Path) -> None:
    body = (
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        f"lists_dir = Path({repr(str(apt_lists_dir))})\n"
        "if args and args[0] == 'clean':\n"
        "    sys.exit(0)\n"
        "if args and args[0] == 'update':\n"
        "    lists_dir.mkdir(parents=True, exist_ok=True)\n"
        "    for p in lists_dir.glob('*InRelease'):\n"
        "        p.write_text('Origin: Ubuntu\\nValid-Until: Tue, 01 Jan 2036 00:00:00 +0000\\n', encoding='utf-8')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(body, encoding="utf-8")
    os.chmod(script_path, 0o755)


def test_config_and_hook_files_present() -> None:
    snap_bin = Path(os.environ.get("NIDO_TEST_SNAPSHOT_BIN", str(DEFAULT_SNAPSHOT_BIN)))
    hook_bin = Path(os.environ.get("NIDO_TEST_HOOK_BIN", str(DEFAULT_HOOK_BIN)))
    apt_conf = Path(os.environ.get("NIDO_TEST_APT_CONF", str(DEFAULT_APT_CONF)))
    conf_ex = Path(os.environ.get("NIDO_TEST_CONF_EXAMPLE", str(DEFAULT_CONF_EXAMPLE)))

    assert snap_bin.is_file() and os.access(snap_bin, os.X_OK), f"Missing executable {snap_bin}"
    assert hook_bin.is_file() and os.access(hook_bin, os.X_OK), f"Missing executable {hook_bin}"
    assert apt_conf.is_file(), f"Missing APT hook config {apt_conf}"
    assert conf_ex.is_file(), f"Missing example config {conf_ex}"

    apt_txt = apt_conf.read_text(encoding="utf-8")
    assert "DPkg::Pre-Invoke" in apt_txt and "nido-apt-pre-snapshot" in apt_txt
    ex_txt = conf_ex.read_text(encoding="utf-8")
    assert "\nENABLED=0\n" in ex_txt
    assert "MAX_SNAPSHOTS=5" in ex_txt
    assert "MIN_FREE_PERCENT=20" in ex_txt
    assert "MIN_FREE_GIB=4" in ex_txt


def test_ext4_and_flat_btrfs_safety() -> None:
    snap_bin = Path(os.environ.get("NIDO_TEST_SNAPSHOT_BIN", str(DEFAULT_SNAPSHOT_BIN)))
    hook_bin = Path(os.environ.get("NIDO_TEST_HOOK_BIN", str(DEFAULT_HOOK_BIN)))
    mod = load_snapshot_module(snap_bin)

    with tempfile.TemporaryDirectory(prefix="nido-snap-ext4-") as td:
        root = Path(td)
        conf = root / "etc/ubuntu-nido/snapshot.conf"
        ext4_mounts = root / "mounts.ext4"
        ext4_mounts.write_text("/dev/nvme0n1p2 / ext4 rw,relatime 0 0\n", encoding="utf-8")

        mock_btrfs = root / "mock-btrfs"
        mod._make_mock_btrfs_script(mock_btrfs, mode="success")

        # 1. Status cleanly marks ext4 untouched & unsupported
        rc, st = mod.cmd_status(
            config_path=conf,
            mounts_file=ext4_mounts,
            snapshots_dir_override=str(root / "snaps"),
            state_dir=root / "state",
            root_mount=root,
            btrfs_bin=str(mock_btrfs),
            statvfs_override=(30 * 1024**3, 60 * 1024**3),
        )
        assert rc == 0 and st["ext4Untouched"] is True and st["supported"] is False and st["enabled"] is False

        # 2. Shell APT hook with missing config exits 0 immediately
        env_hook = dict(os.environ, NIDO_SNAPSHOT_CONF=str(conf), NIDO_SNAPSHOT_BIN=str(snap_bin))
        res_missing = subprocess.run([str(hook_bin)], env=env_hook, capture_output=True, text=True, check=False)
        assert res_missing.returncode == 0, res_missing.stderr

        # 3. Even if admin manually writes ENABLED=1 on ext4, create --from-apt-hook exits 0 safely without touching FS
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text("ENABLED=1\nMIN_FREE_PERCENT=20\nMIN_FREE_GIB=4\n", encoding="utf-8")
        rc, noop = mod.cmd_create(
            config_path=conf,
            mounts_file=ext4_mounts,
            snapshots_dir_override=str(root / "snaps"),
            log_dir=root / "log",
            root_mount=root,
            btrfs_bin=str(mock_btrfs),
            reason="pre-upgrade",
            label=None,
            pinned=False,
            from_apt_hook=True,
            dry_run=False,
            statvfs_override=(30 * 1024**3, 60 * 1024**3),
            require_root=False,
        )
        assert rc == 0 and noop["status"] == "noop_non_btrfs" and noop["ext4Untouched"] is True

        # 4. Flat Btrfs without separate @home or @snapshots MUST be rejected by enable & create
        flat_btrfs = root / "mounts.flat-btrfs"
        flat_btrfs.write_text("/dev/nvme0n1p2 / btrfs rw,subvol=/@ 0 0\n", encoding="utf-8")
        rc, en_flat = mod.cmd_enable(
            config_path=conf,
            mounts_file=flat_btrfs,
            snapshots_dir_override=str(root / "snaps"),
            btrfs_bin=str(mock_btrfs),
            yes=True,
            dry_run=False,
            require_root=False,
        )
        assert rc == 2 and en_flat["error"] == "unsupported_filesystem_or_layout"
        assert "home_not_separate_from_root_subvol" in en_flat["topology"]["layoutErrors"]
        assert "snapshots_not_separate_from_root_subvol" in en_flat["topology"]["layoutErrors"]


def test_btrfs_retention_headroom_and_strict_hook() -> None:
    snap_bin = Path(os.environ.get("NIDO_TEST_SNAPSHOT_BIN", str(DEFAULT_SNAPSHOT_BIN)))
    hook_bin = Path(os.environ.get("NIDO_TEST_HOOK_BIN", str(DEFAULT_HOOK_BIN)))
    mod = load_snapshot_module(snap_bin)

    with tempfile.TemporaryDirectory(prefix="nido-snap-ret-") as td:
        root = Path(td)
        top = root / "top"
        at_root = top / "@"
        at_home = top / "@home"
        at_snaps = top / "@snapshots"
        at_logs = top / "@var_log"
        for d in (at_root / "etc", at_root / "var/lib/dpkg", at_home / "dat/Documents", at_snaps, at_logs):
            d.mkdir(parents=True, exist_ok=True)
        (at_root / "var/lib/dpkg/status").write_text("Package: nido-desktop\n", encoding="utf-8")
        (at_home / "dat/Documents/contract.md").write_text("do not touch\n", encoding="utf-8")

        conf = root / "etc/ubuntu-nido/snapshot.conf"
        mounts = root / "mounts.btrfs"
        mounts.write_text(
            "/dev/vda2 / btrfs rw,subvol=/@ 0 0\n"
            "/dev/vda2 /home btrfs rw,subvol=/@home 0 0\n"
            f"/dev/vda2 {at_snaps} btrfs rw,subvol=/@snapshots 0 0\n"
            "/dev/vda2 /var/log btrfs rw,subvol=/@var_log 0 0\n"
            "/dev/vda2 /var/cache btrfs rw,subvol=/@var_cache 0 0\n",
            encoding="utf-8",
        )
        mock_btrfs = root / "mock-btrfs"
        mod._make_mock_btrfs_script(mock_btrfs, mode="success")

        rc, _ = mod.cmd_enable(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            btrfs_bin=str(mock_btrfs),
            yes=True,
            dry_run=False,
            require_root=False,
        )
        assert rc == 0

        # Clamp test: attempt unsafe 1% and 0.1 GiB in config -> clamped to 10% and 1.0 GiB
        conf.write_text("ENABLED=1\nMAX_SNAPSHOTS=5\nMIN_FREE_PERCENT=1\nMIN_FREE_GIB=0.1\n", encoding="utf-8")
        clamped = mod.load_config(conf)
        assert clamped["minFreePercent"] == 10.0
        assert clamped["minFreeGiB"] == 1.0
        assert len(clamped["warnings"]) == 2

        # Restore 20% / 4 GiB defaults
        mod.cmd_enable(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            btrfs_bin=str(mock_btrfs),
            yes=True,
            dry_run=False,
            require_root=False,
        )

        # Create 1 pinned manual snapshot + 6 pre-upgrade snapshots -> total must cap at 1 manual + 5 auto = 6
        rc, man = mod.cmd_create(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            log_dir=at_logs,
            root_mount=at_root,
            btrfs_bin=str(mock_btrfs),
            reason="manual",
            label="baseline-gold",
            pinned=True,
            from_apt_hook=False,
            dry_run=False,
            statvfs_override=(25 * 1024**3, 60 * 1024**3),
            dpkg_status_path=at_root / "var/lib/dpkg/status",
            kernel_override="6.14.0-1-generic",
            arch_override="amd64",
            require_root=False,
        )
        assert rc == 0 and man["metadata"]["pinned"] is True
        manual_id = man["snapshotId"]

        auto_ids: list[str] = []
        for idx in range(6):
            rc, ares = mod.cmd_create(
                config_path=conf,
                mounts_file=mounts,
                snapshots_dir_override=str(at_snaps),
                log_dir=at_logs,
                root_mount=at_root,
                btrfs_bin=str(mock_btrfs),
                reason="pre-upgrade",
                label=f"apt-{idx}",
                pinned=False,
                from_apt_hook=True,
                dry_run=False,
                statvfs_override=(25 * 1024**3, 60 * 1024**3),
                dpkg_status_path=at_root / "var/lib/dpkg/status",
                kernel_override="6.14.0-1-generic",
                arch_override="amd64",
                require_root=False,
            )
            assert rc == 0 and ares["status"] == "created"
            auto_ids.append(ares["snapshotId"])

        rc, listed = mod.cmd_list(config_path=conf, snapshots_dir_override=str(at_snaps))
        assert rc == 0
        present_ids = {s["id"] for s in listed["snapshots"]}
        assert manual_id in present_ids, "Pinned manual snapshot was pruned!"
        assert auto_ids[0] not in present_ids, "Oldest auto snapshot should have been pruned!"
        for aid in auto_ids[1:]:
            assert aid in present_ids, f"Recent auto snapshot {aid} missing!"

        # Out-of-space non-strict APT hook skips gracefully (exit 0)
        rc, low_non_strict = mod.cmd_create(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            log_dir=at_logs,
            root_mount=at_root,
            btrfs_bin=str(mock_btrfs),
            reason="pre-upgrade",
            label="low-non-strict",
            pinned=False,
            from_apt_hook=True,
            dry_run=False,
            statvfs_override=(3 * 1024**3, 60 * 1024**3),
            dpkg_status_path=at_root / "var/lib/dpkg/status",
            require_root=False,
        )
        assert rc == 0 and low_non_strict["status"] == "skipped_low_space"

        # Strict mode + shell hook aborts APT on failure when APT_HOOK_STRICT=1
        conf.write_text("ENABLED=1\nAPT_HOOK_STRICT=1\n", encoding="utf-8")
        # Create fake wrapper that forces unsupported/failing snap under strict mode
        bad_snap = root / "fail-snap"
        bad_snap.write_text("#!/bin/sh\nexit 2\n", encoding="utf-8")
        os.chmod(bad_snap, 0o755)
        res_strict = subprocess.run(
            [str(hook_bin)],
            env=dict(os.environ, NIDO_SNAPSHOT_CONF=str(conf), NIDO_SNAPSHOT_BIN=str(bad_snap)),
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_strict.returncode == 1
        assert "APT_HOOK_STRICT=1" in res_strict.stderr

        # Disable leaves snapshots intact
        rc, dis = mod.cmd_disable(
            config_path=conf,
            snapshots_dir_override=str(at_snaps),
            yes=True,
            require_root=False,
        )
        assert rc == 0 and dis["enabled"] is False
        rc, after_dis = mod.cmd_list(config_path=conf, snapshots_dir_override=str(at_snaps))
        assert after_dis["count"] == 6


def test_rollback_apply_recovery_and_apt_reconcile() -> None:
    snap_bin = Path(os.environ.get("NIDO_TEST_SNAPSHOT_BIN", str(DEFAULT_SNAPSHOT_BIN)))
    mod = load_snapshot_module(snap_bin)

    with tempfile.TemporaryDirectory(prefix="nido-snap-rb-") as td:
        root = Path(td)
        top = root / "btrfs-top"
        at_root = top / "@"
        at_home = top / "@home"
        at_snaps = top / "@snapshots"
        at_logs = top / "@var_log"
        for d in (
            at_root / "etc/ubuntu-nido",
            at_root / "etc/apt/sources.list.d",
            at_root / "var/lib/dpkg",
            at_root / "var/lib/apt/lists/partial",
            at_root / "lib/modules/6.14.0-1-generic",
            at_home / "alice/Desktop",
            at_home / "alice/Documents",
            at_snaps,
            at_logs,
        ):
            d.mkdir(parents=True, exist_ok=True)

        (at_root / "etc/ubuntu-nido/system-state").write_text("known-good\n", encoding="utf-8")
        (at_root / "var/lib/dpkg/status").write_text("Package: nido-desktop\n", encoding="utf-8")
        (at_home / "alice/Documents/thesis.docx").write_bytes(b"PK\x03\x04user-docx-binary")
        (at_root / "etc/apt/sources.list.d/ubuntu.sources").write_text(
            "Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports\nSuites: resolute\nComponents: main\n",
            encoding="utf-8",
        )

        conf = root / "snapshot.conf"
        mounts = root / "mounts.btrfs"
        mounts.write_text(
            "/dev/vda2 / btrfs rw,subvol=/@ 0 0\n"
            "/dev/vda2 /home btrfs rw,subvol=/@home 0 0\n"
            f"/dev/vda2 {at_snaps} btrfs rw,subvol=/@snapshots 0 0\n"
            "/dev/vda2 /var/log btrfs rw,subvol=/@var_log 0 0\n"
            "/dev/vda2 /boot ext4 rw 0 0\n",
            encoding="utf-8",
        )
        ok_btrfs = root / "btrfs-ok"
        fail_btrfs = root / "btrfs-fail"
        mod._make_mock_btrfs_script(ok_btrfs, mode="success")
        mod._make_mock_btrfs_script(fail_btrfs, mode="fail_snapshot")

        mod.cmd_enable(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            btrfs_bin=str(ok_btrfs),
            yes=True,
            dry_run=False,
            require_root=False,
        )
        rc, created = mod.cmd_create(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            log_dir=at_logs,
            root_mount=at_root,
            btrfs_bin=str(ok_btrfs),
            reason="pre-upgrade",
            label="clean-arm64",
            pinned=False,
            from_apt_hook=False,
            dry_run=False,
            statvfs_override=(20 * 1024**3, 60 * 1024**3),
            dpkg_status_path=at_root / "var/lib/dpkg/status",
            kernel_override="6.14.0-1-generic",
            arch_override="arm64",
            require_root=False,
        )
        assert rc == 0
        snap_id = created["snapshotId"]

        # Mutate @ + user home file after snapshot
        (at_root / "etc/ubuntu-nido/system-state").write_text("broken-after-upgrade\n", encoding="utf-8")
        (at_home / "alice/Documents/new-work.txt").write_text("created-after-snapshot\n", encoding="utf-8")

        # 1. Cross-arch & path traversal guards
        rc, bad_id = mod.cmd_rollback_plan(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            snapshot_id="../../etc/passwd",
        )
        assert rc == 2 and not bad_id["safeToProceed"]

        rc, xarch = mod.cmd_rollback_plan(
            config_path=conf,
            mounts_file=mounts,
            snapshots_dir_override=str(at_snaps),
            snapshot_id=snap_id,
            current_arch="amd64",
            current_kernel="6.14.0-1-generic",
        )
        assert rc == 2 and not xarch["safeToProceed"]
        assert any("cross_arch_mismatch" in b for b in xarch["blockers"])

        # 2. Strict mount, UUID, live-root & partial-clone failure recovery checks
        rescue_mounts = root / "rescue.mounts"
        rescue_mounts.write_text(
            "overlay / overlay rw 0 0\n"
            f"/dev/vda2 {top.resolve()} btrfs rw,subvolid=5,subvol=/ 0 0\n",
            encoding="utf-8",
        )
        not_subvolid5_mounts = root / "bad-sv.mounts"
        not_subvolid5_mounts.write_text(
            f"/dev/vda2 {top.resolve()} btrfs rw,subvol=/@ 0 0\n",
            encoding="utf-8",
        )
        live_root_mounts = root / "live-root.mounts"
        live_root_mounts.write_text(
            "/dev/vda2 / btrfs rw,subvol=/@ 0 0\n"
            f"/dev/vda2 {top.resolve()} btrfs rw,subvolid=5,subvol=/ 0 0\n",
            encoding="utf-8",
        )

        # 2a. Refuses unmounted / non-subvolid5 / live-root / fsUuid mismatch
        rc_u, res_u = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=root / "missing.mounts",
            btrfs_bin=str(ok_btrfs),
            yes=True,
            dry_run=True,
            current_arch="arm64",
            require_root=False,
        )
        assert rc_u == 2 and res_u["error"] == "mounts_file_missing", res_u

        rc_sv, res_sv = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=not_subvolid5_mounts,
            btrfs_bin=str(ok_btrfs),
            yes=True,
            dry_run=True,
            current_arch="arm64",
            require_root=False,
        )
        assert rc_sv == 2 and res_sv["error"] == "top_level_mount_not_subvolid5", res_sv

        rc_lr, res_lr = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=live_root_mounts,
            btrfs_bin=str(ok_btrfs),
            yes=True,
            dry_run=True,
            current_arch="arm64",
            require_root=False,
        )
        assert rc_lr == 2 and res_lr["error"] == "live_root_active_use_rescue_environment", res_lr

        wrong_uuid_btrfs = root / "wrong-uuid-btrfs"
        mod._make_mock_btrfs_script(wrong_uuid_btrfs, mode="success", fs_uuid="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        rc_id, res_id = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=rescue_mounts,
            btrfs_bin=str(wrong_uuid_btrfs),
            yes=True,
            dry_run=True,
            current_arch="arm64",
            require_root=False,
        )
        assert rc_id == 2 and res_id["error"] == "fs_uuid_mismatch", res_id

        # Fail-closed when expected_fs_uuid exists but actual UUID cannot be determined
        empty_uuid_btrfs = root / "empty-uuid-btrfs"
        mod._make_mock_btrfs_script(empty_uuid_btrfs, mode="success", fs_uuid="")
        no_findmnt_dir = root / "no-findmnt-bin"
        no_findmnt_dir.mkdir(exist_ok=True)
        fake_findmnt = no_findmnt_dir / "findmnt"
        fake_findmnt.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        os.chmod(fake_findmnt, 0o755)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{no_findmnt_dir}:{old_path}"
        try:
            rc_unv, res_unv = mod.cmd_rollback_apply(
                snapshot_id=snap_id,
                top_level_mount=top,
                mounts_file=rescue_mounts,
                btrfs_bin=str(empty_uuid_btrfs),
                yes=True,
                dry_run=True,
                current_arch="arm64",
                require_root=False,
            )
        finally:
            os.environ["PATH"] = old_path
        assert rc_unv == 2 and res_unv["error"] == "fs_uuid_unverifiable", res_unv

        # 2b. If clone fails, @_broken is swapped back cleanly
        rc, fail_rb = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=rescue_mounts,
            btrfs_bin=str(fail_btrfs),
            yes=True,
            dry_run=False,
            current_arch="arm64",
            require_root=False,
        )
        assert rc == 1 and fail_rb["revertedOriginalRoot"] is True
        assert (at_root / "etc/ubuntu-nido/system-state").read_text(encoding="utf-8") == "broken-after-upgrade\n"

        # 2c. Partial clone cleanup uses `btrfs subvolume delete` cleanly
        partial_btrfs = root / "partial-btrfs"
        mod._make_mock_btrfs_script(partial_btrfs, mode="fail_clone_partial")
        rc_p, fail_part = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=rescue_mounts,
            btrfs_bin=str(partial_btrfs),
            yes=True,
            dry_run=False,
            current_arch="arm64",
            require_root=False,
        )
        assert rc_p == 1 and fail_part["revertedOriginalRoot"] is True
        assert fail_part["cleanupInfo"]["usedSubvolumeDelete"] is True, fail_part
        assert (at_root / "etc/ubuntu-nido/system-state").read_text(encoding="utf-8") == "broken-after-upgrade\n"

        # 3. Clean rollback-apply via rescue subvolid=5 mount
        rc, ok_rb = mod.cmd_rollback_apply(
            snapshot_id=snap_id,
            top_level_mount=top,
            mounts_file=rescue_mounts,
            btrfs_bin=str(ok_btrfs),
            yes=True,
            dry_run=False,
            current_arch="arm64",
            require_root=False,
        )
        assert rc == 0 and ok_rb["ok"] and ok_rb["homePreserved"] is True
        assert (at_root / "etc/ubuntu-nido/system-state").read_text(encoding="utf-8") == "known-good\n"
        assert (at_home / "alice/Documents/thesis.docx").read_bytes() == b"PK\x03\x04user-docx-binary"
        assert (at_home / "alice/Documents/new-work.txt").read_text(encoding="utf-8") == "created-after-snapshot\n"
        assert Path(ok_rb["brokenSubvol"]).is_dir()

        # 4. Post-rollback APT check detects stale Valid-Until then --apply reconciles cleanly
        lists_dir = at_root / "var/lib/apt/lists"
        (lists_dir / "ports.ubuntu.com_InRelease").write_text(
            "Origin: Ubuntu\nValid-Until: Mon, 01 Jan 2024 00:00:00 +0000\n",
            encoding="utf-8",
        )
        (lists_dir / "partial/stale.tmp").write_text("partial", encoding="utf-8")
        (at_root / "etc/ubuntu-nido/managed-policy.json").write_text('{"aiMode":"disabled"}\n', encoding="utf-8")

        rc, stale_chk = mod.cmd_post_rollback_apt_check(
            state_dir=at_root / "var/lib/nido-recovery",
            log_dir=at_logs,
            apt_lists_dir=lists_dir,
            modules_dir=at_root / "lib/modules",
            sources_dir=at_root / "etc/apt/sources.list.d",
            etc_dir=at_root / "etc",
            arch_override="arm64",
            kernel_override="6.14.0-1-generic",
            now_epoch=1760000000,
            apt_bin=None,
            dpkg_bin="true",
            apply=False,
            require_root=False,
        )
        assert rc == 2
        assert stale_chk["aptListsValidUntil"]["expiredCount"] == 1
        assert stale_chk["verifyOrgPolicyRecommended"] is True
        assert stale_chk["mirrorPolicy"]["compliant"] is True

        mock_apt = root / "mock-apt-get"
        _make_mock_apt(mock_apt, lists_dir)
        rc, fixed_chk = mod.cmd_post_rollback_apt_check(
            state_dir=at_root / "var/lib/nido-recovery",
            log_dir=at_logs,
            apt_lists_dir=lists_dir,
            modules_dir=at_root / "lib/modules",
            sources_dir=at_root / "etc/apt/sources.list.d",
            etc_dir=at_root / "etc",
            arch_override="arm64",
            kernel_override="6.14.0-1-generic",
            now_epoch=1760000000,
            apt_bin=str(mock_apt),
            dpkg_bin="true",
            apply=True,
            require_root=False,
        )
        assert rc == 0 and fixed_chk["reconciled"] is True
        assert fixed_chk["aptListsValidUntil"]["expiredCount"] == 0
        assert not (lists_dir / "partial/stale.tmp").exists()
        saved_state = json.loads((at_root / "var/lib/nido-recovery/post-rollback-state.json").read_text(encoding="utf-8"))
        assert saved_state["aptReconciled"] is True

        # 5. Per-stanza Deb822 APT mirror policy checks (compliant amd64 dual-stanza must not false-positive)
        src_d = at_root / "etc/apt/sources.list.d"
        u_src = src_d / "ubuntu.sources"
        u_src.write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: resolute resolute-updates\nComponents: main\n\n"
            "Types: deb\nURIs: http://security.ubuntu.com/ubuntu/\nSuites: resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        assert mod.check_apt_mirror_policy(src_d, "amd64")["compliant"] is True
        u_src.write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        assert mod.check_apt_mirror_policy(src_d, "amd64")["compliant"] is False
        u_src.write_text(
            "Types: deb\nURIs: http://archive.ubuntu.com/ubuntu/\nSuites: resolute resolute-updates\nComponents: main\n\n"
            "Types: deb\nURIs: http://security.ubuntu.com/ubuntu/\nSuites: resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        assert mod.check_apt_mirror_policy(src_d, "arm64")["compliant"] is False
        u_src.write_text(
            "Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: resolute resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        assert mod.check_apt_mirror_policy(src_d, "arm64")["compliant"] is True


def main() -> int:
    test_config_and_hook_files_present()
    test_ext4_and_flat_btrfs_safety()
    test_btrfs_retention_headroom_and_strict_hook()
    test_rollback_apply_recovery_and_apt_reconcile()
    print("tests/test_btrfs_snapshot_pilot.py: ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
