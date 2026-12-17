#!/usr/bin/env python3
"""Generate a static Debian APT repository tree in `apt-repo/`."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import lzma
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

SUITES = ("resolute", "noble")
ARCHES = ("amd64", "arm64")
DEFAULT_VALID_DAYS = 90
DEFAULT_WARN_SIZE_MB = 23.0
DEFAULT_MAX_SIZE_MB = 24.5
PAGES_PER_FILE_LIMIT_BYTES = 25 * 1024 * 1024


def check_deb_size_limits(
    deb_paths: list[Path],
    warn_size_mb: float = DEFAULT_WARN_SIZE_MB,
    max_size_mb: float = DEFAULT_MAX_SIZE_MB,
) -> list[str]:
    """Warn or fail early when a .deb approaches the 25 MiB static hosting per-file cap."""
    warnings: list[str] = []
    warn_bytes = int(warn_size_mb * 1024 * 1024) if warn_size_mb > 0 else 0
    max_bytes = int(max_size_mb * 1024 * 1024) if max_size_mb > 0 else 0

    for p in deb_paths:
        size = p.stat().st_size
        mib = size / (1024 * 1024)
        headroom_mib = (PAGES_PER_FILE_LIMIT_BYTES - size) / (1024 * 1024)
        if max_bytes > 0 and size > max_bytes:
            raise ValueError(
                f"Package {p.name} is {mib:.2f} MiB ({size} bytes), exceeding max-size limit "
                f"{max_size_mb:.2f} MiB (25 MiB static Pages per-file cap). "
                "Move /pool/* to object storage or reduce package size."
            )
        if warn_bytes > 0 and size >= warn_bytes:
            msg = (
                f"[WARN] {p.name} is {mib:.2f} MiB ({size} bytes) — only {headroom_mib:.2f} MiB "
                "headroom left before the 25.00 MiB static Pages limit; plan /pool/* migration to R2."
            )
            print(msg, file=sys.stderr)
            warnings.append(msg)
    return warnings


def _parse_ar_members(deb_bytes: bytes) -> dict[str, bytes]:
    if not deb_bytes.startswith(b"!<arch>\n"):
        raise ValueError("Invalid .deb file: missing !<arch> magic header")
    pos = 8
    members: dict[str, bytes] = {}
    while pos + 60 <= len(deb_bytes):
        header = deb_bytes[pos : pos + 60]
        pos += 60
        name = header[0:16].decode("ascii", errors="replace").strip().rstrip("/")
        size = int(header[48:58].decode("ascii").strip())
        payload = deb_bytes[pos : pos + size]
        members[name] = payload
        pos += size + (size % 2)
    return members


def extract_control_text(deb_path: Path) -> str:
    members = _parse_ar_members(deb_path.read_bytes())
    raw_tar: bytes | None = None
    if "control.tar.gz" in members:
        raw_tar = gzip.decompress(members["control.tar.gz"])
    elif "control.tar.xz" in members:
        raw_tar = lzma.decompress(members["control.tar.xz"])
    elif "control.tar.zst" in members:
        raw_tar = subprocess.run(
            ["zstd", "-dc"], input=members["control.tar.zst"], check=True, capture_output=True
        ).stdout
    elif "control.tar" in members:
        raw_tar = members["control.tar"]
    else:
        raise ValueError(f"Unsupported control archive format in {deb_path}: {list(members.keys())}")

    with tarfile.open(fileobj=io.BytesIO(raw_tar), mode="r:") as tf:
        for member in tf.getmembers():
            if member.name in ("./control", "control"):
                fobj = tf.extractfile(member)
                if fobj is None:
                    break
                return fobj.read().decode("utf-8")
    raise ValueError(f"No ./control found inside {deb_path}")


def _hashes(data: bytes) -> tuple[str, str, str]:
    return (
        hashlib.md5(data).hexdigest(),
        hashlib.sha1(data).hexdigest(),
        hashlib.sha256(data).hexdigest(),
    )


def _collect_stanza(deb_path: Path, pool_main: Path, out_dir: Path) -> tuple[str, str, str, str]:
    control_text = extract_control_text(deb_path).strip()
    pkg_name = ""
    pkg_arch = "all"
    pkg_ver = ""
    for line in control_text.splitlines():
        if line.startswith("Package:"):
            pkg_name = line.split(":", 1)[1].strip()
        elif line.startswith("Architecture:"):
            pkg_arch = line.split(":", 1)[1].strip()
        elif line.startswith("Version:"):
            pkg_ver = line.split(":", 1)[1].strip()

    subdir = pool_main / (pkg_name[:1] or "n") / (pkg_name or deb_path.stem)
    subdir.mkdir(parents=True, exist_ok=True)
    dest_deb = subdir / deb_path.name
    shutil.copy2(deb_path, dest_deb)

    raw_bytes = deb_path.read_bytes()
    md5, sha1, sha256 = _hashes(raw_bytes)
    rel_filename = dest_deb.relative_to(out_dir).as_posix()

    stanza = (
        f"{control_text}\n"
        f"Filename: {rel_filename}\n"
        f"Size: {len(raw_bytes)}\n"
        f"MD5sum: {md5}\n"
        f"SHA1: {sha1}\n"
        f"SHA256: {sha256}\n"
    )
    return pkg_name, pkg_arch, pkg_ver, stanza


def build_apt_repo(
    dist_dir: Path,
    out_dir: Path,
    vendor_dir: Path | None = None,
    native_dir: Path | None = None,
    native_suites: tuple[str, ...] = ("resolute",),
    valid_days: int = DEFAULT_VALID_DAYS,
    warn_size_mb: float = DEFAULT_WARN_SIZE_MB,
    max_size_mb: float = DEFAULT_MAX_SIZE_MB,
    write_headers: bool = True,
) -> None:
    deb_files = sorted(dist_dir.glob("*.deb"))
    if vendor_dir is not None and vendor_dir.is_dir():
        deb_files.extend(sorted(vendor_dir.glob("*.deb")))
    if not deb_files:
        raise FileNotFoundError(f"No .deb files found in {dist_dir}")

    native_files: list[Path] = []
    if native_dir is not None and native_dir.is_dir():
        native_files = sorted(native_dir.glob("*.deb"))

    check_deb_size_limits(
        deb_files + native_files,
        warn_size_mb=warn_size_mb,
        max_size_mb=max_size_mb,
    )

    if out_dir.exists():
        shutil.rmtree(out_dir)

    pool_main = out_dir / "pool" / "main"
    pool_main.mkdir(parents=True, exist_ok=True)

    # Map (suite, arch, pkg_name, pkg_ver) -> (priority, stanza), where arch-specific beats 'all'
    entries_by_suite_arch: dict[tuple[str, str], dict[tuple[str, str], tuple[int, str]]] = {
        (suite, arch): {} for suite in SUITES for arch in ARCHES
    }

    for deb_path in deb_files:
        pkg_name, pkg_arch, pkg_ver, stanza = _collect_stanza(deb_path, pool_main, out_dir)
        target_arches = ARCHES if pkg_arch == "all" else (pkg_arch,) if pkg_arch in ARCHES else ()
        prio = 1 if pkg_arch == "all" else 2
        for suite in SUITES:
            for arch in target_arches:
                key = (pkg_name, pkg_ver)
                cur = entries_by_suite_arch[(suite, arch)].get(key)
                if cur is None or prio >= cur[0]:
                    entries_by_suite_arch[(suite, arch)][key] = (prio, stanza)

    for deb_path in native_files:
        pkg_name, pkg_arch, pkg_ver, stanza = _collect_stanza(deb_path, pool_main, out_dir)
        target_arches = ARCHES if pkg_arch == "all" else (pkg_arch,) if pkg_arch in ARCHES else ()
        for suite in native_suites:
            if suite not in SUITES:
                continue
            for arch in target_arches:
                entries_by_suite_arch[(suite, arch)][(pkg_name, pkg_ver)] = (3, stanza)

    now_dt = datetime.now(timezone.utc)
    now_rfc2822 = now_dt.strftime("%a, %d %b %Y %H:%M:%S +0000")
    valid_until_rfc2822 = (
        (now_dt + timedelta(days=valid_days)).strftime("%a, %d %b %Y %H:%M:%S +0000")
        if valid_days > 0
        else None
    )

    for suite in SUITES:
        suite_dir = out_dir / "dists" / suite
        release_entries: list[tuple[str, int, str, str, str]] = []

        for arch in ARCHES:
            bin_dir = suite_dir / "main" / f"binary-{arch}"
            bin_dir.mkdir(parents=True, exist_ok=True)
            stanzas = [
                stanza for _, (_, stanza) in sorted(entries_by_suite_arch[(suite, arch)].items())
            ]
            pkg_content = "\n".join(stanzas)
            if pkg_content and not pkg_content.endswith("\n"):
                pkg_content += "\n"
            pkg_bytes = pkg_content.encode("utf-8")
            pkg_gz_bytes = gzip.compress(pkg_bytes, mtime=0)

            (bin_dir / "Packages").write_bytes(pkg_bytes)
            (bin_dir / "Packages.gz").write_bytes(pkg_gz_bytes)

            for fname, fbytes in (("Packages", pkg_bytes), ("Packages.gz", pkg_gz_bytes)):
                rel = f"main/binary-{arch}/{fname}"
                md5, sha1, sha256 = _hashes(fbytes)
                release_entries.append((rel, len(fbytes), md5, sha1, sha256))

        lines = [
            "Origin: Ubuntu-Nido",
            "Label: Ubuntu-Nido",
            f"Suite: {suite}",
            f"Codename: {suite}",
            f"Date: {now_rfc2822}",
        ]
        if valid_until_rfc2822:
            lines.append(f"Valid-Until: {valid_until_rfc2822}")
        lines.extend(
            [
                f"Architectures: {' '.join(ARCHES)}",
                "Components: main",
                "Description: Ubuntu-Nido APT repository",
                "MD5Sum:",
            ]
        )
        for rel, size, md5, _, _ in release_entries:
            lines.append(f" {md5} {size:>16} {rel}")
        lines.append("SHA1:")
        for rel, size, _, sha1, _ in release_entries:
            lines.append(f" {sha1} {size:>16} {rel}")
        lines.append("SHA256:")
        for rel, size, _, _, sha256 in release_entries:
            lines.append(f" {sha256} {size:>16} {rel}")

        (suite_dir / "Release").write_text("\n".join(lines) + "\n", encoding="utf-8")

    if write_headers:
        headers_txt = (
            "/*\n"
            "  Strict-Transport-Security: max-age=31536000; includeSubDomains\n"
            "  X-Content-Type-Options: nosniff\n"
            "  Referrer-Policy: strict-origin-when-cross-origin\n\n"
            "/dists/*\n"
            "  Cache-Control: public, max-age=60, must-revalidate\n\n"
            "/ubuntu-nido.asc\n"
            "  Cache-Control: public, max-age=3600, must-revalidate\n\n"
            "/pool/*\n"
            "  Cache-Control: public, max-age=31536000, immutable\n"
        )
        (out_dir / "_headers").write_text(headers_txt, encoding="utf-8")

    index_html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>NidoOS Official APT Repository</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #0B1117; color: #EDF3F2; margin: 0; padding: 3rem 1.5rem; line-height: 1.6; }
    main { max-width: 720px; margin: 0 auto; }
    h1 { font-size: 1.75rem; margin-bottom: 0.5rem; }
    p, li { color: #8FA5A3; }
    a { color: #14B8A6; text-decoration: none; }
    a:hover { text-decoration: underline; }
    pre { background: #121B24; border: 1px solid rgba(215, 234, 230, 0.12); border-radius: 8px; padding: 1rem; overflow-x: auto; color: #EDF3F2; }
    code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  </style>
</head>
<body>
  <main>
    <h1>NidoOS Official APT Repository</h1>
    <p>GPG-signed Debian package repository for <a href="https://nidoos.nido-holdings.com">NidoOS</a> supporting Ubuntu 26.04 LTS (<code>resolute</code>) and Ubuntu 24.04 LTS (<code>noble</code>) on <code>amd64</code> and <code>arm64</code>.</p>
    <ul>
      <li>Website: <a href="https://nidoos.nido-holdings.com">https://nidoos.nido-holdings.com</a></li>
      <li>Repository Signing Key: <a href="/ubuntu-nido.asc">ubuntu-nido.asc</a> (Fingerprint: <code>AC980631CB8BA9D2602A0990528AF2083F61DC2F</code>)</li>
      <li>Release Metadata: <a href="/dists/resolute/InRelease">dists/resolute/InRelease</a> &middot; <a href="/dists/noble/InRelease">dists/noble/InRelease</a></li>
      <li>Source &amp; Issue Tracker: <a href="https://github.com/stevedat/NidoHub">github.com/stevedat/NidoHub</a></li>
    </ul>
    <pre><code>Types: deb
URIs: https://apt.nido-holdings.com
Suites: resolute
Components: main
Signed-By: /etc/apt/keyrings/ubuntu-nido.asc</code></pre>
  </main>
</body>
</html>
"""
    (out_dir / "index.html").write_text(index_html, encoding="utf-8")

    total_pkgs = len(deb_files) + len(native_files)
    print(f"Generated static APT repository in {out_dir} ({total_pkgs} package(s))")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build static APT repository from .deb artifacts.")
    parser.add_argument("--dist-dir", type=Path, default=Path("packages/dist"))
    parser.add_argument("--vendor-dir", type=Path, default=Path("packages/vendor"))
    parser.add_argument("--native-dir", type=Path, default=None, help="Optional Stage 2 native .deb directory (applied to resolute)")
    parser.add_argument("--out-dir", type=Path, default=Path("apt-repo"))
    parser.add_argument("--valid-days", type=int, default=DEFAULT_VALID_DAYS, help="Valid-Until lifetime in days (0 disables)")
    parser.add_argument("--warn-size-mb", type=float, default=DEFAULT_WARN_SIZE_MB, help="Warn when a .deb reaches this MiB size")
    parser.add_argument("--max-size-mb", type=float, default=DEFAULT_MAX_SIZE_MB, help="Fail when a .deb exceeds this MiB size (0 disables)")
    args = parser.parse_args()
    build_apt_repo(
        args.dist_dir.resolve(),
        args.out_dir.resolve(),
        args.vendor_dir.resolve(),
        native_dir=args.native_dir.resolve() if args.native_dir else None,
        valid_days=args.valid_days,
        warn_size_mb=args.warn_size_mb,
        max_size_mb=args.max_size_mb,
    )


if __name__ == "__main__":
    main()
