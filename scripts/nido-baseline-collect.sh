#!/usr/bin/env bash
# Dual-arch (amd64 + arm64) NidoOS runtime baseline collector for VM, bare-metal hardware, and containers.
set -euo pipefail

OUT_DIR=""
TARGET="auto"
ISO_LABEL="unknown"
RUN_ID="1"
SELF_TEST=0

usage() {
  cat <<'EOF'
Usage: nido-baseline-collect.sh [OPTIONS]

Collect an OS baseline snapshot (architecture, mirrors, systemd boot, memory/PSS,
installed packages, snaps, disk usage, AI policy state, and nido-doctor summary)
into baseline.json and baseline.md.

Options:
  --out-dir <path>                 Output directory (default: ./nido-baseline-<arch>-<utc>)
  --target <auto|vm|hardware|container>
                                   Target environment kind (default: auto)
  --iso-label <label>              Optional ISO or build identifier (default: unknown)
  --run-id <n>                     Run sequence number for repeated measurements (default: 1)
  --self-test                      Run built-in unit tests without requiring systemd/snapd
  -h, --help                       Show this help message
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --out-dir)
      [ "$#" -ge 2 ] || { echo "ERROR: --out-dir requires an argument" >&2; exit 2; }
      OUT_DIR="$2"
      shift 2
      ;;
    --target)
      [ "$#" -ge 2 ] || { echo "ERROR: --target requires an argument" >&2; exit 2; }
      TARGET="$2"
      shift 2
      ;;
    --iso-label)
      [ "$#" -ge 2 ] || { echo "ERROR: --iso-label requires an argument" >&2; exit 2; }
      ISO_LABEL="$2"
      shift 2
      ;;
    --run-id)
      [ "$#" -ge 2 ] || { echo "ERROR: --run-id requires an argument" >&2; exit 2; }
      RUN_ID="$2"
      shift 2
      ;;
    --self-test)
      SELF_TEST=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$TARGET" in
  auto|vm|hardware|container) ;;
  *)
    echo "ERROR: Invalid --target '$TARGET' (expected auto|vm|hardware|container)" >&2
    exit 2
    ;;
esac

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required." >&2
  exit 1
fi

run_collector() {
  local out_dir="$1"
  local target_arg="$2"
  local iso_label="$3"
  local run_id="$4"
  local self_test_flag="$5"

  python3 - "$out_dir" "$target_arg" "$iso_label" "$run_id" "$self_test_flag" <<'PY'
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

OUT_DIR_ARG = sys.argv[1]
TARGET_ARG = sys.argv[2]
ISO_LABEL = sys.argv[3]
RUN_ID = sys.argv[4]
SELF_TEST = sys.argv[5] == "1"

TRACKED_UNITS = (
    "nidoai-gateway.socket",
    "nidoai-gateway.service",
    "nido-update-check.timer",
    "nido-telemetry.timer",
    "nido-hylki-mcp.service",
    "nido-fleet-agent.service",
)
EMAIL_CAL_PKGS = (
    "geary",
    "gnome-calendar",
    "evolution-data-server",
    "evolution-ews-core",
    "showtime",
    "totem",
)
PROCESS_GROUP_PREFIXES = {
    "gnome-shell": ("gnome-shell",),
    "nido-hub": ("nido-hub",),
    "nidoai-gateway": ("nidoai", "node"),
    "nidobox": ("nidobox",),
    "nidooffice": ("nidooffice", "soffice.bin"),
    "geary": ("geary",),
    "evolution": ("evolution-",),
    "vielotus_ibus": ("vielotus", "ibus-"),
    "snapd": ("snapd",),
}


def run_cmd(cmd: list[str], timeout: float = 10.0) -> tuple[int, str, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
        return res.returncode, res.stdout or "", res.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)


def normalize_arch() -> tuple[str, str]:
    machine = platform.machine().lower()
    if shutil.which("dpkg"):
        rc, out, _ = run_cmd(["dpkg", "--print-architecture"], timeout=3.0)
        if rc == 0 and out.strip():
            return out.strip(), machine
    if machine in ("x86_64", "amd64"):
        return "amd64", machine
    if machine in ("aarch64", "arm64"):
        return "arm64", machine
    return machine, machine


def detect_target_kind(explicit: str) -> tuple[str, str]:
    virt = "none"
    if Path("/.dockerenv").exists() or Path("/run/.containerenv").exists():
        virt = "container"
    elif shutil.which("systemd-detect-virt"):
        rc, out, _ = run_cmd(["systemd-detect-virt"], timeout=3.0)
        val = out.strip()
        if rc == 0 and val and val != "none":
            virt = val
        elif Path("/run/systemd/container").is_file():
            virt = "container"
    if explicit != "auto":
        return explicit, virt
    if virt in ("docker", "podman", "lxc", "systemd-nspawn", "container"):
        return "container", virt
    if virt != "none":
        return "vm", virt
    return "hardware", virt


def parse_os_release(root: Path = Path("/")) -> dict[str, str]:
    p = root / "etc" / "os-release"
    data: dict[str, str] = {}
    if not p.is_file():
        return data
    for raw in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip().strip('"').strip("'")
    return data


def validate_apt_mirrors(arch: str, apt_root: Path = Path("/etc/apt")) -> dict[str, Any]:
    uris: list[dict[str, str]] = []
    sources_list = apt_root / "sources.list"
    if sources_list.is_file():
        for line in sources_list.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split()
            if parts[0] in ("deb", "deb-src") and len(parts) >= 3:
                idx = 1
                if parts[1].startswith("["):
                    while idx < len(parts) and not parts[idx].endswith("]"):
                        idx += 1
                    idx += 1
                if idx + 1 < len(parts):
                    uris.append({"file": str(sources_list), "uri": parts[idx], "suites": parts[idx + 1]})

    d_dir = apt_root / "sources.list.d"
    if d_dir.is_dir():
        for item in sorted(d_dir.iterdir()):
            if not item.is_file():
                continue
            if item.suffix == ".list":
                for line in item.read_text(encoding="utf-8", errors="ignore").splitlines():
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    parts = s.split()
                    if parts[0] in ("deb", "deb-src") and len(parts) >= 3:
                        idx = 1
                        if parts[1].startswith("["):
                            while idx < len(parts) and not parts[idx].endswith("]"):
                                idx += 1
                            idx += 1
                        if idx + 1 < len(parts):
                            uris.append({"file": str(item), "uri": parts[idx], "suites": parts[idx + 1]})
            elif item.suffix == ".sources":
                text = item.read_text(encoding="utf-8", errors="ignore")
                for stanza in re.split(r"\n\s*\n", text):
                    fields: dict[str, str] = {}
                    for line in stanza.splitlines():
                        if ":" in line and not line.lstrip().startswith("#") and not line.startswith(" "):
                            k, v = line.split(":", 1)
                            fields[k.strip().lower()] = v.strip()
                    if str(fields.get("enabled", "yes")).lower() in ("no", "false", "0"):
                        continue
                    raw_uris = fields.get("uris", "").split()
                    suites = fields.get("suites", "")
                    for u in raw_uris:
                        uris.append({"file": str(item), "uri": u, "suites": suites})

    violations: list[str] = []
    saw_ubuntu_ports = False
    for entry in uris:
        uri = entry["uri"].lower()
        suites = entry["suites"].lower()
        if "ports.ubuntu.com/ubuntu-ports" in uri:
            saw_ubuntu_ports = True
        if arch == "arm64":
            if "mirror.bizflycloud.vn" in uri or "archive.ubuntu.com/ubuntu" in uri or "security.ubuntu.com/ubuntu" in uri:
                violations.append(f"arm64 must keep ports.ubuntu.com/ubuntu-ports, found {entry['uri']} ({entry['file']})")
        elif arch == "amd64":
            if "ports.ubuntu.com" in uri:
                violations.append(f"amd64 unexpectedly references ports.ubuntu.com: {entry['uri']}")
            if "-security" in suites and "mirror.bizflycloud.vn" in uri:
                violations.append(f"security.ubuntu.com must never be rewritten to mirror.bizflycloud.vn ({entry['file']})")

    if arch == "arm64" and uris and any("ubuntu" in u["uri"].lower() for u in uris) and not saw_ubuntu_ports:
        violations.append("arm64 Ubuntu sources present without ports.ubuntu.com/ubuntu-ports")

    return {
        "entries": uris,
        "policyCompliant": len(violations) == 0,
        "violations": violations,
    }


def _parse_duration_ms(token: str) -> float | None:
    total = 0.0
    matched = False
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(min|ms|s)\b", token):
        matched = True
        val = float(num)
        if unit == "min":
            total += val * 60000.0
        elif unit == "s":
            total += val * 1000.0
        elif unit == "ms":
            total += val
    return round(total, 1) if matched else None


def collect_boot_metrics() -> dict[str, Any]:
    out: dict[str, Any] = {
        "available": False,
        "systemdAnalyzeSummary": "",
        "phasesMs": {},
        "blameTop20": [],
        "criticalChain": [],
        "failedSystemUnits": [],
        "failedUserUnits": [],
        "trackedUnits": {},
    }
    if not Path("/run/systemd/system").is_dir() or not shutil.which("systemd-analyze"):
        return out

    rc, summary, _ = run_cmd(["systemd-analyze"], timeout=5.0)
    if rc == 0 and summary.strip():
        out["available"] = True
        first_line = summary.strip().splitlines()[0]
        out["systemdAnalyzeSummary"] = first_line
        for m in re.finditer(r"(\d+(?:\.\d+)?\s*(?:min|ms|s)(?:\s+\d+(?:\.\d+)?\s*(?:min|ms|s))?)\s*\(([^)]+)\)", first_line):
            ms = _parse_duration_ms(m.group(1))
            if ms is not None:
                out["phasesMs"][m.group(2).strip()] = ms
        total_m = re.search(r"=\s*([^\n]+)$", first_line)
        if total_m:
            tms = _parse_duration_ms(total_m.group(1))
            if tms is not None:
                out["phasesMs"]["total"] = tms

    rc_b, blame, _ = run_cmd(["systemd-analyze", "blame", "--no-pager"], timeout=8.0)
    if rc_b == 0:
        out["blameTop20"] = [ln.strip() for ln in blame.splitlines()[:20] if ln.strip()]

    rc_c, chain, _ = run_cmd(["systemd-analyze", "critical-chain", "--no-pager"], timeout=8.0)
    if rc_c == 0:
        out["criticalChain"] = [ln.rstrip() for ln in chain.splitlines()[:25] if ln.strip()]

    if shutil.which("systemctl"):
        rc_fs, fs_out, _ = run_cmd(["systemctl", "--failed", "--plain", "--no-legend", "--no-pager"], timeout=5.0)
        if rc_fs == 0:
            out["failedSystemUnits"] = [ln.strip() for ln in fs_out.splitlines() if ln.strip()]
        rc_fu, fu_out, _ = run_cmd(["systemctl", "--user", "--failed", "--plain", "--no-legend", "--no-pager"], timeout=5.0)
        if rc_fu == 0:
            out["failedUserUnits"] = [ln.strip() for ln in fu_out.splitlines() if ln.strip()]

        for unit in TRACKED_UNITS:
            scope_flag = ["--user"] if unit.startswith(("nidoai-", "nido-update-", "nido-telemetry", "nido-hylki-")) else []
            rc_u, u_out, _ = run_cmd(["systemctl", *scope_flag, "is-active", unit], timeout=3.0)
            out["trackedUnits"][unit] = u_out.strip() or f"exit-{rc_u}"

    return out


def collect_memory_metrics() -> dict[str, Any]:
    meminfo: dict[str, int] = {}
    p_meminfo = Path("/proc/meminfo")
    if p_meminfo.is_file():
        for line in p_meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                meminfo[parts[0].rstrip(":")] = int(parts[1])

    total_mib = round(meminfo.get("MemTotal", 0) / 1024.0, 1)
    avail_mib = round(meminfo.get("MemAvailable", 0) / 1024.0, 1)
    swap_total_mib = round(meminfo.get("SwapTotal", 0) / 1024.0, 1)
    swap_free_mib = round(meminfo.get("SwapFree", 0) / 1024.0, 1)

    procs: list[dict[str, Any]] = []
    proc_root = Path("/proc")
    if proc_root.is_dir():
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip()
                kib = 0
                metric = "none"
                smaps_rollup = entry / "smaps_rollup"
                if smaps_rollup.is_file():
                    for ln in smaps_rollup.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if ln.startswith("Pss:"):
                            kib = int(ln.split()[1])
                            metric = "pss"
                            break
                if metric == "none":
                    status_txt = (entry / "status").read_text(encoding="utf-8", errors="ignore")
                    for ln in status_txt.splitlines():
                        if ln.startswith("VmRSS:"):
                            kib = int(ln.split()[1])
                            metric = "rss"
                            break
                if kib > 0:
                    procs.append({"pid": int(entry.name), "comm": comm, "kib": kib, "metric": metric})
            except OSError:
                continue

    procs.sort(key=lambda x: x["kib"], reverse=True)
    group_totals: dict[str, float] = {}
    for gname, prefixes in PROCESS_GROUP_PREFIXES.items():
        gkib = sum(p["kib"] for p in procs if any(p["comm"].startswith(pf) for pf in prefixes))
        group_totals[gname] = round(gkib / 1024.0, 2)

    zram_devices: list[dict[str, str]] = []
    sys_block = Path("/sys/block")
    if sys_block.is_dir():
        for d in sorted(sys_block.glob("zram*")):
            algo_p = d / "comp_algorithm"
            disksize_p = d / "disksize"
            zram_devices.append(
                {
                    "device": d.name,
                    "disksize": disksize_p.read_text(errors="ignore").strip() if disksize_p.is_file() else "",
                    "compAlgorithm": algo_p.read_text(errors="ignore").strip() if algo_p.is_file() else "",
                }
            )

    return {
        "memTotalMiB": total_mib,
        "memAvailableMiB": avail_mib,
        "memUsedApproxMiB": round(max(0.0, total_mib - avail_mib), 1),
        "swapTotalMiB": swap_total_mib,
        "swapUsedMiB": round(max(0.0, swap_total_mib - swap_free_mib), 1),
        "zramDevices": zram_devices,
        "top25Processes": procs[:25],
        "groupMemoryMiB": group_totals,
    }


def collect_packages() -> dict[str, Any]:
    out: dict[str, Any] = {"totalInstalled": 0, "nidoPackages": {}, "emailCalendarPackages": {}}
    if not shutil.which("dpkg-query"):
        return out
    rc, raw, _ = run_cmd(
        ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Architecture}\t${Installed-Size}\t${db:Status-Abbrev}\n"],
        timeout=15.0,
    )
    if rc != 0:
        return out
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        pkg, ver, arch, sz, st = parts[:5]
        if st.strip() == "ii":
            out["totalInstalled"] += 1
        info = {
            "version": ver,
            "arch": arch,
            "installedSizeKiB": int(sz) if sz.isdigit() else 0,
            "status": st.strip(),
        }
        if pkg.startswith("nido") or pkg == "vielotus" or pkg == "hylki":
            out["nidoPackages"][pkg] = info
        if pkg in EMAIL_CAL_PKGS:
            out["emailCalendarPackages"][pkg] = info
    return out


def collect_snaps() -> dict[str, Any]:
    out: dict[str, Any] = {"available": False, "installed": [], "connectionsCount": 0, "snapdDiskMiB": None}
    if not shutil.which("snap"):
        return out
    rc_l, l_out, _ = run_cmd(["snap", "list", "--all"], timeout=10.0)
    if rc_l == 0:
        out["available"] = True
        lines = l_out.splitlines()
        for ln in lines[1:]:
            cols = ln.split()
            if len(cols) >= 4:
                out["installed"].append({"name": cols[0], "version": cols[1], "rev": cols[2], "tracking": cols[3]})
    rc_c, c_out, _ = run_cmd(["snap", "connections"], timeout=10.0)
    if rc_c == 0:
        conns = [ln for ln in c_out.splitlines()[1:] if ln.strip()]
        out["connectionsCount"] = len(conns)
    snapd_dir = Path("/var/lib/snapd")
    if snapd_dir.is_dir() and shutil.which("du"):
        rc_d, d_out, _ = run_cmd(["du", "-sm", str(snapd_dir)], timeout=10.0)
        if rc_d == 0 and d_out.split():
            if d_out.split()[0].isdigit():
                out["snapdDiskMiB"] = int(d_out.split()[0])
    return out


def collect_disk() -> dict[str, Any]:
    out: dict[str, Any] = {"rootFs": {}}
    st = os.statvfs("/")
    total = st.f_blocks * st.f_frsize
    avail = st.f_bavail * st.f_frsize
    used = max(0, total - st.f_bfree * st.f_frsize)
    out["rootFs"] = {
        "totalMiB": round(total / (1024 * 1024), 1),
        "usedMiB": round(used / (1024 * 1024), 1),
        "availMiB": round(avail / (1024 * 1024), 1),
        "usedPct": round((used / total) * 100.0, 1) if total > 0 else 0.0,
    }
    return out


def collect_hardware_summary(mem_total_mib: float) -> dict[str, Any]:
    cpu_model = platform.processor() or "unknown"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for ln in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.lower().startswith(("model name", "hardware", "model\t")):
                cpu_model = ln.split(":", 1)[1].strip()
                break
    gpus: list[str] = []
    if shutil.which("lspci"):
        rc_g, g_out, _ = run_cmd(["lspci"], timeout=5.0)
        if rc_g == 0:
            for ln in g_out.splitlines():
                if any(tok in ln.upper() for tok in ("VGA", "3D", "DISPLAY")):
                    gpus.append(ln.strip())
    if not gpus and Path("/sys/class/drm").is_dir():
        gpus = [d.name for d in sorted(Path("/sys/class/drm").glob("card[0-9]*"))]

    net_ifaces = 0
    sys_net = Path("/sys/class/net")
    if sys_net.is_dir():
        for iface in sys_net.iterdir():
            if iface.name == "lo":
                continue
            oper = iface / "operstate"
            if oper.is_file() and oper.read_text(errors="ignore").strip() == "up":
                net_ifaces += 1

    return {
        "cpuModel": cpu_model,
        "cpuCores": os.cpu_count() or 1,
        "memTotalMiB": mem_total_mib,
        "gpuDevices": gpus,
        "sessionType": os.environ.get("XDG_SESSION_TYPE", ""),
        "desktopSession": os.environ.get("XDG_CURRENT_DESKTOP", ""),
        "activeNetworkInterfaces": net_ifaces,
    }


def collect_policy_and_doctor() -> dict[str, Any]:
    out: dict[str, Any] = {"aiPolicyState": None, "nidoDoctorSummary": None}
    bridge = Path("/usr/libexec/ubuntu-nido/nido-host-bridge")
    if bridge.is_file():
        rc, stdout, _ = run_cmd(["bash", str(bridge), "ai-state"], timeout=5.0)
        if rc == 0 and stdout.strip():
            try:
                out["aiPolicyState"] = json.loads(stdout)
            except ValueError:
                pass
    doctor = shutil.which("nido-doctor")
    if doctor:
        rc_d, d_out, _ = run_cmd([doctor, "--json"], timeout=15.0)
        if rc_d in (0, 1) and d_out.strip():
            try:
                parsed = json.loads(d_out)
                counts: dict[str, int] = {"PASS": 0, "WARN": 0, "FAIL": 0, "INFO": 0}
                for item in parsed.get("checks", []):
                    st = str(item.get("status", "INFO")).upper()
                    counts[st] = counts.get(st, 0) + 1
                out["nidoDoctorSummary"] = counts
            except ValueError:
                pass
    return out


def render_markdown(doc: dict[str, Any]) -> str:
    md: list[str] = []
    meta = doc["metadata"]
    hw = doc["hardware"]
    apt = doc["aptMirrors"]
    boot = doc["boot"]
    mem = doc["memory"]
    pkgs = doc["packages"]
    disk = doc["disk"]["rootFs"]

    md.append(f"# NidoOS Baseline Snapshot ({meta['arch']})\n")
    md.append(f"- **Collected (UTC):** `{meta['collectedAtUtc']}`")
    md.append(f"- **Run ID / ISO:** `{meta['runId']}` / `{meta['isoLabel']}`")
    md.append(f"- **Target / Virt:** `{meta['targetKind']}` (`{meta['virtualization']}`)")
    md.append(f"- **OS / Kernel:** `{meta['osRelease'].get('PRETTY_NAME', 'unknown')}` / `{meta['kernel']}`")
    md.append(f"- **Hardware:** `{hw['cpuModel']}` ({hw['cpuCores']} cores), `{hw['memTotalMiB']} MiB` RAM\n")

    md.append("## APT Mirror Compliance\n")
    md.append(f"- **Policy Compliant:** `{apt['policyCompliant']}`")
    if apt["violations"]:
        for v in apt["violations"]:
            md.append(f"- **Violation:** {v}")
    md.append("")

    md.append("## Boot, Memory, Packages & Disk\n")
    md.append(f"- **Boot Summary:** `{boot['systemdAnalyzeSummary'] or 'N/A (no active systemd)'}`")
    md.append(f"- **Memory Used / Avail:** `{mem['memUsedApproxMiB']} MiB` / `{mem['memAvailableMiB']} MiB` (Total `{mem['memTotalMiB']} MiB`)")
    md.append(f"- **Installed Packages / Nido Packages:** `{pkgs['totalInstalled']}` / `{len(pkgs['nidoPackages'])}`")
    md.append(f"- **Snaps Installed:** `{len(doc['snaps']['installed'])}` (snapd disk: `{doc['snaps']['snapdDiskMiB']} MiB`)")
    md.append(f"- **Root `/` Disk Used:** `{disk['usedMiB']} MiB` / `{disk['totalMiB']} MiB` (`{disk['usedPct']}%`)\n")
    return "\n".join(md)


def collect_snapshot(out_dir_arg: str, target_arg: str, iso_label: str, run_id: str) -> Path:
    arch, machine = normalize_arch()
    target_kind, virt = detect_target_kind(target_arg)
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if out_dir_arg:
        out_dir = Path(out_dir_arg)
    else:
        ts = now_utc.strftime("%Y%m%dT%H%M%SZ")
        out_dir = Path(f"./nido-baseline-{arch}-{ts}")
    out_dir.mkdir(parents=True, exist_ok=True)

    mem = collect_memory_metrics()
    os_rel = parse_os_release()
    nido_rel_p = Path("/etc/nido-release")
    nido_rel = nido_rel_p.read_text(encoding="utf-8", errors="ignore").strip() if nido_rel_p.is_file() else ""

    snapshot: dict[str, Any] = {
        "schemaVersion": 1,
        "metadata": {
            "collectedAtUtc": now_utc.isoformat(),
            "runId": run_id,
            "isoLabel": iso_label,
            "targetKind": target_kind,
            "virtualization": virt,
            "arch": arch,
            "unameMachine": machine,
            "kernel": platform.release(),
            "osRelease": {
                "PRETTY_NAME": os_rel.get("PRETTY_NAME", platform.system()),
                "VERSION_CODENAME": os_rel.get("VERSION_CODENAME", ""),
            },
            "nidoRelease": nido_rel,
        },
        "hardware": collect_hardware_summary(mem["memTotalMiB"]),
        "aptMirrors": validate_apt_mirrors(arch),
        "boot": collect_boot_metrics(),
        "memory": mem,
        "packages": collect_packages(),
        "snaps": collect_snaps(),
        "disk": collect_disk(),
        "policyAndDoctor": collect_policy_and_doctor(),
    }

    (out_dir / "baseline.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out_dir / "baseline.md").write_text(render_markdown(snapshot), encoding="utf-8")
    return out_dir


def run_self_tests() -> None:
    with tempfile.TemporaryDirectory(prefix="nido-baseline-test-") as td:
        root = Path(td)

        # 1. Collector output test
        snap_dir = collect_snapshot(str(root / "out"), "container", "self-test-iso", "1")
        parsed = json.loads((snap_dir / "baseline.json").read_text(encoding="utf-8"))
        assert parsed["schemaVersion"] == 1
        assert parsed["metadata"]["targetKind"] == "container"
        assert parsed["metadata"]["isoLabel"] == "self-test-iso"
        assert (snap_dir / "baseline.md").is_file()

        # 2. arm64 ports.ubuntu.com PASS
        arm_good = root / "apt-arm-good"
        (arm_good / "sources.list.d").mkdir(parents=True)
        (arm_good / "sources.list.d" / "ubuntu.sources").write_text(
            "Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: resolute resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        res_arm_good = validate_apt_mirrors("arm64", arm_good)
        assert res_arm_good["policyCompliant"] is True, res_arm_good

        # 3. arm64 with bizfly/archive mirror FAIL
        arm_bad = root / "apt-arm-bad"
        (arm_bad / "sources.list.d").mkdir(parents=True)
        (arm_bad / "sources.list.d" / "ubuntu.sources").write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: noble noble-updates\nComponents: main\n",
            encoding="utf-8",
        )
        res_arm_bad = validate_apt_mirrors("arm64", arm_bad)
        assert res_arm_bad["policyCompliant"] is False, res_arm_bad

        # 4. amd64 with bizfly main + security.ubuntu.com PASS
        amd_good = root / "apt-amd-good"
        (amd_good / "sources.list.d").mkdir(parents=True)
        (amd_good / "sources.list.d" / "ubuntu.sources").write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: resolute resolute-updates\nComponents: main\n\n"
            "Types: deb\nURIs: http://security.ubuntu.com/ubuntu/\nSuites: resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        res_amd_good = validate_apt_mirrors("amd64", amd_good)
        assert res_amd_good["policyCompliant"] is True, res_amd_good

        # 5. amd64 rewriting security suite to mirror.bizflycloud.vn FAIL
        amd_bad = root / "apt-amd-bad"
        (amd_bad / "sources.list.d").mkdir(parents=True)
        (amd_bad / "sources.list.d" / "ubuntu.sources").write_text(
            "Types: deb\nURIs: https://mirror.bizflycloud.vn/ubuntu/\nSuites: resolute-security\nComponents: main\n",
            encoding="utf-8",
        )
        res_amd_bad = validate_apt_mirrors("amd64", amd_bad)
        assert res_amd_bad["policyCompliant"] is False, res_amd_bad

    print("nido-baseline-collect self-test passed (5 assertions: collector output + arm64/amd64 mirror compliance).")


if SELF_TEST:
    run_self_tests()
else:
    out_path = collect_snapshot(OUT_DIR_ARG, TARGET_ARG, ISO_LABEL, RUN_ID)
    print(f"Baseline snapshot saved to: {out_path}")
PY
}

run_collector "$OUT_DIR" "$TARGET" "$ISO_LABEL" "$RUN_ID" "$SELF_TEST"
