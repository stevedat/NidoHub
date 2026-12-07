#!/usr/bin/env python3
"""Prune unwanted pre-seeded Ubuntu snaps from ISO base and live SquashFS layers.

Removes Ubuntu App Center (snap-store), desktop-security-center, Firefox Snap,
Thunderbird Snap, and snapd-desktop-integration from ``/var/lib/snapd/seed/``
and cleans any residual pre-seed artifacts while preserving ``snapd``, ``bare``,
``core*``, GNOME/GTK/Mesa runtime snaps, ``prompting-client``, and the Live
Installer (``ubuntu-desktop-bootstrap``).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import stat
import sys
from pathlib import Path

UNWANTED_SNAPS: tuple[str, ...] = (
    "snap-store",
    "desktop-security-center",
    "firefox",
    "thunderbird",
    "snapd-desktop-integration",
)

SNAPD_WHITEOUT_PREFIXES: tuple[str, ...] = (
    "var/lib/snapd/state.json",
    "var/lib/snapd/snaps",
    "var/lib/snapd/assertions",
    "var/lib/snapd/apparmor/profiles",
    "var/lib/snapd/seccomp/bpf",
    "var/lib/snapd/mount",
    "var/lib/snapd/cookie",
    "var/lib/snapd/sequence",
    "var/lib/snapd/inhibit",
    "var/lib/snapd/desktop/applications",
    "var/lib/snapd/dbus-1/services",
    "var/lib/snapd/dbus-1/system-services",
    "snap",
    "etc/systemd/system",
    "etc/systemd/user",
    "etc/udev/rules.d",
)


def _systemd_escape_snap(name: str) -> str:
    return name.replace("-", r"\x2d")


def _is_whiteout(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISCHR(st.st_mode) and st.st_rdev == 0


def _unlink_if_exists(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISCHR(st.st_mode) and st.st_rdev == 0:
        return False
    if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
        shutil.rmtree(path)
        return True
    path.unlink()
    return True


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_seed_yaml(text: str) -> list[list[tuple[str, str]]]:
    """Parse Canonical snap ``seed.yaml`` into ordered list of key/value pairs per snap.

    Supports both multiline (``  -\\n    name: core24``) and inline
    (``  - name: core24``) list item styles without third-party YAML packages.
    """
    entries: list[list[tuple[str, str]]] = []
    in_snaps = False
    current: list[tuple[str, str]] | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not in_snaps:
            if stripped == "snaps:":
                in_snaps = True
                continue
            raise ValueError(f"Unsupported top-level seed.yaml line before 'snaps:': {raw_line!r}")

        if not raw_line.startswith((" ", "\t")) and stripped.endswith(":"):
            raise ValueError(f"Unsupported extra top-level section in seed.yaml: {raw_line!r}")

        if stripped == "-":
            if current is not None:
                if not current:
                    raise ValueError("Empty snap stanza in seed.yaml")
                entries.append(current)
            current = []
            continue

        if stripped.startswith("- "):
            if current is not None:
                if not current:
                    raise ValueError("Empty snap stanza in seed.yaml")
                entries.append(current)
            rest = stripped[2:].strip()
            if ":" not in rest:
                raise ValueError(f"Malformed inline seed.yaml entry: {raw_line!r}")
            k, v = rest.split(":", 1)
            current = [(k.strip(), v.strip())]
            continue

        if current is None:
            raise ValueError(f"Unexpected seed.yaml field outside snap stanza: {raw_line!r}")
        if ":" not in stripped:
            raise ValueError(f"Malformed seed.yaml field: {raw_line!r}")
        k, v = stripped.split(":", 1)
        current.append((k.strip(), v.strip()))

    if current is not None:
        if not current:
            raise ValueError("Empty trailing snap stanza in seed.yaml")
        entries.append(current)

    if not in_snaps or not entries:
        raise ValueError("seed.yaml missing 'snaps:' list or contains no entries")

    for idx, entry in enumerate(entries):
        keys = {k for k, _ in entry}
        if "name" not in keys or "file" not in keys:
            raise ValueError(f"seed.yaml entry #{idx} missing required 'name' or 'file': {entry!r}")

    return entries


def _entry_get(entry: list[tuple[str, str]], key: str) -> str:
    for k, v in entry:
        if k == key:
            return v.strip().strip("'\"")
    return ""


def format_seed_yaml(entries: list[list[tuple[str, str]]]) -> str:
    lines = ["snaps:"]
    for entry in entries:
        lines.append("  -")
        for k, v in entry:
            lines.append(f"    {k}: {v}")
    return "\n".join(lines) + "\n"


def _packagekit_dbus_belongs_to_unwanted(path: Path, unwanted: set[str]) -> bool:
    if not path.is_file() or path.is_symlink() or _is_whiteout(path):
        return False
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for name in unwanted:
        if f"X-Snap={name}" in txt or f"snap.{name}." in txt or f"snap run {name}" in txt:
            return True
    return False


def _validate_kept_entries(
    kept: list[list[tuple[str, str]]],
    seed_snaps_dir: Path,
    *,
    require_installer: bool,
    delta_only: bool,
) -> None:
    names = {_entry_get(e, "name") for e in kept}
    for req in ("snapd", "bare"):
        if req not in names:
            raise ValueError(f"Refusing to leave seed.yaml without required base snap {req!r}")
    if not any(n.startswith("core") for n in names):
        raise ValueError("Refusing to leave seed.yaml without a core* base snap")
    if require_installer and "ubuntu-desktop-bootstrap" not in names:
        raise ValueError("Refusing to leave live seed.yaml without 'ubuntu-desktop-bootstrap'")

    for e in kept:
        name = _entry_get(e, "name")
        fname = _entry_get(e, "file")
        if delta_only and name != "ubuntu-desktop-bootstrap":
            continue
        if not (seed_snaps_dir / fname).is_file():
            raise ValueError(f"Missing kept seed snap file: {seed_snaps_dir / fname}")


def _iter_unwanted_residual_paths(rootfs: Path, unwanted: set[str]) -> list[Path]:
    found: list[Path] = []

    def add_glob(parent: Path, pattern: str) -> None:
        if not parent.is_dir() or parent.is_symlink():
            return
        for p in sorted(parent.glob(pattern)):
            if not _is_whiteout(p):
                found.append(p)

    for name in sorted(unwanted):
        esc = _systemd_escape_snap(name)
        add_glob(rootfs / "var/lib/snapd/seed/snaps", f"{name}_*.snap")
        add_glob(rootfs / "var/lib/snapd/seed/assertions", f"{name}_*.assert")
        add_glob(rootfs / "var/lib/snapd/snaps", f"{name}_*.snap")
        add_glob(rootfs / "var/lib/snapd/desktop/applications", f"{name}_*.desktop")
        add_glob(rootfs / "var/lib/snapd/apparmor/profiles", f"snap.{name}.*")
        add_glob(rootfs / "var/lib/snapd/apparmor/profiles", f"snap-update-ns.{name}")
        add_glob(rootfs / "var/lib/snapd/seccomp/bpf", f"snap.{name}.*")
        add_glob(rootfs / "var/lib/snapd/mount", f"snap.{name}.*")
        add_glob(rootfs / "var/lib/snapd/cookie", f"snap.{name}")
        add_glob(rootfs / "var/lib/snapd/sequence", f"{name}.json")
        add_glob(rootfs / "var/lib/snapd/inhibit", f"{name}.lock")
        add_glob(rootfs / "var/snap", name)
        add_glob(rootfs / "snap", name)
        add_glob(rootfs / "snap/bin", name)
        add_glob(rootfs / "snap/bin", f"{name}.*")
        add_glob(rootfs / "etc/udev/rules.d", f"70-snap.{name}.rules")
        add_glob(rootfs / "etc/systemd/user", f"snap.{name}.*")
        add_glob(rootfs / "etc/systemd/user", f"*.wants/snap.{name}.*")
        add_glob(rootfs / "etc/systemd/system", f"snap-{esc}-*.mount")
        add_glob(rootfs / "etc/systemd/system", f"*.wants/snap-{esc}-*.mount")
        add_glob(rootfs / "etc/systemd/system", f"snap.{name}.*")
        add_glob(rootfs / "etc/systemd/system", f"*.wants/snap.{name}.*")

    pk_dbus = rootfs / "var/lib/snapd/dbus-1/services/org.freedesktop.PackageKit.service"
    if _packagekit_dbus_belongs_to_unwanted(pk_dbus, unwanted):
        found.append(pk_dbus)

    # Deduplicate while preserving order
    unique: list[Path] = []
    seen: set[Path] = set()
    for p in found:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


def prune_rootfs(
    rootfs: Path,
    *,
    unwanted: set[str] | None = None,
    require_installer: bool = False,
    delta_only: bool = False,
    reset_state: bool = False,
) -> tuple[list[str], int]:
    drop = set(UNWANTED_SNAPS) if unwanted is None else set(unwanted)
    seed_yaml = rootfs / "var/lib/snapd/seed/seed.yaml"
    seed_snaps = rootfs / "var/lib/snapd/seed/snaps"
    removed_names: list[str] = []
    deleted_count = 0

    if seed_yaml.is_file() and not _is_whiteout(seed_yaml):
        entries = parse_seed_yaml(seed_yaml.read_text(encoding="utf-8"))
        kept: list[list[tuple[str, str]]] = []
        for entry in entries:
            name = _entry_get(entry, "name")
            if name in drop:
                removed_names.append(name)
                fname = _entry_get(entry, "file")
                if fname and _unlink_if_exists(seed_snaps / fname):
                    deleted_count += 1
            else:
                kept.append(entry)
        _validate_kept_entries(kept, seed_snaps, require_installer=require_installer, delta_only=delta_only)
        seed_yaml.write_text(format_seed_yaml(kept), encoding="utf-8")

    for p in _iter_unwanted_residual_paths(rootfs, drop):
        if _unlink_if_exists(p):
            deleted_count += 1

    mime_cache = rootfs / "var/lib/snapd/desktop/applications/mimeinfo.cache"
    if _unlink_if_exists(mime_cache):
        deleted_count += 1

    if reset_state:
        if _unlink_if_exists(rootfs / "var/lib/snapd/state.json"):
            deleted_count += 1

    return removed_names, deleted_count


def verify_rootfs(
    rootfs: Path,
    *,
    unwanted: set[str] | None = None,
    require_installer: bool = False,
    delta_only: bool = False,
) -> None:
    drop = set(UNWANTED_SNAPS) if unwanted is None else set(unwanted)
    issues: list[str] = []
    seed_yaml = rootfs / "var/lib/snapd/seed/seed.yaml"
    seed_snaps = rootfs / "var/lib/snapd/seed/snaps"

    if not seed_yaml.is_file() or _is_whiteout(seed_yaml):
        issues.append(f"Missing seed.yaml at {seed_yaml}")
    else:
        entries = parse_seed_yaml(seed_yaml.read_text(encoding="utf-8"))
        present_unwanted = [_entry_get(e, "name") for e in entries if _entry_get(e, "name") in drop]
        if present_unwanted:
            issues.append(f"Unwanted snap(s) still in seed.yaml: {', '.join(present_unwanted)}")
        try:
            _validate_kept_entries(entries, seed_snaps, require_installer=require_installer, delta_only=delta_only)
        except ValueError as exc:
            issues.append(str(exc))

    leftovers = _iter_unwanted_residual_paths(rootfs, drop)
    for p in leftovers:
        issues.append(f"Residual unwanted snap artifact: {p.relative_to(rootfs)}")

    if issues:
        raise ValueError("\n".join(issues))


def dedupe_live_delta(live_delta: Path, base_rootfs: Path) -> int:
    """Unlink byte-identical .snap files in ``live_delta`` already provided by ``base_rootfs``."""
    removed = 0
    for rel_dir in ("var/lib/snapd/snaps", "var/lib/snapd/seed/snaps"):
        upper_dir = live_delta / rel_dir
        lower_dir = base_rootfs / rel_dir
        if not upper_dir.is_dir() or upper_dir.is_symlink() or not lower_dir.is_dir():
            continue
        for upper in sorted(upper_dir.glob("*.snap")):
            try:
                ust = os.lstat(upper)
            except OSError:
                continue
            if not stat.S_ISREG(ust.st_mode):
                continue
            lower = lower_dir / upper.name
            try:
                lst = os.lstat(lower)
            except OSError:
                continue
            if not stat.S_ISREG(lst.st_mode) or ust.st_size != lst.st_size:
                continue
            if _sha256_file(upper) == _sha256_file(lower):
                upper.unlink()
                removed += 1
    return removed


def _is_snapd_managed_rel(rel_posix: str) -> bool:
    if rel_posix == "var/lib/snapd/state.json":
        return True
    if rel_posix.startswith(("var/lib/snapd/", "snap/")):
        return not rel_posix.startswith("var/lib/snapd/seed/")
    base = os.path.basename(rel_posix)
    if rel_posix.startswith(("etc/systemd/system/", "etc/systemd/user/")):
        return base.startswith(("snap-", "snap."))
    if rel_posix.startswith("etc/udev/rules.d/"):
        return base.startswith("70-snap.")
    return False


def record_snapd_absent(base_rootfs: Path, merged: Path, out_list: Path) -> int:
    """Record snapd runtime files present in ``base_rootfs`` that are absent in ``merged``."""
    absent: list[str] = []
    for prefix in SNAPD_WHITEOUT_PREFIXES:
        src = base_rootfs / prefix
        if not os.path.lexists(src):
            continue
        if os.path.isfile(src) or os.path.islink(src):
            if _is_snapd_managed_rel(prefix) and not os.path.lexists(merged / prefix):
                absent.append(prefix)
            continue
        for cur_root, dirs, files in os.walk(src, followlinks=False):
            dirs.sort()
            rel_root = Path(cur_root).relative_to(base_rootfs).as_posix()
            if rel_root.startswith("var/lib/snapd/seed"):
                dirs[:] = []
                continue
            for name in sorted(files):
                rel = f"{rel_root}/{name}"
                if _is_snapd_managed_rel(rel) and not os.path.lexists(merged / rel):
                    absent.append(rel)
            for dname in list(dirs):
                dpath = Path(cur_root) / dname
                if dpath.is_symlink():
                    rel = f"{rel_root}/{dname}"
                    if _is_snapd_managed_rel(rel) and not os.path.lexists(merged / rel):
                        absent.append(rel)
    out_list.parent.mkdir(parents=True, exist_ok=True)
    out_list.write_text("\n".join(sorted(set(absent))) + ("\n" if absent else ""), encoding="utf-8")
    return len(absent)


def apply_whiteouts(live_delta: Path, in_list: Path) -> int:
    """Ensure explicit overlayfs (0,0) whiteouts exist for recorded absent lowerdir files."""
    if not in_list.is_file():
        return 0
    created = 0
    for line in in_list.read_text(encoding="utf-8").splitlines():
        rel = line.strip()
        if not rel or rel.startswith("/") or ".." in Path(rel).parts:
            continue
        target = live_delta / rel
        if os.path.lexists(target):
            continue
        # Skip if any ancestor inside live_delta is already a whiteout
        ancestor_blocked = False
        cur = target.parent
        while cur != live_delta and live_delta in cur.parents:
            if _is_whiteout(cur):
                ancestor_blocked = True
                break
            cur = cur.parent
        if ancestor_blocked:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        os.mknod(target, stat.S_IFCHR | 0o000, os.makedev(0, 0))
        created += 1
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Prune unwanted pre-seeded snaps from NidoOS ISO layers.")
    parser.add_argument("--rootfs", type=Path, help="Target rootfs or overlay mount directory")
    parser.add_argument("--require-installer", action="store_true", help="Require ubuntu-desktop-bootstrap in seed")
    parser.add_argument("--delta-only", action="store_true", help="Only verify live-delta snap file (ubuntu-desktop-bootstrap)")
    parser.add_argument("--reset-state", action="store_true", help="Also remove var/lib/snapd/state.json")
    parser.add_argument("--verify", action="store_true", help="Verify zero unwanted snaps remain (read-only)")
    parser.add_argument("--dedupe-live-delta", type=Path, help="Unlink byte-identical .snap files from live_delta")
    parser.add_argument("--base-rootfs", type=Path, help="Base rootfs path for --dedupe-live-delta / --record-snapd-absent")
    parser.add_argument("--record-snapd-absent", action="store_true", help="Record lowerdir snapd files absent in --merged")
    parser.add_argument("--merged", type=Path, help="Mounted overlay path for --record-snapd-absent")
    parser.add_argument("--out-list", type=Path, help="Output file for --record-snapd-absent")
    parser.add_argument("--apply-whiteouts", action="store_true", help="Create explicit overlayfs whiteouts from --in-list")
    parser.add_argument("--live-delta", type=Path, help="Unmounted live_delta path for --apply-whiteouts")
    parser.add_argument("--in-list", type=Path, help="Input list file for --apply-whiteouts")
    args = parser.parse_args()

    try:
        if args.dedupe_live_delta is not None:
            if args.base_rootfs is None:
                parser.error("--dedupe-live-delta requires --base-rootfs")
            cnt = dedupe_live_delta(args.dedupe_live_delta, args.base_rootfs)
            print(f"Deduplicated {cnt} identical .snap file(s) from {args.dedupe_live_delta}")
            return 0
        if args.record_snapd_absent:
            if not (args.base_rootfs and args.merged and args.out_list):
                parser.error("--record-snapd-absent requires --base-rootfs, --merged, --out-list")
            cnt = record_snapd_absent(args.base_rootfs, args.merged, args.out_list)
            print(f"Recorded {cnt} absent lowerdir snapd file(s) -> {args.out_list}")
            return 0
        if args.apply_whiteouts:
            if not (args.live_delta and args.in_list):
                parser.error("--apply-whiteouts requires --live-delta and --in-list")
            cnt = apply_whiteouts(args.live_delta, args.in_list)
            print(f"Created {cnt} explicit overlayfs whiteout(s) in {args.live_delta}")
            return 0
        if args.rootfs is None:
            parser.error("Specify --rootfs, --dedupe-live-delta, --record-snapd-absent, or --apply-whiteouts")
        if args.verify:
            verify_rootfs(
                args.rootfs,
                require_installer=args.require_installer,
                delta_only=args.delta_only,
            )
            print(f"Verified clean snap seed in {args.rootfs} (installer_required={args.require_installer})")
            return 0
        removed_names, deleted_count = prune_rootfs(
            args.rootfs,
            require_installer=args.require_installer,
            delta_only=args.delta_only,
            reset_state=args.reset_state,
        )
        print(
            f"Pruned snap seed in {args.rootfs}: removed_snaps={removed_names}, deleted_paths={deleted_count}"
        )
        return 0
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
