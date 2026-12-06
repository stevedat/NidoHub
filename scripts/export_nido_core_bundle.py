#!/usr/bin/env python3
"""Export and verify a standalone, zero-GTK Nido Core bundle for Nido Suite.

Copies ONLY the 7 platform-neutral Nido Core modules (excluding app.py, GTK4,
APT/AppStore UI, and Linux recovery modules), generates an executable `nido-core`
entry script, writes SHA-256 checksums to `manifest.json`, and verifies
air-gapped execution under `python3 -I` completely outside the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SRC_DIR = ROOT_DIR / "packages/nido-hub/files/usr/lib/nido-hub"

NIDO_CORE_MODULES = (
    "i18n.py",
    "managed_policy.py",
    "platform_adapter.py",
    "agent_accounts.py",
    "nido_account.py",
    "core_engine.py",
    "core_api.py",
)

EXCLUDED_LINUX_UI_MODULES = (
    "app.py",
    "app_store.py",
    "printer_probe.py",
    "recovery_manager.py",
    "self_test.py",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def export_bundle(out_dir: Path, *, src_dir: Path = DEFAULT_SRC_DIR) -> dict[str, Any]:
    out = out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    module_hashes: dict[str, str] = {}
    for mod in NIDO_CORE_MODULES:
        src = src_dir / mod
        if not src.is_file():
            raise FileNotFoundError(f"Missing required Nido Core module: {src}")
        dst = out / mod
        shutil.copy2(src, dst)
        os.chmod(dst, 0o755 if mod == "core_api.py" else 0o644)
        module_hashes[mod] = _sha256_file(dst)

    launcher = out / "nido-core"
    launcher.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
        "from core_api import run_core_cli\n"
        "if __name__ == '__main__':\n"
        "    raise SystemExit(run_core_cli())\n",
        encoding="utf-8",
    )
    os.chmod(launcher, 0o755)

    manifest = {
        "bundleVersion": 1,
        "coreApiVersion": 1,
        "modules": module_hashes,
        "excludedLinuxUiModules": list(EXCLUDED_LINUX_UI_MODULES),
        "platforms": ["linux", "darwin", "win32"],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def verify_bundle(bundle_dir: Path) -> dict[str, Any]:
    out = bundle_dir.resolve()
    manifest_path = out / "manifest.json"
    if not manifest_path.is_file():
        raise AssertionError(f"Missing bundle manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest.get("bundleVersion") == 1, manifest

    for excl in EXCLUDED_LINUX_UI_MODULES:
        assert not (out / excl).exists(), f"Excluded Linux UI module leaked into Core bundle: {excl}"

    modules = manifest.get("modules") or {}
    assert set(modules.keys()) == set(NIDO_CORE_MODULES), f"Unexpected module list: {list(modules.keys())}"
    for mod, expected_sha in modules.items():
        actual_sha = _sha256_file(out / mod)
        assert actual_sha == expected_sha, f"Checksum mismatch for {mod}: {actual_sha} != {expected_sha}"

    # Air-gapped execution check outside repo using `python3 -I` (isolated mode).
    with tempfile.TemporaryDirectory(prefix="nido-core-airgap-") as td:
        tmp = Path(td)
        iso_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(tmp / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        subprocess.run(
            [sys.executable, "-I", str(out / "core_api.py"), "--self-test"],
            cwd=str(tmp),
            env=iso_env,
            check=True,
        )

        mac_cap = subprocess.run(
            [sys.executable, "-I", str(out / "nido-core"), "capabilities", "--platform", "darwin"],
            cwd=str(tmp),
            env=iso_env,
            capture_output=True,
            text=True,
            check=True,
        )
        mac_data = json.loads(mac_cap.stdout)
        assert mac_data["apiVersion"] == 1 and mac_data["edition"] == "nido-suite-standalone"
        assert mac_data["secretStoreMode"] != "[REDACTED]"

        host_out = tmp / "win-host.json"
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(out / "nido-core"),
                "host-contract-export",
                "--platform",
                "win32",
                "--home",
                str(tmp / "win-home"),
                "--out",
                str(host_out),
            ],
            cwd=str(tmp),
            env=iso_env,
            check=True,
        )
        assert host_out.is_file()
        assert json.loads(host_out.read_text(encoding="utf-8"))["platform"] == "win32"

        linux_health = subprocess.run(
            [
                sys.executable,
                "-I",
                str(out / "nido-core"),
                "suite-health",
                "--platform",
                "linux",
                "--home",
                str(tmp / "linux-home"),
            ],
            cwd=str(tmp),
            env=iso_env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(linux_health.stdout)["hostContract"]["edition"] == "nidoos-distro"

    return manifest


def run_self_test() -> int:
    with tempfile.TemporaryDirectory(prefix="nido-core-bundle-selftest-") as td:
        bundle_dir = Path(td) / "nido-core-bundle"
        export_bundle(bundle_dir)
        verify_bundle(bundle_dir)
    print("export_nido_core_bundle --self-test: ALL CHECKS PASSED")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export and verify standalone Nido Core bundle")
    parser.add_argument("--out", type=Path, default=None, help="Destination bundle directory")
    parser.add_argument("--src-dir", type=Path, default=DEFAULT_SRC_DIR, help="Source nido-hub Python directory")
    parser.add_argument("--verify", action="store_true", help="Verify exported bundle in isolated python3 -I mode")
    parser.add_argument("--self-test", action="store_true", help="Export and verify bundle in a temp directory")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()
    if args.out is None:
        parser.print_help()
        return 2

    manifest = export_bundle(args.out, src_dir=args.src_dir)
    if args.verify:
        verify_bundle(args.out)
    print(json.dumps({"ok": True, "out": str(args.out.resolve()), "modules": sorted(manifest["modules"].keys())}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
