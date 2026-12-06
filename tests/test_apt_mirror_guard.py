#!/usr/bin/env python3
"""Cross-component regression suite for NidoOS dual-arch APT mirror guard & audit."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

ROOT_DIR = Path(__file__).resolve().parents[1]
ENSURE_BIN = ROOT_DIR / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/ensure-apt-mirrors"
DOCTOR_BIN = ROOT_DIR / "packages/nido-desktop-settings/files/usr/bin/nido-doctor"
SNAPSHOT_BIN = ROOT_DIR / "packages/nido-desktop-settings/files/usr/bin/nido-snapshot"
COLLECTOR_SH = ROOT_DIR / "scripts/nido-baseline-collect.sh"


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


def _load_collector_validator():
    raw = COLLECTOR_SH.read_text(encoding="utf-8")
    m = re.search(r"python3 [^\n]*<<'PY'\n", raw)
    assert m is not None, "Missing embedded Python block in nido-baseline-collect.sh"
    start = m.end()
    end = raw.rindex("\nPY\n}")
    py_body = raw[start:end]
    marker = "if SELF_TEST:"
    py_lib = py_body[: py_body.index(marker)]
    ns: dict[str, object] = {}
    orig_argv = sys.argv
    try:
        sys.argv = ["nido-baseline-collect.sh", "", "container", "test", "1", "1"]
        exec(compile(py_lib, str(COLLECTOR_SH), "exec"), ns)
    finally:
        sys.argv = orig_argv
    return ns["validate_apt_mirrors"]


def test_live_arm64_vm_regression_and_self_heal() -> None:
    doctor = _load_mod("nido_doctor_test", DOCTOR_BIN)
    snapshot = _load_mod("nido_snapshot_test", SNAPSHOT_BIN)
    validate_apt_mirrors = _load_collector_validator()

    with tempfile.TemporaryDirectory(prefix="nido-mirror-guard-") as td:
        root = Path(td)
        apt_root = root / "etc/apt"
        src_d = apt_root / "sources.list.d"
        src_d.mkdir(parents=True)

        # Exact live ARM64 VM broken ubuntu.sources + vendor sources + disabled source
        u_src = src_d / "ubuntu.sources"
        u_src.write_text(
            "Types: deb\n"
            "URIs: http://archive.ubuntu.com/ubuntu/\n"
            "Suites: resolute resolute-updates resolute-backports\n"
            "Components: main restricted universe multiverse\n"
            "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n\n"
            "Types: deb\n"
            "URIs: http://security.ubuntu.com/ubuntu/\n"
            "Suites: resolute-security\n"
            "Components: main restricted universe multiverse\n"
            "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n",
            encoding="utf-8",
        )
        os.chmod(u_src, 0o644)

        moz_src = src_d / "nido-vendor-mozilla.sources"
        moz_txt = (
            "Types: deb\n"
            "URIs: https://packages.mozilla.org/apt\n"
            "Suites: mozilla\n"
            "Components: main\n"
            "Signed-By:\n"
            " -----BEGIN PGP PUBLIC KEY BLOCK-----\n"
            " mock-mozilla-gpg-line\n"
            " -----END PGP PUBLIC KEY BLOCK-----\n"
        )
        moz_src.write_text(moz_txt, encoding="utf-8")

        nido_src = src_d / "ubuntu-nido.sources"
        nido_txt = (
            "Types: deb\n"
            "URIs: https://apt.nido-holdings.com\n"
            "Suites: resolute\n"
            "Components: main\n"
            "Signed-By: /etc/apt/keyrings/ubuntu-nido.asc\n"
        )
        nido_src.write_text(nido_txt, encoding="utf-8")

        dis_src = src_d / "disabled.sources"
        dis_txt = (
            "Enabled: no\n"
            "Types: deb\n"
            "URIs: http://archive.ubuntu.com/ubuntu/\n"
            "Suites: resolute\n"
            "Components: main\n"
        )
        dis_src.write_text(dis_txt, encoding="utf-8")

        # Pre-fix: ALL detectors must flag failure
        chk = subprocess.run(
            [sys.executable, str(ENSURE_BIN), "--check", "--arch", "arm64", "--apt-root", str(apt_root), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert chk.returncode == 1
        assert json.loads(chk.stdout)["ok"] is False

        doc_bad = doctor.check_apt_and_packagekit("arm64", False, root=root)
        assert doc_bad.status == "FAIL" and "ensure-apt-mirrors --fix" in doc_bad.detail, doc_bad

        snap_bad = snapshot.check_apt_mirror_policy(src_d, "arm64")
        assert snap_bad["compliant"] is False, snap_bad

        col_bad = validate_apt_mirrors("arm64", apt_root)
        assert col_bad["policyCompliant"] is False, col_bad

        # Fix via helper CLI
        fix = subprocess.run(
            [sys.executable, str(ENSURE_BIN), "--fix", "--arch", "arm64", "--apt-root", str(apt_root), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert fix.returncode == 0, fix.stdout + fix.stderr
        fix_payload = json.loads(fix.stdout)
        assert fix_payload["ok"] is True and fix_payload["changedFiles"] == [str(u_src)]

        healed_txt = u_src.read_text(encoding="utf-8")
        assert "http://ports.ubuntu.com/ubuntu-ports/" in healed_txt
        assert "archive.ubuntu.com" not in healed_txt
        assert "security.ubuntu.com" not in healed_txt
        assert "Components: main restricted universe multiverse" in healed_txt
        assert "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg" in healed_txt
        assert (u_src.stat().st_mode & 0o777) == 0o644
        assert moz_src.read_text(encoding="utf-8") == moz_txt
        assert nido_src.read_text(encoding="utf-8") == nido_txt
        assert dis_src.read_text(encoding="utf-8") == dis_txt

        # Post-fix: ALL detectors must pass cleanly
        doc_ok = doctor.check_apt_and_packagekit("arm64", False, root=root)
        assert doc_ok.status == "PASS" and "mirrors ok" in doc_ok.detail, doc_ok
        assert snapshot.check_apt_mirror_policy(src_d, "arm64")["compliant"] is True
        assert validate_apt_mirrors("arm64", apt_root)["policyCompliant"] is True

        # Idempotency: second --fix leaves file mtime untouched
        mtime_ns = u_src.stat().st_mtime_ns
        fix2 = subprocess.run(
            [sys.executable, str(ENSURE_BIN), "--fix", "--arch", "arm64", "--apt-root", str(apt_root), "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(fix2.stdout)["changedFiles"] == []
        assert u_src.stat().st_mtime_ns == mtime_ns


def test_amd64_dual_stanza_mixed_and_ports_repair() -> None:
    doctor = _load_mod("nido_doctor_amd_test", DOCTOR_BIN)
    snapshot = _load_mod("nido_snapshot_amd_test", SNAPSHOT_BIN)
    validate_apt_mirrors = _load_collector_validator()

    with tempfile.TemporaryDirectory(prefix="nido-mirror-amd64-") as td:
        root = Path(td)
        apt_root = root / "etc/apt"
        src_d = apt_root / "sources.list.d"
        src_d.mkdir(parents=True)
        u_src = src_d / "ubuntu.sources"

        # 1. Compliant 2-stanza amd64 (bizfly + security.ubuntu.com) -> PASS across all tools & zero writes
        u_src.write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: resolute resolute-updates resolute-backports\nComponents: main universe\n\n"
            "Types: deb\nURIs: http://security.ubuntu.com/ubuntu/\nSuites: resolute-security\nComponents: main universe\n",
            encoding="utf-8",
        )
        assert doctor.check_apt_and_packagekit("amd64", False, root=root).status == "PASS"
        assert snapshot.check_apt_mirror_policy(src_d, "amd64")["compliant"] is True
        assert validate_apt_mirrors("amd64", apt_root)["policyCompliant"] is True

        # 2. Mixed stanza on mirror.bizflycloud.vn including resolute-security -> fails then splits cleanly
        u_src.write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: resolute resolute-updates resolute-security\nComponents: main universe\n",
            encoding="utf-8",
        )
        assert doctor.check_apt_and_packagekit("amd64", False, root=root).status == "FAIL"
        assert snapshot.check_apt_mirror_policy(src_d, "amd64")["compliant"] is False
        assert validate_apt_mirrors("amd64", apt_root)["policyCompliant"] is False

        subprocess.run(
            [sys.executable, str(ENSURE_BIN), "--fix", "--arch", "amd64", "--apt-root", str(apt_root)],
            check=True,
            capture_output=True,
        )
        assert doctor.check_apt_and_packagekit("amd64", False, root=root).status == "PASS"
        assert snapshot.check_apt_mirror_policy(src_d, "amd64")["compliant"] is True
        assert validate_apt_mirrors("amd64", apt_root)["policyCompliant"] is True

        # 3. ports.ubuntu.com accidentally present on amd64 -> fails then repaired to archive + security
        u_src.write_text(
            "Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: noble noble-security\nComponents: main\n",
            encoding="utf-8",
        )
        assert doctor.check_apt_and_packagekit("amd64", False, root=root).status == "FAIL"
        assert snapshot.check_apt_mirror_policy(src_d, "amd64")["compliant"] is False
        subprocess.run(
            [sys.executable, str(ENSURE_BIN), "--fix", "--arch", "amd64", "--apt-root", str(apt_root)],
            check=True,
            capture_output=True,
        )
        repaired_txt = u_src.read_text(encoding="utf-8")
        assert "http://archive.ubuntu.com/ubuntu/" in repaired_txt
        assert "http://security.ubuntu.com/ubuntu/" in repaired_txt
        assert "ports.ubuntu.com" not in repaired_txt
        assert doctor.check_apt_and_packagekit("amd64", False, root=root).status == "PASS"
        assert snapshot.check_apt_mirror_policy(src_d, "amd64")["compliant"] is True
        assert validate_apt_mirrors("amd64", apt_root)["policyCompliant"] is True


def test_integration_hooks_wired_and_auditable() -> None:
    doctor = _load_mod("nido_doctor_status_test", DOCTOR_BIN)
    postinst_txt = (ROOT_DIR / "packages/nido-desktop-settings/DEBIAN/postinst").read_text(encoding="utf-8")
    cleanup_txt = (ROOT_DIR / "packages/nido-desktop/files/usr/libexec/ubuntu-nido/native-first-cleanup").read_text(encoding="utf-8")
    customize_txt = (ROOT_DIR / "iso-builder/scripts/customize.sh").read_text(encoding="utf-8")
    repack_txt = (ROOT_DIR / "iso-builder/scripts/repack.sh").read_text(encoding="utf-8")

    assert "/usr/libexec/ubuntu-nido/ensure-apt-mirrors --fix --status-file /var/lib/ubuntu-nido/apt-mirror-fix-status.json" in postinst_txt
    assert ">/dev/null 2>&1 || true" not in postinst_txt.split("ensure-apt-mirrors", 1)[1][:180]
    assert "/usr/libexec/ubuntu-nido/ensure-apt-mirrors --fix --status-file /var/lib/ubuntu-nido/apt-mirror-fix-status.json" in cleanup_txt
    assert "ports.ubuntu.com/ubuntu-ports" in customize_txt
    assert "/usr/libexec/ubuntu-nido/ensure-apt-mirrors --check" in customize_txt
    assert "/usr/libexec/ubuntu-nido/ensure-apt-mirrors --check" in repack_txt

    # Read-only directory write failure is logged to status file & surfaced in nido-doctor (not silent)
    if os.geteuid() != 0:
        with tempfile.TemporaryDirectory(prefix="nido-mirror-ro-") as td:
            root = Path(td)
            apt_root = root / "etc/apt"
            src_d = apt_root / "sources.list.d"
            src_d.mkdir(parents=True)
            (src_d / "ubuntu.sources").write_text(
                "Types: deb\nURIs: http://archive.ubuntu.com/ubuntu/\nSuites: resolute\nComponents: main\n",
                encoding="utf-8",
            )
            status_f = root / "var/lib/ubuntu-nido/apt-mirror-fix-status.json"
            os.chmod(src_d, 0o555)
            try:
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(ENSURE_BIN),
                        "--fix",
                        "--arch",
                        "arm64",
                        "--apt-root",
                        str(apt_root),
                        "--status-file",
                        str(status_f),
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                assert proc.returncode == 1
                payload = json.loads(proc.stdout)
                assert payload["ok"] is False and payload["errors"]
                assert status_f.is_file()
                doc_fail = doctor.check_apt_and_packagekit("arm64", False, root=root)
                assert doc_fail.status == "FAIL" and "last fix hook" in doc_fail.detail, doc_fail
            finally:
                os.chmod(src_d, 0o755)


def main() -> int:
    subprocess.run([sys.executable, str(ENSURE_BIN), "--self-test"], check=True)
    test_live_arm64_vm_regression_and_self_heal()
    test_amd64_dual_stanza_mixed_and_ports_repair()
    test_integration_hooks_wired_and_auditable()
    print("tests/test_apt_mirror_guard.py: ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
