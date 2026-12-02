#!/usr/bin/env python3
"""Check Valid-Until expiry and optional GPG signatures for local or live NidoOS APT metadata."""

from __future__ import annotations

import argparse
import email.utils
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SUITES = ("resolute", "noble")
DEFAULT_WARN_DAYS = 21
DEFAULT_MIN_DAYS = 7


def parse_release_dates(text: str) -> tuple[datetime | None, datetime | None]:
    """Extract Date and Valid-Until UTC datetimes from a Release or clearsigned InRelease file."""
    date_dt: datetime | None = None
    valid_dt: datetime | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("Date:"):
            val = line.split(":", 1)[1].strip()
            dt = email.utils.parsedate_to_datetime(val)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            date_dt = dt.astimezone(timezone.utc)
        elif line.startswith("Valid-Until:"):
            val = line.split(":", 1)[1].strip()
            dt = email.utils.parsedate_to_datetime(val)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            valid_dt = dt.astimezone(timezone.utc)
            break
    return date_dt, valid_dt


def evaluate_expiry(
    valid_until: datetime | None,
    now: datetime,
    warn_days: int = DEFAULT_WARN_DAYS,
    min_days: int = DEFAULT_MIN_DAYS,
) -> tuple[str, float]:
    """Evaluate Valid-Until remaining lifetime and return (status, remaining_days)."""
    if valid_until is None:
        return "MISSING", 0.0
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if valid_until.tzinfo is None:
        valid_until = valid_until.replace(tzinfo=timezone.utc)
    rem_days = (valid_until - now).total_seconds() / 86400.0
    if rem_days <= 0 or rem_days < float(min_days):
        return "FAIL", rem_days
    if rem_days < float(warn_days):
        return "WARN", rem_days
    return "OK", rem_days


def _dearmor_keyring(asc_path: Path, out_gpg: Path) -> None:
    gpg_bin = shutil.which("gpg")
    if not gpg_bin:
        raise RuntimeError("gpg binary is required to dearmor keyring for --verify-gpg")
    out_gpg.write_bytes(
        subprocess.run(
            [gpg_bin, "--dearmor"],
            input=asc_path.read_bytes(),
            check=True,
            capture_output=True,
        ).stdout
    )


def _verify_inrelease_gpg(inrelease_bytes: bytes, pub_gpg: Path) -> None:
    gpgv_bin = shutil.which("gpgv")
    if not gpgv_bin:
        raise RuntimeError("gpgv binary is required for --verify-gpg")
    with tempfile.NamedTemporaryFile(prefix="inrelease-", delete=False) as tf:
        tf.write(inrelease_bytes)
        tmp_path = Path(tf.name)
    try:
        res = subprocess.run(
            [gpgv_bin, "--keyring", str(pub_gpg), str(tmp_path)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"GPG verification failed: {res.stderr.strip() or res.stdout.strip()}")
    finally:
        tmp_path.unlink(missing_ok=True)


def _run_self_test() -> None:
    now = datetime(2026, 12, 3, 0, 0, 0, tzinfo=timezone.utc)
    sample = (
        "-----BEGIN PGP SIGNED MESSAGE-----\n"
        "Hash: SHA512\n\n"
        "Origin: Ubuntu-Nido\n"
        "Suite: resolute\n"
        "Date: Thu, 03 Dec 2026 00:00:00 +0000\n"
        "Valid-Until: Wed, 03 Mar 2027 00:00:00 +0000\n"
        "Components: main\n"
    )
    d_dt, v_dt = parse_release_dates(sample)
    assert d_dt == now, f"Unexpected Date parsed: {d_dt}"
    assert v_dt == datetime(2027, 3, 3, 0, 0, 0, tzinfo=timezone.utc), f"Unexpected Valid-Until: {v_dt}"

    st_ok, rem_ok = evaluate_expiry(now + timedelta(days=60), now, warn_days=21, min_days=7)
    assert st_ok == "OK" and abs(rem_ok - 60.0) < 1e-6

    st_warn, rem_warn = evaluate_expiry(now + timedelta(days=15), now, warn_days=21, min_days=7)
    assert st_warn == "WARN" and abs(rem_warn - 15.0) < 1e-6

    st_fail_min, _ = evaluate_expiry(now + timedelta(days=3), now, warn_days=21, min_days=7)
    assert st_fail_min == "FAIL"

    st_fail_exp, rem_exp = evaluate_expiry(now - timedelta(days=1), now, warn_days=21, min_days=7)
    assert st_fail_exp == "FAIL" and rem_exp < 0

    st_miss, _ = evaluate_expiry(None, now, warn_days=21, min_days=7)
    assert st_miss == "MISSING"
    print("check_apt_expiry.py self-test passed (5 assertions).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Valid-Until lifetime of NidoOS APT metadata.")
    parser.add_argument("--local-dir", type=Path, default=None, help="Inspect local apt-repo directory instead of HTTP URLs")
    parser.add_argument("--url", action="append", default=[], help="APT base URL to inspect (repeatable; defaults to https://apt.nido-holdings.com)")
    parser.add_argument("--keyring", type=Path, default=Path("packages/nido-desktop-settings/files/etc/apt/keyrings/ubuntu-nido.asc"))
    parser.add_argument("--verify-gpg", action="store_true", help="Verify InRelease clearsign signature using --keyring")
    parser.add_argument("--warn-days", type=int, default=DEFAULT_WARN_DAYS)
    parser.add_argument("--min-days", type=int, default=DEFAULT_MIN_DAYS)
    parser.add_argument("--fail-on-warn", action="store_true", help="Exit with code 2 when any suite is in WARN state")
    parser.add_argument("--self-test", action="store_true", help="Run built-in unit checks and exit")
    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
        return 0

    now = datetime.now(timezone.utc)
    worst_rank = 0  # 0=OK, 1=WARN, 2=FAIL/MISSING

    pub_gpg: Path | None = None
    tmp_gpg_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if args.verify_gpg:
            tmp_gpg_dir = tempfile.TemporaryDirectory(prefix="apt-expiry-gpg-")
            pub_gpg = Path(tmp_gpg_dir.name) / "pub.gpg"
            _dearmor_keyring(args.keyring.resolve(), pub_gpg)

        if args.local_dir is not None:
            repo_dir = args.local_dir.resolve()
            for suite in SUITES:
                inrel = repo_dir / "dists" / suite / "InRelease"
                rel = repo_dir / "dists" / suite / "Release"
                target = inrel if inrel.is_file() else rel
                if not target.is_file():
                    print(f"[FAIL] local/{suite}: missing {target}", file=sys.stderr)
                    worst_rank = max(worst_rank, 2)
                    continue
                raw = target.read_bytes()
                if args.verify_gpg and target == inrel and pub_gpg is not None:
                    _verify_inrelease_gpg(raw, pub_gpg)
                _, v_dt = parse_release_dates(raw.decode("utf-8"))
                st, rem = evaluate_expiry(v_dt, now, args.warn_days, args.min_days)
                v_str = v_dt.isoformat() if v_dt else "missing"
                print(f"[{st}] local/{suite}: Valid-Until={v_str} ({rem:.1f}d remaining)")
                if st in ("FAIL", "MISSING"):
                    worst_rank = max(worst_rank, 2)
                elif st == "WARN":
                    worst_rank = max(worst_rank, 1)
        else:
            urls = args.url or ["https://apt.nido-holdings.com"]
            for base_url in urls:
                base = base_url.rstrip("/")
                for suite in SUITES:
                    target_url = f"{base}/dists/{suite}/InRelease"
                    req = urllib.request.Request(
                        target_url,
                        headers={
                            "User-Agent": "nido-apt-expiry-check/1.0",
                            "Cache-Control": "no-cache",
                        },
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=15) as resp:
                            raw = resp.read()
                    except Exception as exc:
                        print(f"[FAIL] {base} ({suite}): fetch failed: {exc}", file=sys.stderr)
                        worst_rank = max(worst_rank, 2)
                        continue
                    if args.verify_gpg and pub_gpg is not None:
                        try:
                            _verify_inrelease_gpg(raw, pub_gpg)
                        except Exception as exc:
                            print(f"[FAIL] {base} ({suite}): {exc}", file=sys.stderr)
                            worst_rank = max(worst_rank, 2)
                            continue
                    _, v_dt = parse_release_dates(raw.decode("utf-8", errors="replace"))
                    st, rem = evaluate_expiry(v_dt, now, args.warn_days, args.min_days)
                    v_str = v_dt.isoformat() if v_dt else "missing"
                    gpg_note = " | gpg=OK" if args.verify_gpg else ""
                    print(f"[{st}] {base} ({suite}): Valid-Until={v_str} ({rem:.1f}d remaining){gpg_note}")
                    if st in ("FAIL", "MISSING"):
                        worst_rank = max(worst_rank, 2)
                    elif st == "WARN":
                        worst_rank = max(worst_rank, 1)
    finally:
        if tmp_gpg_dir is not None:
            tmp_gpg_dir.cleanup()

    if worst_rank >= 1:
        print(
            "Remediation: Run 'make apt-renew-metadata' (re-signs Release/InRelease with fresh "
            "Valid-Until and deploys without Docker Cython recompilation).",
            file=sys.stderr,
        )
    if worst_rank == 2:
        return 1
    if worst_rank == 1 and args.fail_on_warn:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
