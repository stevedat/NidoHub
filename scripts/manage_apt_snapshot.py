#!/usr/bin/env python3
"""Safely verify and renew metadata for immutable NidoOS static APT snapshots.

Provides two operational commands:
  - `renew-metadata`: Updates ONLY `Date:` and `Valid-Until:` in existing
    `dists/{resolute,noble}/Release` files and re-signs `Release.gpg` +
    `InRelease`, without ever rebuilding or altering `/pool/*.deb` bytes
    (preserving `Cache-Control: immutable` compatibility).
  - `verify-snapshot`: Audits a snapshot directory before promoting to
    production (`InRelease` + detached `Release.gpg` signatures, `Valid-Until`,
    `Release` -> `Packages` -> `pool/*.deb` SHA-256 chain, `.deb` size cap,
    embedded `.sha256` + `.sha256.asc` manifest signatures, zero `._*` macOS
    sidecar files, and zero same-version `/pool/*` SHA-256 conflicts against a
    live production APT URL).
"""

from __future__ import annotations

import argparse
import email.utils
import gzip
import hashlib
import io
import lzma
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SUITES: tuple[str, ...] = ("resolute", "noble")
ARCHES: tuple[str, ...] = ("amd64", "arm64")
DEFAULT_VALID_DAYS = 90
DEFAULT_MIN_DAYS = 7.0
MAX_DEB_BYTES = int(24.5 * 1024 * 1024)
HTTP_USER_AGENT = "nido-apt-snapshot/1.0"


def _fmt_rfc2822_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")


def _parse_rfc2822_utc(raw: str) -> datetime:
    dt = email.utils.parsedate_to_datetime(raw.strip())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hashes(data: bytes) -> tuple[str, str, str]:
    return (
        hashlib.md5(data).hexdigest(),
        hashlib.sha1(data).hexdigest(),
        hashlib.sha256(data).hexdigest(),
    )


def _dearmor_keyring(asc_path: Path, out_gpg: Path) -> None:
    gpg = shutil.which("gpg")
    if not gpg:
        raise RuntimeError("gpg binary is required to dearmor keyring")
    res = subprocess.run(
        [gpg, "--batch", "--no-tty", "--dearmor"],
        input=asc_path.read_bytes(),
        capture_output=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"failed to dearmor {asc_path}: {res.stderr.decode('utf-8', 'replace').strip()}")
    out_gpg.write_bytes(res.stdout)


def _gpgv_verify(pub_gpg: Path, sig_or_clear: Path, payload: Path | None = None) -> tuple[bool, str]:
    gpgv = shutil.which("gpgv")
    if not gpgv:
        return False, "gpgv binary unavailable"
    cmd = [gpgv, "--keyring", str(pub_gpg), str(sig_or_clear)]
    if payload is not None:
        cmd.append(str(payload))
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return False, res.stderr.strip() or res.stdout.strip() or f"gpgv exit {res.returncode}"
    return True, "ok"


def _gpg_sign_file(gpg_key: str, src: Path, dst: Path, *, clearsign: bool) -> None:
    gpg = shutil.which("gpg")
    if not gpg:
        raise RuntimeError("gpg binary unavailable")
    cmd = [gpg, "--batch", "--yes", "--no-tty", "-u", gpg_key]
    passphrase = os.environ.get("APT_GPG_PASSPHRASE", "")
    stdin_bytes: bytes | None = None
    if passphrase:
        cmd.extend(["--pinentry-mode", "loopback", "--passphrase-fd", "0"])
        stdin_bytes = passphrase.encode("utf-8") + b"\n"
    if clearsign:
        cmd.extend(["--clearsign", "-o", str(dst), str(src)])
    else:
        cmd.extend(["-abs", "-o", str(dst), str(src)])
    res = subprocess.run(cmd, input=stdin_bytes, capture_output=True, check=False)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"gpg signing failed for {src}: {err}")


def _atomic_write_text(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def parse_release_index(text: str) -> tuple[dict[str, str], dict[str, dict[str, tuple[str, int]]]]:
    """Parse header fields and MD5Sum/SHA1/SHA256 index tables from Release text."""
    headers: dict[str, str] = {}
    sections: dict[str, dict[str, tuple[str, int]]] = {"MD5Sum": {}, "SHA1": {}, "SHA256": {}}
    cur_sec: str | None = None
    for raw in text.splitlines():
        if raw.startswith("-----BEGIN PGP SIGNATURE"):
            break
        if raw.startswith("-----BEGIN PGP SIGNED MESSAGE") or raw.startswith("Hash:"):
            continue
        if not raw.strip():
            cur_sec = None
            continue
        if raw[0].isspace() and cur_sec is not None:
            parts = raw.split()
            if len(parts) == 3 and parts[1].isdigit():
                sections[cur_sec][parts[2]] = (parts[0].lower(), int(parts[1]))
            continue
        cur_sec = None
        if ":" in raw:
            key, val = raw.split(":", 1)
            k = key.strip()
            v = val.strip()
            if k in sections and not v:
                cur_sec = k
            else:
                headers[k] = v
    return headers, sections


def rewrite_release_dates(release_text: str, now_utc: datetime, valid_days: int) -> str:
    """Update ONLY `Date:` and `Valid-Until:` lines while leaving checksum sections verbatim."""
    new_date = f"Date: {_fmt_rfc2822_utc(now_utc)}"
    new_valid = (
        f"Valid-Until: {_fmt_rfc2822_utc(now_utc + timedelta(days=valid_days))}"
        if valid_days > 0
        else None
    )
    lines = release_text.splitlines()
    out: list[str] = []
    saw_date = False
    saw_valid = False
    in_hash_section = False

    for line in lines:
        if line in ("MD5Sum:", "SHA1:", "SHA256:"):
            in_hash_section = True
        if not in_hash_section and line.startswith("Date:"):
            out.append(new_date)
            saw_date = True
            continue
        if not in_hash_section and line.startswith("Valid-Until:"):
            if new_valid is not None:
                out.append(new_valid)
                saw_valid = True
            continue
        out.append(line)

    if not saw_date:
        raise ValueError("Release file is missing required 'Date:' header")
    if new_valid is not None and not saw_valid:
        date_idx = out.index(new_date)
        out.insert(date_idx + 1, new_valid)
    return "\n".join(out) + "\n"


def parse_packages_stanzas(text: str) -> list[dict[str, str]]:
    """Parse Debian `Packages` stanzas into key->value dicts (single-line metadata)."""
    stanzas: list[dict[str, str]] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        fields: dict[str, str] = {}
        cur_key: str | None = None
        for line in block.splitlines():
            if not line:
                continue
            if line[0] in (" ", "\t") and cur_key is not None:
                fields[cur_key] = f"{fields[cur_key]}\n{line}"
            elif ":" in line:
                k, v = line.split(":", 1)
                cur_key = k.strip()
                fields[cur_key] = v.strip()
        if "Package" in fields:
            stanzas.append(fields)
    return stanzas


def _extract_deb_data_files(deb_path: Path) -> dict[str, bytes]:
    raw = deb_path.read_bytes()
    if not raw.startswith(b"!<arch>\n"):
        raise ValueError(f"{deb_path.name}: invalid Debian ar archive")
    pos = 8
    members: dict[str, bytes] = {}
    while pos + 60 <= len(raw):
        hdr = raw[pos : pos + 60]
        pos += 60
        name = hdr[:16].decode("ascii", errors="replace").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii", errors="replace").strip())
        members[name] = raw[pos : pos + size]
        pos += size + (size % 2)
    dk = next((k for k in members if k.startswith("data.tar")), None)
    if dk is None:
        raise ValueError(f"{deb_path.name}: missing data.tar member")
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
                fobj = tf.extractfile(m)
                out[m.name.lstrip(".")] = fobj.read() if fobj is not None else b""
    return out


def verify_deb_manifests(deb_path: Path, pub_gpg: Path, *, require_signed: bool = True) -> list[str]:
    """Verify embedded `/usr/share/nido-security/manifests/*.sha256` (+ `.asc`) inside a `.deb`."""
    errors: list[str] = []
    try:
        files = _extract_deb_data_files(deb_path)
    except Exception as exc:
        return [f"{deb_path.name}: failed to read payload ({exc})"]

    mf_paths = sorted(
        p for p in files if p.startswith("/usr/share/nido-security/manifests/") and p.endswith(".sha256")
    )
    if not mf_paths:
        return errors

    with tempfile.TemporaryDirectory(prefix="nido-deb-mf-") as td:
        tdir = Path(td)
        for mf_rel in mf_paths:
            mf_name = Path(mf_rel).name
            mf_bytes = files[mf_rel]
            sig_rel = f"{mf_rel}.asc"
            if sig_rel in files:
                mf_tmp = tdir / mf_name
                sig_tmp = tdir / f"{mf_name}.asc"
                mf_tmp.write_bytes(mf_bytes)
                sig_tmp.write_bytes(files[sig_rel])
                ok, detail = _gpgv_verify(pub_gpg, sig_tmp, mf_tmp)
                if not ok:
                    errors.append(f"{deb_path.name}: bad GPG signature on {mf_name}.asc ({detail})")
            elif require_signed:
                errors.append(f"{deb_path.name}: missing detached signature {mf_name}.asc")

            for raw_line in mf_bytes.decode("utf-8", errors="replace").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                parts = line.split("  ", 1)
                if len(parts) != 2 or len(parts[0]) != 64:
                    errors.append(f"{deb_path.name}: malformed manifest entry {raw_line!r}")
                    continue
                expected_sha, target_path = parts[0].lower(), parts[1]
                if target_path not in files:
                    errors.append(f"{deb_path.name}: manifest target missing in archive: {target_path}")
                    continue
                actual_sha = hashlib.sha256(files[target_path]).hexdigest().lower()
                if actual_sha != expected_sha:
                    errors.append(f"{deb_path.name}: manifest hash mismatch for {target_path}")
    return errors


def compare_against_prod_index(
    local_index: dict[tuple[str, str], list[dict[str, str]]],
    prod_index: dict[tuple[str, str], list[dict[str, str]]],
    *,
    require_exact_pool_match: bool = False,
) -> list[str]:
    """Ensure zero same-version or same-Filename SHA-256 conflicts against live production."""
    errors: list[str] = []
    local_by_file: dict[str, str] = {}
    prod_by_file: dict[str, str] = {}

    for (suite, arch), p_stanzas in sorted(prod_index.items()):
        l_stanzas = local_index.get((suite, arch), [])
        p_by_pv = {
            (s.get("Package", ""), s.get("Version", ""), s.get("Architecture", "")): s
            for s in p_stanzas
        }
        l_by_pv = {
            (s.get("Package", ""), s.get("Version", ""), s.get("Architecture", "")): s
            for s in l_stanzas
        }
        for s in p_stanzas:
            fn = s.get("Filename", "")
            sha = s.get("SHA256", "").lower()
            if fn and sha:
                prod_by_file[fn] = sha
        for s in l_stanzas:
            fn = s.get("Filename", "")
            sha = s.get("SHA256", "").lower()
            if fn and sha:
                local_by_file[fn] = sha

        for key, ps in sorted(p_by_pv.items()):
            ls = l_by_pv.get(key)
            if ls is None:
                continue
            psha = ps.get("SHA256", "").lower()
            lsha = ls.get("SHA256", "").lower()
            if psha != lsha:
                pkg, ver, parch = key
                errors.append(
                    f"same-version hash conflict ({suite}/{arch}) {pkg}={ver} ({parch}): "
                    f"local={lsha[:12]} != prod={psha[:12]} (breaks immutable /pool/* cache; bump Version or pin prod .deb)"
                )

    for fn in sorted(set(local_by_file) & set(prod_by_file)):
        if local_by_file[fn] != prod_by_file[fn]:
            msg = (
                f"immutable pool filename conflict {fn}: "
                f"local={local_by_file[fn][:12]} != prod={prod_by_file[fn][:12]}"
            )
            if msg not in errors:
                errors.append(msg)

    if require_exact_pool_match:
        only_local = sorted(set(local_by_file) - set(prod_by_file))
        only_prod = sorted(set(prod_by_file) - set(local_by_file))
        if only_local:
            errors.append(f"pool drift (extra local files in renew-metadata): {', '.join(only_local)}")
        if only_prod:
            errors.append(f"pool drift (missing prod files in renew-metadata): {', '.join(only_prod)}")

    return errors


def _fetch_url_text(url: str) -> str:
    curl = shutil.which("curl")
    if not curl:
        raise RuntimeError("curl binary is required to fetch live production APT index")
    res = subprocess.run(
        [curl, "-fsSL", "--max-time", "25", "-A", HTTP_USER_AGENT, url],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"failed to fetch {url}: {res.stderr.strip() or f'curl exit {res.returncode}'}")
    return res.stdout


def renew_metadata(
    repo_dir: Path,
    gpg_key: str,
    keyring_asc: Path,
    *,
    valid_days: int = DEFAULT_VALID_DAYS,
    suites: tuple[str, ...] = SUITES,
    now_utc: datetime | None = None,
) -> None:
    gpg = shutil.which("gpg")
    if not gpg:
        raise RuntimeError("gpg binary unavailable")
    chk = subprocess.run([gpg, "--batch", "--no-tty", "--list-secret-keys", gpg_key], capture_output=True, check=False)
    if chk.returncode != 0:
        raise RuntimeError(f"GPG secret key {gpg_key} not found in keyring; refusing unsigned metadata renewal")
    if not keyring_asc.is_file():
        raise FileNotFoundError(f"Missing public keyring: {keyring_asc}")

    now = now_utc or datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory(prefix="nido-apt-renew-") as td:
        pub_gpg = Path(td) / "pub.gpg"
        _dearmor_keyring(keyring_asc, pub_gpg)

        for suite in suites:
            suite_dir = repo_dir / "dists" / suite
            rel_path = suite_dir / "Release"
            if not rel_path.is_file():
                raise FileNotFoundError(f"Missing Release file: {rel_path}")
            original = rel_path.read_text(encoding="utf-8")
            _, sections = parse_release_index(original)
            sha256_map = sections["SHA256"]
            if not sha256_map:
                raise ValueError(f"{rel_path}: missing SHA256 index entries")
            # Confirm Packages/Packages.gz on disk already match existing Release before re-signing.
            for rel_item, (exp_sha, exp_sz) in sorted(sha256_map.items()):
                item_path = suite_dir / rel_item
                if not item_path.is_file():
                    raise FileNotFoundError(f"Missing indexed metadata file: {item_path}")
                data = item_path.read_bytes()
                if len(data) != exp_sz or hashlib.sha256(data).hexdigest().lower() != exp_sha:
                    raise ValueError(
                        f"{item_path} does not match existing {rel_path} checksum; "
                        "refusing metadata-only renew on a modified tree"
                    )

            updated = rewrite_release_dates(original, now, valid_days)
            _atomic_write_text(rel_path, updated)

            rel_gpg = suite_dir / "Release.gpg"
            inrel = suite_dir / "InRelease"
            _gpg_sign_file(gpg_key, rel_path, rel_gpg, clearsign=False)
            _gpg_sign_file(gpg_key, rel_path, inrel, clearsign=True)

            ok_in, d_in = _gpgv_verify(pub_gpg, inrel)
            if not ok_in:
                raise RuntimeError(f"Post-sign InRelease verification failed for {suite}: {d_in}")
            ok_det, d_det = _gpgv_verify(pub_gpg, rel_gpg, rel_path)
            if not ok_det:
                raise RuntimeError(f"Post-sign Release.gpg verification failed for {suite}: {d_det}")

    print(
        f"Renewed & re-signed APT Release metadata in {repo_dir} "
        f"(suites={','.join(suites)}, valid_days={valid_days}, /pool/* untouched)."
    )


def verify_snapshot(
    repo_dir: Path,
    keyring_asc: Path,
    *,
    prod_url: str = "",
    min_days: float = DEFAULT_MIN_DAYS,
    require_signed_debs: bool = True,
    require_exact_pool_match: bool = False,
    max_size_mb: float = 24.5,
    suites: tuple[str, ...] = SUITES,
    arches: tuple[str, ...] = ARCHES,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    now = now_utc or datetime.now(timezone.utc)

    if not repo_dir.is_dir():
        return {"ok": False, "errors": [f"Snapshot directory not found: {repo_dir}"], "debsChecked": 0}
    if not keyring_asc.is_file():
        return {"ok": False, "errors": [f"Keyring not found: {keyring_asc}"], "debsChecked": 0}

    apple_double = sorted(p.relative_to(repo_dir).as_posix() for p in repo_dir.rglob("._*"))
    if apple_double:
        errors.append(f"Found {len(apple_double)} AppleDouble sidecar file(s): {', '.join(apple_double[:5])}")

    snap_asc = repo_dir / "ubuntu-nido.asc"
    if not snap_asc.is_file():
        errors.append(f"Missing {snap_asc}")
    elif snap_asc.read_bytes().strip() != keyring_asc.read_bytes().strip():
        errors.append("Snapshot ubuntu-nido.asc differs from repository keyring")

    local_index: dict[tuple[str, str], list[dict[str, str]]] = {}
    referenced_debs: set[Path] = set()

    with tempfile.TemporaryDirectory(prefix="nido-apt-ver-") as td:
        pub_gpg = Path(td) / "pub.gpg"
        _dearmor_keyring(keyring_asc, pub_gpg)

        for suite in suites:
            sdir = repo_dir / "dists" / suite
            rel_p = sdir / "Release"
            rel_gpg = sdir / "Release.gpg"
            inrel_p = sdir / "InRelease"
            for req in (rel_p, rel_gpg, inrel_p):
                if not req.is_file():
                    errors.append(f"Missing {req.relative_to(repo_dir).as_posix()}")
            if not (rel_p.is_file() and rel_gpg.is_file() and inrel_p.is_file()):
                continue

            ok_in, d_in = _gpgv_verify(pub_gpg, inrel_p)
            if not ok_in:
                errors.append(f"{suite}/InRelease invalid GPG signature: {d_in}")
            ok_det, d_det = _gpgv_verify(pub_gpg, rel_gpg, rel_p)
            if not ok_det:
                errors.append(f"{suite}/Release.gpg invalid GPG signature: {d_det}")

            rel_txt = rel_p.read_text(encoding="utf-8")
            inrel_txt = inrel_p.read_text(encoding="utf-8")
            r_hdr, r_sec = parse_release_index(rel_txt)
            i_hdr, _ = parse_release_index(inrel_txt)
            if r_hdr.get("Valid-Until") != i_hdr.get("Valid-Until"):
                errors.append(f"{suite}: Release and InRelease Valid-Until mismatch")

            raw_vu = r_hdr.get("Valid-Until", "")
            if not raw_vu:
                errors.append(f"{suite}/Release missing Valid-Until header")
            else:
                vu_dt = _parse_rfc2822_utc(raw_vu)
                rem_days = (vu_dt - now).total_seconds() / 86400.0
                if rem_days < float(min_days):
                    errors.append(f"{suite}/Release expires in {rem_days:.1f}d (< {min_days:.1f}d minimum)")

            for algo, idx_pos in (("MD5Sum", 0), ("SHA1", 1), ("SHA256", 2)):
                for rel_item, (exp_hex, exp_sz) in sorted(r_sec[algo].items()):
                    item_p = sdir / rel_item
                    if not item_p.is_file():
                        errors.append(f"{suite}: missing indexed file {rel_item}")
                        continue
                    data = item_p.read_bytes()
                    digests = _hashes(data)
                    if len(data) != exp_sz or digests[idx_pos] != exp_hex:
                        errors.append(f"{suite}: {algo} mismatch for {rel_item}")

            for arch in arches:
                pkg_p = sdir / "main" / f"binary-{arch}" / "Packages"
                if not pkg_p.is_file():
                    errors.append(f"Missing {pkg_p.relative_to(repo_dir).as_posix()}")
                    continue
                stanzas = parse_packages_stanzas(pkg_p.read_text(encoding="utf-8"))
                local_index[(suite, arch)] = stanzas
                for st in stanzas:
                    fn = st.get("Filename", "")
                    if not fn:
                        errors.append(f"{suite}/{arch}: stanza for {st.get('Package')} missing Filename")
                        continue
                    deb_p = repo_dir / fn
                    if not deb_p.is_file():
                        errors.append(f"{suite}/{arch}: missing pool file {fn}")
                        continue
                    referenced_debs.add(deb_p)
                    raw = deb_p.read_bytes()
                    max_bytes = int(max_size_mb * 1024 * 1024) if max_size_mb > 0 else 0
                    if max_bytes > 0 and len(raw) > max_bytes:
                        errors.append(
                            f"{fn}: size {len(raw) / (1024 * 1024):.2f} MiB exceeds {max_size_mb:.2f} MiB limit"
                        )
                    md5, sha1, sha256 = _hashes(raw)
                    if st.get("Size") != str(len(raw)):
                        errors.append(f"{suite}/{arch}: Size mismatch for {fn}")
                    if st.get("MD5sum", "").lower() != md5:
                        errors.append(f"{suite}/{arch}: MD5sum mismatch for {fn}")
                    if st.get("SHA1", "").lower() != sha1:
                        errors.append(f"{suite}/{arch}: SHA1 mismatch for {fn}")
                    if st.get("SHA256", "").lower() != sha256:
                        errors.append(f"{suite}/{arch}: SHA256 mismatch for {fn}")

        for deb_p in sorted(referenced_debs):
            errors.extend(verify_deb_manifests(deb_p, pub_gpg, require_signed=require_signed_debs))

    if prod_url:
        base = prod_url.rstrip("/")
        prod_index: dict[tuple[str, str], list[dict[str, str]]] = {}
        for suite in suites:
            for arch in arches:
                url = f"{base}/dists/{suite}/main/binary-{arch}/Packages"
                try:
                    ptxt = _fetch_url_text(url)
                except RuntimeError as exc:
                    errors.append(str(exc))
                    continue
                prod_index[(suite, arch)] = parse_packages_stanzas(ptxt)
        if prod_index:
            errors.extend(
                compare_against_prod_index(
                    local_index,
                    prod_index,
                    require_exact_pool_match=require_exact_pool_match,
                )
            )

    return {
        "ok": len(errors) == 0,
        "debsChecked": len(referenced_debs),
        "errors": errors,
    }


def _make_ar_member(name: str, payload: bytes) -> bytes:
    hdr = f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(payload):<10}`\n".encode("ascii")
    return hdr + payload + (b"\n" if len(payload) % 2 else b"")


def _build_test_deb(
    out_path: Path,
    pkg_name: str,
    version: str,
    gpg_key: str,
    gpg_env: dict[str, str],
    *,
    sign_manifest: bool,
) -> None:
    ctrl_buf = io.BytesIO()
    with tarfile.open(fileobj=ctrl_buf, mode="w:gz") as tf:
        cbytes = (
            f"Package: {pkg_name}\nVersion: {version}\nArchitecture: all\n"
            f"Maintainer: Test <test@nido-holdings.com>\nDescription: test\n"
        ).encode("utf-8")
        ti = tarfile.TarInfo("./control")
        ti.size = len(cbytes)
        tf.addfile(ti, io.BytesIO(cbytes))

    bin_bytes = b"#!/bin/sh\necho nido-test\n"
    mf_bytes = f"{hashlib.sha256(bin_bytes).hexdigest()}  /usr/bin/{pkg_name}\n".encode("utf-8")
    sig_bytes: bytes | None = None
    if sign_manifest:
        with tempfile.TemporaryDirectory(prefix="nido-st-sig-") as sd:
            mf_p = Path(sd) / f"{pkg_name}.sha256"
            sig_p = Path(sd) / f"{pkg_name}.sha256.asc"
            mf_p.write_bytes(mf_bytes)
            subprocess.run(
                ["gpg", "--batch", "--yes", "--armor", "-u", gpg_key, "--detach-sign", "-o", str(sig_p), str(mf_p)],
                env=gpg_env,
                check=True,
                capture_output=True,
            )
            sig_bytes = sig_p.read_bytes()

    data_buf = io.BytesIO()
    with tarfile.open(fileobj=data_buf, mode="w:gz") as tf:
        for arcname, payload in (
            (f"./usr/bin/{pkg_name}", bin_bytes),
            (f"./usr/share/nido-security/manifests/{pkg_name}.sha256", mf_bytes),
        ):
            ti = tarfile.TarInfo(arcname)
            ti.size = len(payload)
            tf.addfile(ti, io.BytesIO(payload))
        if sig_bytes is not None:
            ti = tarfile.TarInfo(f"./usr/share/nido-security/manifests/{pkg_name}.sha256.asc")
            ti.size = len(sig_bytes)
            tf.addfile(ti, io.BytesIO(sig_bytes))

    deb_raw = (
        b"!<arch>\n"
        + _make_ar_member("debian-binary", b"2.0\n")
        + _make_ar_member("control.tar.gz", ctrl_buf.getvalue())
        + _make_ar_member("data.tar.gz", data_buf.getvalue())
    )
    out_path.write_bytes(deb_raw)


def run_self_test() -> int:
    # 1. Pure date-rewrite verification (no GPG required)
    sample_rel = (
        "Origin: Ubuntu-Nido\n"
        "Suite: resolute\n"
        "Date: Mon, 01 Dec 2026 00:00:00 +0000\n"
        "Valid-Until: Mon, 01 Mar 2027 00:00:00 +0000\n"
        "SHA256:\n"
        f" {'a' * 64}               12 main/binary-amd64/Packages\n"
    )
    t_now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
    rewritten = rewrite_release_dates(sample_rel, t_now, 90)
    assert "Date: Tue, 08 Dec 2026 12:00:00 +0000\n" in rewritten, rewritten
    assert "Valid-Until: Mon, 08 Mar 2027 12:00:00 +0000\n" in rewritten, rewritten
    assert f" {'a' * 64}               12 main/binary-amd64/Packages\n" in rewritten, rewritten

    # 2. Prod same-version & exact-pool comparisons
    p_idx = {
        ("resolute", "amd64"): [
            {
                "Package": "nido-hub",
                "Version": "0.3.18",
                "Architecture": "amd64",
                "Filename": "pool/main/n/nido-hub/nido-hub_0.3.18_amd64.deb",
                "SHA256": "1" * 64,
            }
        ]
    }
    l_same = {("resolute", "amd64"): [dict(p_idx[("resolute", "amd64")][0])]}
    assert compare_against_prod_index(l_same, p_idx, require_exact_pool_match=True) == []

    l_conflict = {("resolute", "amd64"): [{**p_idx[("resolute", "amd64")][0], "SHA256": "2" * 64}]}
    c_errs = compare_against_prod_index(l_conflict, p_idx)
    assert any("same-version hash conflict" in e for e in c_errs), c_errs

    l_bumped = {
        ("resolute", "amd64"): [
            {
                "Package": "nido-hub",
                "Version": "0.3.19",
                "Architecture": "amd64",
                "Filename": "pool/main/n/nido-hub/nido-hub_0.3.19_amd64.deb",
                "SHA256": "3" * 64,
            }
        ]
    }
    assert compare_against_prod_index(l_bumped, p_idx, require_exact_pool_match=False) == []
    assert compare_against_prod_index(l_bumped, p_idx, require_exact_pool_match=True) != []

    # 3. End-to-end GPG snapshot verify + metadata-only renew (when gpg & gpgv installed)
    if shutil.which("gpg") and shutil.which("gpgv"):
        tmp_base = "/tmp" if Path("/tmp").is_dir() else None
        with tempfile.TemporaryDirectory(prefix="nido-snap-st-", dir=tmp_base) as td:
            root = Path(td)
            gnupg = root / "gnupg"
            gnupg.mkdir(mode=0o700)
            old_gnupg = os.environ.get("GNUPGHOME")
            genv = {**os.environ, "GNUPGHOME": str(gnupg)}
            try:
                os.environ["GNUPGHOME"] = str(gnupg)
                subprocess.run(
                    [
                        "gpg", "--batch", "--passphrase", "", "--quick-generate-key",
                        "NidoOS Snap Test <snap@nido-holdings.com>", "ed25519", "sign", "never",
                    ],
                    env=genv,
                    check=True,
                    capture_output=True,
                )
                fpr_txt = subprocess.run(
                    ["gpg", "--batch", "--list-keys", "--with-colons", "snap@nido-holdings.com"],
                    env=genv,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                fpr = next(ln.split(":")[9].upper() for ln in fpr_txt.splitlines() if ln.startswith("fpr:"))
                asc_path = root / "ubuntu-nido.asc"
                asc_path.write_text(
                    subprocess.run(
                        ["gpg", "--batch", "--armor", "--export", fpr],
                        env=genv,
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout,
                    encoding="utf-8",
                )

                repo = root / "repo"
                pool_dir = repo / "pool/main/n/nido-demo"
                pool_dir.mkdir(parents=True)
                deb_p = pool_dir / "nido-demo_1.0.0_all.deb"
                _build_test_deb(deb_p, "nido-demo", "1.0.0", fpr, genv, sign_manifest=True)
                orig_deb_sha = hashlib.sha256(deb_p.read_bytes()).hexdigest()
                d_md5, d_sha1, d_sha256 = _hashes(deb_p.read_bytes())
                (repo / "ubuntu-nido.asc").write_bytes(asc_path.read_bytes())

                stanza = (
                    f"Package: nido-demo\nVersion: 1.0.0\nArchitecture: all\n"
                    f"Maintainer: Test <test@nido-holdings.com>\nDescription: test\n"
                    f"Filename: pool/main/n/nido-demo/nido-demo_1.0.0_all.deb\n"
                    f"Size: {deb_p.stat().st_size}\n"
                    f"MD5sum: {d_md5}\nSHA1: {d_sha1}\nSHA256: {d_sha256}\n"
                ).encode("utf-8")
                stanza_gz = gzip.compress(stanza, mtime=0)

                old_now = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
                for suite in SUITES:
                    sdir = repo / "dists" / suite
                    entries = []
                    for arch in ARCHES:
                        bdir = sdir / "main" / f"binary-{arch}"
                        bdir.mkdir(parents=True)
                        (bdir / "Packages").write_bytes(stanza)
                        (bdir / "Packages.gz").write_bytes(stanza_gz)
                        for fn, data in (("Packages", stanza), ("Packages.gz", stanza_gz)):
                            m, s1, s2 = _hashes(data)
                            entries.append((f"main/binary-{arch}/{fn}", len(data), m, s1, s2))
                    lines = [
                        "Origin: Ubuntu-Nido",
                        f"Suite: {suite}",
                        f"Codename: {suite}",
                        f"Date: {_fmt_rfc2822_utc(old_now)}",
                        f"Valid-Until: {_fmt_rfc2822_utc(old_now + timedelta(days=15))}",
                        "MD5Sum:",
                        *[f" {m} {sz:>16} {r}" for r, sz, m, _, _ in entries],
                        "SHA1:",
                        *[f" {s1} {sz:>16} {r}" for r, sz, _, s1, _ in entries],
                        "SHA256:",
                        *[f" {s2} {sz:>16} {r}" for r, sz, _, _, s2 in entries],
                    ]
                    rel_p = sdir / "Release"
                    rel_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    _gpg_sign_file(fpr, rel_p, sdir / "Release.gpg", clearsign=False)
                    _gpg_sign_file(fpr, rel_p, sdir / "InRelease", clearsign=True)

                v_ok = verify_snapshot(repo, asc_path, now_utc=old_now, min_days=7)
                assert v_ok["ok"] is True and v_ok["debsChecked"] == 1, v_ok

                # Renew metadata -> Valid-Until advances to +120d, pool .deb bytes unchanged
                renew_now = datetime(2026, 12, 8, 0, 0, 0, tzinfo=timezone.utc)
                renew_metadata(repo, fpr, asc_path, valid_days=120, now_utc=renew_now)
                assert hashlib.sha256(deb_p.read_bytes()).hexdigest() == orig_deb_sha
                v_ren = verify_snapshot(repo, asc_path, now_utc=renew_now, min_days=119)
                assert v_ren["ok"] is True, v_ren

                # AppleDouble sidecar file -> must FAIL
                sidecar = pool_dir / "._nido-demo_1.0.0_all.deb"
                sidecar.write_bytes(b"mac")
                v_ad = verify_snapshot(repo, asc_path, now_utc=renew_now, min_days=7)
                assert v_ad["ok"] is False and any("AppleDouble" in e for e in v_ad["errors"]), v_ad
                sidecar.unlink()

                # Unsigned .deb manifest -> must FAIL
                unsigned_deb = root / "unsigned.deb"
                _build_test_deb(unsigned_deb, "nido-unsigned", "1.0.0", fpr, genv, sign_manifest=False)
                pub_gpg = root / "pub.gpg"
                _dearmor_keyring(asc_path, pub_gpg)
                u_errs = verify_deb_manifests(unsigned_deb, pub_gpg, require_signed=True)
                assert any("missing detached signature" in e for e in u_errs), u_errs
            finally:
                if old_gnupg is None:
                    os.environ.pop("GNUPGHOME", None)
                else:
                    os.environ["GNUPGHOME"] = old_gnupg

    print("manage_apt_snapshot self-test passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify and renew NidoOS static APT snapshots.")
    parser.add_argument("--self-test", action="store_true", help="Run built-in unit self-test.")
    sub = parser.add_subparsers(dest="cmd")

    p_ren = sub.add_parser("renew-metadata", help="Update Date/Valid-Until and re-sign Release without altering /pool/*.")
    p_ren.add_argument("--repo-dir", type=Path, required=True)
    p_ren.add_argument("--gpg-key", required=True)
    p_ren.add_argument("--keyring", type=Path, required=True)
    p_ren.add_argument("--valid-days", type=int, default=DEFAULT_VALID_DAYS)

    p_ver = sub.add_parser("verify-snapshot", help="Audit a static APT snapshot directory prior to deploy/promote.")
    p_ver.add_argument("--repo-dir", type=Path, required=True)
    p_ver.add_argument("--keyring", type=Path, required=True)
    p_ver.add_argument("--prod-url", default="", help="Optional live production APT URL to check for immutable /pool/* conflicts.")
    p_ver.add_argument("--min-days", type=float, default=DEFAULT_MIN_DAYS)
    p_ver.add_argument("--allow-unsigned-debs", action="store_true")
    p_ver.add_argument(
        "--max-size-mb",
        type=float,
        default=24.5,
        help="Fail when a .deb exceeds this MiB size (0 disables).",
    )
    p_ver.add_argument(
        "--require-exact-pool-match",
        action="store_true",
        help="Require snapshot /pool/* file map to match --prod-url identically (metadata-only renewal).",
    )

    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if args.cmd == "renew-metadata":
        renew_metadata(
            args.repo_dir.resolve(),
            args.gpg_key.strip(),
            args.keyring.resolve(),
            valid_days=args.valid_days,
        )
        return 0
    if args.cmd == "verify-snapshot":
        res = verify_snapshot(
            args.repo_dir.resolve(),
            args.keyring.resolve(),
            prod_url=args.prod_url.strip(),
            min_days=args.min_days,
            require_signed_debs=not args.allow_unsigned_debs,
            require_exact_pool_match=args.require_exact_pool_match,
            max_size_mb=args.max_size_mb,
        )
        if res["ok"]:
            print(
                f"APT SNAPSHOT OK: {args.repo_dir} "
                f"({res['debsChecked']} unique .deb(s), GPG + manifests + expiry verified"
                f"{', 0 prod pool conflicts' if args.prod_url else ''})."
            )
            return 0
        for err in res["errors"]:
            print(f"[ERR] {err}", file=sys.stderr)
        return 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
