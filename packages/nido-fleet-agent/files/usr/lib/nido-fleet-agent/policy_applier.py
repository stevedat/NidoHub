"""Atomic root-managed policy applier for NidoOS Fleet & Lab endpoints."""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable

PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]{1,63}$")
SAFE_URL_RE = re.compile(r"^https?://[A-Za-z0-9._:\-\[\]/]+$")


def atomic_write_text(path: Path, text: str, mode: int = 0o644) -> None:
    """Atomically write text file with exact permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
        os.chmod(path, mode)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def normalize_policy_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize policy payload with Exam Mode hard overrides."""
    ai = raw.get("ai") if isinstance(raw.get("ai"), dict) else {}
    locks = raw.get("hubLocks") if isinstance(raw.get("hubLocks"), dict) else {}
    tel = raw.get("telemetry") if isinstance(raw.get("telemetry"), dict) else {}
    net = raw.get("network") if isinstance(raw.get("network"), dict) else {}
    reset = raw.get("sessionReset") if isinstance(raw.get("sessionReset"), dict) else {}
    exam = raw.get("examMode") if isinstance(raw.get("examMode"), dict) else {}
    apt = raw.get("apt") if isinstance(raw.get("apt"), dict) else {}
    dconf_cfg = raw.get("dconf") if isinstance(raw.get("dconf"), dict) else {}

    exam_active = bool(exam.get("active", False))
    ai_mode = str(ai.get("mode") or "user-managed").strip().lower()
    if ai_mode not in {"user-managed", "disabled", "managed-proxy"}:
        ai_mode = "user-managed"
    if exam_active:
        ai_mode = "disabled"

    net_prof = str(net.get("profile") or "standard").strip().lower()
    if net_prof not in {"standard", "lab", "exam"}:
        net_prof = "standard"
    if exam_active:
        net_prof = "exam"

    usb = str(raw.get("usbStorage") or "allow").strip().lower()
    if usb not in {"allow", "read-only", "block"}:
        usb = "allow"
    if exam_active:
        usb = "block"

    tel_mode = str(tel.get("mode") or "user-managed").strip().lower()
    if tel_mode not in {"user-managed", "disabled"}:
        tel_mode = "user-managed"
    if exam_active:
        tel_mode = "disabled"

    def _slist(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        return []

    return {
        "schemaVersion": 1,
        "managed": bool(raw.get("managed", True)),
        "orgId": str(raw.get("orgId") or "").strip(),
        "orgName": str(raw.get("orgName") or "").strip(),
        "siteId": str(raw.get("siteId") or "").strip(),
        "fleetGroup": str(raw.get("fleetGroup") or "").strip(),
        "policyRevision": int(raw.get("policyRevision") or 0),
        "skipOnboarding": bool(raw.get("skipOnboarding", True)),
        "ai": {
            "mode": ai_mode,
            "proxyUrl": str(ai.get("proxyUrl") or "").strip(),
            "brokerUrl": str(ai.get("brokerUrl") or ("http://127.0.0.1:18095/v1" if ai_mode == "managed-proxy" else "")).strip(),
            "tokenFile": str(ai.get("tokenFile") or "/run/ubuntu-nido/fleet/ai-session.token").strip(),
            "deviceTokenFile": str(ai.get("deviceTokenFile") or "/run/ubuntu-nido/fleet/ai-session.token").strip(),
            "defaultModel": str(ai.get("defaultModel") or "").strip(),
            "dailyDeviceQuota": int(ai.get("dailyDeviceQuota") or 0),
            "hourlyDeviceQuota": int(ai.get("hourlyDeviceQuota") or 0),
            "systemPrompt": str(ai.get("systemPrompt") or ""),
        },
        "hubLocks": {
            "lockAiSettings": bool(locks.get("lockAiSettings", False) or exam_active or ai_mode in {"disabled", "managed-proxy"}),
            "lockAppStore": bool(locks.get("lockAppStore", False) or exam_active),
            "lockAutomations": bool(locks.get("lockAutomations", False) or exam_active or ai_mode == "disabled"),
            "lockTelemetry": bool(locks.get("lockTelemetry", False) or tel_mode == "disabled" or exam_active),
        },
        "telemetry": {
            "mode": tel_mode,
        },
        "network": {
            "profile": net_prof,
            "allowSshFrom": _slist(net.get("allowSshFrom")),
            "examAllowTcp": _slist(net.get("examAllowTcp")),
            "examAllowUdp": _slist(net.get("examAllowUdp")),
            "examAllowDomains": _slist(net.get("examAllowDomains")),
        },
        "usbStorage": usb,
        "dconf": {
            "lockDesktop": bool(dconf_cfg.get("lockDesktop", True)),
            "labLite": bool(dconf_cfg.get("labLite", False)),
        },
        "sessionReset": {
            "enabled": bool(reset.get("enabled", False)),
            "mode": str(reset.get("mode") or "boot").strip(),
            "users": _slist(reset.get("users")) or ["hocsinh"],
            "preserveDirs": _slist(reset.get("preserveDirs")),
            "goldenDir": str(reset.get("goldenDir") or "/var/lib/nido-edu/skel-golden").strip(),
        },
        "examMode": {
            "active": exam_active,
            "reason": str(exam.get("reason") or "").strip(),
            "updatedAt": str(exam.get("updatedAt") or "").strip(),
        },
        "apt": {
            "cacheUrl": str(apt.get("cacheUrl") or "").strip(),
            "ensurePresent": _slist(apt.get("ensurePresent")),
            "ensureAbsent": _slist(apt.get("ensureAbsent")),
        },
        "updatedAt": str(raw.get("updatedAt") or "").strip(),
    }


def _default_runner(argv: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except FileNotFoundError:
        return 127, "", f"command not found: {argv[0]}"


class PolicyApplier:
    """Applies verified organization/lab policy cleanly to the local filesystem and OS."""

    def __init__(
        self,
        root_dir: Path = Path("/"),
        dry_run: bool = False,
        command_runner: Callable[[list[str]], tuple[int, str, str]] | None = None,
    ) -> None:
        self.root = Path(root_dir)
        self.dry_run = dry_run
        self.runner = command_runner or _default_runner

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        if self.dry_run:
            return 0, f"[DRY-RUN] {' '.join(argv)}", ""
        return self.runner(argv)

    def apply(self, raw_policy: dict[str, Any], session_token: str = "", apply_packages: bool = True) -> dict[str, Any]:
        pol = normalize_policy_payload(raw_policy)
        actions: list[str] = []
        errors: list[str] = []

        # 1. Atomic /etc/ubuntu-nido/managed-policy.json (0644 root:root)
        pol_path = self.root / "etc/ubuntu-nido/managed-policy.json"
        atomic_write_text(pol_path, json.dumps(pol, ensure_ascii=False, indent=2) + "\n", mode=0o644)
        actions.append(f"wrote {pol_path}")

        # 2. /etc/ubuntu-nido/ai-disabled marker & root-only (0600) device AI session token
        ai_disabled_path = self.root / "etc/ubuntu-nido/ai-disabled"
        ai_mode = pol["ai"]["mode"]
        exam_active = pol["examMode"]["active"]
        fleet_run_dir = self.root / "run/ubuntu-nido/fleet"
        token_path = fleet_run_dir / "ai-session.token"
        legacy_token_path = self.root / "run/ubuntu-nido/ai-session.token"
        if legacy_token_path.exists():
            try:
                legacy_token_path.unlink()
                actions.append("removed legacy world-readable ai-session.token")
            except OSError:
                pass

        if exam_active or ai_mode == "disabled":
            atomic_write_text(ai_disabled_path, "disabled-by-nido-fleet\n", mode=0o644)
            actions.append("ai-disabled=on")
            if token_path.exists():
                token_path.unlink()
                actions.append("removed fleet ai-session.token")
            run_user_dir = self.root / "run/user"
            if run_user_dir.is_dir():
                for brk_tok in run_user_dir.glob("*/nido-ai-broker.token"):
                    try:
                        brk_tok.unlink()
                    except OSError:
                        pass
            if not self.dry_run and self.root == Path("/"):
                self._stop_user_gateways()
        else:
            if ai_disabled_path.exists():
                ai_disabled_path.unlink()
                actions.append("ai-disabled=off")
            if ai_mode == "managed-proxy" and session_token:
                fleet_run_dir.mkdir(parents=True, exist_ok=True)
                os.chmod(fleet_run_dir, 0o700)
                atomic_write_text(token_path, session_token.strip() + "\n", mode=0o600)
                os.chmod(fleet_run_dir, 0o700)
                actions.append("wrote root-only 0600 fleet ai-session.token")
            elif ai_mode == "user-managed" and token_path.exists():
                token_path.unlink()

        # 3. dconf system settings & locks
        self._apply_dconf(pol)
        actions.append("updated dconf managed locks")

        # 4. USB Storage udev policy
        self._apply_usb_policy(pol["usbStorage"])
        actions.append(f"usbStorage={pol['usbStorage']}")

        # 5. Firewall profile
        fw_script = self.root / "usr/libexec/ubuntu-nido/configure-firewall"
        if not fw_script.exists() and self.root != Path("/"):
            fw_script = Path("/usr/libexec/ubuntu-nido/configure-firewall")
        if fw_script.exists():
            cmd = [str(fw_script), "--force", "--profile", pol["network"]["profile"]]
            for cidr in pol["network"]["allowSshFrom"]:
                cmd.extend(["--allow-ssh-from", cidr])
            for target in pol["network"]["examAllowTcp"]:
                cmd.extend(["--exam-allow-tcp", target])
            for target in pol["network"]["examAllowUdp"]:
                cmd.extend(["--exam-allow-udp", target])
            rc, _, err = self._run(cmd)
            if rc == 0:
                actions.append(f"firewall={pol['network']['profile']}")
            elif not self.dry_run:
                errors.append(f"firewall exit {rc}: {err.strip()}")

        # 6. APT LAN Cache Proxy
        apt_proxy_path = self.root / "etc/apt/apt.conf.d/60-nido-fleet-proxy"
        cache_url = pol["apt"]["cacheUrl"]
        if cache_url and SAFE_URL_RE.match(cache_url):
            atomic_write_text(
                apt_proxy_path,
                f'Acquire::http::Proxy "{cache_url}";\n'
                f'Acquire::https::Proxy "DIRECT";\n',
                mode=0o644,
            )
            actions.append(f"apt-proxy={cache_url}")
        elif apt_proxy_path.exists():
            apt_proxy_path.unlink()
            actions.append("removed apt-proxy")

        # 7. Browser Enterprise Policies (Firefox & Chromium: CA roots, telemetry off, Exam Mode lockouts)
        self._apply_browser_policies(pol)
        actions.append("updated browser managed policies")

        # 8. Allowlisted APT packages (present / absent)
        if apply_packages:
            pkg_errs = self._sync_packages(pol["apt"]["ensurePresent"], pol["apt"]["ensureAbsent"])
            errors.extend(pkg_errs)
            if pol["apt"]["ensurePresent"] or pol["apt"]["ensureAbsent"]:
                actions.append(
                    f"pkg-sync(+{len(pol['apt']['ensurePresent'])}/-{len(pol['apt']['ensureAbsent'])})"
                )

        return {
            "ok": len(errors) == 0,
            "policyRevision": pol["policyRevision"],
            "examModeActive": exam_active,
            "aiMode": ai_mode,
            "networkProfile": pol["network"]["profile"],
            "usbStorage": pol["usbStorage"],
            "actions": actions,
            "errors": errors,
        }

    def _stop_user_gateways(self) -> None:
        if shutil.which("pkill"):
            self._run(["pkill", "-f", "/usr/libexec/nidoai/gateway-daemon"])

    def _apply_dconf(self, pol: dict[str, Any]) -> None:
        db_dir = self.root / "etc/dconf/db/local.d"
        locks_dir = db_dir / "locks"
        cfg_file = db_dir / "50-nido-managed"
        lock_file = locks_dir / "50-nido-managed"

        cfg_lines: list[str] = []
        lock_lines: list[str] = []
        dconf_opt = pol.get("dconf") or {}

        if dconf_opt.get("labLite"):
            cfg_lines.extend(
                [
                    "[org/gnome/desktop/interface]",
                    "enable-animations=false",
                    "",
                    "[org/gnome/desktop/search-providers]",
                    "disable-external=true",
                    "",
                ]
            )
            lock_lines.extend(
                [
                    "/org/gnome/desktop/interface/enable-animations",
                    "/org/gnome/desktop/search-providers/disable-external",
                ]
            )

        if dconf_opt.get("lockDesktop", True):
            cfg_lines.extend(
                [
                    "[org/gnome/desktop/privacy]",
                    "report-technical-problems=false",
                    "send-software-usage-stats=false",
                    "",
                    "[org/gnome/shell]",
                    "disable-user-extensions=true",
                    "",
                ]
            )
            lock_lines.extend(
                [
                    "/org/gnome/desktop/background/picture-uri",
                    "/org/gnome/desktop/background/picture-uri-dark",
                    "/org/gnome/desktop/privacy/report-technical-problems",
                    "/org/gnome/desktop/privacy/send-software-usage-stats",
                    "/org/gnome/shell/disable-user-extensions",
                    "/org/gnome/system/proxy/mode",
                ]
            )

        if cfg_lines:
            atomic_write_text(cfg_file, "\n".join(cfg_lines).strip() + "\n", mode=0o644)
        elif cfg_file.exists():
            cfg_file.unlink()

        if lock_lines:
            atomic_write_text(lock_file, "\n".join(lock_lines) + "\n", mode=0o644)
        elif lock_file.exists():
            lock_file.unlink()

        if shutil.which("dconf"):
            self._run(["dconf", "update"])

    def _is_companion_xpi_signed(self) -> bool:
        xpi_path = self.root / "usr/share/nido-browser-companion/browser-companion@nido-holdings.com.xpi"
        if not xpi_path.is_file():
            return False
        try:
            with zipfile.ZipFile(xpi_path, "r") as zf:
                names = zf.namelist()
                return any(
                    n == "META-INF/mozilla.rsa"
                    or n == "META-INF/mozilla.sf"
                    or (n.startswith("META-INF/") and (n.endswith(".rsa") or n.endswith(".sf")))
                    for n in names
                )
        except Exception:
            return False

    def _apply_browser_policies(self, pol: dict[str, Any]) -> None:
        """Write Firefox & Chromium enterprise policies merging NidoOS base defaults with Fleet & Exam rules."""
        exam_active = bool((pol.get("examMode") or {}).get("active", False))
        allow_domains = [
            d for d in ((pol.get("network") or {}).get("examAllowDomains") or [])
            if re.match(r"^[A-Za-z0-9.*:/_-]{1,253}$", d)
        ]

        ff_policies: dict[str, Any] = {}
        base_ff_path = self.root / "usr/share/nido-browser-companion/firefox-policy-base.json"
        if base_ff_path.is_file():
            try:
                loaded_base = json.loads(base_ff_path.read_text(encoding="utf-8"))
                if isinstance(loaded_base, dict) and isinstance(loaded_base.get("policies"), dict):
                    ff_policies = copy.deepcopy(loaded_base["policies"])
            except Exception:
                ff_policies = {}

        ff_home = dict(ff_policies.get("FirefoxHome") or {})
        ff_home["SponsoredTopSites"] = False
        ff_home["SponsoredPocket"] = False
        ff_certs = dict(ff_policies.get("Certificates") or {})
        ff_certs["ImportEnterpriseRoots"] = True

        ff_policies.update(
            {
                "Certificates": ff_certs,
                "DisableTelemetry": True,
                "DisablePocket": True,
                "FirefoxHome": ff_home,
            }
        )

        companion_id = "browser-companion@nido-holdings.com"
        companion_url = f"file:///usr/share/nido-browser-companion/{companion_id}.xpi"
        xpi_signed = self._is_companion_xpi_signed()
        ext_settings = dict(ff_policies.get("ExtensionSettings") or {})

        if exam_active:
            ext_settings["*"] = {"installation_mode": "blocked"}
            if xpi_signed:
                ext_settings[companion_id] = {
                    "installation_mode": "force_installed",
                    "install_url": companion_url,
                }
            else:
                ext_settings[companion_id] = {"installation_mode": "allowed"}
            ff_policies.update(
                {
                    "DisableDeveloperTools": True,
                    "DisablePrivateBrowsing": True,
                    "BlockAboutConfig": True,
                    "ExtensionSettings": ext_settings,
                }
            )
            if allow_domains:
                ff_policies["WebsiteFilter"] = {
                    "Block": ["<all_urls>"],
                    "Exceptions": [
                        d if "://" in d else f"*://{d}/*"
                        for d in allow_domains
                    ],
                }
        elif xpi_signed:
            ext_settings[companion_id] = {
                "installation_mode": "force_installed",
                "install_url": companion_url,
            }
            ff_policies["ExtensionSettings"] = ext_settings

        atomic_write_text(
            self.root / "etc/firefox/policies/policies.json",
            json.dumps({"policies": ff_policies}, ensure_ascii=False, indent=2) + "\n",
            mode=0o644,
        )

        ch_policies: dict[str, Any] = {
            "MetricsReportingEnabled": False,
        }
        if exam_active:
            ch_policies.update(
                {
                    "DeveloperToolsAvailability": 2,
                    "IncognitoModeAvailability": 1,
                    "ExtensionInstallBlocklist": ["*"],
                }
            )
            if allow_domains:
                ch_policies["URLBlocklist"] = ["*"]
                ch_policies["URLAllowlist"] = allow_domains
        atomic_write_text(
            self.root / "etc/chromium/policies/managed/nido-fleet.json",
            json.dumps(ch_policies, ensure_ascii=False, indent=2) + "\n",
            mode=0o644,
        )

    def _apply_usb_policy(self, usb_mode: str) -> None:
        rule_path = self.root / "etc/udev/rules.d/90-nido-usb-policy.rules"
        if usb_mode == "allow":
            if rule_path.exists():
                rule_path.unlink()
        elif usb_mode == "read-only":
            atomic_write_text(
                rule_path,
                '# Managed by NidoOS Fleet Agent (read-only USB storage)\n'
                'ACTION=="add|change", SUBSYSTEM=="block", KERNEL=="sd*[!0-9]", ENV{ID_BUS}=="usb", ATTR{ro}="1"\n',
                mode=0o644,
            )
        elif usb_mode == "block":
            atomic_write_text(
                rule_path,
                '# Managed by NidoOS Fleet Agent (block USB mass storage — Exam/Strict Policy)\n'
                'ACTION=="add", SUBSYSTEM=="usb", ATTR{bInterfaceClass}=="08", ATTR{authorized}="0"\n'
                'ACTION=="add", SUBSYSTEM=="usb", ENV{ID_USB_INTERFACES}=="*:08*", ATTR{authorized}="0"\n'
                'ACTION=="add|change", SUBSYSTEM=="block", ENV{ID_BUS}=="usb", ENV{UDISKS_IGNORE}="1"\n',
                mode=0o644,
            )
        if shutil.which("udevadm") and (self.root != Path("/") or (self.root / "run/udev/control").exists()):
            self._run(["udevadm", "control", "--reload-rules"])

    def _sync_packages(self, ensure_present: list[str], ensure_absent: list[str]) -> list[str]:
        errors: list[str] = []
        valid_present = [p for p in ensure_present if PACKAGE_NAME_RE.match(p)]
        valid_absent = [p for p in ensure_absent if PACKAGE_NAME_RE.match(p)]
        invalid = set(ensure_present + ensure_absent) - set(valid_present + valid_absent)
        for bad in sorted(invalid):
            errors.append(f"rejected invalid package name: {bad}")
        if valid_present:
            rc, _, err = self._run(
                [
                    "env",
                    "DEBIAN_FRONTEND=noninteractive",
                    "apt-get",
                    "install",
                    "-y",
                    "--no-install-recommends",
                    *valid_present,
                ]
            )
            if rc != 0 and not self.dry_run:
                errors.append(f"apt install failed ({rc}): {err.strip()}")
        if valid_absent:
            rc, _, err = self._run(
                [
                    "env",
                    "DEBIAN_FRONTEND=noninteractive",
                    "apt-get",
                    "remove",
                    "-y",
                    *valid_absent,
                ]
            )
            if rc != 0 and not self.dry_run:
                errors.append(f"apt remove failed ({rc}): {err.strip()}")
        return errors
