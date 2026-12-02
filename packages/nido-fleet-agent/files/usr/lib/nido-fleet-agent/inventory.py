"""Host hardware, package, compliance, and uptime inventory collector for NidoOS Fleet."""

from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any

from crypto_utils import compute_machine_id_hash

CORE_PACKAGES = (
    "nido-desktop",
    "nido-hub",
    "nido-desktop-settings",
    "nidoai-gateway",
    "nidoagent-cli",
    "nidooffice-desktop",
    "nidooffice-cli",
    "nidobox",
    "vielotus",
    "nido-fleet-agent",
)


def _read_meminfo_mb(root_dir: Path = Path("/")) -> tuple[int, int]:
    meminfo = root_dir / "proc/meminfo"
    if not meminfo.is_file():
        return 0, 0
    total_kb = 0
    avail_kb = 0
    try:
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                total_kb = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                avail_kb = int(line.split()[1])
    except Exception:
        return 0, 0
    return total_kb // 1024, avail_kb // 1024


def _read_uptime_sec(root_dir: Path = Path("/")) -> int:
    up = root_dir / "proc/uptime"
    if not up.is_file():
        return 0
    try:
        return int(float(up.read_text(encoding="utf-8", errors="ignore").split()[0]))
    except Exception:
        return 0


def _read_os_version(root_dir: Path = Path("/")) -> str:
    for p in (root_dir / "etc/nido-release", root_dir / "etc/os-release"):
        if p.is_file():
            try:
                for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
                    if line.startswith("VERSION_ID="):
                        val = line.split("=", 1)[1].strip().strip('"')
                        if p.name == "nido-release":
                            return f"NidoOS {val}"
            except OSError:
                pass
    return f"{platform.system()} {platform.release()}"


def _read_package_versions() -> dict[str, str]:
    if not shutil.which("dpkg-query"):
        return {}
    proc = subprocess.run(
        ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${db:Status-Abbrev}\n", *CORE_PACKAGES],
        capture_output=True,
        text=True,
        check=False,
    )
    versions: dict[str, str] = {}
    for line in (proc.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[2].startswith("i"):
            versions[parts[0]] = parts[1]
    return versions


def collect_inventory(root_dir: Path = Path("/")) -> dict[str, Any]:
    """Collect real endpoint hardware, OS, package, and policy compliance telemetry."""
    total_mb, avail_mb = _read_meminfo_mb(root_dir)
    disk_target = root_dir if root_dir.exists() else Path("/")
    usage = shutil.disk_usage(disk_target)
    disk_total_gb = round(usage.total / (1024**3), 1)
    disk_free_gb = round(usage.free / (1024**3), 1)

    pol_path = root_dir / "etc/ubuntu-nido/managed-policy.json"
    pol_rev = 0
    exam_active = False
    net_prof = "standard"
    usb_mode = "allow"
    if pol_path.is_file():
        try:
            pol = json.loads(pol_path.read_text(encoding="utf-8"))
            if isinstance(pol, dict):
                pol_rev = int(pol.get("policyRevision") or 0)
                exam_active = bool((pol.get("examMode") or {}).get("active", False))
                net_prof = str((pol.get("network") or {}).get("profile") or "standard")
                usb_mode = str(pol.get("usbStorage") or "allow")
        except Exception:
            pass

    compliance_ok = True
    if pol_path.is_file():
        mode = pol_path.stat().st_mode & 0o777
        if (mode & 0o022) != 0:
            compliance_ok = False
    if exam_active and not (root_dir / "etc/ubuntu-nido/ai-disabled").is_file():
        compliance_ok = False

    return {
        "hostname": socket.gethostname(),
        "arch": platform.machine(),
        "kernel": platform.release(),
        "osVersion": _read_os_version(root_dir),
        "cpuCores": os.cpu_count() or 1,
        "ramTotalMb": total_mb,
        "ramAvailableMb": avail_mb,
        "diskTotalGb": disk_total_gb,
        "diskFreeGb": disk_free_gb,
        "uptimeSec": _read_uptime_sec(root_dir),
        "machineIdHash": compute_machine_id_hash(root_dir / "etc/machine-id"),
        "packages": _read_package_versions(),
        "policyRevision": pol_rev,
        "examModeActive": exam_active,
        "networkProfile": net_prof,
        "usbStorage": usb_mode,
        "complianceOk": compliance_ok,
    }
