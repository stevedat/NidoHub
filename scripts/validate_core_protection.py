#!/usr/bin/env python3
"""Validate NidoOS Core Protection Manifest against APT configs, helper guards, repo sources, and .deb archives."""

from __future__ import annotations

import argparse
import ast
import gzip
import io
import json
import lzma
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

REQUIRED_CORE_MUST_STAY_PROTECTED = ("nidooffice-desktop", "nidooffice-cli", "nidobox")
ARCHS = ("amd64", "arm64")
NEVER_AUTOREMOVE_RE = re.compile(r'"\^([a-z0-9][a-z0-9+.-]+)\$"')


def parse_ar(raw: bytes) -> dict[str, bytes]:
    if not raw.startswith(b"!<arch>\n"):
        raise AssertionError("Missing Debian ar archive magic")
    pos = 8
    out: dict[str, bytes] = {}
    while pos + 60 <= len(raw):
        hdr = raw[pos : pos + 60]
        pos += 60
        name = hdr[:16].decode("ascii", errors="replace").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        out[name] = raw[pos : pos + size]
        pos += size + (size % 2)
    return out


def extract_deb_control_info(deb_path: Path) -> dict[str, Any]:
    members = parse_ar(deb_path.read_bytes())
    ctrl_key = next((k for k in members if k.startswith("control.tar")), None)
    if ctrl_key is None:
        raise AssertionError(f"{deb_path}: missing control.tar archive")
    raw_ctrl = members[ctrl_key]
    if ctrl_key.endswith(".gz"):
        tar_bytes = gzip.decompress(raw_ctrl)
    elif ctrl_key.endswith(".xz"):
        tar_bytes = lzma.decompress(raw_ctrl)
    elif ctrl_key.endswith(".zst"):
        tar_bytes = subprocess.run(
            ["zstd", "-dc"],
            input=raw_ctrl,
            check=True,
            capture_output=True,
        ).stdout
    else:
        tar_bytes = raw_ctrl

    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
        names = {m.name.lstrip("./"): m for m in tf.getmembers()}
        ctrl_member = names.get("control")
        if ctrl_member is None:
            raise AssertionError(f"{deb_path}: missing control file in control archive")
        ctrl_txt = tf.extractfile(ctrl_member).read().decode("utf-8")
        prerm_txt = ""
        if "prerm" in names:
            prerm_txt = tf.extractfile(names["prerm"]).read().decode("utf-8", errors="replace")

    fields: dict[str, str] = {}
    for line in ctrl_txt.splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip()

    return {
        "package": fields.get("Package", ""),
        "version": fields.get("Version", ""),
        "arch": fields.get("Architecture", ""),
        "depends": fields.get("Depends", ""),
        "protected": fields.get("Protected", "").lower() == "yes",
        "hasPrerm": bool(prerm_txt),
        "prermGuard": "NIDOOS_FORCE_REMOVE_CORE" in prerm_txt,
    }


def parse_never_autoremove(path: Path) -> set[str]:
    if not path.is_file():
        raise AssertionError(f"Missing NeverAutoRemove config: {path}")
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        m = NEVER_AUTOREMOVE_RE.search(stripped)
        if m:
            out.add(m.group(1))
    return out


def parse_pkg_helper_protected_set(path: Path) -> set[str]:
    if not path.is_file():
        raise AssertionError(f"Missing nido-pkg-helper: {path}")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "PROTECTED_PACKAGES":
                    val = node.value
                    if isinstance(val, ast.Call) and len(val.args) == 1:
                        lit = ast.literal_eval(val.args[0])
                        return {str(x) for x in lit}
    raise AssertionError(f"Could not extract PROTECTED_PACKAGES from {path}")


def _parse_vendor_archs(raw: str | tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    if raw is None:
        return ARCHS
    parts = [p.strip() for p in raw.split(",") if p.strip()] if isinstance(raw, str) else [str(p).strip() for p in raw if str(p).strip()]
    if not parts:
        raise AssertionError("--vendor-archs must specify at least one architecture (amd64, arm64)")
    unknown = sorted(set(parts) - set(ARCHS))
    if unknown:
        raise AssertionError(f"Unsupported --vendor-archs entries: {unknown} (allowed: {list(ARCHS)})")
    return tuple(a for a in ARCHS if a in parts)


def validate_repo(
    root: Path,
    *,
    check_dist: bool = True,
    check_vendor: bool = True,
    vendor_archs: tuple[str, ...] | list[str] | str | None = None,
) -> dict[str, Any]:
    expected_vendor_archs = _parse_vendor_archs(vendor_archs)
    manifest_path = root / "docs" / "core-protection-manifest.json"
    if not manifest_path.is_file():
        raise AssertionError(f"Missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schemaVersion") != 1:
        raise AssertionError(f"Unsupported schemaVersion: {manifest.get('schemaVersion')!r}")
    if manifest.get("architectures") != list(ARCHS):
        raise AssertionError(f"architectures must be {list(ARCHS)}, got {manifest.get('architectures')!r}")

    entries = manifest.get("packages")
    if not isinstance(entries, list) or not entries:
        raise AssertionError("Manifest packages list is empty or invalid")

    by_name: dict[str, dict[str, Any]] = {}
    for entry in entries:
        pkg = entry.get("package")
        if not isinstance(pkg, str) or not pkg:
            raise AssertionError(f"Invalid manifest entry without package name: {entry!r}")
        if pkg in by_name:
            raise AssertionError(f"Duplicate package in manifest: {pkg}")
        if entry.get("protectionPolicy") not in ("required-core", "optional"):
            raise AssertionError(f"{pkg}: invalid protectionPolicy {entry.get('protectionPolicy')!r}")
        for req_key in ("role", "source", "verifyCommand", "repairCommand"):
            if not isinstance(entry.get(req_key), str) or not entry[req_key].strip():
                raise AssertionError(f"{pkg}: missing string field '{req_key}'")
        layers = entry.get("declaredLayers")
        if not isinstance(layers, dict):
            raise AssertionError(f"{pkg}: missing declaredLayers")
        for lk in ("neverAutoRemove", "pkgHelperProtected", "dpkgProtectedField", "prermGuard"):
            if not isinstance(layers.get(lk), bool):
                raise AssertionError(f"{pkg}: declaredLayers.{lk} must be boolean")
        by_name[pkg] = entry

    for core_pkg in REQUIRED_CORE_MUST_STAY_PROTECTED:
        if core_pkg not in by_name:
            raise AssertionError(f"Missing mandatory core package in manifest: {core_pkg}")
        if by_name[core_pkg]["protectionPolicy"] != "required-core":
            raise AssertionError(f"{core_pkg} protectionPolicy MUST stay 'required-core'")
        layers = by_name[core_pkg]["declaredLayers"]
        if not layers["neverAutoRemove"] or not layers["pkgHelperProtected"]:
            raise AssertionError(f"{core_pkg} must keep neverAutoRemove and pkgHelperProtected enabled")

    never_auto_path = (
        root / "packages" / "nido-desktop-settings" / "files" / "etc" / "apt" / "apt.conf.d" / "50-nidoos-never-autoremove"
    )
    never_auto_actual = parse_never_autoremove(never_auto_path)
    expected_never_auto = {p for p, e in by_name.items() if e["declaredLayers"]["neverAutoRemove"]}
    if never_auto_actual != expected_never_auto:
        raise AssertionError(
            f"NeverAutoRemove mismatch: expected={sorted(expected_never_auto)}, actual={sorted(never_auto_actual)}"
        )

    helper_path = root / "packages" / "nido-hub" / "files" / "usr" / "libexec" / "nido-hub" / "nido-pkg-helper"
    helper_protected = parse_pkg_helper_protected_set(helper_path)
    expected_helper = {p for p, e in by_name.items() if e["declaredLayers"]["pkgHelperProtected"]}
    missing_in_helper = sorted(expected_helper - helper_protected)
    if missing_in_helper:
        raise AssertionError(f"Packages missing from nido-pkg-helper PROTECTED_PACKAGES: {missing_in_helper}")
    optional_in_helper = sorted(
        {p for p, e in by_name.items() if not e["declaredLayers"]["pkgHelperProtected"]} & helper_protected
    )
    if optional_in_helper:
        raise AssertionError(f"Optional packages unexpectedly in PROTECTED_PACKAGES: {optional_in_helper}")

    # Validate repo DEBIAN/control + DEBIAN/prerm sources
    repo_checked = 0
    for ctrl in sorted((root / "packages").glob("*/DEBIAN/control")):
        pkg_dir = ctrl.parent.parent
        ctrl_txt = ctrl.read_text(encoding="utf-8")
        fields: dict[str, str] = {}
        for ln in ctrl_txt.splitlines():
            if ":" in ln and not ln.startswith(" "):
                k, v = ln.split(":", 1)
                fields[k.strip()] = v.strip()
        pkg_name = fields.get("Package", "")
        if pkg_name not in by_name:
            raise AssertionError(f"Repo package {pkg_name} ({ctrl}) is not documented in core-protection-manifest.json")
        layers = by_name[pkg_name]["declaredLayers"]
        actual_prot = fields.get("Protected", "").lower() == "yes"
        prerm_path = pkg_dir / "DEBIAN" / "prerm"
        actual_prerm_guard = prerm_path.is_file() and (
            "NIDOOS_FORCE_REMOVE_CORE" in prerm_path.read_text(encoding="utf-8", errors="replace")
        )
        if actual_prot != layers["dpkgProtectedField"]:
            raise AssertionError(
                f"Repo {pkg_name}: Protected: yes={actual_prot} != manifest {layers['dpkgProtectedField']}"
            )
        if actual_prerm_guard != layers["prermGuard"]:
            raise AssertionError(
                f"Repo {pkg_name}: prerm NIDOOS_FORCE_REMOVE_CORE={actual_prerm_guard} != manifest {layers['prermGuard']}"
            )
        repo_checked += 1

    # Validate built packages/dist/*.deb if requested & present
    dist_checked = 0
    dist_dir = root / "packages" / "dist"
    if check_dist and dist_dir.is_dir():
        for deb in sorted(dist_dir.glob("*.deb")):
            info = extract_deb_control_info(deb)
            pkg_name = info["package"]
            if pkg_name in by_name:
                layers = by_name[pkg_name]["declaredLayers"]
                if info["protected"] != layers["dpkgProtectedField"]:
                    raise AssertionError(
                        f"{deb.name}: Protected={info['protected']} != manifest {layers['dpkgProtectedField']}"
                    )
                if info["prermGuard"] != layers["prermGuard"]:
                    raise AssertionError(
                        f"{deb.name}: prermGuard={info['prermGuard']} != manifest {layers['prermGuard']}"
                    )
                dist_checked += 1

    # Validate vendor packages and amd64/arm64 dual-arch parity
    vendor_checked = 0
    vendor_dir = root / "packages" / "vendor"
    if check_vendor and vendor_dir.is_dir():
        by_vendor_arch: dict[str, dict[str, dict[str, Any]]] = {}
        for deb in sorted(vendor_dir.glob("*.deb")):
            info = extract_deb_control_info(deb)
            pkg_name = info["package"]
            if pkg_name not in by_name:
                raise AssertionError(f"Vendor .deb {deb.name} ({pkg_name}) is not in core-protection-manifest.json")
            layers = by_name[pkg_name]["declaredLayers"]
            if info["protected"] != layers["dpkgProtectedField"]:
                raise AssertionError(
                    f"Vendor {deb.name}: Protected={info['protected']} != manifest {layers['dpkgProtectedField']}"
                )
            if info["prermGuard"] != layers["prermGuard"]:
                raise AssertionError(
                    f"Vendor {deb.name}: prermGuard={info['prermGuard']} != manifest {layers['prermGuard']}"
                )
            by_vendor_arch.setdefault(pkg_name, {})[info["arch"]] = info
            vendor_checked += 1

        for pkg_name, arch_map in by_vendor_arch.items():
            if set(arch_map.keys()) != set(expected_vendor_archs):
                scope_label = "dual-arch" if len(expected_vendor_archs) == len(ARCHS) else "scoped-arch"
                raise AssertionError(
                    f"Vendor {pkg_name} {scope_label} mismatch: found {sorted(arch_map.keys())}, expected {list(expected_vendor_archs)}"
                )
            if set(expected_vendor_archs) == set(ARCHS):
                amd = arch_map["amd64"]
                arm = arch_map["arm64"]
                for fld in ("version", "protected", "prermGuard", "depends"):
                    if amd[fld] != arm[fld]:
                        raise AssertionError(
                            f"Vendor {pkg_name} {fld} mismatch between amd64 ({amd[fld]!r}) and arm64 ({arm[fld]!r})"
                        )

    return {
        "manifestPackages": len(by_name),
        "requiredCoreCount": len(expected_never_auto),
        "repoChecked": repo_checked,
        "distChecked": dist_checked,
        "vendorChecked": vendor_checked,
        "vendorArchs": list(expected_vendor_archs),
    }


def _expect_failure(fn, needle: str, label: str) -> None:
    try:
        fn()
    except AssertionError as exc:
        if needle not in str(exc):
            raise AssertionError(f"Self-test '{label}': expected '{needle}' in {exc}") from exc
        return
    raise AssertionError(f"Self-test '{label}' unexpectedly succeeded")


def run_self_test(repo_root: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="nido-core-prot-test-") as td:
        tmp = Path(td)
        # Copy only text manifests/repo control files to synthetic root
        for rel in (
            "docs/core-protection-manifest.json",
            "packages/nido-desktop-settings/files/etc/apt/apt.conf.d/50-nidoos-never-autoremove",
            "packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper",
        ):
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(repo_root / rel, dst)
        for ctrl in (repo_root / "packages").glob("*/DEBIAN/control"):
            rel_dir = ctrl.parent.relative_to(repo_root)
            (tmp / rel_dir).mkdir(parents=True, exist_ok=True)
            for item in ctrl.parent.iterdir():
                if item.is_file():
                    shutil.copy2(item, tmp / rel_dir / item.name)

        res = validate_repo(tmp, check_dist=False, check_vendor=False)
        assert res["manifestPackages"] == 16 and res["requiredCoreCount"] == 11, res

        # Case A: Missing NeverAutoRemove entry detected
        na_file = tmp / "packages/nido-desktop-settings/files/etc/apt/apt.conf.d/50-nidoos-never-autoremove"
        na_orig = na_file.read_text(encoding="utf-8")
        na_file.write_text(na_orig.replace('"^nidobox$";\n', ""), encoding="utf-8")
        _expect_failure(lambda: validate_repo(tmp, check_dist=False, check_vendor=False), "NeverAutoRemove mismatch", "missing_never_autoremove")
        na_file.write_text(na_orig, encoding="utf-8")

        # Case B: Downgrading nidobox/nidooffice-desktop policy detected
        mf_file = tmp / "docs/core-protection-manifest.json"
        mf_orig = mf_file.read_text(encoding="utf-8")
        mf_bad = json.loads(mf_orig)
        for p in mf_bad["packages"]:
            if p["package"] == "nidobox":
                p["protectionPolicy"] = "optional"
        mf_file.write_text(json.dumps(mf_bad), encoding="utf-8")
        _expect_failure(lambda: validate_repo(tmp, check_dist=False, check_vendor=False), "MUST stay 'required-core'", "downgraded_nidobox")
        mf_file.write_text(mf_orig, encoding="utf-8")

        # Case C: Mismatched Protected: yes detected
        hub_ctrl = tmp / "packages/nido-hub/DEBIAN/control"
        hc_orig = hub_ctrl.read_text(encoding="utf-8")
        hub_ctrl.write_text(hc_orig.replace("Protected: yes\n", ""), encoding="utf-8")
        _expect_failure(lambda: validate_repo(tmp, check_dist=False, check_vendor=False), "Protected: yes=False != manifest True", "missing_protected_field")
        hub_ctrl.write_text(hc_orig, encoding="utf-8")

        # Case D: Architecture scope validation (default requires dual-arch; explicit scope isolates single arch)
        assert _parse_vendor_archs(None) == ARCHS
        assert _parse_vendor_archs("amd64") == ("amd64",)
        assert _parse_vendor_archs("arm64,amd64") == ARCHS
        _expect_failure(lambda: _parse_vendor_archs("riscv64"), "Unsupported --vendor-archs", "invalid_vendor_arch")
        _expect_failure(lambda: _parse_vendor_archs(""), "at least one architecture", "empty_vendor_arch")

        # Synthetic single-arch vendor .deb check (default dual-arch MUST reject; --vendor-archs amd64 passes)
        deb_builder = repo_root / "scripts" / "build_deb_portable.py"
        if deb_builder.is_file():
            ime_stage = tmp / "_ime_stage"
            shutil.copytree(repo_root / "packages/nido-ime-bridge/DEBIAN", ime_stage / "DEBIAN")
            (ime_stage / "files").mkdir(parents=True, exist_ok=True)
            ictrl = ime_stage / "DEBIAN/control"
            ictrl.write_text(ictrl.read_text(encoding="utf-8").replace("@ARCH@", "amd64"), encoding="utf-8")
            vdir = tmp / "packages/vendor"
            vdir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [sys.executable, str(deb_builder), "--source-dir", str(ime_stage), "--output", str(vdir / "nido-ime-bridge_0.2.14_amd64.deb")],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _expect_failure(
                lambda: validate_repo(tmp, check_dist=False, check_vendor=True),
                "dual-arch mismatch",
                "single_arch_rejected_by_default",
            )
            scoped = validate_repo(tmp, check_dist=False, check_vendor=True, vendor_archs=("amd64",))
            assert scoped["vendorChecked"] == 1 and scoped["vendorArchs"] == ["amd64"], scoped
            _expect_failure(
                lambda: validate_repo(tmp, check_dist=False, check_vendor=True, vendor_archs=("arm64",)),
                "scoped-arch mismatch",
                "wrong_single_arch_rejected",
            )
            shutil.rmtree(vdir)
            shutil.rmtree(ime_stage)

    print("validate_core_protection self-test passed (synthetic pass, 3 policy guards, and dual/single-arch vendor scope guards).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate NidoOS Core Protection Manifest.")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent),
        help="Repository root directory",
    )
    parser.add_argument("--no-dist", action="store_true", help="Skip packages/dist/*.deb checks")
    parser.add_argument("--no-vendor", action="store_true", help="Skip packages/vendor/*.deb checks")
    parser.add_argument(
        "--vendor-archs",
        default="amd64,arm64",
        help="Comma-separated vendor architectures required per vendor package (default: amd64,arm64)",
    )
    parser.add_argument("--self-test", action="store_true", help="Run validator self-tests")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if args.self_test:
        run_self_test(root)
        return 0

    summary = validate_repo(
        root,
        check_dist=not args.no_dist,
        check_vendor=not args.no_vendor,
        vendor_archs=args.vendor_archs,
    )
    print(
        "Core protection manifest verified cleanly: "
        f"{summary['manifestPackages']} packages ({summary['requiredCoreCount']} required-core), "
        f"repo={summary['repoChecked']}, dist={summary['distChecked']}, vendor={summary['vendorChecked']} "
        f"(vendorArchs={','.join(summary['vendorArchs'])})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
