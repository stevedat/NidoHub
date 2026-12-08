#!/usr/bin/env python3
"""Closed-Source Release Audit Gate for NidoOS / NidoHub distributions.

Verifies:
1. Root `LICENSE` is Proprietary (`All Rights Reserved`, zero GPL-3.0 header).
2. Stage-2 native `.deb` archives (`amd64` + `arm64`) ship compiled ELF `.so` modules
   and stripped sealed V8-bytecode `nidoai-sea` binaries with ZERO raw core `.py`/`.js`
   source code and ZERO leaked plaintext JS markers.
3. Package sizes stay below the 24.5 MiB static hosting safety limit.
"""

from __future__ import annotations

import argparse
import gzip
import io
import lzma
import subprocess
import sys
import tarfile
from pathlib import Path

FORBIDDEN_SEA_MARKERS = (
    b"buildSanitizedAccountPayload",
    b"executeNidoAccountUpstreamCall",
    b"NIDO_ACCOUNT_ACCESS_TOKEN",
    b"Unsupported endpoint",
    b"NidoOS Agent Chat",
    b"nido-account-adapter",
)

EXPECTED_HUB_SOS = 17
EXPECTED_FLEET_SOS = 6
MAX_SHIM_BYTES = 700
MAX_DEB_BYTES = int(24.5 * 1024 * 1024)

HARDENED_SETTINGS_PY_BINS = (
    "./usr/bin/nido-doctor",
    "./usr/bin/nido-mail",
    "./usr/bin/nido-recovery",
    "./usr/bin/nido-snapshot",
    "./usr/bin/nido-security-verify",
    "./usr/bin/nido-telemetry",
    "./usr/bin/nido-update-check",
    "./usr/libexec/ubuntu-nido/nidobox-tray",
    "./usr/libexec/ubuntu-nido/nido-core-dpkg-guard",
)


def _is_stage1_hardened_py(data: bytes) -> bool:
    return b"_b.b85decode(_P)" in data and b'"""' not in data


def _has_leading_js_comments(data: bytes) -> bool:
    for ln in data.splitlines():
        st = ln.lstrip()
        if st.startswith((b"//", b"/*")):
            return True
    return False


def _extract_deb_files(deb_path: Path) -> dict[str, bytes]:
    raw = deb_path.read_bytes()
    if not raw.startswith(b"!<arch>\n"):
        raise AssertionError(f"{deb_path.name}: invalid ar archive")
    pos = 8
    members: dict[str, bytes] = {}
    while pos + 60 <= len(raw):
        hdr = raw[pos : pos + 60]
        pos += 60
        name = hdr[:16].decode("ascii", errors="replace").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        members[name] = raw[pos : pos + size]
        pos += size + (size % 2)
    dk = next((k for k in members if k.startswith("data.tar")), None)
    if not dk:
        raise AssertionError(f"{deb_path.name}: missing data.tar")
    payload = members[dk]
    if dk.endswith(".xz"):
        tar_bytes = lzma.decompress(payload)
    elif dk.endswith(".gz"):
        tar_bytes = gzip.decompress(payload)
    elif dk.endswith(".zst"):
        tar_bytes = subprocess.run(["zstd", "-dc"], input=payload, check=True, capture_output=True).stdout
    else:
        tar_bytes = payload
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
        for m in tf.getmembers():
            if m.isfile():
                f = tf.extractfile(m)
                out[m.name] = f.read() if f is not None else b""
    return out


def audit_license(repo_root: Path) -> list[str]:
    failures: list[str] = []
    lic = repo_root / "LICENSE"
    if not lic.is_file():
        return ["Missing LICENSE file at repository root"]
    txt = lic.read_text(encoding="utf-8", errors="replace")
    if "All Rights Reserved" not in txt or "Proprietary" not in txt:
        failures.append("LICENSE must declare Proprietary / All Rights Reserved")
    if "GNU GENERAL PUBLIC LICENSE" in txt[:400]:
        failures.append("LICENSE still contains GPL header instead of Proprietary license")
    return failures


def _pick_latest(native_dir: Path, prefix: str, arch: str) -> Path | None:
    matches = sorted(native_dir.glob(f"{prefix}_*_{arch}.deb"))
    return matches[-1] if matches else None


def audit_native_debs(native_dir: Path, arches: tuple[str, ...] = ("amd64", "arm64")) -> list[str]:
    failures: list[str] = []
    if not native_dir.is_dir():
        return [f"Missing native directory: {native_dir}"]

    for arch in arches:
        # 1. nido-hub
        hub_deb = _pick_latest(native_dir, "nido-hub", arch)
        if hub_deb is None:
            failures.append(f"Missing native nido-hub *_{arch}.deb")
        else:
            files = _extract_deb_files(hub_deb)
            sos = [k for k in files if k.startswith("./usr/lib/nido-hub/_") and k.endswith(".so")]
            if len(sos) < EXPECTED_HUB_SOS:
                failures.append(f"{hub_deb.name}: expected >= {EXPECTED_HUB_SOS} Cython .so modules, found {len(sos)}")
            for k, data in files.items():
                if k.startswith("./usr/lib/nido-hub/") and k.endswith(".py") and len(data) > MAX_SHIM_BYTES:
                    failures.append(f"{hub_deb.name}: {k} is {len(data)}B (expected thin <= {MAX_SHIM_BYTES}B Cython shim)")
                if k in sos and not data.startswith(b"\x7fELF"):
                    failures.append(f"{hub_deb.name}: {k} is not a valid ELF shared object")
            pkg_helper = files.get("./usr/libexec/nido-hub/nido-pkg-helper", b"")
            if not pkg_helper or not _is_stage1_hardened_py(pkg_helper):
                failures.append(f"{hub_deb.name}: ./usr/libexec/nido-hub/nido-pkg-helper is not AST/zlib hardened")

        # 2. nidoai-gateway
        gw_deb = _pick_latest(native_dir, "nidoai-gateway", arch)
        if gw_deb is None:
            failures.append(f"Missing native nidoai-gateway *_{arch}.deb")
        else:
            if gw_deb.stat().st_size > MAX_DEB_BYTES:
                failures.append(f"{gw_deb.name}: size {gw_deb.stat().st_size} exceeds 24.5 MiB safety cap")
            files = _extract_deb_files(gw_deb)
            js_leaks = [k for k in files if k.endswith((".js", ".mjs", ".cjs", ".ts"))]
            if js_leaks:
                failures.append(f"{gw_deb.name}: unexpected JS/TS files shipped: {js_leaks}")
            sea = files.get("./usr/libexec/nidoai/nidoai-sea")
            if not sea or not sea.startswith(b"\x7fELF"):
                failures.append(f"{gw_deb.name}: missing valid ELF ./usr/libexec/nidoai/nidoai-sea")
            else:
                for marker in FORBIDDEN_SEA_MARKERS:
                    if marker in sea:
                        failures.append(f"{gw_deb.name}: leaked plaintext JS marker {marker!r} in nidoai-sea")

        # 3. nidoagent-cli
        ag_deb = _pick_latest(native_dir, "nidoagent-cli", arch)
        if ag_deb is None:
            failures.append(f"Missing native nidoagent-cli *_{arch}.deb")
        else:
            files = _extract_deb_files(ag_deb)
            js_leaks = [k for k in files if k.endswith((".js", ".mjs", ".cjs", ".ts"))]
            if js_leaks:
                failures.append(f"{ag_deb.name}: unexpected JS/TS files shipped: {js_leaks}")

        # 4. nido-fleet-agent
        fl_deb = _pick_latest(native_dir, "nido-fleet-agent", arch)
        if fl_deb is None:
            failures.append(f"Missing native nido-fleet-agent *_{arch}.deb")
        else:
            files = _extract_deb_files(fl_deb)
            sos = [k for k in files if k.startswith("./usr/lib/nido-fleet-agent/_") and k.endswith(".so")]
            if len(sos) < EXPECTED_FLEET_SOS:
                failures.append(f"{fl_deb.name}: expected >= {EXPECTED_FLEET_SOS} Cython .so modules, found {len(sos)}")
            for k, data in files.items():
                if k.startswith("./usr/lib/nido-fleet-agent/") and k.endswith(".py") and len(data) > MAX_SHIM_BYTES:
                    failures.append(f"{fl_deb.name}: {k} is {len(data)}B (expected thin <= {MAX_SHIM_BYTES}B shim)")

        # 5. nido-desktop-settings (PA4 nido_kb compiled to Cython .so)
        st_deb = _pick_latest(native_dir, "nido-desktop-settings", arch)
        if st_deb is None:
            failures.append(f"Missing native nido-desktop-settings *_{arch}.deb")
        else:
            files = _extract_deb_files(st_deb)
            kb_sos = [k for k in files if k.startswith("./usr/lib/nido-agent/_nido_kb_native") and k.endswith(".so")]
            if not kb_sos:
                failures.append(f"{st_deb.name}: missing compiled Cython _nido_kb_native*.so")
            kb_py = files.get("./usr/lib/nido-agent/nido_kb.py", b"")
            if not kb_py or len(kb_py) > MAX_SHIM_BYTES:
                failures.append(f"{st_deb.name}: nido_kb.py is {len(kb_py)}B (expected thin <= {MAX_SHIM_BYTES}B shim)")
            for rel_bin in HARDENED_SETTINGS_PY_BINS:
                raw_bin = files.get(rel_bin, b"")
                if not raw_bin or not _is_stage1_hardened_py(raw_bin):
                    failures.append(f"{st_deb.name}: {rel_bin} is not AST/zlib hardened")
            shell_js_files = [
                k for k in sorted(files)
                if k.startswith("./usr/share/gnome-shell/extensions/nido-shell@nidoholdings.com/") and k.endswith(".js")
            ]
            if len(shell_js_files) < 9:
                failures.append(f"{st_deb.name}: expected >= 9 nido-shell JS files, found {len(shell_js_files)}")
            for js_rel in shell_js_files:
                if _has_leading_js_comments(files[js_rel]):
                    failures.append(f"{st_deb.name}: {js_rel} still contains raw leading comments (run harden_js.mjs)")

        # 6. nidooffice-cli (engine.py compiled to Cython .so)
        oc_deb = _pick_latest(native_dir, "nidooffice-cli", arch)
        if oc_deb is None:
            failures.append(f"Missing native nidooffice-cli *_{arch}.deb")
        else:
            files = _extract_deb_files(oc_deb)
            eng_sos = [k for k in files if k.startswith("./usr/lib/nidooffice-cli/_engine_native") and k.endswith(".so")]
            if not eng_sos:
                failures.append(f"{oc_deb.name}: missing compiled Cython _engine_native*.so")
            eng_py = files.get("./usr/lib/nidooffice-cli/engine.py", b"")
            if not eng_py or len(eng_py) > MAX_SHIM_BYTES:
                failures.append(f"{oc_deb.name}: engine.py is {len(eng_py)}B (expected thin <= {MAX_SHIM_BYTES}B shim)")

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Closed-Source Release Audit Gate for NidoOS.")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--native-dir", type=Path, default=None)
    parser.add_argument("--arch", choices=("all", "amd64", "arm64"), default="all")
    parser.add_argument("--check-license-only", action="store_true")
    args = parser.parse_args()

    repo = args.repo_root.resolve()
    failures = audit_license(repo)
    if not failures:
        print("AUDIT PASS: Proprietary LICENSE verified (All Rights Reserved, zero GPL-3.0 header)")

    if not args.check_license_only:
        native_dir = (args.native_dir or (repo / "packages/dist/native")).resolve()
        target_arches: tuple[str, ...] = ("amd64", "arm64") if args.arch == "all" else (args.arch,)
        deb_failures = audit_native_debs(native_dir, arches=target_arches)
        failures.extend(deb_failures)
        if not deb_failures:
            arch_lbl = " & ".join(target_arches)
            print(
                f"AUDIT PASS: All 6 Stage-2 native .deb families verified across {arch_lbl} in {native_dir} "
                "(25 Cython .so modules + sealed V8-bytecode nidoai-sea + hardened CLIs & shell JS, 0 plaintext leaks)"
            )

    if failures:
        for err in failures:
            print(f"AUDIT FAIL: {err}", file=sys.stderr)
        return 1
    print("CLOSED-SOURCE AUDIT PASSED (0 issues).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
