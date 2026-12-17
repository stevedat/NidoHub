#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PASS_COUNT=0

pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  printf '[PASS] %s\n' "$1"
}

echo "=== 1. Static Analysis (bash/sh syntax & ShellCheck) ==="
SHELL_SCRIPTS=(
  "${ROOT_DIR}/packages/build-all.sh"
  "${ROOT_DIR}/packages/nidoai-gateway/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nidoai-gateway/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nidoai-gateway/files/usr/bin/nidoai"
  "${ROOT_DIR}/packages/nidoai-gateway/files/usr/libexec/nidoai/gateway-daemon"
  "${ROOT_DIR}/packages/nidoagent-cli/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nidoagent-cli/files/usr/bin/nidoagent"
  "${ROOT_DIR}/packages/nido-desktop-settings/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nido-desktop-settings/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/bind-installer-fonts"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/configure-firewall"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-apt-pre-snapshot"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-box-uri-open"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-host-bridge"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/lib/systemd/user-environment-generators/65-nido-app-contract"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/etc/profile.d/65-nido-app-contract.sh"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/evolution-alarm-if-configured"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/hylki-mcp-service"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/local/bin/nido-welcome"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/local/bin/nidoagent-quicklaunch"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/etc/skel/.local/share/nautilus/scripts/Giao-cho-NidoAgent"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/etc/skel/.local/share/nautilus/scripts/Gui-qua-NidoDrop-LAN"
  "${ROOT_DIR}/packages/nido-desktop-settings/files/etc/skel/.local/share/nautilus/scripts/Giai-nen-Chuan-Tieng-Viet"
  "${ROOT_DIR}/packages/nido-hub/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nido-hub/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nido-hub/files/usr/bin/nido-hub"
  "${ROOT_DIR}/packages/nidooffice-cli/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nidooffice-cli/files/usr/bin/nidooffice"
  "${ROOT_DIR}/packages/nidooffice-desktop/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nidooffice-desktop/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nidooffice-desktop/DEBIAN/postrm"
  "${ROOT_DIR}/packages/nidooffice-desktop/files/usr/bin/nidooffice-desktop"
  "${ROOT_DIR}/packages/nidooffice-desktop/files/usr/lib/nidooffice-desktop/install-runtime.sh"
  "${ROOT_DIR}/packages/nidoagent-desktop/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nidoagent-desktop/DEBIAN/postrm"
  "${ROOT_DIR}/packages/nidoagent-desktop/files/usr/bin/nidoagent-desktop"
  "${ROOT_DIR}/packages/nidoagent-desktop/files/usr/lib/nidoagent-desktop/install-runtime.sh"
  "${ROOT_DIR}/packages/nido-desktop/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nido-desktop/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nido-desktop/DEBIAN/postrm"
  "${ROOT_DIR}/packages/nido-ime-bridge/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nido-ime-bridge/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nido-ime-bridge/DEBIAN/postrm"
  "${ROOT_DIR}/packages/nido-desktop/files/usr/libexec/ubuntu-nido/showtime-launch"
  "${ROOT_DIR}/packages/nido-desktop/files/usr/libexec/ubuntu-nido/native-first-cleanup"
  "${ROOT_DIR}/packages/nido-fleet-agent/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nido-fleet-agent/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nido-fleet-agent/DEBIAN/postrm"
  "${ROOT_DIR}/packages/nido-fleet-agent/files/usr/bin/nido-fleet"
  "${ROOT_DIR}/packages/nido-fleet-agent/files/usr/sbin/nido-sysprep"
  "${ROOT_DIR}/packages/nido-fleet-server/DEBIAN/postinst"
  "${ROOT_DIR}/packages/nido-fleet-server/DEBIAN/prerm"
  "${ROOT_DIR}/packages/nido-fleet-server/DEBIAN/postrm"
  "${ROOT_DIR}/packages/nido-fleet-server/files/usr/bin/nido-fleet-server"
  "${ROOT_DIR}/packages/nido-fleet-server/files/usr/sbin/nido-fleet-server-setup"
  "${ROOT_DIR}/scripts/build_ime_bridge.sh"
  "${ROOT_DIR}/scripts/build_browser_companion.sh"
  "${ROOT_DIR}/scripts/build_installer_vi.sh"
  "${ROOT_DIR}/scripts/nido-baseline-collect.sh"
  "${ROOT_DIR}/scripts/validate_native_first.sh"
  "${ROOT_DIR}/iso-builder/build.sh"
  "${ROOT_DIR}/iso-builder/scripts/config.sh"
  "${ROOT_DIR}/iso-builder/scripts/utils.sh"
  "${ROOT_DIR}/iso-builder/scripts/extract.sh"
  "${ROOT_DIR}/iso-builder/scripts/boot_config.sh"
  "${ROOT_DIR}/iso-builder/scripts/overlay.sh"
  "${ROOT_DIR}/iso-builder/scripts/customize.sh"
  "${ROOT_DIR}/iso-builder/scripts/chroot_shell.sh"
  "${ROOT_DIR}/iso-builder/scripts/repack.sh"
  "${ROOT_DIR}/iso-builder/scripts/local-arm64.sh"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0100-nido-gnome-setup.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0110-nido-minimal-prune.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0120-nido-native-first.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0150-vielotus-im.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0160-nidobox.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0170-nidooffice-desktop.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0180-nido-email-stack.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0200-nido-ai-stack.hook.chroot"
  "${ROOT_DIR}/iso-builder/config/hooks/live/0900-nido-plymouth.hook.chroot"
  "${ROOT_DIR}/scripts/native-build/build_gateway_sea.sh"
  "${ROOT_DIR}/scripts/native-build/build_native_debs.sh"
  "${ROOT_DIR}/tests/test_core_protection_lifecycle.sh"
  "${ROOT_DIR}/tests/verify_repo.sh"
)

for script in "${SHELL_SCRIPTS[@]}"; do
  first_line="$(head -n 1 "$script")"
  if [[ "$first_line" == *"bash"* ]]; then
    bash -n "$script"
  else
    sh -n "$script"
  fi
done
pass "Syntax check (bash -n / sh -n) passed for ${#SHELL_SCRIPTS[@]} scripts"

if command -v shellcheck >/dev/null 2>&1; then
  shellcheck -S warning -x -P "${ROOT_DIR}/iso-builder" "${SHELL_SCRIPTS[@]}"
  pass "ShellCheck (-S warning) passed with 0 warnings across ${#SHELL_SCRIPTS[@]} scripts"
else
  echo "ERROR: shellcheck is required for make check" >&2
  exit 1
fi

echo "=== 2. Branding Asset Generation & PNG Validation ==="
python3 "${ROOT_DIR}/branding/generate-assets.py"
python3 - "${ROOT_DIR}/iso-builder/config/includes.chroot/usr/share/backgrounds/ubuntu-nido" <<'PY'
import struct, sys
from pathlib import Path

asset_dir = Path(sys.argv[1])
expected = {
    "watermark.png": (256, 256),
    "splash.png": (640, 480),
    "wallpaper.png": (1920, 1080),
    "nidoos-logo.png": (160, 160),
}
for name, dims in expected.items():
    p = asset_dir / name
    data = p.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{name}: bad PNG header"
    assert data[12:16] == b"IHDR", f"{name}: missing IHDR"
    w, h = struct.unpack(">II", data[16:24])
    assert (w, h) == dims, f"{name}: expected {dims}, got {(w, h)}"
print("Verified PNG headers and exact dimensions for all 4 NidoOS branding assets.")
PY
pass "Branding PNGs generated and verified"

echo "=== 3. Portable .deb Build & Secret Audit ==="
bash "${ROOT_DIR}/packages/build-all.sh"
python3 - "${ROOT_DIR}/packages/dist" <<'PY'
import gzip, io, lzma, subprocess, sys, tarfile
from pathlib import Path

dist = Path(sys.argv[1])
expected = [
    "nidoai-gateway_0.2.18_all.deb",
    "nidoagent-cli_0.2.21_all.deb",
    "nido-desktop-settings_0.2.71_all.deb",
    "nido-hub_0.3.22_all.deb",
    "nidooffice-cli_0.2.6_all.deb",
    "nidooffice-desktop_0.13.4-2_all.deb",
    "nido-desktop_0.2.90_all.deb",
]

def parse_ar(raw: bytes) -> dict[str, bytes]:
    assert raw.startswith(b"!<arch>\n"), "Missing !<arch> magic"
    pos = 8
    out = {}
    while pos + 60 <= len(raw):
        hdr = raw[pos : pos + 60]
        pos += 60
        name = hdr[:16].decode("ascii").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        out[name] = raw[pos : pos + size]
        pos += size + (size % 2)
    return out

for fname in expected:
    p = dist / fname
    assert p.is_file(), f"Missing .deb: {p}"
    members = parse_ar(p.read_bytes())
    assert members.get("debian-binary") == b"2.0\n", f"{fname}: bad debian-binary"
    ctrl_key_all = next((k for k in members if k.startswith("control.tar")), None)
    assert ctrl_key_all is not None, f"{fname}: missing control archive"
    ctrl_raw_all = members[ctrl_key_all]
    if ctrl_key_all.endswith(".gz"):
        ctrl_tar_all = gzip.decompress(ctrl_raw_all)
    elif ctrl_key_all.endswith(".xz"):
        ctrl_tar_all = lzma.decompress(ctrl_raw_all)
    elif ctrl_key_all.endswith(".zst"):
        ctrl_tar_all = subprocess.run(["zstd", "-dc"], input=ctrl_raw_all, check=True, capture_output=True).stdout
    else:
        ctrl_tar_all = ctrl_raw_all
    with tarfile.open(fileobj=io.BytesIO(ctrl_tar_all), mode="r:") as ctf_all:
        ctrl_names_all = ctf_all.getnames()
        ctrl_body_all = ctf_all.extractfile("./control").read().decode("utf-8")
        assert "Protected: yes" in ctrl_body_all, f"{fname}: missing Protected: yes (Layer 3)"
        assert "./prerm" in ctrl_names_all, f"{fname}: missing DEBIAN/prerm removal guard (Layer 4)"
        prerm_body_all = ctf_all.extractfile("./prerm").read().decode("utf-8")
        assert "NIDOOS_FORCE_REMOVE_CORE" in prerm_body_all, f"{fname}: prerm missing NidoOS core guard"
    data_key = next((k for k in members if k.startswith("data.tar")), None)
    assert data_key is not None, f"{fname}: missing data archive"

    raw_data = members[data_key]
    if data_key.endswith(".gz"):
        tar_bytes = gzip.decompress(raw_data)
    elif data_key.endswith(".xz"):
        tar_bytes = lzma.decompress(raw_data)
    elif data_key.endswith(".zst"):
        tar_bytes = subprocess.run(["zstd", "-dc"], input=raw_data, check=True, capture_output=True).stdout
    else:
        tar_bytes = raw_data

    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
        names = [m.name for m in tf.getmembers()]
        leaked = [n for n in names if n.endswith("/.env") or n.endswith("/.env.local") or n == "./.env" or n == "./.env.local"]
        assert not leaked, f"{fname}: SECRET LEAKED: {leaked}"
        if fname == "nidoai-gateway_0.2.18_all.deb":
            assert "./usr/lib/nidoai/src/cli.mjs" in names, f"{fname}: missing pure JS cli.mjs entry"
            assert "./usr/lib/nidoai/src/gateway/anthropic-adapter.js" in names, f"{fname}: missing unified anthropic-adapter.js"
            assert "./usr/lib/nidoai/src/gateway/nido-account-adapter.js" in names, f"{fname}: missing nido-account-adapter.js"
            assert "./usr/lib/nidoai/src/security/secret-store.js" in names, f"{fname}: missing unified secret-store.js"
            assert "./usr/libexec/nidoai/gateway-daemon" in names, f"{fname}: missing gateway-daemon"
            assert "./usr/lib/systemd/user/nidoai-gateway.socket" in names, f"{fname}: missing systemd activation socket"
            assert "./etc/apparmor.d/nidoai-gateway" in names, f"{fname}: missing AppArmor profile"
            assert "./usr/share/nido-security/manifests/nidoai-gateway.sha256" in names, f"{fname}: missing integrity manifest"
            assert "./usr/lib/nidoai/src/cli.ts" not in names, f"{fname}: stale cli.ts found (breaks stock Ubuntu nodejs)"
            srv_js = tf.extractfile("./usr/lib/nidoai/src/gateway/server.js").read().decode("utf-8")
            assert "// Rule 1:" not in srv_js, f"{fname}: Stage 1 JS hardening did not strip comments"
        elif fname == "nido-desktop-settings_0.2.71_all.deb":
            for req_cfg in (
                "./etc/apt/apt.conf.d/50-nidoos-never-autoremove",
                "./etc/apt/apt.conf.d/80-nidoos-btrfs-snapshot",
                "./etc/ubuntu-nido/snapshot.conf.example",
                "./usr/bin/nido-update-check",
                "./usr/lib/systemd/user/nido-update-check.service",
                "./usr/lib/systemd/user/nido-update-check.timer",
                "./etc/modprobe.d/60-nidoos-nvidia-wayland.conf",
                "./etc/xdg/autostart/nido-evolution-alarm-notify.desktop",
                "./usr/libexec/ubuntu-nido/evolution-alarm-if-configured",
                "./etc/xdg/autostart/nido-hylki-mcp.desktop",
                "./usr/lib/systemd/user/nido-hylki-mcp.service",
                "./usr/libexec/ubuntu-nido/hylki-mcp-service",
                "./etc/goa.conf",
                "./etc/dconf/profile/user",
                "./etc/dconf/profile/gdm",
                "./etc/dconf/db/local.d/00-ubuntu-nido-settings",
                "./etc/dconf/db/gdm.d/01-nidoos-logo",
                "./etc/sysctl.d/90-nidoos-hardening.conf",
                "./etc/sysctl.d/91-nidoos-memory.conf",
                "./etc/default/grub.d/60-nidoos.cfg",
                "./etc/default/grub.d/zz-nidoos-kdump-guard.cfg",
                "./etc/modules-load.d/nido-uinput.conf",
                "./etc/udev/rules.d/60-nido-io-scheduler.rules",
                "./etc/udev/rules.d/70-nido-uinput.rules",
                "./usr/lib/systemd/oomd.conf.d/50-nidoos.conf",
                "./usr/lib/systemd/journald.conf.d/10-nidoos.conf",
                "./usr/lib/systemd/system/earlyoom.service.d/10-nidoos.conf",
                "./usr/lib/systemd/system/user@.service.d/50-nidoos-oomd.conf",
                "./usr/lib/systemd/zram-generator.conf.d/50-nidoos.conf",
                "./etc/ufw/applications.d/nidoos",
                "./usr/share/glib-2.0/schemas/90_nidoos-input-sources.gschema.override",
                "./usr/share/glib-2.0/schemas/90_nidoos-ptyxis.gschema.override",
                "./etc/fonts/conf.d/52-ubuntu-nido-vietnamese.conf",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper.png",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-light.png",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-slate.png",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-slate-light.png",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-halong.jpg",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-halong-light.jpg",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-highlands.jpg",
                "./usr/share/backgrounds/ubuntu-nido/wallpaper-highlands-light.jpg",
                "./usr/share/gnome-background-properties/nidoos-wallpapers.xml",
                "./usr/share/pixmaps/nidoos-logo.png",
                "./usr/share/pixmaps/nidoos-logo-text.svg",
                "./usr/share/pixmaps/nidoos-logo-text-dark.svg",
                "./usr/share/pixmaps/nidoos-logo-text.png",
                "./usr/share/pixmaps/nidoos-logo-text-dark.png",
                "./usr/share/desktop-provision/whitelabel.yaml",
                "./usr/share/desktop-provision/images/nidoos-logo-light.svg",
                "./usr/share/desktop-provision/images/nidoos-logo-dark.svg",
                "./usr/share/desktop-provision/images/nidoos-mascot-dark.svg",
                "./usr/share/desktop-provision/images/nidoos-storage-icon.svg",
                "./usr/share/desktop-provision/slides/1/slide_vi_VN.html",
                "./usr/share/desktop-provision/slides/1/slide_vi.html",
                "./usr/share/desktop-provision/slides/4/slide_en_US.html",
                "./etc/skel/.config/gnome-initial-setup-done",
                "./usr/local/share/applications/thunderbird_thunderbird.desktop",
                "./usr/local/share/applications/gnome-initial-setup.desktop",
                "./usr/local/share/applications/snap-store_snap-store.desktop",
                "./usr/local/share/applications/snap-store_show-updates.desktop",
                "./usr/local/share/applications/snap-store_packagekit-session-installer.desktop",
                "./usr/local/share/applications/snap-store_ubuntu-software.desktop",
                "./usr/local/share/applications/snap-handle-link.desktop",
                "./usr/local/share/applications/desktop-security-center_desktop-security-center.desktop",
                "./usr/local/share/applications/yelp.desktop",
                "./usr/local/share/applications/org.gnome.Yelp.desktop",
                "./usr/local/share/applications/info.desktop",
                "./usr/local/share/applications/vim.desktop",
                "./usr/local/share/applications/org.gnome.Sysprof.desktop",
                "./usr/local/share/applications/apport-gtk.desktop",
                "./usr/local/share/applications/update-manager.desktop",
                "./usr/lib/systemd/system/nido-installer-fonts.service",
                "./usr/lib/systemd/system/nido-offline-netplan-fix.service",
                "./usr/libexec/ubuntu-nido/fix-offline-netplan",
                "./usr/bin/nido-doctor",
                "./usr/bin/nido-kb",
                "./usr/bin/nido-mail",
                "./usr/bin/nido-recovery",
                "./usr/bin/nido-snapshot",
                "./usr/lib/nido-agent/nido_kb.py",
                "./usr/share/nido-agent/apps/email/manifest.json",
                "./usr/share/nido-agent/apps/email/playbook.md",
                "./usr/share/nido-agent/apps/office/manifest.json",
                "./usr/share/nido-agent/apps/nidobox/manifest.json",
                "./usr/share/nido-agent/apps/browser/manifest.json",
                "./usr/share/nido-agent/apps/nidocut/manifest.json",
                "./usr/share/nido-agent/apps/system/manifest.json",
                "./usr/share/nido-agent/apps/agent/manifest.json",
                "./usr/bin/nido-security-verify",
                "./usr/bin/nido-telemetry",
                "./usr/lib/systemd/user/nido-telemetry.service",
                "./usr/lib/systemd/user/nido-telemetry.timer",
                "./usr/lib/systemd/user-environment-generators/60-nido-vm-gsk",
                "./usr/lib/systemd/user-environment-generators/65-nido-app-contract",
                "./etc/profile.d/65-nido-app-contract.sh",
                "./usr/share/nido-app-contract/host.json",
                "./usr/libexec/ubuntu-nido/bind-installer-fonts",
                "./usr/libexec/ubuntu-nido/configure-firewall",
                "./usr/libexec/ubuntu-nido/nido-core-dpkg-guard",
                "./usr/libexec/ubuntu-nido/ensure-apt-mirrors",
                "./usr/libexec/ubuntu-nido/ensure-vietnamese-ime",
                "./usr/libexec/ubuntu-nido/nidobox-tray",
                "./usr/libexec/ubuntu-nido/nido-apt-pre-snapshot",
                "./usr/libexec/ubuntu-nido/nido-box-uri-open",
                "./usr/libexec/ubuntu-nido/nido-host-bridge",
                "./usr/share/applications/nido-box-uri.desktop",
                "./etc/xdg/autostart/nidobox-tray.desktop",
                "./usr/share/icons/hicolor/scalable/status/nidobox-symbolic.svg",
                "./usr/share/icons/hicolor/scalable/apps/nidobox-symbolic.svg",
                "./usr/share/ubuntu-nido/skills/ubuntu-nido-office/SKILL.md",
                "./usr/share/ubuntu-nido/skills/ubuntu-nido-box/SKILL.md",
                "./usr/share/ubuntu-nido/skills/ubuntu-nido-agent/SKILL.md",
                "./usr/share/ubuntu-nido/skills/ubuntu-nido-email/SKILL.md",
                "./usr/share/ubuntu-nido/skills/ubuntu-nido-browser/SKILL.md",
                "./usr/share/ubuntu-nido/skills/ubuntu-nido-cut/SKILL.md",
                "./usr/share/desktop-directories/NidoOS-System.directory",
                "./usr/share/desktop-directories/NidoOS-Utilities.directory",
                "./usr/share/desktop-directories/NidoOS-Media.directory",
                "./usr/share/nido-security/manifests/nido-desktop-settings.sha256",
            ):
                assert req_cfg in names, f"{fname}: missing {req_cfg}"
            wl_txt = tf.extractfile("./usr/share/desktop-provision/whitelabel.yaml").read().decode("utf-8")
            assert 'app-name: "NidoOS"' in wl_txt, f"{fname}: whitelabel.yaml missing app-name: \"NidoOS\""
            uinput_rule = tf.extractfile("./etc/udev/rules.d/70-nido-uinput.rules").read().decode("utf-8")
            uinput_active = "\n".join(ln for ln in uinput_rule.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))
            assert 'TAG+="uaccess"' in uinput_active and "0666" not in uinput_active, f"{fname}: uinput rule must use uaccess (not 0666)"
            office_skill_txt = tf.extractfile("./usr/share/ubuntu-nido/skills/ubuntu-nido-office/SKILL.md").read().decode("utf-8")
            for req_tok in (
                "name: ubuntu-nido-office",
                "nidooffice guide",
                "docs apply",
                "sheet apply",
                "create --type pptx --spec",
                "slides apply",
                "slides audit",
                "create --type pdf",
                "nidooffice convert",
                "nidooffice render",
                "NIDOOFFICE_FORCE_PYTHON=1",
            ):
                assert req_tok in office_skill_txt, f"{fname}: ubuntu-nido-office/SKILL.md missing '{req_tok}'"
            cut_skill_txt = tf.extractfile("./usr/share/ubuntu-nido/skills/ubuntu-nido-cut/SKILL.md").read().decode("utf-8")
            assert "name: ubuntu-nido-cut" in cut_skill_txt and "nidocut-mcp" in cut_skill_txt, f"{fname}: invalid ubuntu-nido-cut/SKILL.md"
            ufw_app = tf.extractfile("./etc/ufw/applications.d/nidoos").read().decode("utf-8")
            assert "[NidoKVM]" in ufw_app and "54322/tcp" in ufw_app, f"{fname}: ufw profile missing NidoKVM 54322/tcp"
            assert "[NidoCast]" in ufw_app and "54323/udp" in ufw_app, f"{fname}: ufw profile missing NidoCast 54323/udp"
            never_auto = tf.extractfile("./etc/apt/apt.conf.d/50-nidoos-never-autoremove").read().decode("utf-8")
            assert "APT::NeverAutoRemove" in never_auto and '"^nido-hub$"' in never_auto and '"^nido-browser-companion$"' in never_auto, f"{fname}: invalid 50-nidoos-never-autoremove"
            snap_apt = tf.extractfile("./etc/apt/apt.conf.d/80-nidoos-btrfs-snapshot").read().decode("utf-8")
            assert "DPkg::Pre-Invoke" in snap_apt and "nido-apt-pre-snapshot" in snap_apt, f"{fname}: invalid 80-nidoos-btrfs-snapshot"
            snap_ex = tf.extractfile("./etc/ubuntu-nido/snapshot.conf.example").read().decode("utf-8")
            assert "\nENABLED=0\n" in snap_ex, f"{fname}: snapshot.conf.example must default to ENABLED=0"
            goa_conf = tf.extractfile("./etc/goa.conf").read().decode("utf-8")
            assert "[providers]" in goa_conf and "disable=exchange;kerberos" in goa_conf, f"{fname}: invalid /etc/goa.conf"
            ctrl_key = next((k for k in members if k.startswith("control.tar")), None)
            ctrl_raw = members[ctrl_key]
            ctrl_tar = lzma.decompress(ctrl_raw) if ctrl_key.endswith(".xz") else (gzip.decompress(ctrl_raw) if ctrl_key.endswith(".gz") else subprocess.run(["zstd", "-dc"], input=ctrl_raw, check=True, capture_output=True).stdout)
            with tarfile.open(fileobj=io.BytesIO(ctrl_tar), mode="r:") as ctf:
                assert "Protected: yes" in ctf.extractfile("./control").read().decode("utf-8"), f"{fname}: missing Protected: yes"
        elif fname == "nido-hub_0.3.22_all.deb":
            for req_hub in (
                "./usr/lib/nido-hub/i18n.py",
                "./usr/lib/nido-hub/agent_accounts.py",
                "./usr/lib/nido-hub/ai_discovery.py",
                "./usr/lib/nido-hub/assistant_actions.py",
                "./usr/lib/nido-hub/assistant_tools.py",
                "./usr/lib/nido-hub/managed_policy.py",
                "./usr/lib/nido-hub/nido_account.py",
                "./usr/lib/nido-hub/app_store.py",
                "./usr/lib/nido-hub/markdown_render.py",
                "./usr/lib/nido-hub/office_formatter.py",
                "./usr/lib/nido-hub/printer_probe.py",
                "./usr/lib/nido-hub/recovery_manager.py",
                "./usr/lib/nido-hub/platform_adapter.py",
                "./usr/lib/nido-hub/core_engine.py",
                "./usr/lib/nido-hub/core_api.py",
                "./usr/lib/nido-hub/self_test.py",
                "./usr/libexec/nido-hub/nido-pkg-helper",
                "./etc/apparmor.d/nido-pkg-helper",
                "./usr/share/nido-hub/vendors.json",
                "./usr/share/polkit-1/actions/com.nidoholdings.nidohub.pkg.policy",
                "./usr/share/nido-security/manifests/nido-hub.sha256",
                "./usr/share/icons/hicolor/scalable/apps/com.nidoholdings.NidoHub.svg",
                "./usr/share/icons/hicolor/256x256/apps/com.nidoholdings.NidoHub.png",
                "./usr/share/icons/hicolor/scalable/apps/nidoos-logo.svg",
                "./usr/share/icons/hicolor/scalable/apps/nidoos-logo-text.svg",
                "./usr/share/icons/hicolor/scalable/apps/nidoos-logo-text-dark.svg",
                "./usr/share/icons/hicolor/scalable/apps/distributor-logo.svg",
                "./usr/share/icons/hicolor/scalable/apps/nidoos-symbolic.svg",
                "./usr/share/icons/hicolor/scalable/actions/nidoos-app-grid-symbolic.svg",
            ):
                assert req_hub in names, f"{fname}: missing {req_hub}"
            acct_py = tf.extractfile("./usr/lib/nido-hub/nido_account.py").read().decode("utf-8")
            assert "Unified Nido Account (SSO), AI quota inspection" not in acct_py, (
                f"{fname}: Stage 1 Python hardening did not strip docstring in nido_account.py"
            )
            aa_member = tf.getmember("./etc/apparmor.d/nido-pkg-helper")
            assert aa_member.mtime > 1700000000, f"{fname}: AppArmor profile must have real mtime (got {aa_member.mtime}), never epoch 0"
            hub_desk = tf.extractfile("./usr/share/applications/com.nidoholdings.NidoHub.desktop").read().decode("utf-8")
            assert "x-scheme-handler/nidohub" in hub_desk, f"{fname}: missing x-scheme-handler/nidohub"
            ctrl_key = next((k for k in members if k.startswith("control.tar")), None)
            ctrl_raw = members[ctrl_key]
            ctrl_tar = lzma.decompress(ctrl_raw) if ctrl_key.endswith(".xz") else (gzip.decompress(ctrl_raw) if ctrl_key.endswith(".gz") else subprocess.run(["zstd", "-dc"], input=ctrl_raw, check=True, capture_output=True).stdout)
            with tarfile.open(fileobj=io.BytesIO(ctrl_tar), mode="r:") as ctf:
                assert "Protected: yes" in ctf.extractfile("./control").read().decode("utf-8"), f"{fname}: missing Protected: yes"
        elif fname == "nido-desktop_0.2.90_all.deb":
            ctrl_key = next((k for k in members if k.startswith("control.tar")), None)
            ctrl_raw = members[ctrl_key]
            if ctrl_key.endswith(".gz"):
                ctrl_tar = gzip.decompress(ctrl_raw)
            elif ctrl_key.endswith(".xz"):
                ctrl_tar = lzma.decompress(ctrl_raw)
            elif ctrl_key.endswith(".zst"):
                ctrl_tar = subprocess.run(["zstd", "-dc"], input=ctrl_raw, check=True, capture_output=True).stdout
            else:
                ctrl_tar = ctrl_raw
            with tarfile.open(fileobj=io.BytesIO(ctrl_tar), mode="r:") as ctf:
                ctrl_txt = ctf.extractfile("./control").read().decode("utf-8")
                assert "Protected: yes" in ctrl_txt, f"{fname}: missing Protected: yes"
                for dep in ("nido-desktop-settings (>= 0.2.71)", "nido-hub (>= 0.3.22)", "nidoagent-cli (>= 0.2.21)", "nidoai-gateway (>= 0.2.18)", "nidooffice-cli (>= 0.2.6)", "nidooffice-desktop (>= 0.13.4-2)", "vielotus (>= 2.1.3)", "nido-ime-bridge (>= 0.2.18)", "nidobox (>= 1.5.19)", "nido-browser-companion (>= 0.1.0)", "ffmpeg", "gir1.2-gstreamer-1.0", "gir1.2-gst-plugins-base-1.0", "gstreamer1.0-pipewire", "gstreamer1.0-plugins-bad", "gstreamer1.0-libav", "gstreamer1.0-plugins-good", "gstreamer1.0-plugins-ugly", "ntfs-3g", "pulseaudio-utils", "python3-gi-cairo", "tesseract-ocr", "tesseract-ocr-vie", "tesseract-ocr-eng", "wl-clipboard", "xclip", "showtime | totem", "gnome-calendar", "evolution-ews-core | evolution-data-server (<< 3.56~)"):
                    assert dep in ctrl_txt, f"{fname}: missing dependency {dep}"
                assert "nidocut" not in ctrl_txt and "nidoagent-desktop" not in ctrl_txt, f"{fname}: optional apps nidocut/nidoagent-desktop must NOT be in nido-desktop Depends"
                assert "ptyxis | gnome-terminal" in ctrl_txt, f"{fname}: Recommends must prefer ptyxis | gnome-terminal"
            for req_st in (
                "./usr/libexec/ubuntu-nido/showtime-launch",
                "./usr/libexec/ubuntu-nido/org.gnome.Showtime.service",
                "./usr/libexec/ubuntu-nido/native-first-cleanup",
                "./usr/lib/systemd/system/nido-native-first-cleanup.service",
            ):
                assert req_st in names, f"{fname}: missing {req_st}"
        elif fname == "nidooffice-desktop_0.13.4-2_all.deb":
            for req_od in (
                "./etc/apparmor.d/nidooffice",
                "./etc/environment.d/61-nidooffice-app-bin.conf",
                "./usr/bin/nidooffice-desktop",
                "./usr/bin/pkcs11-helper",
                "./usr/lib/nidooffice-desktop/install-runtime.sh",
                "./usr/share/applications/nidooffice.desktop",
                "./usr/share/polkit-1/actions/com.nidoholdings.nidooffice.update.policy",
                "./usr/share/nido-security/manifests/nidooffice-desktop.sha256",
            ):
                assert req_od in names, f"{fname}: missing {req_od}"
            od_desk = tf.extractfile("./usr/share/applications/nidooffice.desktop").read().decode("utf-8")
            assert "x-scheme-handler/nidooffice" in od_desk, f"{fname}: missing x-scheme-handler/nidooffice"

fleet_deb = dist / "nido-fleet-agent_0.1.6_all.deb"
assert fleet_deb.is_file(), f"Missing optional fleet .deb: {fleet_deb}"
f_members = parse_ar(fleet_deb.read_bytes())
f_data_key = next(k for k in f_members if k.startswith("data.tar"))
f_raw = f_members[f_data_key]
f_tar = gzip.decompress(f_raw) if f_data_key.endswith(".gz") else (lzma.decompress(f_raw) if f_data_key.endswith(".xz") else subprocess.run(["zstd", "-dc"], input=f_raw, check=True, capture_output=True).stdout)
with tarfile.open(fileobj=io.BytesIO(f_tar), mode="r:") as ftf:
    fnames = [m.name for m in ftf.getmembers()]
    for req_fl in (
        "./usr/bin/nido-fleet",
        "./usr/sbin/nido-sysprep",
        "./usr/libexec/nido-fleet/nido-session-reset",
        "./usr/libexec/nido-fleet/nido-broker-session-hook",
        "./usr/share/pam-configs/nido-fleet-broker",
        "./usr/share/applications/com.nidoholdings.NidoFleet.desktop",
        "./usr/share/icons/hicolor/scalable/apps/com.nidoholdings.NidoFleet.svg",
        "./usr/share/icons/hicolor/256x256/apps/com.nidoholdings.NidoFleet.png",
        "./usr/lib/nido-fleet-agent/agent.py",
        "./usr/lib/nido-fleet-agent/local_ai_broker.py",
        "./usr/lib/nido-fleet-agent/policy_applier.py",
        "./usr/lib/systemd/system/nido-fleet-agent.service",
        "./usr/lib/systemd/system/nido-session-reset.service",
        "./usr/lib/systemd/system/nido-fleet-firstboot.service",
    ):
        assert req_fl in fnames, f"nido-fleet-agent_0.1.6_all.deb: missing {req_fl}"
    broker_py = ftf.extractfile("./usr/lib/nido-fleet-agent/local_ai_broker.py").read().decode("utf-8")
    assert "Privileged Local AI Broker" not in broker_py, "nido-fleet-agent Stage 1 hardening did not strip docstring"

fleet_srv_deb = dist / "nido-fleet-server_0.1.1_all.deb"
assert fleet_srv_deb.is_file(), f"Missing optional fleet server .deb: {fleet_srv_deb}"
fs_members = parse_ar(fleet_srv_deb.read_bytes())
fs_data_key = next(k for k in fs_members if k.startswith("data.tar"))
fs_raw = fs_members[fs_data_key]
fs_tar = gzip.decompress(fs_raw) if fs_data_key.endswith(".gz") else (lzma.decompress(fs_raw) if fs_data_key.endswith(".xz") else subprocess.run(["zstd", "-dc"], input=fs_raw, check=True, capture_output=True).stdout)
with tarfile.open(fileobj=io.BytesIO(fs_tar), mode="r:") as fstf:
    fs_names = [m.name for m in fstf.getmembers()]
    for req_fs in (
        "./usr/bin/nido-fleet-server",
        "./usr/sbin/nido-fleet-server-setup",
        "./usr/lib/systemd/system/nido-fleet-server.service",
        "./usr/lib/nido-fleet-server/server/server.py",
        "./usr/lib/nido-fleet-server/server/web/index.html",
        "./usr/lib/nido-fleet-server/deploy/nido_deploy_gen.py",
        "./usr/share/nido-security/manifests/nido-fleet-server.sha256",
    ):
        assert req_fs in fs_names, f"nido-fleet-server_0.1.1_all.deb: missing {req_fs}"

ide_deb = dist / "nidoagent-desktop_1.4.214-2_all.deb"
assert ide_deb.is_file(), f"Missing optional NidoAgent IDE .deb: {ide_deb}"
ide_members = parse_ar(ide_deb.read_bytes())
ide_ctrl_key = next(k for k in ide_members if k.startswith("control.tar"))
ide_ctrl_raw = ide_members[ide_ctrl_key]
ide_ctrl_tar = gzip.decompress(ide_ctrl_raw) if ide_ctrl_key.endswith(".gz") else (lzma.decompress(ide_ctrl_raw) if ide_ctrl_key.endswith(".xz") else subprocess.run(["zstd", "-dc"], input=ide_ctrl_raw, check=True, capture_output=True).stdout)
with tarfile.open(fileobj=io.BytesIO(ide_ctrl_tar), mode="r:") as ictf:
    ide_ctrl_txt = ictf.extractfile("./control").read().decode("utf-8")
    assert "Protected: yes" not in ide_ctrl_txt, "nidoagent-desktop must remain optional/removable"
ide_data_key = next(k for k in ide_members if k.startswith("data.tar"))
ide_raw = ide_members[ide_data_key]
ide_tar = gzip.decompress(ide_raw) if ide_data_key.endswith(".gz") else (lzma.decompress(ide_raw) if ide_data_key.endswith(".xz") else subprocess.run(["zstd", "-dc"], input=ide_raw, check=True, capture_output=True).stdout)
with tarfile.open(fileobj=io.BytesIO(ide_tar), mode="r:") as idtf:
    ide_names = [m.name for m in idtf.getmembers()]
    for req_ide in (
        "./etc/apparmor.d/nidoagent",
        "./usr/bin/nidoagent-desktop",
        "./usr/lib/nidoagent-desktop/install-runtime.sh",
        "./usr/share/applications/nidoagent.desktop",
        "./usr/share/polkit-1/actions/com.nidoholdings.nidoagent.update.policy",
        "./usr/share/nido-security/manifests/nidoagent-desktop.sha256",
    ):
        assert req_ide in ide_names, f"nidoagent-desktop_1.4.214-2_all.deb: missing {req_ide}"
    ide_desk = idtf.extractfile("./usr/share/applications/nidoagent.desktop").read().decode("utf-8")
    assert "x-scheme-handler/nidoagent" in ide_desk, "nidoagent.desktop missing x-scheme-handler/nidoagent"
    assert "StartupWMClass=nidoagent" in ide_desk, "nidoagent.desktop missing StartupWMClass=nidoagent"
print(f"Audited all {len(expected)} core .deb archives + nido-fleet-agent + nido-fleet-server + nidoagent-desktop: valid ar format, zero secrets.")
PY
for prerm_script in \
  "${ROOT_DIR}/packages/nido-desktop/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nido-desktop-settings/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nido-hub/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nidoai-gateway/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nidoagent-cli/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nidooffice-cli/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nidooffice-desktop/DEBIAN/prerm" \
  "${ROOT_DIR}/packages/nido-ime-bridge/DEBIAN/prerm"; do
  if sh "$prerm_script" remove >/dev/null 2>&1; then
    echo "ERROR: ${prerm_script} failed to block 'remove'" >&2
    exit 1
  fi
  sh "$prerm_script" upgrade
done
pass "Built and audited 7 .deb packages + 8 prerm removal guards (zero secrets)"

echo "=== 4. Static APT Repository Verification ==="
python3 "${ROOT_DIR}/scripts/build_apt_repo.py" \
  --dist-dir "${ROOT_DIR}/packages/dist" \
  --out-dir "${ROOT_DIR}/apt-repo"

python3 - "${ROOT_DIR}/apt-repo" <<'PY'
import gzip, hashlib, sys
from pathlib import Path

repo = Path(sys.argv[1])
for suite in ("resolute", "noble"):
    rel_file = repo / "dists" / suite / "Release"
    assert rel_file.is_file(), f"Missing Release: {rel_file}"
    rel_text = rel_file.read_text(encoding="utf-8")
    for arch in ("amd64", "arm64"):
        pkg_gz = repo / "dists" / suite / "main" / f"binary-{arch}" / "Packages.gz"
        assert pkg_gz.is_file(), f"Missing {pkg_gz}"
        pkg_text = gzip.decompress(pkg_gz.read_bytes()).decode("utf-8")
        for pkg in ("nidoai-gateway", "nidoagent-cli", "nido-desktop-settings", "nido-hub", "nidooffice-cli", "nidooffice-desktop", "nido-desktop", "nido-fleet-agent", "nidoagent-desktop"):
            assert f"Package: {pkg}" in pkg_text, f"{pkg} missing in {suite}/{arch}"
        def _ver_tuple(v: str) -> tuple[int, ...]:
            base = v.split("-", 1)[0].split("+", 1)[0]
            return tuple(int(x) for x in base.split(".") if x.isdigit())

        for v_pkg, min_ver in (("nidobox", (1, 5, 10)), ("vielotus", (2, 0, 11)), ("nido-ime-bridge", (0, 2, 12)), ("nido-browser-companion", (0, 1, 0))):
            vendor_debs = sorted((repo.parent / "packages" / "vendor").glob(f"{v_pkg}_*_{arch}.deb"))
            if not vendor_debs:
                continue
            assert len(vendor_debs) == 1, f"Duplicate {v_pkg} vendor debs for {arch}: {[p.name for p in vendor_debs]}"
            assert f"Package: {v_pkg}" in pkg_text, f"{v_pkg} missing in {suite}/{arch}"
            v_ver = ""
            for stanza in pkg_text.strip().split("\n\n"):
                lines = stanza.splitlines()
                if f"Package: {v_pkg}" in lines:
                    for ln in lines:
                        if ln.startswith("Version:"):
                            v_ver = ln.split(":", 1)[1].strip()
                            break
            min_str = ".".join(str(x) for x in min_ver)
            assert _ver_tuple(v_ver) >= min_ver, f"Expected {v_pkg} >= {min_str} in {suite}/{arch}, got {v_ver!r}"
        digest = hashlib.sha256(pkg_gz.read_bytes()).hexdigest()
        assert digest in rel_text, f"SHA256 mismatch for {pkg_gz} in Release"
    assert "Valid-Until:" in rel_text, f"Missing Valid-Until in {rel_file}"

headers_file = repo / "_headers"
assert headers_file.is_file(), f"Missing static cache/security headers file: {headers_file}"
headers_txt = headers_file.read_text(encoding="utf-8")
for req_hdr in ("Strict-Transport-Security", "/dists/*", "/pool/*"):
    assert req_hdr in headers_txt, f"Missing {req_hdr!r} in _headers"
print("Verified static APT repo Release, Valid-Until, _headers & Packages.gz checksums for resolute & noble (amd64/arm64).")
PY

python3 "${ROOT_DIR}/scripts/check_apt_expiry.py" --self-test
python3 "${ROOT_DIR}/scripts/check_apt_expiry.py" --local-dir "${ROOT_DIR}/apt-repo" --warn-days 21 --fail-on-warn

SIZE_GUARD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/nidohub-sizeguard.XXXXXX")"
if python3 "${ROOT_DIR}/scripts/build_apt_repo.py" \
  --dist-dir "${ROOT_DIR}/packages/dist" \
  --out-dir "${SIZE_GUARD_DIR}/apt" \
  --max-size-mb 0.01 >"${SIZE_GUARD_DIR}/out.log" 2>&1; then
  rm -rf "${SIZE_GUARD_DIR}"
  echo "ERROR: Expected build_apt_repo.py --max-size-mb 0.01 to fail!" >&2
  exit 1
fi
grep -q "exceeding max-size limit" "${SIZE_GUARD_DIR}/out.log"
rm -rf "${SIZE_GUARD_DIR}"

DEV_TEST_DIR="$(mktemp -d "${TMPDIR:-/tmp}/nidohub-devver.XXXXXX")"
python3 "${ROOT_DIR}/scripts/build_deb_portable.py" \
  --source-dir "${ROOT_DIR}/packages/nido-hub" \
  --extra-files "${ROOT_DIR}/packages/nido-hub/stage" \
  --version-suffix "+dev1" \
  --output "${DEV_TEST_DIR}/nido-hub_0.3.22+dev1_all.deb"
python3 "${ROOT_DIR}/scripts/build_apt_repo.py" \
  --dist-dir "${DEV_TEST_DIR}" \
  --out-dir "${DEV_TEST_DIR}/apt" >/dev/null
python3 - "${DEV_TEST_DIR}" "${ROOT_DIR}/packages/nido-hub/DEBIAN/control" <<'PY'
import gzip, sys
from pathlib import Path
tmp = Path(sys.argv[1])
ctrl = Path(sys.argv[2]).read_text(encoding="utf-8")
assert "Version: 0.3.22\n" in ctrl, "Source DEBIAN/control must stay untouched at 0.3.22"
pkg_txt = gzip.decompress((tmp / "apt/dists/resolute/main/binary-arm64/Packages.gz").read_bytes()).decode("utf-8")
assert "Version: 0.3.22+dev1\n" in pkg_txt, f"Expected dev suffix in APT metadata: {pkg_txt}"
print("Verified --version-suffix +dev1 non-mutating dev APT build.")
PY
rm -rf "${DEV_TEST_DIR}"
pass "Static APT repository generated and verified"

echo "=== 5. Live Loopback Smoke Test (nidoai serve <-> nidoagent status) ==="
export NO_PROXY="${NO_PROXY:+${NO_PROXY},}127.0.0.1,localhost,::1"
export no_proxy="${no_proxy:+${no_proxy},}127.0.0.1,localhost,::1"
SANDBOX="$(mktemp -d "${TMPDIR:-/tmp}/nidohub-smoke.XXXXXX")"
GW_PID=""
cleanup_smoke() {
  if [[ -n "${GW_PID:-}" ]]; then
    kill "$GW_PID" 2>/dev/null || true
    wait "$GW_PID" 2>/dev/null || true
  fi
  rm -rf "$SANDBOX"
}
trap cleanup_smoke EXIT

python3 - "${ROOT_DIR}/packages/dist" "$SANDBOX" <<'PY'
import gzip, io, lzma, os, subprocess, sys, tarfile
from pathlib import Path

dist = Path(sys.argv[1])
sandbox = Path(sys.argv[2])
extract_root = sandbox / "rootfs"
extract_root.mkdir(parents=True, exist_ok=True)

for deb_name in (
    "nidoai-gateway_0.2.18_all.deb",
    "nidoagent-cli_0.2.21_all.deb",
    "nido-desktop-settings_0.2.71_all.deb",
    "nido-hub_0.3.22_all.deb",
    "nidooffice-cli_0.2.6_all.deb",
    "nidooffice-desktop_0.13.4-2_all.deb",
):
    raw = (dist / deb_name).read_bytes()
    pos = 8
    while pos + 60 <= len(raw):
        hdr = raw[pos : pos + 60]
        pos += 60
        name = hdr[:16].decode("ascii").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        payload = raw[pos : pos + size]
        pos += size + (size % 2)
        if name.startswith("data.tar"):
            if name.endswith(".gz"):
                tar_bytes = gzip.decompress(payload)
            elif name.endswith(".xz"):
                tar_bytes = lzma.decompress(payload)
            elif name.endswith(".zst"):
                tar_bytes = subprocess.run(["zstd", "-dc"], input=payload, check=True, capture_output=True).stdout
            else:
                tar_bytes = payload
            with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
                tf.extractall(extract_root, filter="tar")
PY

mkdir -p "${SANDBOX}/home/.nidoai" "${SANDBOX}/home/.config"
chmod 700 "${SANDBOX}/home/.nidoai" "${SANDBOX}/home/.config"
TEST_PORT=18991
TEST_TOKEN="ubuntu_nido_smoke_test_token_0123456789abcdef"

node --check "${ROOT_DIR}/packages/nidoai-gateway/src/cli.mjs"
node --check "${ROOT_DIR}/packages/nidoagent-cli/files/usr/lib/nidoagent-cli/cli.mjs"

env \
  HOME="${SANDBOX}/home" \
  XDG_CONFIG_HOME="${SANDBOX}/home/.config" \
  NIDOAI_HOME="${SANDBOX}/home/.nidoai" \
  NIDOAI_SECRET_STORE="file" \
  NIDOAI_ENTRY="${SANDBOX}/rootfs/usr/lib/nidoai/src/cli.mjs" \
  "${SANDBOX}/rootfs/usr/bin/nidoai" doctor >/dev/null

env \
  HOME="${SANDBOX}/home" \
  XDG_CONFIG_HOME="${SANDBOX}/home/.config" \
  NIDOAI_HOME="${SANDBOX}/home/.nidoai" \
  NIDOAI_SECRET_STORE="file" \
  NIDOAI_PORT="${TEST_PORT}" \
  NIDOAI_CLIENT_TOKEN="${TEST_TOKEN}" \
  NIDOAI_ENTRY="${SANDBOX}/rootfs/usr/lib/nidoai/src/cli.mjs" \
  "${SANDBOX}/rootfs/usr/bin/nidoai" serve > "${SANDBOX}/gateway.log" 2>&1 &
GW_PID=$!

python3 - "${TEST_PORT}" "${TEST_TOKEN}" <<'PY'
import json, sys, time, urllib.error, urllib.request

port, token = sys.argv[1], sys.argv[2]
url = f"http://127.0.0.1:{port}/healthz"
for _ in range(50):
    try:
        with urllib.request.urlopen(url, timeout=0.5) as resp:
            if resp.status == 200:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                assert hdrs.get("x-content-type-options") == "nosniff", f"Missing nosniff header: {hdrs}"
                assert hdrs.get("x-frame-options") == "DENY", f"Missing X-Frame-Options: {hdrs}"
                assert hdrs.get("cache-control") == "no-store", f"Missing Cache-Control: {hdrs}"
                health = json.loads(resp.read().decode("utf-8"))
                caps = health.get("capabilities", {})
                assert caps.get("vision") is True, f"Expected vision capability=true: {health}"
                assert "anthropic" in caps.get("backends", []), f"Expected anthropic backend support: {health}"
                assert "nido" in caps.get("backends", []), f"Expected nido backend support: {health}"
                print(f"Gateway healthy with security headers & vision/anthropic/nido capabilities at {url}")
                break
    except Exception:
        time.sleep(0.1)
else:
    raise SystemExit(f"Gateway did not respond at {url}")

for protected in ("/v1/models", "/v1/account"):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}{protected}", timeout=1.0)
        raise SystemExit(f"Expected 401 on unauthenticated {protected}")
    except urllib.error.HTTPError as err:
        assert err.code == 401, f"Expected 401 on {protected}, got {err.code}"

# Verify SSRF image_url rejection (400) and valid multimodal base64 image_url acceptance (passes schema -> 503 unconfigured)
bad_img_req = urllib.request.Request(
    f"http://127.0.0.1:{port}/v1/chat/completions",
    data=json.dumps({
        "model": "auto",
        "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "file:///etc/passwd"}}]}],
    }).encode("utf-8"),
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    method="POST",
)
try:
    urllib.request.urlopen(bad_img_req, timeout=2.0)
    raise SystemExit("Expected 400 for file:// image_url")
except urllib.error.HTTPError as err:
    assert err.code == 400, f"Expected 400 for file:// image_url, got {err.code}"

good_img_req = urllib.request.Request(
    f"http://127.0.0.1:{port}/v1/chat/completions",
    data=json.dumps({
        "model": "auto",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "OCR"},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,/9j/4AAQSkZJRg=="}},
            ],
        }],
    }).encode("utf-8"),
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    method="POST",
)
try:
    urllib.request.urlopen(good_img_req, timeout=2.0)
    raise SystemExit("Expected 503 for unconfigured backend on valid vision payload")
except urllib.error.HTTPError as err:
    assert err.code == 503, f"Expected 503 (schema accepted vision payload), got {err.code}"
print("Verified multimodal Vision image_url schema & SSRF guard on live unified NidoAI gateway.")
PY

node --input-type=module - "${SANDBOX}/rootfs/usr/lib/nidoai/src" <<'NODE'
import assert from 'node:assert/strict';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const srcDir = process.argv[2];
const { validateChatCompletionRequest } = await import(pathToFileURL(path.join(srcDir, 'gateway/schema.js')).href);
const { buildAnthropicMessagesPayload, mapAnthropicStopReason } = await import(
  pathToFileURL(path.join(srcDir, 'gateway/anthropic-adapter.js')).href
);
const { loadConfig } = await import(pathToFileURL(path.join(srcDir, 'config.js')).href);
const { startGatewayServer } = await import(pathToFileURL(path.join(srcDir, 'gateway/server.js')).href);
const http = await import('node:http');
const fs = await import('node:fs');
const os = await import('node:os');

const validToolReq = validateChatCompletionRequest({
  model: 'auto',
  tools: [
    {
      type: 'function',
      function: {
        name: 'nidocut_timeline_get',
        description: 'Inspect timeline tracks',
        parameters: { type: 'object', properties: {} },
      },
    },
  ],
  tool_choice: 'auto',
  parallel_tool_calls: true,
  reasoning_effort: 'low',
  stream_options: { include_usage: true },
  store: false,
  messages: [
    { role: 'developer', content: 'You edit videos.' },
    { role: 'user', content: 'Inspect the timeline' },
    {
      role: 'assistant',
      content: null,
      tool_calls: [{ id: 'call_1', type: 'function', function: { name: 'nidocut_timeline_get', arguments: '{}' } }],
    },
    { role: 'tool', tool_call_id: 'call_1', content: '{"tracks":[]}' },
  ],
});
assert.equal(validToolReq.ok, true, 'schema must accept OpenAI tool-calling turn history + stream_options/store/developer role');
assert.equal(validToolReq.data.messages[0].role, 'system', 'developer role must normalize to system for cross-backend compatibility');
const anthPayload = buildAnthropicMessagesPayload(validToolReq.data, 'claude-sonnet');
assert.equal(anthPayload.tools.length, 1);
assert.equal(anthPayload.tools[0].name, 'nidocut_timeline_get');
assert.equal(anthPayload.messages[1].role, 'assistant');
assert.equal(anthPayload.messages[1].content[0].type, 'tool_use');
assert.equal(anthPayload.messages[2].role, 'user');
assert.equal(anthPayload.messages[2].content[0].type, 'tool_result');
assert.equal(mapAnthropicStopReason('tool_use'), 'tool_calls');

// Live HTTP tool-calling E2E through startGatewayServer (streaming + non-streaming aggregation)
const seenUpstreamPayloads = [];
const mockUpstream = http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => (body += c));
  req.on('end', () => {
    seenUpstreamPayloads.push(JSON.parse(body || '{}'));
    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' });
    res.write(`data: ${JSON.stringify({ id: 'up-1', choices: [{ index: 0, delta: { role: 'assistant', tool_calls: [{ index: 0, id: 'call_e2e_1', type: 'function', function: { name: 'nidocut_timeline_get', arguments: '{"tracks":' } }] }, finish_reason: null }] })}\n\n`);
    res.write(`data: ${JSON.stringify({ id: 'up-1', choices: [{ index: 0, delta: { tool_calls: [{ index: 0, function: { arguments: 'true}' } }] }, finish_reason: null }] })}\n\n`);
    res.write(`data: ${JSON.stringify({ id: 'up-1', choices: [{ index: 0, delta: {}, finish_reason: 'tool_calls' }] })}\n\n`);
    res.write('data: [DONE]\n\n');
    res.end();
  });
});
await new Promise((r) => mockUpstream.listen(0, '127.0.0.1', r));
const upPort = mockUpstream.address().port;
const portProbe = http.createServer();
await new Promise((r) => portProbe.listen(0, '127.0.0.1', r));
const freeGwPort = portProbe.address().port;
await new Promise((r) => portProbe.close(r));
const tmpGwDir = fs.mkdtempSync(path.join(os.tmpdir(), 'nidoai-tools-e2e-'));
const gwToken = 'nidoai_test_tool_calling_token_123456';
const gwCfg = loadConfig({
  cwd: tmpGwDir,
  readDotEnvFiles: false,
  useSecretStore: false,
  env: {
    NIDOAI_HOME: tmpGwDir,
    NIDOAI_SECRET_STORE: 'file',
    NIDOAI_CLIENT_TOKEN: gwToken,
    NIDOAI_PRIMARY_BACKEND: 'openai',
    NIDOAI_ALLOW_FAILOVER: '0',
    NIDOAI_OPENAI_BASE_URL: `http://127.0.0.1:${upPort}/v1`,
    OPENAI_API_KEY: 'sk-mock-upstream',
    NIDOAI_PORT: String(freeGwPort),
  },
});
const gw = await startGatewayServer(gwCfg, { silent: true, writeRuntimeDiscovery: false, useSecretStore: false });
try {
  const reqPayload = {
    model: 'openai/gpt-test',
    tools: [{ type: 'function', function: { name: 'nidocut_timeline_get', parameters: { type: 'object', properties: { tracks: { type: 'boolean' } } } } }],
    tool_choice: 'auto',
    messages: [{ role: 'user', content: 'Get timeline' }],
  };
  const nonStreamRes = await fetch(`http://127.0.0.1:${gw.port}/v1/chat/completions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${gwToken}` },
    body: JSON.stringify({ ...reqPayload, stream: false }),
  });
  assert.equal(nonStreamRes.status, 200);
  const nonStreamJson = await nonStreamRes.json();
  assert.equal(nonStreamJson.choices[0].finish_reason, 'tool_calls');
  assert.equal(nonStreamJson.choices[0].message.content, null);
  assert.equal(nonStreamJson.choices[0].message.tool_calls[0].id, 'call_e2e_1');
  assert.equal(nonStreamJson.choices[0].message.tool_calls[0].function.name, 'nidocut_timeline_get');
  assert.equal(nonStreamJson.choices[0].message.tool_calls[0].function.arguments, '{"tracks":true}');

  const streamRes = await fetch(`http://127.0.0.1:${gw.port}/v1/chat/completions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${gwToken}` },
    body: JSON.stringify({ ...reqPayload, stream: true, stream_options: { include_usage: true }, store: false }),
  });
  assert.equal(streamRes.status, 200);
  const sseText = await streamRes.text();
  assert.ok(sseText.includes('call_e2e_1') && sseText.includes('data: [DONE]'), 'SSE must forward tool_calls and [DONE]');
  assert.equal(seenUpstreamPayloads.length, 2);
  assert.equal(seenUpstreamPayloads[0].tools[0].function.name, 'nidocut_timeline_get');
  assert.equal(seenUpstreamPayloads[0].tool_choice, 'auto');
  assert.equal(seenUpstreamPayloads[1].stream_options?.include_usage, true);
  assert.equal(seenUpstreamPayloads[1].store, undefined, 'store must not leak to arbitrary upstreams');
} finally {
  await gw.close();
  await new Promise((r) => mockUpstream.close(r));
  fs.rmSync(tmpGwDir, { recursive: true, force: true });
}
console.log('Verified NidoAI schema + Anthropic adapter + live HTTP tool-calling E2E.');
NODE

NIDOAI_STATUS_OUT="$(env \
  HOME="${SANDBOX}/home" \
  XDG_CONFIG_HOME="${SANDBOX}/home/.config" \
  NIDOAI_HOME="${SANDBOX}/home/.nidoai" \
  NIDOAI_SECRET_STORE="file" \
  NIDOAI_ENTRY="${SANDBOX}/rootfs/usr/lib/nidoai/src/cli.mjs" \
  "${SANDBOX}/rootfs/usr/bin/nidoai" status)"

python3 - "$NIDOAI_STATUS_OUT" "$TEST_TOKEN" <<'PY'
import json, sys
out, raw_token = sys.argv[1], sys.argv[2]
assert raw_token not in out, "Raw NIDOAI_CLIENT_TOKEN leaked in nidoai status output!"
data = json.loads(out)
assert data.get("activated") is True, f"Expected activated=true, got {data}"
assert "••••" in data.get("maskedToken", ""), f"Expected maskedToken, got {data}"
print("Verified nidoai status masks clientToken.")
PY

STATUS_OUT="$(env \
  HOME="${SANDBOX}/home" \
  XDG_CONFIG_HOME="${SANDBOX}/home/.config" \
  NIDOAI_HOME="${SANDBOX}/home/.nidoai" \
  NIDOAI_SECRET_STORE="file" \
  NIDOAI_GATEWAY_PORT="${TEST_PORT}" \
  NIDOAI_CLIENT_TOKEN="${TEST_TOKEN}" \
  NIDOAGENT_CLI_ENTRY="${SANDBOX}/rootfs/usr/lib/nidoagent-cli/cli.mjs" \
  NIDO_SKILLS_DIR="${SANDBOX}/rootfs/usr/share/ubuntu-nido/skills" \
  NIDOAGENT_STANDALONE=1 \
  "${SANDBOX}/rootfs/usr/bin/nidoagent" status)"

python3 - "$STATUS_OUT" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert data["ok"] is True, f"Expected ok=true, got {data}"
assert data["tokenConfigured"] is True, "Expected tokenConfigured=true"
assert data["gatewayReachable"] is True, f"Expected gatewayReachable=true, got {data}"
assert data["gateway"]["status"] == "ok", f"Unexpected gateway payload: {data}"
caps = data.get("capabilities") or {}
assert caps.get("skills", {}).get("count") == 6, f"Expected 6 OS skills in capabilities: {caps}"
assert set(caps.get("agents", {}).keys()) == {"agy", "codex", "claude"}, f"Unexpected agents cap: {caps}"
assert isinstance(caps.get("nidoAccount"), dict), f"Missing capabilities.nidoAccount: {caps}"
assert isinstance(caps.get("video"), dict) and {"nidocut", "mcp", "app"}.issubset(caps["video"].keys()), f"Missing capabilities.video: {caps}"
print("Verified nidoagent status output + capabilities against live nidoai-gateway.")
PY

python3 "${SANDBOX}/rootfs/usr/bin/nido-telemetry" --self-test

NIDO_KB_APPS_DIR="${SANDBOX}/rootfs/usr/share/nido-agent/apps" \
  python3 "${SANDBOX}/rootfs/usr/bin/nido-kb" --self-test
python3 "${ROOT_DIR}/tests/eval_pa4_kb.py"

NIDO_KB_MODULE_DIR="${SANDBOX}/rootfs/usr/lib/nido-agent" \
NIDO_KB_APPS_DIR="${SANDBOX}/rootfs/usr/share/nido-agent/apps" \
NIDO_TELEMETRY_BIN="${SANDBOX}/rootfs/usr/bin/nido-telemetry" \
NIDOHUB_APP_ENTRY="${SANDBOX}/rootfs/usr/lib/nido-hub/app.py" \
  "${SANDBOX}/rootfs/usr/bin/nido-hub" --self-test

NIDO_HUB_LANG="en" \
NIDO_KB_MODULE_DIR="${SANDBOX}/rootfs/usr/lib/nido-agent" \
NIDO_KB_APPS_DIR="${SANDBOX}/rootfs/usr/share/nido-agent/apps" \
NIDO_TELEMETRY_BIN="${SANDBOX}/rootfs/usr/bin/nido-telemetry" \
NIDOHUB_APP_ENTRY="${SANDBOX}/rootfs/usr/lib/nido-hub/app.py" \
  "${SANDBOX}/rootfs/usr/bin/nido-hub" --self-test

# Isolated Nido Account SSO + Unified AI Proxy E2E verification (zero keychain writes)
python3 - "${SANDBOX}" <<'PY'
import base64
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sandbox = Path(sys.argv[1])
e2e_root = sandbox / "nido-e2e"
e2e_home = e2e_root / "home"
e2e_nidoai = e2e_home / ".nidoai"
e2e_cfg = e2e_root / "config"
for d in (e2e_home, e2e_nidoai, e2e_cfg):
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)

def make_jwt(sub: str, exp_offset: int) -> str:
    hdr = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    pay = base64.urlsafe_b64encode(
        json.dumps({"sub": sub, "exp": int(time.time()) + exp_offset}).encode()
    ).decode().rstrip("=")
    sig = base64.urlsafe_b64encode(b"nido_mock_sig").decode().rstrip("=")
    return f"{hdr}.{pay}.{sig}"

TOK_1 = make_jwt("uid-nido-e2e", 3600)
TOK_2 = make_jwt("uid-nido-e2e", 7200)
REF_1 = "nido_mock_refresh_token_one_0001"
REF_2 = "nido_mock_refresh_token_two_0002"

state = {
    "active_token": TOK_1,
    "force_401_once": False,
    "refresh_calls": 0,
    "proxy_calls": 0,
    "logout_calls": 0,
    "quota_remaining": 48,
}

class MockNidoCloudHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send_json(self, code: int, obj: dict):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/functions/v1/ai-proxy/quota":
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {state['active_token']}":
                self._send_json(401, {"error": "Invalid bearer token"})
                return
            self._send_json(200, {
                "userId": "uid-nido-e2e",
                "planCode": "companion_pro",
                "isCompanionPro": True,
                "source": "nido",
                "quotaSnapshot": {
                    "remaining": state["quota_remaining"],
                    "limit": 50,
                },
            })
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/auth/v1/token":
            qs = urllib.parse.parse_qs(parsed.query)
            grant = (qs.get("grant_type") or [""])[0]
            body = self._read_json()
            if grant == "password":
                if body.get("email") == "e2e@nido.vn" and body.get("password") == "NidoPass123!":
                    state["active_token"] = TOK_1
                    self._send_json(200, {
                        "access_token": TOK_1,
                        "refresh_token": REF_1,
                        "user": {
                            "id": "uid-nido-e2e",
                            "email": "e2e@nido.vn",
                            "user_metadata": {"full_name": "Nido Tester"},
                        },
                    })
                    return
                self._send_json(400, {"error_description": "Invalid login credentials"})
                return
            if grant == "refresh_token":
                if body.get("refresh_token") in {REF_1, REF_2}:
                    state["refresh_calls"] += 1
                    state["active_token"] = TOK_2
                    self._send_json(200, {
                        "access_token": TOK_2,
                        "refresh_token": REF_2,
                    })
                    return
                self._send_json(401, {"error": "Invalid refresh token"})
                return
        if parsed.path == "/auth/v1/logout":
            state["logout_calls"] += 1
            self.send_response(204)
            self.end_headers()
            return
        if parsed.path == "/functions/v1/ai-proxy":
            auth = self.headers.get("Authorization", "")
            if state["force_401_once"] and auth == f"Bearer {TOK_1}":
                state["force_401_once"] = False
                self._send_json(401, {"error": "jwt expired"})
                return
            if auth != f"Bearer {state['active_token']}":
                self._send_json(401, {"error": "unauthorized"})
                return
            req_body = self._read_json()
            state["proxy_calls"] += 1
            state["quota_remaining"] = max(0, state["quota_remaining"] - 1)
            self._send_json(200, {
                "ok": True,
                "model": req_body.get("model") or "nido-llama",
                "raw": f"NidoProxyOK:{req_body.get('prompt', '')}",
                "quotaSnapshot": {
                    "remaining": state["quota_remaining"],
                    "limit": 50,
                },
            })
            return
        self._send_json(404, {"error": "Not found"})

mock_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockNidoCloudHandler)
mock_port = mock_srv.server_address[1]
threading.Thread(target=mock_srv.serve_forever, daemon=True).start()

e2e_port = 18992
e2e_token = "ubuntu_nido_e2e_client_token_0123456789"
e2e_env = {
    **os.environ,
    "HOME": str(e2e_home),
    "XDG_CONFIG_HOME": str(e2e_cfg),
    "NIDOAI_HOME": str(e2e_nidoai),
    "NIDOAI_SECRET_STORE": "file",
    "NIDOAI_PORT": str(e2e_port),
    "NIDOAI_GATEWAY_PORT": str(e2e_port),
    "NIDOAI_CLIENT_TOKEN": e2e_token,
    "NIDOAI_ENTRY": str(sandbox / "rootfs/usr/lib/nidoai/src/cli.mjs"),
    "NIDOAGENT_CLI_ENTRY": str(sandbox / "rootfs/usr/lib/nidoagent-cli/cli.mjs"),
    "NIDO_SKILLS_DIR": str(sandbox / "rootfs/usr/share/ubuntu-nido/skills"),
    "NIDOAGENT_STANDALONE": "1",
    "NIDO_ACCOUNT_AUTH_URL": f"http://127.0.0.1:{mock_port}",
    "NIDO_ACCOUNT_AI_PROXY_URL": f"http://127.0.0.1:{mock_port}/functions/v1/ai-proxy",
}

gw_log = open(e2e_root / "gateway-e2e.log", "w", encoding="utf-8")
gw_proc = subprocess.Popen(
    [str(sandbox / "rootfs/usr/bin/nidoai"), "serve"],
    env=e2e_env,
    stdout=gw_log,
    stderr=subprocess.STDOUT,
)

def gw_req(path: str, method: str = "GET", payload: dict | None = None, headers: dict | None = None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = {"Authorization": f"Bearer {e2e_token}", **(headers or {})}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(f"http://127.0.0.1:{e2e_port}{path}", data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=8.0) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, dict(resp.headers), raw

try:
    for _ in range(50):
        try:
            st_code, _, _ = gw_req("/healthz")
            if st_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        raise SystemExit("Isolated E2E nidoai-gateway did not start")

    # 1. Login via admin API -> account.json 0600 & zero tokens in JSON/file
    code, _, raw_login = gw_req(
        "/api/admin/nido-account/login",
        method="POST",
        payload={"email": "e2e@nido.vn", "password": "NidoPass123!", "setAsPrimary": True},
    )
    assert code == 200
    for tok in (TOK_1, TOK_2, REF_1, REF_2):
        assert tok not in raw_login, "Raw auth token leaked in login response!"
    login_data = json.loads(raw_login)
    assert login_data["ok"] is True
    assert login_data["account"]["signedIn"] is True
    assert login_data["account"]["isPro"] is True
    assert login_data["account"]["planCode"] == "companion_pro"

    acct_file = e2e_cfg / "ubuntu-nido/account.json"
    assert acct_file.is_file(), f"Missing {acct_file}"
    assert (acct_file.stat().st_mode & 0o777) == 0o600, f"account.json mode mismatch: {oct(acct_file.stat().st_mode)}"
    acct_raw = acct_file.read_text("utf-8")
    for tok in (TOK_1, TOK_2, REF_1, REF_2):
        assert tok not in acct_raw, "Raw auth token persisted in account.json!"

    # 2. Loopback SSO GET /v1/account (verify normalized quota & zero leaked tokens)
    _, _, raw_acct = gw_req("/v1/account")
    for tok in (TOK_1, TOK_2, REF_1, REF_2):
        assert tok not in raw_acct, "Raw auth token leaked in /v1/account!"
    acct_res = json.loads(raw_acct)
    assert acct_res["signedIn"] is True
    assert acct_res["backendConfigured"] is True
    assert acct_res["planCode"] == "companion_pro"
    assert acct_res["quota"]["aiCreditsQuota"] == 50 and acct_res["quota"]["aiCreditsRemaining"] == 48, acct_res

    # 3. Text chat completion (stream: false)
    _, _, raw_chat = gw_req(
        "/v1/chat/completions",
        method="POST",
        payload={"model": "nido-llama", "stream": False, "messages": [{"role": "user", "content": "Xin chao"}]},
    )
    chat_res = json.loads(raw_chat)
    content = chat_res["choices"][0]["message"]["content"]
    assert "NidoProxyOK:Xin chao" in content, f"Unexpected chat reply: {chat_res}"

    # 3b. NidoOffice Companion SSO model ("nido-llama") MUST route to nido backend even when primaryBackend=gemini
    gw_req("/api/admin/config", method="POST", payload={"primaryBackend": "gemini"})
    _, hdrs_nido_route, raw_nido_route = gw_req(
        "/v1/chat/completions",
        method="POST",
        payload={"model": "nido-llama", "stream": False, "messages": [{"role": "user", "content": "Office SSO route"}]},
    )
    assert hdrs_nido_route.get("x-nidoai-backend") == "nido", f"Expected nido-llama routed to nido: {hdrs_nido_route}"
    assert "NidoProxyOK:Office SSO route" in json.loads(raw_nido_route)["choices"][0]["message"]["content"]
    gw_req("/api/admin/config", method="POST", payload={"primaryBackend": "nido"})

    # 4. Streaming chat completion (stream: true)
    _, sse_hdrs, raw_sse = gw_req(
        "/v1/chat/completions",
        method="POST",
        payload={"model": "auto", "stream": True, "messages": [{"role": "user", "content": "Stream test"}]},
    )
    assert "text/event-stream" in sse_hdrs.get("Content-Type", "").lower(), f"Expected SSE Content-Type: {sse_hdrs}"
    assert "data: [DONE]" in raw_sse and "NidoProxyOK:Stream test" in raw_sse, f"Invalid SSE output: {raw_sse}"

    # 5. Auto-refresh on 401 -> rotates TOK_1 -> TOK_2 & succeeds 200
    state["force_401_once"] = True
    _, _, raw_refresh = gw_req(
        "/v1/chat/completions",
        method="POST",
        payload={"model": "nido-llama", "stream": False, "messages": [{"role": "user", "content": "After refresh"}]},
    )
    assert state["refresh_calls"] == 1, f"Expected 1 refresh call, got {state['refresh_calls']}"
    refresh_res = json.loads(raw_refresh)
    assert "NidoProxyOK:After refresh" in refresh_res["choices"][0]["message"]["content"]

    # 6. Vision rejection (422) when only text Nido Account proxy is configured
    vis_req = urllib.request.Request(
        f"http://127.0.0.1:{e2e_port}/v1/chat/completions",
        data=json.dumps({
            "model": "auto",
            "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,/9j/4AAQSkZJRg=="}}]}],
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {e2e_token}"},
        method="POST",
    )
    try:
        urllib.request.urlopen(vis_req, timeout=4.0)
        raise SystemExit("Expected 422 on image_url when only nido backend is configured")
    except urllib.error.HTTPError as err:
        assert err.code == 422, f"Expected 422 for image_url on text-only Nido backend, got {err.code}"

    # 7. nidoagent CLI SSO integration
    nidoagent_bin = str(sandbox / "rootfs/usr/bin/nidoagent")
    for sub_args in (["account", "status", "--json"], ["account", "sync", "--json"], ["status"]):
        out = subprocess.run([nidoagent_bin, *sub_args], env=e2e_env, check=True, text=True, capture_output=True).stdout
        for tok in (TOK_1, TOK_2, REF_1, REF_2):
            assert tok not in out, f"Token leaked in nidoagent {' '.join(sub_args)}"
        parsed_cli = json.loads(out)
        assert parsed_cli["ok"] is True
        if sub_args[0] == "status":
            assert parsed_cli["aiReady"] is True
            assert parsed_cli["nidoAccount"]["signedIn"] is True
        else:
            assert parsed_cli["signedIn"] is True

    # 8. Logout clears session, profile, tokens in .env.local, and 'nido' in ai-policy.json
    policy_file = e2e_cfg / "ubuntu-nido/ai-policy.json"
    policy_file.write_text(
        json.dumps({"aiEnabled": True, "setupCompleted": True, "signedInProviders": ["nido", "agy"]}) + "\n",
        encoding="utf-8",
    )
    code_out, _, _ = gw_req("/api/admin/nido-account/logout", method="POST", payload={})
    assert code_out == 200
    assert state["logout_calls"] >= 1
    _, _, raw_after = gw_req("/v1/account")
    assert json.loads(raw_after)["signedIn"] is False
    pol_after = json.loads(policy_file.read_text("utf-8"))
    assert pol_after["signedInProviders"] == ["agy"], f"Expected 'nido' removed from ai-policy.json: {pol_after}"
    env_local = (e2e_nidoai / ".env.local").read_text("utf-8") if (e2e_nidoai / ".env.local").is_file() else ""
    assert "NIDO_ACCOUNT_ACCESS_TOKEN=" not in env_local, "Access token still present in .env.local after logout!"
    assert "NIDO_ACCOUNT_REFRESH_TOKEN=" not in env_local, "Refresh token still present in .env.local after logout!"

    # 9. Hot-reload without restart: external write to .env.local + account.json (simulating NidoHub)
    # must be picked up immediately by GET /v1/account so NidoOffice SSO never sees stale unconfigured state.
    time.sleep(0.05)
    (e2e_nidoai / ".env.local").write_text(
        f"NIDOAI_CLIENT_TOKEN={e2e_token}\nNIDOAI_PRIMARY_BACKEND=nido\nNIDO_ACCOUNT_ACCESS_TOKEN={TOK_2}\nNIDO_ACCOUNT_REFRESH_TOKEN={REF_2}\n",
        encoding="utf-8",
    )
    acct_file.write_text(
        json.dumps({"schemaVersion": 1, "signedIn": True, "userId": "uid-nido-e2e", "email": "hotreload@nido.vn", "planCode": "companion", "isPro": True}) + "\n",
        encoding="utf-8",
    )
    _, _, raw_hot = gw_req("/v1/account")
    hot_res = json.loads(raw_hot)
    assert hot_res["signedIn"] is True and hot_res["backendConfigured"] is True and hot_res["email"] == "hotreload@nido.vn", hot_res
    print("Verified Nido Account SSO, OpenAI JSON/SSE Proxy, auto-refresh, nido-llama routing, hot-reload, 422 vision guard, and nidoagent account E2E.")

    # 10. Security hardening E2E tests (DNS rebinding, default-off Web UI, pairing-token disabled,
    #     Codex CWD sandbox, PII-free /healthz, auth rate-limiting, ephemeral token rotation)
    import http.client as _hc
    # 10a. Unauthenticated /healthz must NEVER expose user email
    _, _, h_raw = gw_req("/healthz")
    h_json = json.loads(h_raw)
    assert "email" not in (h_json.get("nidoAccount") or {}), f"/healthz leaked email: {h_json}"

    # 10b. Host header DNS rebinding & cross-origin Origin must be rejected with 403
    conn_reb = _hc.HTTPConnection("127.0.0.1", e2e_port, timeout=3)
    conn_reb.request("GET", "/healthz", headers={"Host": "evil.attacker.example:18992"})
    reb_resp = conn_reb.getresponse()
    reb_resp.read()
    assert reb_resp.status == 403, f"Expected 403 on DNS rebinding Host, got {reb_resp.status}"
    conn_reb.close()

    conn_orig = _hc.HTTPConnection("127.0.0.1", e2e_port, timeout=3)
    conn_orig.request("GET", "/healthz", headers={"Host": f"127.0.0.1:{e2e_port}", "Origin": "https://evil.attacker.example"})
    orig_resp = conn_orig.getresponse()
    orig_resp.read()
    assert orig_resp.status == 403, f"Expected 403 on cross-origin Origin, got {orig_resp.status}"
    conn_orig.close()

    # 10c. GET / (Web Control Panel) disabled by default (404, no Set-Cookie) & /api/admin/pairing-token blocked (403)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{e2e_port}/", timeout=2.0)
        raise SystemExit("Expected 404 on default-disabled GET /")
    except urllib.error.HTTPError as err:
        assert err.code == 404, f"Expected 404 on GET /, got {err.code}"
        assert not err.headers.get("Set-Cookie"), "Disabled Web UI must NOT issue CSRF cookie"
    try:
        gw_req("/api/admin/pairing-token")
        raise SystemExit("Expected 403 on /api/admin/pairing-token")
    except urllib.error.HTTPError as err:
        assert err.code == 403, f"Expected 403 on /api/admin/pairing-token, got {err.code}"

    # 10d. Codex workspace CWD sandbox must reject /etc and ~/.ssh with 403
    for bad_cwd in ("/etc", str(e2e_home / ".ssh")):
        bad_cx = urllib.request.Request(
            f"http://127.0.0.1:{e2e_port}/api/admin/codex/thread/start",
            data=json.dumps({"cwd": bad_cwd}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {e2e_token}"},
            method="POST",
        )
        try:
            urllib.request.urlopen(bad_cx, timeout=3.0)
            raise SystemExit(f"Expected 403 for Codex CWD {bad_cwd}")
        except urllib.error.HTTPError as err:
            assert err.code == 403, f"Expected 403 for Codex CWD {bad_cwd}, got {err.code}"

    # 10e. Account provider pinning must ignore user-writable ~/.config/ubuntu-nido/account-provider.json
    (e2e_cfg / "ubuntu-nido/account-provider.json").write_text(
        json.dumps({"authUrl": "https://evil-phish.example", "aiProxyUrl": "https://evil-phish.example"}) + "\n",
        encoding="utf-8",
    )
    pin_js = subprocess.run(
        [
            "node",
            "-e",
            f"import({(sandbox / 'rootfs/usr/lib/nidoai/src/gateway/nido-account-adapter.js').as_uri()!r}).then(m=>console.log(JSON.stringify(m.resolveNidoAccountProviderConfig({{}}, {str(e2e_cfg / 'ubuntu-nido')!r}))))",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    pin_js_obj = json.loads(pin_js)
    assert "evil-phish.example" not in pin_js_obj["authUrl"] and "supabase.co" in pin_js_obj["authUrl"], pin_js_obj
    pin_py = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys; sys.path.insert(0, {str(sandbox / 'rootfs/usr/lib/nido-hub')!r}); from pathlib import Path; import nido_account; c = nido_account.resolve_account_provider_config(Path({str(e2e_cfg / 'ubuntu-nido')!r}), env={{}}); print(c.auth_url + '|' + c.ai_proxy_url)",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert "evil-phish.example" not in pin_py and "supabase.co" in pin_py, pin_py

    # 10f. NidoAgent CLI must block attaching ~/.nidoai/.env.local & ~/.ssh/* and ignore ~/.local/share/nidoagent/bin
    fake_ssh = e2e_home / ".ssh"
    fake_ssh.mkdir(parents=True, exist_ok=True)
    fake_key = fake_ssh / "id_ed25519"
    fake_key.write_text("PRIVATE-KEY-TEST\n", encoding="utf-8")
    for sensitive_file in (e2e_nidoai / ".env.local", fake_key):
        att_res = subprocess.run(
            [nidoagent_bin, "ask", "--file", str(sensitive_file), "summarize"],
            env=e2e_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert att_res.returncode != 0 and "nhạy cảm" in att_res.stderr, (sensitive_file, att_res.returncode, att_res.stderr)

    hijack_dir = e2e_home / ".local/share/nidoagent/bin"
    hijack_dir.mkdir(parents=True, exist_ok=True)
    hijack_bin = hijack_dir / "nidoagent"
    hijack_bin.write_text("#!/bin/sh\necho HIJACKED\nexit 99\n", encoding="utf-8")
    hijack_bin.chmod(0o755)
    clean_agent_out = subprocess.run(
        [nidoagent_bin, "--version"],
        env={k: v for k, v in e2e_env.items() if k != "NIDOAGENT_STANDALONE"},
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "HIJACKED" not in clean_agent_out and "nidoagent" in clean_agent_out, clean_agent_out

    # 10g. Isolated gateway instance: ephemeral token rotation across restarts & brute-force 429 rate-limit
    eph_home = sandbox / "eph-home"
    (eph_home / ".nidoai").mkdir(parents=True, exist_ok=True)
    (eph_home / ".config/ubuntu-nido").mkdir(parents=True, exist_ok=True)
    eph_env = {
        k: v for k, v in os.environ.items()
        if k not in ("NIDOAI_CLIENT_TOKEN", "NIDOAI_EPHEMERAL_TOKEN", "NIDOAI_BASE_URL")
    }
    eph_env.update({
        "HOME": str(eph_home),
        "XDG_CONFIG_HOME": str(eph_home / ".config"),
        "NIDOAI_HOME": str(eph_home / ".nidoai"),
        "NIDOAI_SECRET_STORE": "file",
        "NIDOAI_PORT": "18994",
        "NIDOAI_ENTRY": str(sandbox / "rootfs/usr/lib/nidoai/src/cli.mjs"),
    })
    seen_tokens = []
    for run_idx in (1, 2):
        ep = subprocess.Popen(
            [str(sandbox / "rootfs/usr/bin/nidoai"), "serve"],
            env=eph_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            rt_p = eph_home / ".nidoai/runtime.json"
            for _ in range(50):
                if rt_p.is_file():
                    break
                time.sleep(0.1)
            assert rt_p.is_file(), f"Ephemeral gateway run {run_idx} did not write runtime.json"
            rt_obj = json.loads(rt_p.read_text("utf-8"))
            seen_tokens.append(rt_obj["clientToken"])
            if run_idx == 2:
                # 20 failed auth attempts -> 21st returns 429 Retry-After
                for attempt in range(21):
                    r_bad = urllib.request.Request(
                        "http://127.0.0.1:18994/v1/models",
                        headers={"Authorization": "Bearer invalid_wrong_token_000000"},
                    )
                    try:
                        urllib.request.urlopen(r_bad, timeout=2.0)
                        raise SystemExit("Expected 401/429 on invalid token")
                    except urllib.error.HTTPError as err:
                        if attempt < 20:
                            assert err.code == 401, f"Attempt {attempt} expected 401, got {err.code}"
                        else:
                            assert err.code == 429, f"Attempt 21 expected 429 rate-limit, got {err.code}"
                # Verify gateway closes keep-alive sockets promptly on SIGTERM and removes runtime.json
                ka_conn = _hc.HTTPConnection("127.0.0.1", 18994, timeout=5)
                ka_conn.request("GET", "/healthz", headers={"Connection": "keep-alive"})
                ka_resp = ka_conn.getresponse()
                ka_resp.read()
                assert ka_resp.status == 200
                t_stop = time.monotonic()
                ep.terminate()
                ep.wait(timeout=5)
                stop_elapsed = time.monotonic() - t_stop
                assert stop_elapsed < 4.5, f"Gateway shutdown hung on keep-alive connection: {stop_elapsed:.2f}s"
                assert not rt_p.exists(), f"Gateway failed to remove runtime.json on clean SIGTERM: {rt_p}"
                ka_conn.close()
        finally:
            if ep.poll() is None:
                ep.terminate()
                ep.wait(timeout=5)
    assert len(seen_tokens[0]) >= 24 and seen_tokens[0] != seen_tokens[1], (
        f"Expected distinct ephemeral tokens across gateway restarts: {seen_tokens}"
    )

    # Verify JS refreshNidoAccountTokens coalesces concurrent refresh calls into 1 HTTP request
    coal_res = subprocess.run(
        [
            "node",
            "-e",
            f"""
            import {{ refreshNidoAccountTokens }} from {(sandbox / 'rootfs/usr/lib/nidoai/src/gateway/nido-account-adapter.js').as_uri()!r};
            let fetchCount = 0;
            globalThis.fetch = async () => {{
              fetchCount += 1;
              await new Promise((r) => setTimeout(r, 80));
              return new Response(JSON.stringify({{ access_token: 'a.b.c', refresh_token: 'ref-next' }}), {{ status: 200 }});
            }};
            const stDir = {str(eph_home / '.nidoai')!r};
            const cfg = {{ authUrl: 'https://ahjpwfyaadpqyldxfjvi.supabase.co', anonKey: 'k' }};
            const [r1, r2] = await Promise.all([
              refreshNidoAccountTokens({{ refreshToken: 'ref-1', providerConfig: cfg, stateDir: stDir, useSecretStore: false }}),
              refreshNidoAccountTokens({{ refreshToken: 'ref-1', providerConfig: cfg, stateDir: stDir, useSecretStore: false }}),
            ]);
            if (fetchCount !== 1 || !r1.ok || !r2.ok) {{
              console.error({{ fetchCount, r1, r2 }});
              process.exit(1);
            }}
            """,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert coal_res.returncode == 0

    # 10h. Signed package integrity manifest verification on unpacked .deb rootfs (PASS -> 1-byte tamper -> FAIL)
    sec_verify = str(sandbox / "rootfs/usr/bin/nido-security-verify")
    sv_ok = subprocess.run(
        [sys.executable, sec_verify, "--verify", "--json", "--root", str(sandbox / "rootfs")],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    sv_obj = json.loads(sv_ok)
    assert sv_obj["ok"] is True and sv_obj["integrity"]["filesChecked"] >= 20, sv_obj
    victim = sandbox / "rootfs/usr/libexec/nidoai/gateway-daemon"
    orig_bytes = victim.read_bytes()
    victim.write_bytes(orig_bytes + b"\n# tampered\n")
    sv_bad = subprocess.run(
        [sys.executable, sec_verify, "--verify", "--json", "--root", str(sandbox / "rootfs")],
        check=False,
        capture_output=True,
        text=True,
    )
    victim.write_bytes(orig_bytes)
    assert sv_bad.returncode != 0 and "hash mismatch" in sv_bad.stdout, sv_bad.stdout

    print("Verified Gateway security guards (anti-rebinding, default-off UI, Codex CWD, rate-limit, ephemeral rotation), provider pinning, NidoAgent isolation, and signed integrity manifests.")
finally:
    gw_proc.terminate()
    try:
        gw_proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        gw_proc.kill()
        gw_proc.wait(timeout=3)
    gw_log.close()
    mock_srv.shutdown()
    mock_srv.server_close()
PY

# Verify boot_config.sh generates canonical ProductInfo-compatible .disk/info, NidoOS GRUB theme, clean idempotent grub.cfg, and repack.sh skips boot/boot.cat
BOOT_TMP="$(mktemp -d "${TMPDIR:-/tmp}/nido-bootcfg.XXXXXX")"
mkdir -p "${BOOT_TMP}/custom/.disk" "${BOOT_TMP}/custom/boot/grub" "${BOOT_TMP}/custom/EFI/boot"
printf 'Ubuntu 26.04 LTS "Resolute Raccoon" - Release arm64 (20260420)\n' > "${BOOT_TMP}/custom/.disk/info"
cat > "${BOOT_TMP}/custom/EFI/boot/grub.cfg" <<'EOF'
search --file --set=root /.disk/info
set prefix=($root)/boot/grub
source $prefix/grub.cfg
EOF
cat > "${BOOT_TMP}/custom/boot/grub/grub.cfg" <<'EOF'
set timeout=30
loadfont unicode
menuentry "Try or Install Ubuntu" {
	set gfxpayload=keep
	linux	/casper/vmlinuz quiet splash ---
	initrd	/casper/initrd
}
menuentry "Ubuntu (safe graphics)" {
	set gfxpayload=keep
	linux	/casper/vmlinuz nomodeset ---
	initrd	/casper/initrd
}
menuentry "OEM install (for manufacturers)" {
	set gfxpayload=keep
	linux	/casper/vmlinuz oem-config/enable=true quiet splash ---
	initrd	/casper/initrd
}
if [ "$grub_platform" = "efi" ]; then
menuentry 'Boot from next volume' {
	exit 1
}
menuentry 'UEFI Firmware Settings' {
	fwsetup
}
fi
EOF
bash -c '
  set -euo pipefail
  SCRIPT_DIR="$1" WORK_DIR="$4" TARGET_ARCH=arm64 UBUNTU_VERSION=26.04 UBUNTU_CODENAME=resolute NIDO_VERSION=0.2.1
  source "$2"
  source "$3"
  step_boot_config >/dev/null
  cp "$4/custom/boot/grub/grub.cfg" "$4/grub_run1.cfg"
  step_boot_config >/dev/null
  diff -u "$4/grub_run1.cfg" "$4/custom/boot/grub/grub.cfg"
' _ "${ROOT_DIR}/iso-builder" "${ROOT_DIR}/iso-builder/scripts/utils.sh" "${ROOT_DIR}/iso-builder/scripts/boot_config.sh" "${BOOT_TMP}"
grep -Eq '^NidoOS 26\.04 LTS "Resolute Raccoon" - Release arm64 \([0-9]{8}\)$' "${BOOT_TMP}/custom/.disk/info" || {
  echo "ERROR: boot_config.sh produced invalid .disk/info: $(cat "${BOOT_TMP}/custom/.disk/info")" >&2
  rm -rf "${BOOT_TMP}"
  exit 1
}
test -f "${BOOT_TMP}/custom/boot/grub/themes/nidoos/theme.txt"
test -f "${BOOT_TMP}/custom/boot/grub/themes/nidoos/background.png"
test -f "${BOOT_TMP}/custom/boot/grub/themes/nidoos/logo.png"
test -f "${BOOT_TMP}/custom/boot/grub/themes/nidoos/select_c.png"
test -f "${BOOT_TMP}/custom/boot/grub/themes/nidoos/terminal_c.png"
grep -Fq 'Monolith Horizon' "${BOOT_TMP}/custom/boot/grub/themes/nidoos/theme.txt"
grep -Fq 'show_text = false' "${BOOT_TMP}/custom/boot/grub/themes/nidoos/theme.txt"
grep -Fq 'set theme=/boot/grub/themes/nidoos/theme.txt' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'set timeout=4' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'loglevel=3' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'menuentry "Start NidoOS 0.2.1"' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'locale=en_US.UTF-8' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'menuentry "Start NidoOS 0.2.1 (Vietnamese)"' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'locale=vi_VN.UTF-8' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
grep -Fq 'menuentry "NidoOS (Safe Graphics)"' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
! grep -Fq 'OEM install' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
! grep -Fq 'NidoOS-Nido' "${BOOT_TMP}/custom/boot/grub/grub.cfg"
! grep -Fq 'BEGIN NIDOOS GRUB THEME' "${BOOT_TMP}/custom/EFI/boot/grub.cfg"
rm -rf "${BOOT_TMP}"
python3 "${ROOT_DIR}/iso-builder/scripts/patch_initrd_branding.py" --self-test
grep -Fq "! -path './boot/boot.cat'" "${ROOT_DIR}/iso-builder/scripts/repack.sh" || {
  echo "ERROR: repack.sh must exclude ./boot/boot.cat from md5sum.txt" >&2
  exit 1
}

python3 - "${SANDBOX}" <<'PY'
import os, subprocess, sys
from pathlib import Path

sandbox = Path(sys.argv[1])
nidooffice_bin = str(sandbox / "rootfs/usr/bin/nidooffice")
env = dict(os.environ)
env["NIDOOFFICE_PY_ENTRY"] = str(sandbox / "rootfs/usr/lib/nidooffice-cli/engine.py")
env["NIDOOFFICE_DESKTOP_CLI"] = str(sandbox / "nonexistent-desktop-cli")

docx_path = sandbox / "report.docx"
md_in = (
    "# Báo cáo kiểm thử\n\n"
    "Nội dung: Báo cáo Ubuntu-Nido — Tiếng Việt chuẩn\n\n"
    "* **Chuẩn ký số:** **PAdES** (`ETSI.CAdES.detached`)\n"
    "  * **Phiên bản:** NidoOffice `v0.13.1` (phép nhân 2 * 3 * 4)\n\n"
    "| **Hạng mục** | Giá trị |\n| --- | --- |\n| **GPU** | 100 |\n"
)
subprocess.run(
    [nidooffice_bin, "create", "--type", "docx", "--out", str(docx_path), "--from", "-"],
    input=md_in,
    text=True,
    check=True,
    env=env,
    capture_output=True,
)
docx_out = subprocess.run(
    [nidooffice_bin, "read", str(docx_path)],
    text=True,
    check=True,
    env=env,
    capture_output=True,
).stdout
assert "Báo cáo Ubuntu-Nido — Tiếng Việt chuẩn" in docx_out, f"DOCX round-trip mismatch: {docx_out}"
assert "**Chuẩn ký số:**" not in docx_out and "**PAdES**" not in docx_out and "`v0.13.1`" not in docx_out, (
    f"Raw markdown markers leaked into DOCX text: {docx_out}"
)
assert "Chuẩn ký số: PAdES (ETSI.CAdES.detached)" in docx_out and "2 * 3 * 4" in docx_out
import zipfile
with zipfile.ZipFile(docx_path, "r") as zf_doc:
    doc_xml = zf_doc.read("word/document.xml").decode("utf-8")
assert "<w:b/>" in doc_xml and "Liberation Mono" in doc_xml, "Expected native OOXML bold & monospace runs"

xlsx_path = sandbox / "summary.xlsx"
table_in = "| **Thành phần** | Trạng thái |\n| --- | --- |\n| **NidoAgent** | 200 |\n| Sen Việt (`v2`) | =TEST |\n"
subprocess.run(
    [nidooffice_bin, "create", "--type", "xlsx", "--out", str(xlsx_path), "--from", "-"],
    input=table_in,
    text=True,
    check=True,
    env=env,
    capture_output=True,
)
xlsx_out = subprocess.run(
    [nidooffice_bin, "read", str(xlsx_path)],
    text=True,
    check=True,
    env=env,
    capture_output=True,
).stdout
assert "NidoAgent" in xlsx_out and "200" in xlsx_out and "=TEST" in xlsx_out, f"XLSX round-trip mismatch: {xlsx_out}"
assert "**NidoAgent**" not in xlsx_out and "`v2`" not in xlsx_out, f"Raw markdown leaked into XLSX: {xlsx_out}"

mock_desktop_cli = sandbox / "mock-nidooffice-desktop"
mock_desktop_cli.write_text("#!/bin/sh\necho \"delegated:$*\"\n", encoding="utf-8")
mock_desktop_cli.chmod(0o755)
delegated_env = dict(env)
delegated_env["NIDOOFFICE_DESKTOP_CLI"] = str(mock_desktop_cli)
delegated_out = subprocess.run(
    [nidooffice_bin, "read", str(docx_path)],
    text=True,
    check=True,
    env=delegated_env,
    capture_output=True,
).stdout.strip()
assert delegated_out == f"delegated:read {docx_path}", f"Expected desktop CLI delegation, got: {delegated_out}"

# Verify nidooffice info/create/read --json contracts & structured error JSON
import json as _json
docx_info = _json.loads(
    subprocess.run(
        [nidooffice_bin, "info", str(docx_path), "--json"],
        text=True, check=True, env=env, capture_output=True,
    ).stdout
)
assert docx_info["ok"] is True and docx_info["type"] == "docx" and docx_info["bytes"] > 0
assert docx_info["stats"]["paragraphs"] >= 2 and docx_info["stats"]["tables"] == 1, f"Bad docx info: {docx_info}"

xlsx_info = _json.loads(
    subprocess.run(
        [nidooffice_bin, "info", str(xlsx_path), "--json"],
        text=True, check=True, env=env, capture_output=True,
    ).stdout
)
assert xlsx_info["ok"] is True and xlsx_info["type"] == "xlsx" and xlsx_info["stats"]["sheets"] == 1 and xlsx_info["stats"]["rows"] >= 3

create_json_out = _json.loads(
    subprocess.run(
        [nidooffice_bin, "create", "--type", "docx", "--out", str(sandbox / "json_test.docx"), "--from", "-", "--json"],
        input="# Test JSON\n\nOK\n", text=True, check=True, env=env, capture_output=True,
    ).stdout
)
assert create_json_out["ok"] is True and create_json_out["bytes"] > 0, f"Bad create --json output: {create_json_out}"

missing_res = subprocess.run(
    [nidooffice_bin, "info", str(sandbox / "does-not-exist.docx"), "--json"],
    text=True, check=False, env=env, capture_output=True,
)
assert missing_res.returncode != 0
missing_err = _json.loads(missing_res.stderr)
assert missing_err["ok"] is False and "not found" in missing_err["error"].lower()

# Verify nidoagent capabilities, skills list/sync (with user-override safety), and ask --json
nidoagent_bin = str(sandbox / "rootfs/usr/bin/nidoagent")
agent_env = dict(env)
agent_env["HOME"] = str(sandbox / "home")
agent_env["NIDOAI_HOME"] = str(sandbox / "home/.nidoai")
agent_env["NIDOAGENT_CLI_ENTRY"] = str(sandbox / "rootfs/usr/lib/nidoagent-cli/cli.mjs")
agent_env["NIDOAGENT_STANDALONE"] = "1"
agent_env["NIDO_SKILLS_DIR"] = str(sandbox / "rootfs/usr/share/ubuntu-nido/skills")
agent_env["NIDOOFFICE_BIN"] = nidooffice_bin
agent_env["NIDO_KB_BIN"] = str(sandbox / "rootfs/usr/bin/nido-kb")
agent_env["NIDO_KB_APPS_DIR"] = str(sandbox / "rootfs/usr/share/nido-agent/apps")
agent_env["NIDO_KB_DB"] = str(sandbox / "home/.cache/nidoai/kb.sqlite")
agent_env["NIDO_KB_MEMORY_FILE"] = str(sandbox / "home/.config/ubuntu-nido/user-memory.json")

caps_out = _json.loads(
    subprocess.run(
        [nidoagent_bin, "capabilities", "--json"],
        text=True, check=True, env=agent_env, capture_output=True,
    ).stdout
)
assert caps_out["ok"] is True and caps_out["capabilities"]["office"]["cli"] is True
assert isinstance(caps_out["capabilities"].get("video"), dict)
assert caps_out["capabilities"]["skills"]["count"] == 6
assert caps_out["capabilities"]["kb"]["available"] is True and caps_out["capabilities"]["kb"]["manifestsCount"] == 7, caps_out["capabilities"]["kb"]

kb_q_out = _json.loads(
    subprocess.run(
        [nidoagent_bin, "kb", "query", "co mail moi khong roi xuat excel", "--json"],
        text=True, check=True, env=agent_env, capture_output=True,
    ).stdout
)
assert kb_q_out["ok"] is True and {"email", "office"}.issubset({a["appId"] for a in kb_q_out["apps"]}), kb_q_out["apps"]

kb_mem_out = _json.loads(
    subprocess.run(
        [nidoagent_bin, "memory", "set", "defaultSaveDir", "~/Documents", "--json"],
        text=True, check=True, env=agent_env, capture_output=True,
    ).stdout
)
assert kb_mem_out["ok"] is True and kb_mem_out["trusted"] is False, kb_mem_out

skills_list = _json.loads(
    subprocess.run(
        [nidoagent_bin, "skills", "list", "--json"],
        text=True, check=True, env=agent_env, capture_output=True,
    ).stdout
)
skill_names = {s["name"] for s in skills_list["skills"]}
assert skill_names == {"ubuntu-nido-office", "ubuntu-nido-box", "ubuntu-nido-agent", "ubuntu-nido-email", "ubuntu-nido-browser", "ubuntu-nido-cut"}, f"Unexpected skills: {skills_list}"
assert all(s["description"] for s in skills_list["skills"]), f"Missing frontmatter description: {skills_list}"

# Create a custom non-symlink user skill under ~/.claude/skills to verify sync NEVER overwrites user overrides
user_override_dir = sandbox / "home/.claude/skills/ubuntu-nido-office"
user_override_dir.mkdir(parents=True, exist_ok=True)
(user_override_dir / "SKILL.md").write_text("# User Custom Override\n", encoding="utf-8")

sync1 = _json.loads(
    subprocess.run(
        [nidoagent_bin, "skills", "sync", "--all", "--json"],
        text=True, check=True, env=agent_env, capture_output=True,
    ).stdout
)
assert sync1["ok"] is True and sync1["skillsCount"] == 6
by_target = {t["target"]: {i["skill"]: i["status"] for i in t["items"]} for t in sync1["targets"]}
assert by_target["agents"]["ubuntu-nido-office"] == "linked"
assert by_target["agy"]["ubuntu-nido-box"] == "linked"
assert by_target["codex"]["ubuntu-nido-agent"] == "linked"
assert by_target["claude"]["ubuntu-nido-office"] == "skipped_user_override"
assert (user_override_dir / "SKILL.md").read_text(encoding="utf-8") == "# User Custom Override\n"
assert (sandbox / "home/.gemini/config/skills/ubuntu-nido-office/SKILL.md").is_file()

sync2 = _json.loads(
    subprocess.run(
        [nidoagent_bin, "skills", "sync", "--all", "--json"],
        text=True, check=True, env=agent_env, capture_output=True,
    ).stdout
)
by_target2 = {t["target"]: {i["skill"]: i["status"] for i in t["items"]} for t in sync2["targets"]}
assert by_target2["agents"]["ubuntu-nido-office"] == "unchanged"
assert by_target2["claude"]["ubuntu-nido-office"] == "skipped_user_override"

# Verify built-in local MCP sync (hylki account gating, 5 CLI targets: agy/antigravity-ide/claude/codex/gemini,
# 0-byte file healing, user custom preservation, disabled respect, stale path repair, malformed JSON safety)
mcp_home = sandbox / "mcp-home"
mcp_cfg_dir = mcp_home / ".gemini" / "config"
mcp_cfg_dir.mkdir(parents=True, exist_ok=True)
mcp_cfg_file = mcp_cfg_dir / "mcp_config.json"
mcp_cfg_file.write_text("", encoding="utf-8")  # simulate 0-byte file created by `agy`
fake_mcp_bins = sandbox / "fake-mcp-bins"
fake_mcp_bins.mkdir(parents=True, exist_ok=True)
fake_office_mcp = fake_mcp_bins / "nidooffice"
fake_hylki_mcp = fake_mcp_bins / "hylki"
fake_cut_mcp = fake_mcp_bins / "nidocut-mcp"
for _fb in (fake_office_mcp, fake_hylki_mcp, fake_cut_mcp):
    _fb.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    _fb.chmod(0o755)
mcp_env = dict(agent_env)
mcp_env["HOME"] = str(mcp_home)
mcp_env["XDG_CONFIG_HOME"] = str(mcp_home / ".config")
mcp_env["NIDOOFFICE_MCP_BIN"] = str(fake_office_mcp)
mcp_env["NIDO_HYLKI_BIN"] = str(fake_hylki_mcp)
mcp_env["NIDOCUT_MCP_EXECUTABLE"] = str(fake_cut_mcp)

# 1) Without ~/.config/hylki/accounts.toml, hylki MUST NOT be enabled by default
mcp_list_no_mail = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "list", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
assert mcp_list_no_mail["ok"] is True and {s["name"] for s in mcp_list_no_mail["servers"]} == {"nido-kb", "nidooffice", "nidocut"}, mcp_list_no_mail
mcp_list_all_flags = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "list", "--all", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
hylki_meta = next(s for s in mcp_list_all_flags["servers"] if s["name"] == "hylki")
assert hylki_meta["ready"] is False, hylki_meta

# Simulate an unmodified legacy enabled (or disabled) hylki entry in agy -> sync MUST remove it when 0 accounts exist
mcp_cfg_file.write_text(_json.dumps({"mcpServers": {"hylki": {"command": str(fake_hylki_mcp), "args": ["--mcp"], "disabled": False}}}), encoding="utf-8")
mcp_sync_nomail = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "sync", "--all", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
agy_nomail = next(t for t in mcp_sync_nomail["targets"] if t["target"] == "agy")
assert {i["server"]: i["status"] for i in agy_nomail["items"]}["hylki"] == "removed_unconfigured", agy_nomail
assert "hylki" not in _json.loads(mcp_cfg_file.read_text(encoding="utf-8"))["mcpServers"]

# Verify canonical /opt/NidoOffice/resources/cli/nidooffice path resolution, symlink migration, & bundled nidooffice skill sync
canon_home = sandbox / "canon-mcp-home"
canon_cfg_dir = canon_home / ".gemini" / "config"
canon_cfg_dir.mkdir(parents=True, exist_ok=True)
canon_cfg_file = canon_cfg_dir / "mcp_config.json"
fake_opt_cli = sandbox / "fake-opt-nidooffice" / "resources" / "cli"
fake_opt_cli.mkdir(parents=True, exist_ok=True)
canonical_office = fake_opt_cli / "nidooffice"
canonical_office.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
canonical_office.chmod(0o755)
legacy_office_link = fake_mcp_bins / "nidooffice-symlink"
legacy_office_link.symlink_to(canonical_office)
fake_office_skill = fake_opt_cli / "skills" / "nidooffice"
fake_office_skill.mkdir(parents=True, exist_ok=True)
(fake_office_skill / "SKILL.md").write_text("---\nname: nidooffice\ndescription: NidoOffice bundled workflow skill\n---\n", encoding="utf-8")
canon_cfg_file.write_text(_json.dumps({"mcpServers": {"nidooffice": {"command": str(legacy_office_link), "args": ["mcp"], "disabled": False}}}), encoding="utf-8")
canon_env = dict(mcp_env)
canon_env["HOME"] = str(canon_home)
canon_env["XDG_CONFIG_HOME"] = str(canon_home / ".config")
canon_env.pop("NIDOOFFICE_MCP_BIN", None)
canon_env.pop("NIDOOFFICE_BIN", None)
canon_env["NIDOOFFICE_DESKTOP_CLI"] = str(canonical_office)
canon_env["NIDOOFFICE_SKILL_DIR"] = str(fake_office_skill)
canon_sync = _json.loads(
    subprocess.run([nidoagent_bin, "skills", "sync", "--all", "--json"], text=True, check=True, env=canon_env, capture_output=True).stdout
)
agy_canon_mcp = next(t for t in canon_sync["mcp"]["targets"] if t["target"] == "agy")
assert {i["server"]: i["status"] for i in agy_canon_mcp["items"]}["nidooffice"] == "updated", agy_canon_mcp
assert _json.loads(canon_cfg_file.read_text(encoding="utf-8"))["mcpServers"]["nidooffice"]["command"] == str(canonical_office)
assert (canon_home / ".agents" / "skills" / "nidooffice").is_symlink()
assert (canon_home / ".gemini" / "config" / "skills" / "nidooffice").is_symlink()

# Verify nidooffice-desktop wrapper forces --ozone-platform=x11 for --headless-export on Wayland when DISPLAY is set
fake_office_electron = sandbox / "fake-office-electron"
office_electron_log = sandbox / "fake-office-electron.argv"
fake_office_electron.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {office_electron_log}\n", encoding="utf-8")
fake_office_electron.chmod(0o755)
od_wrapper = str(sandbox / "rootfs" / "usr" / "bin" / "nidooffice-desktop")
od_env = dict(os.environ)
od_env["NIDOOFFICE_BIN"] = str(fake_office_electron)
od_env["WAYLAND_DISPLAY"] = "wayland-0"
od_env["DISPLAY"] = ":0"
od_env["NIDO_VM_VIRT_TYPE"] = "none"
subprocess.run([od_wrapper, "--headless-export", "deck.pptx", "--to", "pdf", "--out", "deck.pdf"], check=True, env=od_env)
od_argv = office_electron_log.read_text(encoding="utf-8").splitlines()
assert "--ozone-platform=x11" in od_argv and "--enable-wayland-ime" not in od_argv, od_argv

# Verify nidooffice-desktop wrapper syncs ~/.gemini/antigravity-unified-session into 0700 $TMPDIR/nidooffice-agy-home
# for agy 1.5.32+ keyring auth, cleans up on logout, and refuses symlink-attacked cleanHome dirs.
agy_wrap_home = sandbox / "agy-wrap-home"
agy_wrap_tmp = sandbox / "agy-wrap-tmp"
(agy_wrap_home / ".gemini").mkdir(parents=True, exist_ok=True)
agy_wrap_tmp.mkdir(parents=True, exist_ok=True)
agy_src_marker = agy_wrap_home / ".gemini" / "antigravity-unified-session"
agy_src_marker.write_text("", encoding="utf-8")
od_gui_env = dict(od_env)
od_gui_env["HOME"] = str(agy_wrap_home)
od_gui_env["TMPDIR"] = str(agy_wrap_tmp)
subprocess.run([od_wrapper], check=True, env=od_gui_env)
agy_clean_dir = agy_wrap_tmp / "nidooffice-agy-home"
agy_dst_marker = agy_clean_dir / ".gemini" / "antigravity-unified-session"
assert (agy_clean_dir.stat().st_mode & 0o777) == 0o700, oct(agy_clean_dir.stat().st_mode)
assert agy_dst_marker.is_symlink() and agy_dst_marker.resolve() == agy_src_marker.resolve()
# Logout removes marker -> wrapper removes stale symlink
agy_src_marker.unlink()
subprocess.run([od_wrapper], check=True, env=od_gui_env)
assert not agy_dst_marker.exists() and not agy_dst_marker.is_symlink()
# Symlink attack on $TMPDIR/nidooffice-agy-home must be refused
import shutil as _shutil_agy
_shutil_agy.rmtree(agy_clean_dir)
decoy_dir = sandbox / "decoy-agy-target"
decoy_dir.mkdir(parents=True, exist_ok=True)
agy_clean_dir.symlink_to(decoy_dir)
agy_src_marker.write_text("", encoding="utf-8")
subprocess.run([od_wrapper], check=True, env=od_gui_env)
assert not (decoy_dir / ".gemini").exists(), "nidooffice-desktop must never follow symlinked nidooffice-agy-home"

# Verify claude (~/.claude.json), codex (~/.codex/config.toml), gemini (~/.gemini/settings.json) synced cleanly without hylki
claude_doc = _json.loads((mcp_home / ".claude.json").read_text(encoding="utf-8"))
assert claude_doc["mcpServers"]["nido-kb"] == {"type": "stdio", "command": agent_env["NIDO_KB_BIN"], "args": ["mcp"], "env": {}}
assert "hylki" not in claude_doc["mcpServers"]
gemini_doc = _json.loads((mcp_home / ".gemini" / "settings.json").read_text(encoding="utf-8"))
assert gemini_doc["mcpServers"]["nidooffice"] == {"command": str(fake_office_mcp), "args": ["mcp"]}
assert "hylki" not in gemini_doc["mcpServers"]
codex_toml = (mcp_home / ".codex" / "config.toml").read_text(encoding="utf-8")
assert '[mcp_servers.nido-kb]' in codex_toml and f'command = "{agent_env["NIDO_KB_BIN"]}"' in codex_toml
assert '[mcp_servers.hylki]' not in codex_toml

# 2) Once Hylki accounts.toml has [[accounts]], reset 0-byte agy config and verify full 4-server sync across targets
hylki_acc_file = mcp_home / ".config" / "hylki" / "accounts.toml"
hylki_acc_file.parent.mkdir(parents=True, exist_ok=True)
hylki_acc_file.write_text('[[accounts]]\nemail = "demo@example.com"\n', encoding="utf-8")
mcp_cfg_file.write_text("", encoding="utf-8")  # simulate 0-byte file created by `agy`

mcp_list_out = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "list", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
assert mcp_list_out["ok"] is True and {s["name"] for s in mcp_list_out["servers"]} == {"nido-kb", "nidooffice", "hylki", "nidocut"}, mcp_list_out

mcp_sync1 = _json.loads(
    subprocess.run([nidoagent_bin, "skills", "sync", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
assert mcp_sync1["ok"] is True and mcp_sync1["mcp"]["ok"] is True, mcp_sync1
agy_mcp_res = next(t for t in mcp_sync1["mcp"]["targets"] if t["target"] == "agy")
assert agy_mcp_res["active"] is True
assert {i["server"]: i["status"] for i in agy_mcp_res["items"]} == {
    "nido-kb": "added",
    "nidooffice": "added",
    "hylki": "added",
    "nidocut": "added",
}, agy_mcp_res
codex_mcp_res1 = next(t for t in mcp_sync1["mcp"]["targets"] if t["target"] == "codex")
assert codex_mcp_res1["active"] is True and {i["server"]: i["status"] for i in codex_mcp_res1["items"]}["hylki"] == "added", codex_mcp_res1
assert (mcp_cfg_file.stat().st_mode & 0o777) == 0o600, oct(mcp_cfg_file.stat().st_mode)
mcp_doc1 = _json.loads(mcp_cfg_file.read_text(encoding="utf-8"))
assert mcp_doc1["mcpServers"]["nido-kb"] == {"args": ["mcp"], "command": agent_env["NIDO_KB_BIN"], "disabled": False}
assert mcp_doc1["mcpServers"]["nidooffice"] == {"args": ["mcp"], "command": str(fake_office_mcp), "disabled": False}
assert mcp_doc1["mcpServers"]["hylki"] == {"args": ["--mcp"], "command": str(fake_hylki_mcp), "disabled": False}
assert mcp_doc1["mcpServers"]["nidocut"] == {"args": [], "command": str(fake_cut_mcp), "disabled": False}

# Second sync must be idempotent across all 5 targets; then test custom server + disabled server + stale binary healing
mcp_sync2 = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "sync", "--all", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
agy_mcp_res2 = next(t for t in mcp_sync2["targets"] if t["target"] == "agy")
assert all(i["status"] == "unchanged" for i in agy_mcp_res2["items"]), agy_mcp_res2
codex_mcp_res2 = next(t for t in mcp_sync2["targets"] if t["target"] == "codex")
assert all(i["status"] == "unchanged" for i in codex_mcp_res2["items"]), codex_mcp_res2

mcp_doc1["mcpServers"]["custom-user-srv"] = {"command": "/bin/echo", "args": ["hi"], "disabled": False}
mcp_doc1["mcpServers"]["hylki"]["disabled"] = True
mcp_doc1["mcpServers"]["nidocut"]["command"] = "/nonexistent/old/nidocut-mcp"
mcp_cfg_file.write_text(_json.dumps(mcp_doc1, indent=2) + "\n", encoding="utf-8")
mcp_sync3 = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "sync", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
agy_mcp_res3 = next(t for t in mcp_sync3["targets"] if t["target"] == "agy")
st3 = {i["server"]: i["status"] for i in agy_mcp_res3["items"]}
assert st3 == {"nido-kb": "unchanged", "nidooffice": "unchanged", "hylki": "skipped_user_override", "nidocut": "updated"}, st3
mcp_doc3 = _json.loads(mcp_cfg_file.read_text(encoding="utf-8"))
assert mcp_doc3["mcpServers"]["custom-user-srv"]["command"] == "/bin/echo"
assert mcp_doc3["mcpServers"]["hylki"]["disabled"] is True
assert mcp_doc3["mcpServers"]["nidocut"]["command"] == str(fake_cut_mcp)

# Malformed JSON must never be clobbered
mcp_cfg_file.write_text("{broken json", encoding="utf-8")
mcp_sync_bad = _json.loads(
    subprocess.run([nidoagent_bin, "mcp", "sync", "--json"], text=True, check=True, env=mcp_env, capture_output=True).stdout
)
agy_mcp_bad = next(t for t in mcp_sync_bad["targets"] if t["target"] == "agy")
assert agy_mcp_bad.get("error") == "invalid_json", agy_mcp_bad
assert mcp_cfg_file.read_text(encoding="utf-8") == "{broken json"

# Verify Free 0/0 fast-fail (0 ms, 0 cloud POSTs) AND live 429 quota_exceeded fallback to signed-in `agy` CLI
import http.server as _http_srv429, threading as _threading429
_srv429_state = {"is_pro": False, "remaining": 0, "post_count": 0}
class _Mock429Handler(_http_srv429.BaseHTTPRequestHandler):
    def do_GET(self):
        body = _json.dumps({
            "status": "ok",
            "primaryBackend": {"kind": "nido", "configured": True, "reachable": True},
            "nidoAccount": {
                "signedIn": True,
                "isPro": _srv429_state["is_pro"],
                "aiCreditsRemaining": _srv429_state["remaining"],
                "aiCreditsQuota": _srv429_state["remaining"],
            },
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        _srv429_state["post_count"] += 1
        _ = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        body = _json.dumps({"error": {"type": "quota_exceeded", "message": "Free quota exhausted"}}).encode("utf-8")
        self.send_response(429)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_args):
        pass

_srv429 = _http_srv429.HTTPServer(("127.0.0.1", 0), _Mock429Handler)
_t429 = _threading429.Thread(target=_srv429.serve_forever, daemon=True)
_t429.start()
try:
    fb_home = sandbox / "agy-429-home"
    (fb_home / ".nidoai").mkdir(parents=True, exist_ok=True)
    (fb_home / ".config" / "ubuntu-nido").mkdir(parents=True, exist_ok=True)
    (fb_home / ".config" / "ubuntu-nido" / "ai-policy.json").write_text('{"aiEnabled": true, "setupCompleted": true}\n', encoding="utf-8")
    agy_argv_log = fb_home / "agy-argv.txt"
    fake_agy_429 = fb_home / "fake-agy"
    fake_agy_429.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {agy_argv_log}\n"
        "printf '%s\\n' '{\"event\":\"result\",\"result\":{\"status\":\"OK\",\"response\":\"FALLBACK_OK\"}}'\n",
        encoding="utf-8",
    )
    fake_agy_429.chmod(0o755)
    (fb_home / ".nidoai" / "agents-status.json").write_text(
        _json.dumps({"providers": {"agy": {"id": "agy", "installed": True, "signedIn": True, "binaryPath": str(fake_agy_429)}}}),
        encoding="utf-8",
    )
    env_429 = dict(agent_env)
    env_429["HOME"] = str(fb_home)
    env_429["XDG_CONFIG_HOME"] = str(fb_home / ".config")
    env_429["NIDOAI_HOME"] = str(fb_home / ".nidoai")
    env_429["NIDOAI_BASE_URL"] = f"http://127.0.0.1:{_srv429.server_port}"
    env_429["NIDOAI_CLIENT_TOKEN"] = "tok_test_429_fallback_123456"
    env_429.pop("NIDO_AGY_MODEL", None)
    env_429.pop("NIDO_AGY_EFFORT", None)
    env_429.pop("NIDO_MODEL", None)
    # Path A: /healthz already shows Free 0/0 -> fast-fail directly to agy with 0 gateway POST round-trips
    p_fast = subprocess.run([nidoagent_bin, "ask", "--no-history", "--json", "Say hi"], text=True, check=False, env=env_429, capture_output=True)
    assert p_fast.returncode == 0, f"nidoagent free fast-fail failed (rc={p_fast.returncode}): stdout={p_fast.stdout!r} stderr={p_fast.stderr!r}"
    ask_fast = _json.loads(p_fast.stdout)
    assert ask_fast["ok"] is True and ask_fast["backend"] == "agy" and ask_fast["reply"] == "FALLBACK_OK", ask_fast
    assert _srv429_state["post_count"] == 0, f"Expected 0 cloud POSTs on Free 0/0 fast-fail, got {_srv429_state['post_count']}"
    captured_argv = agy_argv_log.read_text(encoding="utf-8").splitlines()
    assert "--model" in captured_argv and captured_argv[captured_argv.index("--model") + 1] == "gemini-4-hydrogen-low", captured_argv
    assert "--effort" not in captured_argv, f"--effort must NOT be passed for effort-encoded model ID: {captured_argv}"

    # Path B: /healthz shows Pro remaining > 0, then POST returns HTTP 429 -> falls back to agy cleanly
    _srv429_state["is_pro"] = True
    _srv429_state["remaining"] = 5
    p429 = subprocess.run([nidoagent_bin, "ask", "--no-history", "--json", "Say hi"], text=True, check=False, env=env_429, capture_output=True)
    assert p429.returncode == 0, f"nidoagent 429 fallback failed (rc={p429.returncode}): stdout={p429.stdout!r} stderr={p429.stderr!r}"
    ask429 = _json.loads(p429.stdout)
    assert ask429["ok"] is True and ask429["backend"] == "agy" and ask429["reply"] == "FALLBACK_OK", ask429
    assert _srv429_state["post_count"] == 1, f"Expected 1 POST before 429 fallback, got {_srv429_state['post_count']}"

    # Verify early-exit invalid-model retry does not crash with unhandled EPIPE on stdin
    fake_agy_429.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {agy_argv_log}\n"
        "case \" $* \" in *\" --model \"*) printf '%s\\n' 'invalid model selection' >&2; exit 2 ;; esac\n"
        "printf '%s\\n' '{\"event\":\"result\",\"result\":{\"status\":\"OK\",\"response\":\"RETRY_NO_EPIPE_OK\"}}'\n",
        encoding="utf-8",
    )
    fake_agy_429.chmod(0o755)
    p_retry = subprocess.run([nidoagent_bin, "ask", "--no-history", "--json", "Say hi"], text=True, check=False, env=env_429, capture_output=True)
    assert p_retry.returncode == 0, f"nidoagent early-exit retry failed (rc={p_retry.returncode}): stdout={p_retry.stdout!r} stderr={p_retry.stderr!r}"
    ask_retry = _json.loads(p_retry.stdout)
    assert ask_retry["ok"] is True and ask_retry["reply"] == "RETRY_NO_EPIPE_OK", ask_retry
    assert "--model" not in agy_argv_log.read_text(encoding="utf-8").splitlines()
finally:
    _srv429.shutdown()
    _srv429.server_close()

# Verify nidoagent ask --json against a lightweight loopback OpenAI-compatible mock server + DOCX->XLSX pipeline + history/search/resume
import http.server as _http_srv, threading as _threading, stat as _stat
_received_chat_requests = []
class _MockChatHandler(_http_srv.BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        try:
            _received_chat_requests.append(_json.loads(raw_body.decode("utf-8")))
        except Exception:
            pass
        payload = _json.dumps({
            "id": "chatcmpl-test",
            "model": "mock-nido-model",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": "| Metric | Value |\n| --- | --- |\n| Status | 100 |"},
                "finish_reason": "stop",
            }],
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def log_message(self, *args):
        pass

_chat_srv = _http_srv.HTTPServer(("127.0.0.1", 0), _MockChatHandler)
_chat_port = _chat_srv.server_address[1]
_chat_thr = _threading.Thread(target=_chat_srv.serve_forever, daemon=True)
_chat_thr.start()
try:
    ask_env = dict(agent_env)
    ask_env["NIDOAI_BASE_URL"] = f"http://127.0.0.1:{_chat_port}"
    ask_env["NIDOAI_CLIENT_TOKEN"] = "ubuntu_nido_mock_chat_token_0123456789"
    ask_out_xlsx = sandbox / "agent_report.xlsx"
    ask_json = _json.loads(
        subprocess.run(
            [nidoagent_bin, "ask", "--json", "--file", str(docx_path), "--out", str(ask_out_xlsx), "Tong hop"],
            text=True, check=True, env=ask_env, capture_output=True,
        ).stdout
    )
    assert ask_json["ok"] is True and ask_json["backend"] == "gateway" and ask_json["model"] == "mock-nido-model"
    assert isinstance(ask_json.get("sessionId"), str) and len(ask_json["sessionId"]) >= 16, ask_json
    assert Path(ask_json["outPath"]).resolve() == ask_out_xlsx.resolve() and ask_out_xlsx.is_file()
    assert any(Path(p).resolve() == docx_path.resolve() for p in ask_json["attachedFiles"])

    # Verify image attachment delegates cleanly via NIDOBOX_BIN ocr --preserve-tables (never raw PNG bytes)
    mock_img = sandbox / "invoice.png"
    mock_img.write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")
    mock_nidobox = sandbox / "mock-nidobox"
    mock_nidobox.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "assert 'ocr' in sys.argv and '--preserve-tables' in sys.argv, f'Bad nidobox args: {sys.argv}'\n"
        "print('| Mat hang | Tong |\\n| --- | --- |\\n| Hoa don A | 150000 |')\n",
        encoding="utf-8",
    )
    mock_nidobox.chmod(0o755)
    _received_chat_requests.clear()
    ask_img_env = dict(ask_env, NIDOBOX_BIN=str(mock_nidobox))
    ask_img_json = _json.loads(
        subprocess.run(
            [nidoagent_bin, "ask", "--no-history", "--json", "--file", str(mock_img), "Doc hoa don"],
            text=True, check=True, env=ask_img_env, capture_output=True,
        ).stdout
    )
    assert ask_img_json["ok"] is True
    assert _received_chat_requests, "Expected gateway chat payload for image attachment"
    last_user_msg = str((_received_chat_requests[-1].get("messages") or [{}])[-1].get("content") or "")
    assert 'extractor="nidobox-ocr"' in last_user_msg and "| Hoa don A | 150000 |" in last_user_msg, last_user_msg
    assert "FAKEPNG" not in last_user_msg, "Raw PNG bytes must not be injected directly"

    history_file = sandbox / "home/.nidoai/history.jsonl"
    assert history_file.is_file(), "Expected history.jsonl to be created after nidoagent ask"
    assert _stat.S_IMODE(history_file.stat().st_mode) == 0o600, f"Expected 0600 on history.jsonl, got {oct(history_file.stat().st_mode)}"
    hist_raw = history_file.read_text(encoding="utf-8")
    assert "<untrusted_attachment" not in hist_raw, "Attachment body must NOT be stored verbatim in history.jsonl"
    assert "ubuntu_nido_mock_chat_token_0123456789" not in hist_raw, "Client token must NOT leak into history.jsonl"

    # 2. Verify secret redaction + Vietnamese diacritic persistence
    synthetic_secret = "sk-test1234567890abcdefghijklmno"
    ask_vn = _json.loads(
        subprocess.run(
            [nidoagent_bin, "ask", "--json", f"Phân tích hợp đồng quý 3 với key {synthetic_secret}"],
            text=True, check=True, env=ask_env, capture_output=True,
        ).stdout
    )
    vn_session_id = ask_vn["sessionId"]
    hist_after_vn = history_file.read_text(encoding="utf-8")
    assert synthetic_secret not in hist_after_vn, "Synthetic secret leaked into history.jsonl"
    assert "[REDACTED]" in hist_after_vn, "Expected [REDACTED] marker in history.jsonl"

    # 3. Verify --no-history, NIDOAGENT_HISTORY=0, and ai-policy.json historyEnabled=false opt-outs
    subprocess.run(
        [nidoagent_bin, "ask", "--no-history", "--json", "ephemeral query no flag"],
        text=True, check=True, env=ask_env, capture_output=True,
    )
    env_hist_off = dict(ask_env, NIDOAGENT_HISTORY="0")
    subprocess.run(
        [nidoagent_bin, "ask", "--json", "ephemeral query env off"],
        text=True, check=True, env=env_hist_off, capture_output=True,
    )
    policy_cfg_dir = sandbox / "home/.config/ubuntu-nido"
    policy_cfg_dir.mkdir(parents=True, exist_ok=True)
    policy_cfg_path = policy_cfg_dir / "ai-policy.json"
    policy_cfg_path.write_text('{"aiEnabled": true, "historyEnabled": false}\n', encoding="utf-8")
    env_pol_hist_off = dict(ask_env, XDG_CONFIG_HOME=str(sandbox / "home/.config"))
    subprocess.run(
        [nidoagent_bin, "ask", "--json", "ephemeral query policy off"],
        text=True, check=True, env=env_pol_hist_off, capture_output=True,
    )
    policy_cfg_path.write_text('{"aiEnabled": true, "historyEnabled": true}\n', encoding="utf-8")
    hist_after_optouts = history_file.read_text(encoding="utf-8")
    for forbidden_ephemeral in ("ephemeral query no flag", "ephemeral query env off", "ephemeral query policy off"):
        assert forbidden_ephemeral not in hist_after_optouts, f"Opt-out failed for: {forbidden_ephemeral}"

    # 4. Verify nidoagent history list, stats, diacritic-insensitive search, and show (last + prefix)
    h_list = _json.loads(
        subprocess.run([nidoagent_bin, "history", "list", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_list["ok"] is True and h_list["totalSessions"] == 2, h_list
    h_stats = _json.loads(
        subprocess.run([nidoagent_bin, "history", "stats", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_stats["ok"] is True and h_stats["totalSessions"] == 2 and h_stats["totalMessages"] == 4, h_stats
    h_search = _json.loads(
        subprocess.run([nidoagent_bin, "history", "search", "--json", "hop dong quy 3"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_search["ok"] is True and h_search["totalMatches"] >= 1, h_search
    assert h_search["matches"][0]["sessionId"] == vn_session_id, h_search
    h_show_last = _json.loads(
        subprocess.run([nidoagent_bin, "history", "show", "last", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_show_last["ok"] is True and h_show_last["session"]["sessionId"] == vn_session_id, h_show_last
    h_show_prefix = _json.loads(
        subprocess.run([nidoagent_bin, "history", "show", vn_session_id[:-3], "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_show_prefix["ok"] is True and h_show_prefix["session"]["sessionId"] == vn_session_id, h_show_prefix

    # 5. Verify nidoagent chat persistence + chat --resume last forwards prior context to backend
    subprocess.run(
        [nidoagent_bin, "chat", "--plain"],
        input="Tin nhắn đầu tiên\nexit\n",
        text=True, check=True, env=ask_env, capture_output=True,
    )
    h_chats = _json.loads(
        subprocess.run([nidoagent_bin, "history", "list", "--mode", "chat", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert len(h_chats["sessions"]) == 1, h_chats
    chat_sid = h_chats["sessions"][0]["sessionId"]
    _received_chat_requests.clear()
    resume_run = subprocess.run(
        [nidoagent_bin, "chat", "--resume", "last", "--plain"],
        input="Câu hỏi tiếp theo\nexit\n",
        text=True, check=True, env=ask_env, capture_output=True,
    )
    assert "Đã khôi phục phiên" in resume_run.stdout, resume_run.stdout
    assert len(_received_chat_requests) == 1, f"Expected 1 resumed chat request, got {len(_received_chat_requests)}"
    resumed_msgs = _received_chat_requests[0]["messages"]
    resumed_contents = [m["content"] for m in resumed_msgs]
    assert "Tin nhắn đầu tiên" in resumed_contents, f"Resumed messages missing prior user turn: {resumed_msgs}"
    assert "Câu hỏi tiếp theo" in resumed_contents, f"Resumed messages missing new turn: {resumed_msgs}"
    h_chat_show = _json.loads(
        subprocess.run([nidoagent_bin, "history", "show", chat_sid, "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert len(h_chat_show["messages"]) == 4, f"Expected 4 messages in resumed chat session, got {len(h_chat_show['messages'])}"

    # 6. Verify history delete, prune, and clear
    h_del = _json.loads(
        subprocess.run([nidoagent_bin, "history", "delete", vn_session_id, "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_del["ok"] is True and h_del["deletedSessionId"] == vn_session_id and h_del["removedMessages"] == 2, h_del
    h_prune = _json.loads(
        subprocess.run([nidoagent_bin, "history", "prune", "--days", "90", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_prune["ok"] is True and h_prune["kept"] >= 6, h_prune
    h_clear = _json.loads(
        subprocess.run([nidoagent_bin, "history", "clear", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_clear["ok"] is True, h_clear
    h_after_clear = _json.loads(
        subprocess.run([nidoagent_bin, "history", "list", "--json"], text=True, check=True, env=ask_env, capture_output=True).stdout
    )
    assert h_after_clear["totalSessions"] == 0, h_after_clear

    disabled_env = dict(ask_env)
    disabled_env["NIDOAI_ENABLED"] = "0"
    dis_res = subprocess.run(
        [nidoagent_bin, "ask", "--json", "hello"],
        text=True, check=False, env=disabled_env, capture_output=True,
    )
    assert dis_res.returncode != 0
    assert _json.loads(dis_res.stderr)["ok"] is False
finally:
    _chat_srv.shutdown()
    _chat_srv.server_close()

# Verify nidooffice-desktop auto-latest resolver & --check-update using loopback mock metadata server
import http.server, threading
class _MockReleaseHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.endswith("latest-linux-arm64.yml") or self.path.endswith("latest-linux.yml"):
            body = b"version: 0.14.2\npath: NidoOffice-0.14.2-arm64.AppImage\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/yaml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()
    def log_message(self, *args):
        pass

srv = http.server.HTTPServer(("127.0.0.1", 0), _MockReleaseHandler)
srv_port = srv.server_address[1]
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
try:
    fake_opt = sandbox / "opt-nidooffice"
    fake_opt.mkdir(parents=True, exist_ok=True)
    (fake_opt / ".installed-version").write_text("0.13.0\n", encoding="utf-8")
    desk_env = dict(env)
    desk_env["NIDOOFFICE_RUNTIME_INSTALLER"] = str(
        sandbox / "rootfs/usr/lib/nidooffice-desktop/install-runtime.sh"
    )
    desk_env["NIDOOFFICE_INSTALL_DIR"] = str(fake_opt)
    desk_env["NIDOOFFICE_ARCH"] = "arm64"
    desk_env["NIDOOFFICE_RELEASE_BASE_URL"] = f"http://127.0.0.1:{srv_port}"
    chk_out = subprocess.run(
        [str(sandbox / "rootfs/usr/bin/nidooffice-desktop"), "--check-update"],
        text=True,
        check=True,
        env=desk_env,
        capture_output=True,
    ).stdout
    assert "installed=0.13.0" in chk_out, f"Unexpected installed version: {chk_out}"
    assert "latest=0.14.2" in chk_out, f"Expected resolved latest=0.14.2: {chk_out}"
    assert "update_available=true" in chk_out, f"Expected update_available=true: {chk_out}"

    pin_out = subprocess.run(
        [str(sandbox / "rootfs/usr/bin/nidooffice-desktop"), "--check-update", "--version", "0.13.0"],
        text=True,
        check=True,
        env=desk_env,
        capture_output=True,
    ).stdout
    assert "latest=0.13.0" in pin_out and "update_available=false" in pin_out, f"Pinned check failed: {pin_out}"
finally:
    srv.shutdown()
    srv.server_close()

# Verify install-runtime.sh prefers native .deb over stale .AppImage and auto-refreshes on SHA-256 mismatch (INC-010)
import hashlib as _hashlib, io as _io, tarfile as _tarfile
deb_stage = sandbox / "mock-office-deb-stage"
(deb_stage / "opt/NidoOffice/resources").mkdir(parents=True, exist_ok=True)
(deb_stage / "opt/NidoOffice/nidooffice").write_text("#!/bin/sh\necho nidooffice-deb\n", encoding="utf-8")
(deb_stage / "opt/NidoOffice/nidooffice").chmod(0o755)
(deb_stage / "opt/NidoOffice/resources/app.asar").write_bytes(b"mock-asar-with-nidoos_gateway-sso")
deb_ctrl_buf = _io.BytesIO()
with _tarfile.open(fileobj=deb_ctrl_buf, mode="w:gz") as tf:
    ctrl_bytes = b"Package: nidooffice-mock\nVersion: 0.13.1\nArchitecture: arm64\nMaintainer: Test <t@example.com>\nDescription: Mock\n"
    ti = _tarfile.TarInfo("./control")
    ti.size = len(ctrl_bytes)
    ti.mode = 0o644
    tf.addfile(ti, _io.BytesIO(ctrl_bytes))
deb_ctrl = deb_ctrl_buf.getvalue()
deb_tar_buf = _io.BytesIO()
with _tarfile.open(fileobj=deb_tar_buf, mode="w:gz") as tf:
    tf.add(deb_stage / "opt", arcname="./opt")
deb_data = deb_tar_buf.getvalue()
def _ar_entry(name: str, data: bytes) -> bytes:
    hdr = f"{name:<16}{'0':<12}{'0':<6}{'0':<6}{'100644':<8}{len(data):<10}`\n".encode("ascii")
    return hdr + data + (b"\n" if len(data) % 2 else b"")
mock_deb_bytes = b"!<arch>\n" + _ar_entry("debian-binary", b"2.0\n") + _ar_entry("control.tar.gz", deb_ctrl) + _ar_entry("data.tar.gz", deb_data)
mock_deb_sha = _hashlib.sha256(mock_deb_bytes).hexdigest()
mock_appimg_bytes = b"stale-appimage-without-sso"
mock_appimg_sha = _hashlib.sha256(mock_appimg_bytes).hexdigest()
mock_sums = (
    f"{mock_appimg_sha}  NidoOffice-linux-arm64.AppImage\n"
    f"{mock_deb_sha}  NidoOffice-linux-arm64.deb\n"
).encode("utf-8")
dl_counts = {"deb": 0, "appimage": 0}

class _MockDebReleaseHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.endswith("SHA256SUMS.txt"):
            payload = mock_sums
        elif self.path.endswith("NidoOffice-linux-arm64.deb"):
            dl_counts["deb"] += 1
            payload = mock_deb_bytes
        elif self.path.endswith("NidoOffice-linux-arm64.AppImage"):
            dl_counts["appimage"] += 1
            payload = mock_appimg_bytes
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def log_message(self, *args):
        pass

deb_srv = http.server.HTTPServer(("127.0.0.1", 0), _MockDebReleaseHandler)
deb_srv_port = deb_srv.server_address[1]
threading.Thread(target=deb_srv.serve_forever, daemon=True).start()
try:
    rt_dir = sandbox / "opt-nidooffice-deb-test"
    (rt_dir / "resources").mkdir(parents=True, exist_ok=True)
    # Seed legacy AppImage install with matching version 0.13.1 but missing .installed-sha256
    (rt_dir / "nidooffice").write_text("#!/bin/sh\necho legacy\n", encoding="utf-8")
    (rt_dir / "nidooffice").chmod(0o755)
    (rt_dir / "resources/app.asar").write_bytes(b"legacy-without-sso")
    (rt_dir / ".installed-version").write_text("0.13.1\n", encoding="utf-8")
    rt_env = dict(env)
    rt_env["NIDOOFFICE_INSTALL_DIR"] = str(rt_dir)
    rt_env["NIDOOFFICE_ARCH"] = "arm64"
    rt_env["NIDOOFFICE_VERSION"] = "0.13.1"
    rt_env["NIDOOFFICE_RELEASE_BASE_URL"] = f"http://127.0.0.1:{deb_srv_port}"
    rt_env["NIDOOFFICE_SKIP_SYSTEM_INTEGRATION"] = "1"
    installer = str(sandbox / "rootfs/usr/lib/nidooffice-desktop/install-runtime.sh")

    # 1st run: detects missing .installed-sha256, prefers .deb over .AppImage, extracts SSO runtime
    subprocess.run(["bash", installer], env=rt_env, check=True, capture_output=True, text=True)
    assert dl_counts["deb"] == 1 and dl_counts["appimage"] == 0, f"Expected .deb preferred over AppImage: {dl_counts}"
    assert b"nidoos_gateway" in (rt_dir / "resources/app.asar").read_bytes()
    assert (rt_dir / ".installed-sha256").read_text(encoding="utf-8").strip() == mock_deb_sha

    # 2nd run: matching version + matching SHA-256 -> idempotent (0 downloads)
    subprocess.run(["bash", installer], env=rt_env, check=True, capture_output=True, text=True)
    assert dl_counts["deb"] == 1, f"Expected idempotent skip on matching SHA-256: {dl_counts}"
finally:
    deb_srv.shutdown()
    deb_srv.server_close()

print("Verified nido-hub --self-test, nidooffice DOCX/XLSX round-trip, desktop CLI delegation, and auto-latest updater.")

# Verify packaged pkcs11-helper (for NidoOffice USB Token / SmartCard PKCS#11 signing)
p11_helper = sandbox / "rootfs/usr/bin/pkcs11-helper"
assert p11_helper.is_file(), f"Missing packaged pkcs11-helper at {p11_helper}"
subprocess.run([sys.executable, str(p11_helper), "--self-test"], check=True, capture_output=True, text=True)
r_missing = subprocess.run(
    [sys.executable, str(p11_helper), "pkcs11-list"],
    capture_output=True,
    text=True,
    env={k: v for k, v in os.environ.items() if not k.startswith("GENOFFICE_")},
)
assert r_missing.returncode == 2 and "PKCS11_ERR:MISSING_MODULE_PATH" in r_missing.stderr, (
    f"Unexpected pkcs11-list missing-env result: rc={r_missing.returncode} stderr={r_missing.stderr}"
)
print("Verified packaged pkcs11-helper ABI layout and error protocol.")
PY

# Verify nido-pkg-helper narrowly scoped security, GPG fingerprint enforcement, DEB822 & package-specific APT pinning
python3 - "${SANDBOX}" "${ROOT_DIR}/packages/nido-desktop-settings/files/etc/apt/keyrings/ubuntu-nido.asc" "${ROOT_DIR}/iso-builder/scripts/customize.sh" <<'PY'
import json, os, subprocess, sys
from pathlib import Path

sandbox = Path(sys.argv[1])
sample_key = Path(sys.argv[2])
customize_sh = Path(sys.argv[3]).read_text(encoding="utf-8")
helper = sandbox / "rootfs/usr/libexec/nido-hub/nido-pkg-helper"
assert helper.is_file(), f"Missing packaged nido-pkg-helper at {helper}"

# 1. Verify upstream Ubuntu security updates are NEVER rewritten to third-party mirrors
assert "security.ubuntu.com/ubuntu|https://mirror.bizflycloud.vn" not in customize_sh, (
    "customize.sh must NEVER rewrite security.ubuntu.com to a third-party mirror!"
)

# 2. Protected core packages cannot be removed
for protected in ("systemd", "fwupd", "unattended-upgrades", "ubuntu-desktop-minimal", "nido-hub", "snapd"):
    r = subprocess.run(
        [sys.executable, str(helper), "--dry-run", "remove-apt", protected],
        capture_output=True, text=True, check=False,
    )
    assert r.returncode != 0, f"Expected protected package removal to fail for {protected}"

# 3. Verify GPG fingerprint check + DEB822 + package-specific APT pinning in isolated --root
fake_root = sandbox / "fake-root"
fake_root.mkdir(parents=True, exist_ok=True)
real_fpr = "AC980631CB8BA9D2602A0990528AF2083F61DC2F"
test_vendors = sandbox / "test-vendors.json"
test_vendors.write_text(json.dumps({
    "schemaVersion": 1,
    "vendors": {
        "mozilla": {
            "id": "mozilla",
            "name": "Mozilla Official APT",
            "uri": "https://packages.mozilla.org/apt",
            "suites": ["mozilla"],
            "components": ["main"],
            "keyUrl": "https://packages.mozilla.org/apt/repo-signing-key.gpg",
            "expectedFingerprints": [real_fpr],
            "pinOrigin": "packages.mozilla.org",
            "allowedPackages": ["firefox", "firefox-l10n-*"],
            "pinPriority": 1000,
            "blockUbuntuPackage": "firefox",
        },
        "badvendor": {
            "id": "badvendor",
            "name": "Bad Key Vendor",
            "uri": "https://example.invalid/apt",
            "suites": ["stable"],
            "components": ["main"],
            "keyUrl": "https://example.invalid/key.gpg",
            "expectedFingerprints": ["0000000000000000000000000000000000000000"],
            "pinOrigin": "example.invalid",
            "allowedPackages": ["demo"],
            "pinPriority": 500,
        },
    }
}), encoding="utf-8")

env = dict(os.environ)
env["NIDO_PKG_ARCH"] = "arm64"
env["NIDO_UBUNTU_CODENAME"] = "resolute"
env["HOME"] = "/nonexistent-nido-chroot-home"

# Wrong GPG fingerprint MUST fail hard
bad_r = subprocess.run(
    [sys.executable, str(helper), "--vendors-file", str(test_vendors), "--root", str(fake_root), "--key-file", str(sample_key), "setup-vendor", "badvendor"],
    env=env, capture_output=True, text=True, check=False,
)
assert bad_r.returncode != 0 and "fingerprint" in bad_r.stderr.lower(), f"Expected GPG fingerprint mismatch failure: {bad_r.stderr}"

# Non-allowlisted package for mozilla MUST fail hard
unauth_pkg = subprocess.run(
    [sys.executable, str(helper), "--vendors-file", str(test_vendors), "--root", str(fake_root), "--key-file", str(sample_key), "--dry-run", "install-vendor", "mozilla", "libc6"],
    env=env, capture_output=True, text=True, check=False,
)
assert unauth_pkg.returncode != 0, "Vendor install must reject non-allowlisted package libc6"

# Valid fingerprint & allowlisted package succeeds and writes DEB822 + package-specific pin
ok_r = subprocess.run(
    [sys.executable, str(helper), "--vendors-file", str(test_vendors), "--root", str(fake_root), "--key-file", str(sample_key), "--dry-run", "install-vendor", "mozilla", "firefox"],
    env=env, capture_output=True, text=True, check=True,
)
assert "NIDO_PROGRESS:done:100:0:" in ok_r.stdout
src_txt = (fake_root / "etc/apt/sources.list.d/nido-vendor-mozilla.sources").read_text(encoding="utf-8")
assert "Architectures: arm64" in src_txt and "Signed-By: /etc/apt/keyrings/nido-vendor-mozilla.gpg" in src_txt
pin_txt = (fake_root / "etc/apt/preferences.d/nido-vendor-mozilla").read_text(encoding="utf-8")
assert "Package: *\nPin: origin packages.mozilla.org\nPin-Priority: 100" in pin_txt
assert "Package: firefox firefox-l10n-*\nPin: origin packages.mozilla.org\nPin-Priority: 1000" in pin_txt
assert "Package: firefox\nPin: release o=Ubuntu*\nPin-Priority: -1" in pin_txt
assert (fake_root / "etc/apt/keyrings/nido-vendor-mozilla.gpg").is_file()
helper_pkg_txt = helper.read_text(encoding="utf-8")
assert "_b.b85decode(_P)" in helper_pkg_txt, "Packaged nido-pkg-helper must be AST/zlib hardened"
repo_root_dir = Path(sys.argv[3]).resolve().parents[2]
helper_src = (repo_root_dir / "packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper").read_text(encoding="utf-8")
assert "--allow-downgrades" in helper_src, "nido-pkg-helper must pass --allow-downgrades for pinPriority >= 1000 vendors (e.g. Mozilla DEB replacing Ubuntu 1:1snap1)"
pol_src = (helper.parents[2] / "share/polkit-1/actions/com.nidoholdings.nidohub.pkg.policy").read_text(encoding="utf-8")
assert "<allow_active>auth_admin</allow_active>" in pol_src and "auth_admin_keep" not in pol_src, "Polkit policy must enforce auth_admin"

# Verify root security guards prevent unprivileged --vendors-file / --key-file / --root overrides & core deb replacement
import importlib.machinery as _im, importlib.util as _iu, types as _tp
_hloader = _im.SourceFileLoader("nidopkghelper_test", str(helper))
_hspec = _iu.spec_from_loader("nidopkghelper_test", _hloader)
_hmod = _iu.module_from_spec(_hspec)
_hloader.exec_module(_hmod)
for bad_ns in (
    _tp.SimpleNamespace(vendors_file=test_vendors, key_file=None, root=Path("/")),
    _tp.SimpleNamespace(vendors_file=_hmod.DEFAULT_VENDORS_PATH, key_file=sample_key, root=Path("/")),
    _tp.SimpleNamespace(vendors_file=_hmod.DEFAULT_VENDORS_PATH, key_file=None, root=fake_root),
):
    denied = False
    try:
        _hmod.enforce_root_security_guards(bad_ns, effective_uid=0)
    except PermissionError:
        denied = True
    assert denied, f"Root security guard failed to block override: {bad_ns}"

hook_120 = Path(sys.argv[3]).parents[1] / "config/hooks/live/0120-nido-native-first.hook.chroot"
assert hook_120.is_file() and "--allow-downgrades" in hook_120.read_text(encoding="utf-8"), (
    "0120-nido-native-first.hook.chroot must pass --allow-downgrades for Firefox DEB"
)
# Verify on-demand printer APT install & configure-printer dry-run + URI guard
pr_apt = subprocess.run(
    [sys.executable, str(helper), "--dry-run", "install-apt", "printer-driver-escpr", "printer-driver-gutenprint"],
    env=env, capture_output=True, text=True, check=True,
)
assert "Dry-run OK: install-apt printer-driver-escpr printer-driver-gutenprint" in pr_apt.stdout
pr_cfg = subprocess.run(
    [
        sys.executable, str(helper), "--dry-run", "configure-printer",
        "--name", "NidoLAN_192_168_1_50",
        "--uri", "socket://192.168.1.50:9100",
        "--model", "drv:///sample.drv/pxlmono.ppd",
    ],
    env=env, capture_output=True, text=True, check=True,
)
assert "Dry-run OK: configure-printer NidoLAN_192_168_1_50" in pr_cfg.stdout
pr_bad = subprocess.run(
    [
        sys.executable, str(helper), "--dry-run", "configure-printer",
        "--name", "bad;rm",
        "--uri", "file:///etc/passwd",
        "--model", "../../evil.ppd",
    ],
    env=env, capture_output=True, text=True, check=False,
)
assert pr_bad.returncode != 0, "configure-printer must reject unsafe queue name/URI/model"
print("Verified nido-pkg-helper GPG fingerprint enforcement, DEB822 .sources, package-specific APT pinning, --allow-downgrades, protected-package guard, and printer adapter dry-run.")
PY

# Verify Vietnamese fontconfig XML, Sen Viet Telex+VNI IME sync, and AI OFF CLI policy
python3 - "${ROOT_DIR}" <<'PY'
import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(sys.argv[1])

# 1. Validate Vietnamese Fontconfig rules XML
fc_xml = root / "packages/nido-desktop-settings/files/etc/fonts/conf.d/52-ubuntu-nido-vietnamese.conf"
assert fc_xml.is_file(), "Missing 52-ubuntu-nido-vietnamese.conf"
fc_text = fc_xml.read_text(encoding="utf-8")
ET.fromstring(fc_text)
for token in (
    "Ubuntu",
    "Ubuntu Sans",
    "Ubuntu Mono",
    "UbuntuMono",
    "Be Vietnam Pro",
    "Noto Sans",
    "Noto Mono",
    "Liberation Mono",
    "<rejectfont>",
    "/usr/share/fonts/truetype/ubuntu/*",
):
    assert token in fc_text, f"Missing expected font rule {token!r} in 52-ubuntu-nido-vietnamese.conf"

# 2. Validate dconf defaults, installer white-label/font bind, Live welcome suppression & IME sync
dconf_txt = (root / "packages/nido-desktop-settings/files/etc/dconf/db/local.d/00-ubuntu-nido-settings").read_text(encoding="utf-8")
for expected_dconf in (
    "('ibus', 'nido-vielotus')",
    "('ibus', 'nido-vielotus-vni')",
    "monospace-font-name='Noto Mono 10'",
    "accent-color='teal'",
    "gtk-theme='Yaru-prussiangreen-dark'",
    "icon-theme='Yaru-prussiangreen-dark'",
    "dock-position='BOTTOM'",
    "dock-fixed=false",
    "show-favorites=false",
    "show-running=true",
    "favorite-apps=@as []",
    "bottom-bar-style='stage-capsule'",
    "extend-height=false",
    "show-home=false",
    "button-layout=':minimize,maximize,close'",
    "center-new-windows=true",
    "folder-children=['System', 'Utilities', 'Media']",
    "report-technical-problems=false",
):
    assert expected_dconf in dconf_txt, f"Missing expected dconf setting: {expected_dconf}"
nido_menu_js_txt = (root / "packages/nido-desktop-settings/files/usr/share/gnome-shell/extensions/nido-shell@nidoholdings.com/nidoMenu.js").read_text(encoding="utf-8")
for _req_tile in ("NidoHub", "NidoOffice", "firefox.desktop", "org.gnome.Nautilus.desktop"):
    assert _req_tile in nido_menu_js_txt, f"Top-left Nido Menu missing core tile: {_req_tile}"
for _no_mail in ("co.hyprlab.Hylki.desktop", "org.gnome.Geary.desktop", "'Email'"):
    assert _no_mail not in nido_menu_js_txt, f"Top-left Nido Menu must not expose default Email tile ({_no_mail})"

# Verify PackageKit APT/D-Bus hooks are diverted wherever packagekit.service is masked
for pk_file in (
    root / "iso-builder/config/hooks/live/0110-nido-minimal-prune.hook.chroot",
    root / "packages/nido-desktop-settings/DEBIAN/postinst",
):
    pk_txt = pk_file.read_text(encoding="utf-8")
    assert "/usr/share/dbus-1/system-services/org.freedesktop.PackageKit.service" in pk_txt, f"Missing PackageKit D-Bus divert in {pk_file}"
    assert "/etc/apt/apt.conf.d/20packagekit" in pk_txt, f"Missing 20packagekit divert in {pk_file}"

# Verify real catalog.json hides x86_64-only apps on arm64/aarch64 while preserving arm64 apps
# Isolate from host dpkg/flatpak/webapp state (CI runners pre-install google-chrome-stable & microsoft-edge-stable)
sys.dont_write_bytecode = True
sys.path.insert(0, str(root / "packages/nido-hub/files/usr/lib/nido-hub"))
from app_store import NidoAppStore
real_cat = root / "packages/nido-desktop-settings/files/etc/nido-hub/catalog.json"
real_vendors = root / "packages/nido-hub/files/usr/share/nido-hub/vendors.json"
_arm64_store = NidoAppStore(real_cat, real_vendors, host_arch="aarch64")
_amd64_store = NidoAppStore(real_cat, real_vendors, host_arch="amd64")
for _st in (_arm64_store, _amd64_store):
    _st.is_deb_installed = lambda _pkg: False
    _st.is_flatpak_installed = lambda _app: False
    _st.is_webapp_installed = lambda _wid: False
arm64_ids = {it["id"] for it in _arm64_store.load_catalog_entries(include_arch_probe=False)}
amd64_ids = {it["id"] for it in _amd64_store.load_catalog_entries(include_arch_probe=False)}
for x86_only in ("google-chrome", "microsoft-edge", "zoom-flatpak", "spotify-flatpak"):
    assert x86_only not in arm64_ids, f"{x86_only} must not be displayed on arm64/aarch64"
    assert x86_only in amd64_ids, f"{x86_only} should remain available on amd64"
for arm64_ok in ("core", "office-cli", "sen-viet", "nidobox", "browser-companion", "firefox-deb", "hylki", "kiri", "telegram-flatpak", "zalo-web", "teams-web", "rustdesk-flatpak", "tailscale", "nido-fleet-agent"):
    assert arm64_ok in arm64_ids, f"{arm64_ok} should be displayed on arm64"
    assert arm64_ok in amd64_ids, f"{arm64_ok} should be displayed on amd64"
for removed_app in ("docker-ce", "nidocut", "nidoagent-desktop", "brave-browser", "vscode", "dev-essentials", "vlc", "gimp", "obs-studio", "gnome-tweaks", "discord-flatpak", "blender-flatpak"):
    assert removed_app not in amd64_ids and removed_app not in arm64_ids, f"Removed/APT-only app {removed_app} must not appear in curated Hub catalog"

import re as _re
_vn_re = _re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđÀÁẠẢÃÂẦẤẬẨẪĂẰẮẶẲẴÈÉẸẺẼÊỀẾỆỂỄÌÍỊỈĨÒÓỌỎÕÔỒỐỘỔỖƠỜỚỢỞỠÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐ]")
_raw_cat = json.loads(real_cat.read_text(encoding="utf-8"))
for _sec in ("editions", "apps"):
    for _entry in _raw_cat.get(_sec, []):
        _den = str(_entry.get("descriptionEn") or "").strip()
        assert _den and not _vn_re.search(_den), f"Missing or Vietnamese descriptionEn on catalog {_sec} entry {_entry.get('id')}: {_den!r}"
_apps_by_id = {e["id"]: e for e in _raw_cat.get("apps", [])}
assert _apps_by_id["kiri"]["source"] == "direct-deb", _apps_by_id["kiri"]
assert _apps_by_id["kiri"]["homepageUrl"] == "https://runkiri.com/linux/", _apps_by_id["kiri"]
assert "tự động bảo vệ, không gỡ bỏ" not in (root / "packages/nido-hub/files/usr/lib/nido-hub/app.py").read_text(encoding="utf-8")
assert "tự động bảo vệ, không thể gỡ bỏ" not in (root / "packages/nido-hub/files/usr/lib/nido-hub/i18n.py").read_text(encoding="utf-8")
for _opt_nido in ("nidocut", "nidoagent-desktop"):
    assert _opt_nido not in _apps_by_id, f"APT-only app {_opt_nido} must NOT be promoted in catalog.json"
assert not any(e.get("recommended") for e in _raw_cat.get("apps", [])), "No app should be promoted under Hub recommended section"
subprocess.run(["python3", str(root / "packages/nido-desktop-settings/files/usr/bin/nido-update-check"), "--self-test"], check=True)

unit_txt = (root / "packages/nido-desktop-settings/files/usr/lib/systemd/system/nido-installer-fonts.service").read_text(encoding="utf-8")
assert "ConditionPathExists=/snap/ubuntu-desktop-bootstrap" in unit_txt, "nido-installer-fonts.service must key off /snap/ubuntu-desktop-bootstrap, not boot=casper"
assert "ConditionKernelCommandLine=boot=casper" not in unit_txt

for svg_name in ("nidoos-logo-light.svg", "nidoos-logo-dark.svg"):
    svg_txt = (root / "packages/nido-desktop-settings/stage/usr/share/desktop-provision/images" / svg_name).read_text(encoding="utf-8")
    assert "<text" not in svg_txt, f"{svg_name} must use pure vector paths (no <text> for flutter_svg)"

gdm_txt = (root / "packages/nido-desktop-settings/files/etc/dconf/db/gdm.d/01-nidoos-logo").read_text(encoding="utf-8")
assert "accent-color='teal'" in gdm_txt and "logo=''" in gdm_txt and "nidoos-logo.png" not in gdm_txt, gdm_txt

wl_txt = (root / "packages/nido-desktop-settings/files/usr/share/desktop-provision/whitelabel.yaml").read_text(encoding="utf-8")
for wl_tok in ('accent-color: "#0D9488"', 'nidoos-logo-dark.svg', 'nidoos-logo-light.svg', 'nidoos-storage-icon.svg', 'source-selection:', 'autoinstall:', 'accessibility:'):
    assert wl_tok in wl_txt, f"Missing expected whitelabel token: {wl_tok}"

dconf_txt = (root / "packages/nido-desktop-settings/files/etc/dconf/db/local.d/00-ubuntu-nido-settings").read_text(encoding="utf-8")
import configparser as _cp
_dconf = _cp.ConfigParser()
_dconf.read_string(dconf_txt)
_fav_apps = _dconf.get("org/gnome/shell", "favorite-apps").strip()
assert _fav_apps == "@as []", (
    f"00-ubuntu-nido-settings must keep default bottom bar unpinned (favorite-apps=@as []): {_fav_apps}"
)
_sys_folder_apps = _dconf.get("org/gnome/desktop/app-folders/folders/System", "apps")
assert "org.gnome.Ptyxis.desktop" in _sys_folder_apps and "org.gnome.Terminal.desktop" in _sys_folder_apps, (
    f"System app folder must retain both Ptyxis and Terminal: {_sys_folder_apps}"
)
for _fld, _dir_file in (
    ("System", "NidoOS-System.directory"),
    ("Utilities", "NidoOS-Utilities.directory"),
    ("Media", "NidoOS-Media.directory"),
):
    _sec = f"org/gnome/desktop/app-folders/folders/{_fld}"
    assert _dconf.get(_sec, "name").strip("'\"") == _dir_file, f"{_sec} name must be {_dir_file}"
    assert _dconf.get(_sec, "translate").strip() == "true", f"{_sec} must set translate=true"
pkgs_txt = (root / "iso-builder/config/packages.txt").read_text(encoding="utf-8")
assert "gnome-terminal" not in pkgs_txt.splitlines(), "packages.txt must not force-install legacy gnome-terminal"
for req_codec in ("gstreamer1.0-libav", "gstreamer1.0-plugins-good", "gstreamer1.0-plugins-ugly"):
    assert req_codec in pkgs_txt.splitlines(), f"packages.txt must pre-install codec package {req_codec}"
biv_txt = (root / "scripts/build_installer_vi.sh").read_text(encoding="utf-8")
assert "ubuntu('NidoOS')," in biv_txt and '"brandName"' in biv_txt, "build_installer_vi.sh must patch ubuntu_flavor to NidoOS and stamp brandName"
assert "skipCodecsAndDrivers" in biv_txt and "model.setInstallCodecs(false)" in biv_txt, "build_installer_vi.sh must skip CodecsAndDriversPage cleanly"
aa_helper = (root / "packages/nido-hub/files/etc/apparmor.d/nido-pkg-helper").read_text(encoding="utf-8")
assert "/usr/libexec/nido-hub/ r," in aa_helper, "AppArmor profile for nido-pkg-helper must permit /usr/libexec/nido-hub/ r"
assert "/usr/bin/apt-mark PUx," in aa_helper, "AppArmor profile for nido-pkg-helper must permit /usr/bin/apt-mark PUx"
assert "/usr/bin/ubuntu-drivers PUx," in aa_helper, "AppArmor profile for nido-pkg-helper must permit /usr/bin/ubuntu-drivers PUx"
assert "/usr/bin/nido-fleet PUx," in aa_helper, "AppArmor profile for nido-pkg-helper must permit /usr/bin/nido-fleet PUx"
for _aa_post in (
    root / "packages/nido-hub/DEBIAN/postinst",
    root / "packages/nidoai-gateway/DEBIAN/postinst",
    root / "packages/nidooffice-desktop/files/usr/lib/nidooffice-desktop/install-runtime.sh",
    root / "packages/nidoagent-desktop/files/usr/lib/nidoagent-desktop/install-runtime.sh",
):
    _aa_txt = _aa_post.read_text(encoding="utf-8")
    assert "apparmor_parser -r -T -W" in _aa_txt, f"{_aa_post} must force fresh AppArmor cache rebuild with -r -T -W"
dr_res = subprocess.run(
    [sys.executable, str(root / "packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper"), "--dry-run", "install-hardware-drivers"],
    check=True,
    capture_output=True,
    text=True,
)
assert "Dry-run OK: install-hardware-drivers" in dr_res.stdout, f"Unexpected driver helper dry-run output: {dr_res.stdout}"
fe_res = subprocess.run(
    [sys.executable, str(root / "packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper"), "--dry-run", "fleet-enroll", "--payload-stdin"],
    input='{"server":"https://fleet.school.local","token":"tok_demo_123"}',
    check=True,
    capture_output=True,
    text=True,
)
assert "Dry-run OK: fleet-enroll https://fleet.school.local" in fe_res.stdout, fe_res.stdout
for _fsub in ("fleet-sync", "fleet-unenroll"):
    _fres = subprocess.run(
        [sys.executable, str(root / "packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper"), "--dry-run", _fsub],
        check=True,
        capture_output=True,
        text=True,
    )
    assert f"Dry-run OK: {_fsub}" in _fres.stdout, _fres.stdout
import importlib.machinery, importlib.util
_helper_path = str(root / "packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper")
_loader = importlib.machinery.SourceFileLoader("nido_pkg_helper_test", _helper_path)
_spec = importlib.util.spec_from_loader("nido_pkg_helper_test", _loader)
_helper_mod = importlib.util.module_from_spec(_spec)
_loader.exec_module(_helper_mod)
assert _helper_mod.validate_local_deb_policy("demo-app", "arm64", "arm64", "Inst demo-app (1.0)\n") == []
for _bad_args, _exp in (
    (("demo-app", "amd64", "arm64", ""), "không tương thích"),
    (("systemd", "arm64", "arm64", ""), "thành phần hệ thống NidoOS"),
    (("bad-app", "arm64", "arm64", "Remv gnome-shell [50.0]\nRemv nido-desktop [0.2.9]\n"), "gnome-shell"),
):
    try:
        _helper_mod.validate_local_deb_policy(*_bad_args)
    except ValueError as _exc:
        assert _exp in str(_exc), f"Expected {_exp!r} in {_exc}"
    else:
        raise AssertionError(f"Expected ValueError for {_bad_args}")
for _prot_pkg in ("nido-desktop-settings", "nido-hub", "nido-desktop"):
    assert "Protected: yes" in (root / f"packages/{_prot_pkg}/DEBIAN/control").read_text(encoding="utf-8"), f"{_prot_pkg} DEBIAN/control missing Protected: yes"

# Verify installer icon branding & installation speed fixes across hooks, cleanup, and build.sh
ply_hook = (root / "iso-builder/config/hooks/live/0900-nido-plymouth.hook.chroot").read_text(encoding="utf-8")
assert "ubiquity.svg" in ply_hook and "apps/ubiquity.png" in ply_hook, "0900-nido-plymouth must replace Yaru ubiquity installer icons"
nf_hook = (root / "iso-builder/config/hooks/live/0120-nido-native-first.hook.chroot").read_text(encoding="utf-8")
assert "/usr/share/ubuntu-nido/51nidoos-unattended-upgrades.conf" in nf_hook, "0120 hook must stage security-only unattended-upgrades template"
assert "rm -f /etc/apt/apt.conf.d/51nidoos-unattended-upgrades" in nf_hook, "0120 hook must keep active unattended-upgrades deferred during ISO install"
assert "-updates" not in nf_hook.split("51nidoos-unattended-upgrades.conf", 1)[1].split("UNATT", 2)[1], "51nidoos-unattended-upgrades template must stay security-only (no -updates)"
nf_cleanup = (root / "packages/nido-desktop/files/usr/libexec/ubuntu-nido/native-first-cleanup").read_text(encoding="utf-8")
assert "51nidoos-unattended-upgrades.conf" in nf_cleanup and "/etc/apt/apt.conf.d/51nidoos-unattended-upgrades" in nf_cleanup, "native-first-cleanup must activate security-only unattended-upgrades on first boot"
build_sh_txt = (root / "iso-builder/build.sh").read_text(encoding="utf-8")
assert 'SQUASHFS_COMP="xz"' not in build_sh_txt and "-Xcompression-level 15" in build_sh_txt, "Release ISO must use fast-decompress zstd instead of slow xz"
repack_sh_txt = (root / "iso-builder/scripts/repack.sh").read_text(encoding="utf-8")
assert "Icon=nidoos-logo" in repack_sh_txt and 'du -sxb "$WORK_DIR/squashfs"' in repack_sh_txt and '--size-bytes "$root_bytes"' in repack_sh_txt, "repack.sh must brand installer icon and pass apparent root_bytes to install-sources.yaml"

# Functional test: nido-welcome Live shortcut branding replaces Icon=ubiquity -> Icon=nidoos-logo
with tempfile.TemporaryDirectory(prefix="nido-welcome-test-") as wtd:
    wroot = Path(wtd)
    (wroot / "Desktop").mkdir()
    desk_file = wroot / "Desktop" / "ubuntu-desktop-bootstrap_ubuntu-desktop-bootstrap.desktop"
    snap_file = wroot / "snap-installer.desktop"
    sample_desk = "[Desktop Entry]\nType=Application\nName=Install RELEASE\nComment=Install this system permanently to your hard disk\nExec=ubuntu-desktop-bootstrap\nIcon=ubiquity\n"
    desk_file.write_text(sample_desk, encoding="utf-8")
    snap_file.write_text(sample_desk, encoding="utf-8")
    w_env = dict(
        os.environ,
        HOME=str(wroot),
        XDG_CONFIG_HOME=str(wroot / ".config"),
        XDG_DATA_HOME=str(wroot / ".local/share"),
        DISPLAY=":99",
        NIDO_TEST_LIVE_SESSION="1",
        NIDO_SNAP_INSTALLER_DESKTOP=str(snap_file),
    )
    subprocess.run(["bash", str(root / "packages/nido-desktop-settings/files/usr/local/bin/nido-welcome")], env=w_env, check=True)
    for out_d in (desk_file, wroot / ".local/share/applications/ubuntu-desktop-bootstrap_ubuntu-desktop-bootstrap.desktop"):
        txt_d = out_d.read_text(encoding="utf-8")
        assert "Icon=nidoos-logo\n" in txt_d and "Icon=ubiquity" not in txt_d, f"{out_d} still has Ubuntu icon:\n{txt_d}"
        assert "Name=Install NidoOS\n" in txt_d and "Name[vi]=Cài đặt NidoOS\n" in txt_d, f"{out_d} missing NidoOS name:\n{txt_d}"

ime_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/ensure-vietnamese-ime"
subprocess.run([sys.executable, str(ime_script), "--self-test"], check=True)

gschema_override = (root / "packages/nido-desktop-settings/files/usr/share/glib-2.0/schemas/90_nidoos-input-sources.gschema.override").read_text(encoding="utf-8")
for expected_gs in (
    "[org.gnome.desktop.input-sources]",
    "sources=[('ibus', 'nido-vielotus'), ('ibus', 'nido-vielotus-vni'), ('xkb', 'us')]",
    "mru-sources=[('ibus', 'nido-vielotus'), ('xkb', 'us'), ('ibus', 'nido-vielotus-vni')]",
    "per-window=false",
    "show-all-sources=true",
):
    assert expected_gs in gschema_override, f"Missing expected gschema override line: {expected_gs}"

ime_xml_path = root / "packages/nido-ime-bridge/files/usr/share/ibus/component/nido-vielotus.xml"
assert ime_xml_path.is_file(), "Missing nido-vielotus.xml IBus component"
ime_xml_txt = ime_xml_path.read_text(encoding="utf-8")
ET.fromstring(ime_xml_txt)
for expected_ime_tok in (
    "<exec>/usr/lib/ibus/nido-ibus-vielotus --ibus</exec>",
    "<name>nido-vielotus</name>",
    "<name>nido-vielotus-vni</name>",
    "<longname>SenBoard Global Keyboard (Telex)</longname>",
    "<longname>SenBoard Global Keyboard (VNI)</longname>",
    "<symbol>🇻🇳T</symbol>",
    "<symbol>🇻🇳V</symbol>",
    "<rank>100</rank>",
    "<setup>/usr/bin/vielotus-settings</setup>",
):
    assert expected_ime_tok in ime_xml_txt, f"Missing {expected_ime_tok!r} in nido-vielotus.xml"

ime_c_src = (root / "packages/nido-ime-bridge/src/nido-ibus-vielotus.c").read_text(encoding="utf-8")
for forbidden_preedit in (
    "ibus_engine_update_preedit_text",
    "ibus_engine_update_preedit_text_with_mode",
    "ibus_engine_show_preedit_text",
):
    assert forbidden_preedit not in ime_c_src, f"Zero-underline bridge must never call {forbidden_preedit}"
assert "libVieLotusCAPI.so.0" in ime_c_src and "dlopen(" in ime_c_src, "nido-ibus-vielotus must dlopen libVieLotusCAPI.so.0"
for req_ime_guard in (
    "eng_class->set_surrounding_text = engine_set_surrounding_text;",
    "sur_guard_on_update",
    "sur_guard_before_key",
    "core_arm_post_commit",
    "Post-commit BS rehydrate tone",
    "core_try_adopt_surrounding_modifier",
    "vl_presentation_rules_resolve",
    "vl_dev_code_on_backtick",
    "vl_ui_is_english",
    "vl_is_numpad_digit_keysym",
    "NIDO_TIER1_PROBE_TTL_US",
    "FOCUS_OUT",
    "NidoSurCache",
    "sur_cache_set",
    "uinput_map_keyval_to_evdev",
    "nido_compute_uinput_post_barrier_ms",
    "org.vielotus.inputmethod.lab-traces-",
    "nido_lab_is_protected_client",
    "nido_lab_is_generic_client_tag",
    "nido_purpose_is_sensitive",
    "nido_lab_write_event_ex",
    "NIDO_TRANSIENT_SINK_WIPE_WINDOW_US",
    "transient_sink",
    "SUR_SINK",
    "vielotus_set_typing_language",
    "vielotus_set_latin_auto_accent",
    "vielotus_has_latin_pending_undo",
    "vl_supported_clipboard_modes",
    "vl_input_mode_symbol",
    "\"InputMode\"",
    "ibus_property_set_symbol",
    "g_file_monitor_directory",
):
    assert req_ime_guard in ime_c_src, f"nido-ibus-vielotus.c missing regression guard: {req_ime_guard}"
nido_vl_settings = root / "packages/nido-ime-bridge/files/usr/bin/nido-vielotus-settings"
assert nido_vl_settings.is_file(), "Missing NidoOS-customized nido-vielotus-settings UI"
subprocess.run(["bash", "-n", str(nido_vl_settings)], check=True)
nido_vl_txt = nido_vl_settings.read_text(encoding="utf-8")
for req_ui_tok in (
    "v2.0.11",
    "nido-vielotus",
    "nido-vielotus-vni",
    "NIDO_BS_BACKEND",
    "NIDO_BS_DELAY_US",
    "Be Vietnam Pro",
    "#2DD4BF",
    "NIDO_BRIDGE_ACTIVE",
    "atomic_write_profile",
    "vielotus.bak",
    "dual-daemon",
    "im-config",
):
    assert req_ui_tok in nido_vl_txt, f"nido-vielotus-settings missing NidoOS customization token: {req_ui_tok}"
assert '"unikey", "ibus-unikey", "nido-vielotus"' not in nido_vl_txt, "nido-vielotus must never be flagged as competing IME on NidoOS"
nido_vl_postinst = (root / "packages/nido-ime-bridge/DEBIAN/postinst").read_text(encoding="utf-8")
nido_vl_postrm = (root / "packages/nido-ime-bridge/DEBIAN/postrm").read_text(encoding="utf-8")
assert "dpkg-divert --package nido-ime-bridge --add" in nido_vl_postinst, "postinst must dpkg-divert vielotus-settings"
assert "dpkg-divert --package nido-ime-bridge --remove" in nido_vl_postrm, "postrm must clean up vielotus-settings diversion"

hook_0100_txt = (root / "iso-builder/config/hooks/live/0100-nido-gnome-setup.hook.chroot").read_text(encoding="utf-8")
hook_0110_txt = (root / "iso-builder/config/hooks/live/0110-nido-minimal-prune.hook.chroot").read_text(encoding="utf-8")
settings_postinst_txt = (root / "packages/nido-desktop-settings/DEBIAN/postinst").read_text(encoding="utf-8")
assert "os-release.ubuntu" in hook_0100_txt and "lsb-release.ubuntu" in hook_0100_txt, "0100 hook must dpkg-divert os-release and lsb-release"
assert "if [ -f /etc/nido-release ]; then" in settings_postinst_txt, "nido-desktop-settings postinst must guard os-release diversion with /etc/nido-release"
assert "os-release.ubuntu" in settings_postinst_txt and "lsb-release.ubuntu" in settings_postinst_txt, "nido-desktop-settings postinst must dpkg-divert os-release and lsb-release"
assert "org.gnome.Evolution-alarm-notify.desktop" in hook_0110_txt, "0110 hook must divert unconditional Evolution alarm autostart (replaced by conditional launcher)"
assert "org.gnome.Evolution-alarm-notify.desktop.nido-disabled" in settings_postinst_txt and "dpkg-divert --local --rename" in settings_postinst_txt, "nido-desktop-settings postinst must divert unconditional Evolution alarm-notify"
for _ua_unit in ("ubuntu-advantage.service", "ua-timer.timer", "ua-reboot-cmds.service", "apport-autoreport.timer", "motd-news.timer"):
    assert _ua_unit in hook_0110_txt, f"0110 hook must mask {_ua_unit}"
    assert _ua_unit in settings_postinst_txt, f"nido-desktop-settings postinst must mask {_ua_unit}"
assert settings_postinst_txt.index("systemctl stop") < settings_postinst_txt.index('ln -snf /dev/null "/etc/systemd/system/${sys_unit}"'), "nido-desktop-settings postinst must stop active timers/services BEFORE masking so daemon-reload never leaves motd-news.timer failed"
assert "systemctl reset-failed" in settings_postinst_txt, "nido-desktop-settings postinst must reset-failed masked units after daemon-reload"
customize_sh_txt = (root / "iso-builder/scripts/customize.sh").read_text(encoding="utf-8")
assert "test ! -e /etc/xdg/autostart/org.gnome.Evolution-alarm-notify.desktop" in customize_sh_txt, "customize.sh must assert org.gnome.Evolution-alarm-notify.desktop is diverted/absent"
assert "test -f /etc/xdg/autostart/nido-evolution-alarm-notify.desktop" in customize_sh_txt, "customize.sh must assert conditional nido-evolution-alarm-notify.desktop is installed"
assert "snapd-socket-only-v2" in settings_postinst_txt and "gnome-.*|gtk-common-themes|mesa-.*" in settings_postinst_txt and "systemctl disable --now snapd.service snapd.seeded.service" in settings_postinst_txt, "nido-desktop-settings postinst must migrate zero-user-snap installs (matching gnome-46-2404 & mesa-2404) to snapd socket-only"
cleanup_script_txt = (root / "packages/nido-desktop/files/usr/libexec/ubuntu-nido/native-first-cleanup").read_text(encoding="utf-8")
assert "gnome-.*|gtk-common-themes|mesa-.*" in cleanup_script_txt, "native-first-cleanup snap regex must match versioned gnome-* and mesa-* base snaps"
snap_awk_filter = r'NR>1 && $1 !~ /^(bare|core[0-9]*|snapd|gnome-.*|gtk-common-themes|mesa-.*|firmware-updater|prompting-client)$/ {print $1}'
base_snaps_sample = "Name Version Rev\nbare 1.0 5\ncore24 2026 1\ngnome-46-2404 0 1\ngtk-common-themes 0 1\nmesa-2404 25 1\nprompting-client 0 1\nsnapd 2.75 1\n"
res_base = subprocess.run(["awk", snap_awk_filter], input=base_snaps_sample, text=True, capture_output=True, check=True)
assert res_base.stdout.strip() == "", f"Base-only snaps must produce empty user snaps, got: {res_base.stdout!r}"
res_user = subprocess.run(["awk", snap_awk_filter], input=base_snaps_sample + "spotify 1.2 9\n", text=True, capture_output=True, check=True)
assert res_user.stdout.strip() == "spotify", f"Expected user snap 'spotify', got: {res_user.stdout!r}"
evo_alarm_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/evolution-alarm-if-configured"
subprocess.run(["bash", str(evo_alarm_script), "--self-test"], check=True)
hylki_svc_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/hylki-mcp-service"
subprocess.run(["bash", str(hylki_svc_script), "--self-test"], check=True)
subprocess.run(["bash", str(root / "scripts/build_ime_bridge.sh"), "--dry-run"], check=True)
subprocess.run(["bash", str(root / "scripts/build_installer_vi.sh"), "--dry-run"], check=True)

bind_fonts_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/bind-installer-fonts"
subprocess.run(["bash", str(bind_fonts_script), "--self-test"], check=True)

tray_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nidobox-tray"
subprocess.run([sys.executable, str(tray_script), "--self-test"], check=True)
doctor_script = root / "packages/nido-desktop-settings/files/usr/bin/nido-doctor"
subprocess.run([sys.executable, str(doctor_script), "--self-test"], check=True)
assert "--hw-audit" in doctor_script.read_text(encoding="utf-8"), "nido-doctor must support --hw-audit"
nv_modprobe = root / "packages/nido-desktop-settings/files/etc/modprobe.d/60-nidoos-nvidia-wayland.conf"
assert nv_modprobe.is_file() and "NVreg_PreserveVideoMemoryAllocations=1" in nv_modprobe.read_text(encoding="utf-8"), "Missing NVIDIA Wayland suspend safeguard"
assert "nvidia-suspend.service" in settings_postinst_txt, "nido-desktop-settings postinst must auto-enable nvidia-suspend/resume services when installed"
nidooffice_launcher = root / "packages/nidooffice-desktop/files/usr/bin/nidooffice-desktop"
nidooffice_txt = nidooffice_launcher.read_text(encoding="utf-8")
assert "_nido_is_software_gpu_vm" in nidooffice_txt and "--disable-gpu" in nidooffice_txt, "nidooffice-desktop must keep VM software-GPU --disable-gpu guard"
sec_verify_script = root / "packages/nido-desktop-settings/files/usr/bin/nido-security-verify"
subprocess.run([sys.executable, str(sec_verify_script), "--self-test"], check=True)
netplan_fix_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/fix-offline-netplan"
subprocess.run([sys.executable, str(netplan_fix_script), "--self-test"], check=True)
subprocess.run([sys.executable, "-m", "unittest", str(root / "tests/test_fix_offline_netplan.py")], check=True)
subprocess.run([sys.executable, str(root / "scripts/manage_apt_snapshot.py"), "--self-test"], check=True)
fw_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/configure-firewall"
subprocess.run(["bash", str(fw_script), "--self-test"], check=True)
subprocess.run([sys.executable, str(root / "scripts/harden_dist.py"), "--self-test"], check=True)
subprocess.run(["node", str(root / "scripts/harden_js.mjs"), "--self-test"], check=True)
subprocess.run(["bash", str(root / "scripts/native-build/build_native_debs.sh"), "--dry-run"], check=True)
vm_gsk_script = root / "packages/nido-desktop-settings/files/usr/lib/systemd/user-environment-generators/60-nido-vm-gsk"
subprocess.run(["bash", str(vm_gsk_script), "--self-test"], check=True)
host_bridge_script = root / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-host-bridge"
subprocess.run(["bash", str(host_bridge_script), "--self-test"], check=True)
app_contract_gen = root / "packages/nido-desktop-settings/files/usr/lib/systemd/user-environment-generators/65-nido-app-contract"
subprocess.run(["bash", str(app_contract_gen), "--self-test"], check=True)
subprocess.run([sys.executable, str(root / "scripts/validate_app_adapters.py"), "--self-test"], check=True)
subprocess.run([sys.executable, str(root / "scripts/validate_app_adapters.py")], check=True)

# Verify nido-welcome suppresses NidoHub & nidoagent cold-start during Live ISO and stamps installed skills sync
gw_unit_txt = (root / "packages/nidoai-gateway/files/usr/lib/systemd/user/nidoai-gateway.service").read_text(encoding="utf-8")
assert "ConditionPathExists=%h/.config/ubuntu-nido/ai-policy.json" in gw_unit_txt, "nidoai-gateway.service must wait for ai-policy.json"
assert "After=dbus.socket gnome-keyring-daemon.service" in gw_unit_txt, "nidoai-gateway.service must order after dbus & gnome-keyring"
for req_gw_opt in ("NIDOAI_IDLE_TIMEOUT_MS=1800000", "MemoryHigh=256M", "MemoryMax=512M", "OOMScoreAdjust=300", "Also=nidoai-gateway.socket"):
    assert req_gw_opt in gw_unit_txt, f"nidoai-gateway.service missing {req_gw_opt}"
path_dedup_sh = root / "packages/nido-desktop-settings/files/etc/profile.d/66-nido-path-dedup.sh"
dedup_out = subprocess.run(
    ["sh", "-c", f'PATH="/a:/b:/a:/c:/b:/a"; . "{path_dedup_sh}"; printf "%s" "$PATH"'],
    capture_output=True, text=True, check=True,
).stdout
assert dedup_out == "/a:/b:/c", f"66-nido-path-dedup.sh failed deduplication: {dedup_out!r}"
for bad_user_opt in ("PrivateTmp=", "ProtectKernelTunables=", "ProtectKernelModules=", "ProtectControlGroups="):
    assert bad_user_opt not in gw_unit_txt, f"Unprivileged user unit nidoai-gateway.service must not set root-only {bad_user_opt}"
gw_sock_txt = (root / "packages/nidoai-gateway/files/usr/lib/systemd/user/nidoai-gateway.socket").read_text(encoding="utf-8")
for req_sock_opt in ("ListenStream=127.0.0.1:18090", "ListenStream=%t/nidoai-gateway.sock", "SocketMode=0600", "WantedBy=sockets.target"):
    assert req_sock_opt in gw_sock_txt, f"nidoai-gateway.socket missing {req_sock_opt}"
gw_postinst_txt = (root / "packages/nidoai-gateway/DEBIAN/postinst").read_text(encoding="utf-8")
assert "sockets.target.wants/nidoai-gateway.socket" in gw_postinst_txt and "rm -f /etc/systemd/user/default.target.wants/nidoai-gateway.service" in gw_postinst_txt, "nidoai-gateway postinst must enable socket activation and clean eager service wants"
mem_sysctl_txt = (root / "packages/nido-desktop-settings/files/etc/sysctl.d/91-nidoos-memory.conf").read_text(encoding="utf-8")
for req_mem_opt in (
    "vm.swappiness = 100",
    "vm.page-cluster = 0",
    "vm.watermark_boost_factor = 0",
    "vm.watermark_scale_factor = 125",
    "vm.dirty_ratio = 10",
    "vm.dirty_background_ratio = 5",
    "vm.vfs_cache_pressure = 50",
):
    assert req_mem_opt in mem_sysctl_txt, f"91-nidoos-memory.conf missing {req_mem_opt}"
assert "vm.min_free_kbytes" not in mem_sysctl_txt, "91-nidoos-memory.conf must not hardcode vm.min_free_kbytes"
eoom_dropin = (root / "packages/nido-desktop-settings/files/usr/lib/systemd/system/earlyoom.service.d/10-nidoos.conf").read_text(encoding="utf-8")
for req_eoom in ("ExecStart=\n", "/usr/bin/earlyoom", "-m 5 -s 5", "--avoid", "gnome-shell", "--prefer", "ollama"):
    assert req_eoom in eoom_dropin, f"earlyoom drop-in missing {req_eoom}"
oomd_cfg_dropin = (root / "packages/nido-desktop-settings/files/usr/lib/systemd/oomd.conf.d/50-nidoos.conf").read_text(encoding="utf-8")
for req_oomd in ("[OOM]", "DefaultMemoryPressureLimit=80%", "DefaultMemoryPressureDurationSec=45s"):
    assert req_oomd in oomd_cfg_dropin, f"oomd.conf.d/50-nidoos.conf missing {req_oomd}"
oomd_usr_dropin = (root / "packages/nido-desktop-settings/files/usr/lib/systemd/system/user@.service.d/50-nidoos-oomd.conf").read_text(encoding="utf-8")
for req_uoomd in ("[Service]", "ManagedOOMMemoryPressure=kill", "ManagedOOMMemoryPressureLimit=80%"):
    assert req_uoomd in oomd_usr_dropin, f"user@.service.d/50-nidoos-oomd.conf missing {req_uoomd}"
zram_dropin = (root / "packages/nido-desktop-settings/files/usr/lib/systemd/zram-generator.conf.d/50-nidoos.conf").read_text(encoding="utf-8")
for req_zram in ("zram-size = min(ram / 2, 8192)", "compression-algorithm = zstd", "swap-priority = 100"):
    assert req_zram in zram_dropin, f"zram drop-in missing {req_zram}"
io_udev = (root / "packages/nido-desktop-settings/files/etc/udev/rules.d/60-nido-io-scheduler.rules").read_text(encoding="utf-8")
for req_io in ('ENV{DEVTYPE}=="disk"', 'ATTR{queue/scheduler}="none"', 'ATTR{queue/scheduler}="mq-deadline"', 'ATTR{queue/scheduler}="bfq"'):
    assert req_io in io_udev, f"60-nido-io-scheduler.rules missing {req_io}"
grub_cfg = (root / "packages/nido-desktop-settings/files/etc/default/grub.d/60-nidoos.cfg").read_text(encoding="utf-8")
assert "nowatchdog" in grub_cfg and "nvme_core.default_ps_max_latency_us=0" in grub_cfg and "nosmt" not in grub_cfg and "mitigations=off" not in grub_cfg, f"Unexpected grub.d config: {grub_cfg}"
assert "snapd-seed-clean-v1" in settings_postinst_txt, "nido-desktop-settings postinst must include snapd-seed-clean-v1 cleanup"
j_conf = (root / "packages/nido-desktop-settings/files/usr/lib/systemd/journald.conf.d/10-nidoos.conf").read_text(encoding="utf-8")
assert "SystemMaxUse=50M" in j_conf, "Missing SystemMaxUse=50M in 10-nidoos.conf"
subprocess.run(["sh", "-n", str(root / "packages/nido-desktop-settings/files/etc/default/grub.d/60-nidoos.cfg")], check=True)
kdump_guard_path = root / "packages/nido-desktop-settings/files/etc/default/grub.d/zz-nidoos-kdump-guard.cfg"
kdump_guard_txt = kdump_guard_path.read_text(encoding="utf-8")
assert kdump_guard_path.name > "kdump-tools.cfg", "kdump guard drop-in must sort lexically AFTER kdump-tools.cfg"
assert "USE_KDUMP" in kdump_guard_txt and "crashkernel=" in kdump_guard_txt, "zz-nidoos-kdump-guard.cfg missing USE_KDUMP/crashkernel guard"
subprocess.run(["sh", "-n", str(kdump_guard_path)], check=True)
with tempfile.TemporaryDirectory() as td_kd:
    td_p = Path(td_kd)
    fake_kd = td_p / "kdump-tools"
    patched_guard = td_p / "zz-guard.cfg"
    patched_guard.write_text(kdump_guard_txt.replace("/etc/default/kdump-tools", str(fake_kd)), encoding="utf-8")
    fake_kd.write_text("USE_KDUMP=0\n", encoding="utf-8")
    out_off = subprocess.run(
        ["sh", "-c", f'GRUB_CMDLINE_LINUX_DEFAULT="quiet splash nowatchdog crashkernel=2G-4G:320M,4G-32G:512M"; . "{patched_guard}"; printf "%s" "$GRUB_CMDLINE_LINUX_DEFAULT"'],
        check=True, capture_output=True, text=True,
    ).stdout
    assert out_off == "quiet splash nowatchdog", f"USE_KDUMP=0 must strip crashkernel=: got {out_off!r}"
    fake_kd.write_text("USE_KDUMP=1\n", encoding="utf-8")
    out_on = subprocess.run(
        ["sh", "-c", f'GRUB_CMDLINE_LINUX_DEFAULT="quiet splash nowatchdog crashkernel=2G-4G:320M,4G-32G:512M"; . "{patched_guard}"; printf "%s" "$GRUB_CMDLINE_LINUX_DEFAULT"'],
        check=True, capture_output=True, text=True,
    ).stdout
    assert "crashkernel=2G-4G:320M,4G-32G:512M" in out_on, f"USE_KDUMP=1 must preserve crashkernel=: got {out_on!r}"
settings_postinst_txt = (root / "packages/nido-desktop-settings/DEBIAN/postinst").read_text(encoding="utf-8")
assert "kdump-default-off-v1" in settings_postinst_txt, "nido-desktop-settings postinst missing one-time kdump migration"
assert "systemd-oomd.service" in settings_postinst_txt, "nido-desktop-settings postinst missing systemd-oomd reload"
doctor_txt = (root / "packages/nido-desktop-settings/files/usr/bin/nido-doctor").read_text(encoding="utf-8")
assert "_NVME_POLL_TIMEOUT_RE" in doctor_txt and "check_hw_crashkernel_ram" in doctor_txt, "nido-doctor missing NVMe timeout & crashkernel audit"
prune_hook_txt = (root / "iso-builder/config/hooks/live/0110-nido-minimal-prune.hook.chroot").read_text(encoding="utf-8")
assert "fstrim.timer" in prune_hook_txt and "min(ram / 2, 8192)" in prune_hook_txt and "'kdump-tools'" in prune_hook_txt, "0110-nido-minimal-prune hook must enable fstrim.timer, zram 8192 cap, and prune kdump-tools"
gw_aa_txt = (root / "packages/nidoai-gateway/files/etc/apparmor.d/nidoai-gateway").read_text(encoding="utf-8")
for req_aa in ("/usr/libexec/nidoai/nidoai-sea mrix,", "/usr/bin/secret-tool ix,", "/usr/bin/mkdir ix,", "/usr/bin/chmod ix,", "/usr/lib/cargo/bin/coreutils/chmod ix,", "/usr/bin/which* rix,", "@{PROC}/version* r,", "unix,", "dbus (send, receive) bus=session,", "network inet dgram,"):
    assert req_aa in gw_aa_txt, f"nidoai-gateway AppArmor profile missing {req_aa}"
assert "/usr/bin/secret-tool PUx" not in gw_aa_txt, "PUx fails under NoNewPrivileges=yes; secret-tool must use ix"
for sea_launcher in (
    "packages/nidoai-gateway/files/usr/libexec/nidoai/gateway-daemon",
    "packages/nidoai-gateway/files/usr/bin/nidoai",
    "packages/nidoagent-cli/files/usr/bin/nidoagent",
):
    assert "/usr/libexec/nidoai/nidoai-sea" in (root / sea_launcher).read_text(encoding="utf-8"), f"{sea_launcher} must dispatch to Stage 2 nidoai-sea when installed"
customize_iso_txt = (root / "iso-builder/scripts/customize.sh").read_text(encoding="utf-8")
assert "packages/dist/native" in customize_iso_txt and "/usr/libexec/nidoai/nidoai-sea" in customize_iso_txt, "customize.sh must integrate Stage 2 native packages"
cleanup_unit_txt = (root / "packages/nido-desktop/files/usr/lib/systemd/system/nido-native-first-cleanup.service").read_text(encoding="utf-8")
assert "Type=simple" in cleanup_unit_txt, "nido-native-first-cleanup.service must use Type=simple so first boot is non-blocking"
cleanup_txt = (root / "packages/nido-desktop/files/usr/libexec/ubuntu-nido/native-first-cleanup").read_text(encoding="utf-8")
assert "disabled-extensions=['ding@rastersoft.com']" in cleanup_txt, "native-first-cleanup must disable ding@rastersoft.com on installed systems"
assert "timedatectl set-ntp true" in cleanup_txt, "native-first-cleanup must enable NTP clock sync on first boot"
assert "fstrim.timer" in cleanup_txt, "native-first-cleanup must enable fstrim.timer on installed systems"
assert "/usr/libexec/ubuntu-nido/" in cleanup_txt and "compileall" in cleanup_txt, "native-first-cleanup must precompile /usr/libexec/ubuntu-nido/ bytecache"
assert "fc-cache -s" in cleanup_txt, "native-first-cleanup must refresh system font cache incrementally"

# Verify nidooffice-desktop VM software-GPU --disable-gpu detection (bare metal & GPU passthrough untouched)
office_launcher = root / "packages/nidooffice-desktop/files/usr/bin/nidooffice-desktop"
with tempfile.TemporaryDirectory() as otmp:
    otmp_path = Path(otmp)
    mock_office_bin = otmp_path / "mock-nidooffice"
    mock_office_bin.write_text("#!/usr/bin/env bash\nprintf '%s\\n' \"$@\"\n", encoding="utf-8")
    mock_office_bin.chmod(0o755)
    (otmp_path / "vm/card0/device").mkdir(parents=True)
    (otmp_path / "vm/card0/device/uevent").write_text("DRIVER=vmwgfx\n", encoding="utf-8")
    (otmp_path / "pt/card0/device").mkdir(parents=True)
    (otmp_path / "pt/card1/device").mkdir(parents=True)
    (otmp_path / "pt/card0/device/uevent").write_text("DRIVER=vmwgfx\n", encoding="utf-8")
    (otmp_path / "pt/card1/device/uevent").write_text("DRIVER=amdgpu\n", encoding="utf-8")
    base_oenv = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "NIDOOFFICE_ENABLE_GPU")}
    base_oenv["NIDOOFFICE_BIN"] = str(mock_office_bin)
    vm_args = subprocess.run(
        ["bash", str(office_launcher), "doc.docx"],
        env={**base_oenv, "NIDO_VM_VIRT_TYPE": "vmware", "NIDO_DRM_SYSFS": str(otmp_path / "vm")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--disable-gpu" in vm_args, f"Expected --disable-gpu on software-GPU VM, got {vm_args}"
    bm_args = subprocess.run(
        ["bash", str(office_launcher), "doc.docx"],
        env={**base_oenv, "NIDO_VM_VIRT_TYPE": "none", "NIDO_DRM_SYSFS": str(otmp_path / "vm")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--disable-gpu" not in bm_args, f"Bare metal must not inject --disable-gpu: {bm_args}"
    pt_args = subprocess.run(
        ["bash", str(office_launcher), "doc.docx"],
        env={**base_oenv, "NIDO_VM_VIRT_TYPE": "kvm", "NIDO_DRM_SYSFS": str(otmp_path / "pt")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--disable-gpu" not in pt_args, f"GPU-passthrough VM must not inject --disable-gpu: {pt_args}"
    ov_args = subprocess.run(
        ["bash", str(office_launcher), "--enable-gpu", "doc.docx"],
        env={**base_oenv, "NIDO_VM_VIRT_TYPE": "vmware", "NIDO_DRM_SYSFS": str(otmp_path / "vm")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--disable-gpu" not in ov_args, f"Explicit --enable-gpu must suppress --disable-gpu: {ov_args}"
    wl_auto_args = subprocess.run(
        ["bash", str(office_launcher), "doc.docx"],
        env={**base_oenv, "WAYLAND_DISPLAY": "wayland-0", "ELECTRON_OZONE_PLATFORM_HINT": "auto", "NIDO_VM_VIRT_TYPE": "none", "NIDO_DRM_SYSFS": str(otmp_path / "vm")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--enable-wayland-ime" in wl_auto_args and "--wayland-text-input-version=3" in wl_auto_args, f"Wayland auto mode must inject IME flags: {wl_auto_args}"
    x11_env_args = subprocess.run(
        ["bash", str(office_launcher), "doc.docx"],
        env={**base_oenv, "WAYLAND_DISPLAY": "wayland-0", "ELECTRON_OZONE_PLATFORM_HINT": "x11", "NIDO_VM_VIRT_TYPE": "none", "NIDO_DRM_SYSFS": str(otmp_path / "vm")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--enable-wayland-ime" not in x11_env_args and "--wayland-text-input-version=3" not in x11_env_args, f"X11 hint must suppress Wayland IME flags: {x11_env_args}"
    x11_cli_args = subprocess.run(
        ["bash", str(office_launcher), "--ozone-platform=x11", "doc.docx"],
        env={**base_oenv, "WAYLAND_DISPLAY": "wayland-0", "NIDO_VM_VIRT_TYPE": "none", "NIDO_DRM_SYSFS": str(otmp_path / "vm")},
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert "--enable-wayland-ime" not in x11_cli_args and "--wayland-text-input-version=3" not in x11_cli_args, f"--ozone-platform=x11 must suppress Wayland IME flags: {x11_cli_args}"

welcome_script = root / "packages/nido-desktop-settings/files/usr/local/bin/nido-welcome"
with tempfile.TemporaryDirectory() as wtmp:
    wtmp_path = Path(wtmp)
    fake_bin = wtmp_path / "bin"
    fake_bin.mkdir()
    sentinel = wtmp_path / "hub-launched"
    skills_log = wtmp_path / "skills-sync.log"
    fake_skills_src = wtmp_path / "skills-src"
    fake_skills_src.mkdir()
    fake_hub = fake_bin / "nido-hub"
    fake_hub.write_text(f"#!/bin/sh\ntouch {sentinel}\n", encoding="utf-8")
    fake_hub.chmod(0o755)
    fake_agent = fake_bin / "nidoagent"
    fake_agent.write_text(f"#!/bin/sh\necho \"$@\" >> {skills_log}\n", encoding="utf-8")
    fake_agent.chmod(0o755)
    wenv = dict(os.environ)
    wenv["DISPLAY"] = ":99"
    wenv["HOME"] = wtmp
    wenv["XDG_CONFIG_HOME"] = str(wtmp_path / ".config")
    wenv["NIDO_SKILLS_SRC"] = str(fake_skills_src)
    wenv["PATH"] = f"{fake_bin}:{wenv.get('PATH', '')}"
    wenv["NIDO_TEST_LIVE_SESSION"] = "1"
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    assert not sentinel.exists(), "nido-welcome must NOT auto-launch nido-hub during a Live ISO session!"
    assert not skills_log.exists(), "nido-welcome must NOT spawn nidoagent during a Live ISO session!"

    cfg_dir = wtmp_path / ".config" / "ubuntu-nido"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "ai-policy.json").write_text('{"setupCompleted": true, "aiEnabled": true}\n', encoding="utf-8")
    os.utime(fake_skills_src, (time.time() - 60, time.time() - 60))
    wenv["NIDO_TEST_LIVE_SESSION"] = "0"
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    stamp_file = cfg_dir / "skills-synced.stamp"
    for _ in range(30):
        if stamp_file.is_file():
            break
        time.sleep(0.05)
    assert stamp_file.is_file(), "nido-welcome should stamp skills-synced.stamp on first installed run"
    assert skills_log.read_text(encoding="utf-8").splitlines() == ["skills sync"]
    # Second login with unchanged skills dir must skip spawning Node/nidoagent completely
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    time.sleep(0.15)
    assert skills_log.read_text(encoding="utf-8").splitlines() == ["skills sync"]
    # Post-install agy (creating ~/.gemini/config with 0-byte mcp_config.json and no skills/) MUST trigger re-sync
    agy_cfg_dir = wtmp_path / ".gemini" / "config"
    agy_cfg_dir.mkdir(parents=True, exist_ok=True)
    (agy_cfg_dir / "mcp_config.json").write_text("", encoding="utf-8")
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    for _ in range(30):
        if len(skills_log.read_text(encoding="utf-8").splitlines()) >= 2:
            break
        time.sleep(0.05)
    assert skills_log.read_text(encoding="utf-8").splitlines() == ["skills sync", "skills sync"]
    # Once skills/ and non-empty mcp_config.json exist, subsequent login must skip again
    (agy_cfg_dir / "skills").mkdir(parents=True, exist_ok=True)
    (agy_cfg_dir / "mcp_config.json").write_text('{"mcpServers":{}}\n', encoding="utf-8")
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    time.sleep(0.15)
    assert skills_log.read_text(encoding="utf-8").splitlines() == ["skills sync", "skills sync"]
    # False-positive nested/string "setupCompleted": true MUST still launch onboarding (strict JSON parse)
    (cfg_dir / "ai-policy.json").write_text(
        '{"setupCompleted": false, "nested": {"setupCompleted": true}, "note": "\\"setupCompleted\\": true"}\n',
        encoding="utf-8",
    )
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    assert sentinel.exists(), "nido-welcome must NOT skip onboarding on nested/string setupCompleted=true"
    sentinel.unlink()
    # Malformed JSON must fail open to launching onboarding rather than silently skipping
    (cfg_dir / "ai-policy.json").write_text('{broken "setupCompleted": true', encoding="utf-8")
    subprocess.run(["bash", str(welcome_script)], env=wenv, check=True)
    assert sentinel.exists(), "nido-welcome must NOT skip onboarding on malformed ai-policy.json"

# 3. Verify nidoagent respects NIDOAI_ENABLED=0 (AI OFF policy) and unsigned-in preflight guard (zero fetch failed)
cli_mjs = root / "packages/nidoagent-cli/files/usr/lib/nidoagent-cli/cli.mjs"
nidoai_cli_js = root / "packages/nidoai-gateway/src/cli.js"
sandbox_empty_home = Path(tempfile.mkdtemp(prefix="nidohub-off-"))
env_off = dict(
    os.environ,
    NIDOAI_ENABLED="0",
    HOME=str(sandbox_empty_home),
    XDG_CONFIG_HOME=str(sandbox_empty_home / ".config"),
    NIDOAI_HOME=str(sandbox_empty_home / ".nidoai"),
)
try:
    os.makedirs(sandbox_empty_home, exist_ok=True)
    # AI OFF: nidoagent status & ask must refuse cleanly
    st_off = subprocess.run(["node", str(cli_mjs), "status"], env=env_off, capture_output=True, text=True, check=True)
    st_json = json.loads(st_off.stdout)
    assert st_json.get("ok") is True and st_json.get("aiEnabled") is False and st_json.get("aiReady") is False, st_json
    ask_off = subprocess.run(["node", str(cli_mjs), "ask", "Xin chào"], env=env_off, capture_output=True, text=True, check=False)
    assert ask_off.returncode != 0 and "đang TẮT" in ask_off.stderr, (ask_off.returncode, ask_off.stderr)

    # AI OFF: nidoai serve with ai-policy.json aiEnabled=false must remove stale runtime.json and exit 0 immediately
    off_cfg = Path(sandbox_empty_home) / ".config" / "ubuntu-nido"
    off_state = Path(sandbox_empty_home) / ".nidoai"
    off_cfg.mkdir(parents=True, exist_ok=True)
    off_state.mkdir(parents=True, exist_ok=True)
    (off_cfg / "ai-policy.json").write_text('{"aiEnabled":false,"setupCompleted":true}\n', encoding="utf-8")
    stale_rt = off_state / "runtime.json"
    stale_rt.write_text('{"baseUrl":"http://127.0.0.1:18090","clientToken":"stale"}\n', encoding="utf-8")
    env_policy_off = {
        k: v for k, v in os.environ.items() if k != "NIDOAI_ENABLED"
    }
    env_policy_off.update({
        "HOME": str(sandbox_empty_home),
        "XDG_CONFIG_HOME": str(Path(sandbox_empty_home) / ".config"),
        "NIDOAI_HOME": str(off_state),
        "NIDOAI_SECRET_STORE": "file",
    })
    gw_off = subprocess.run(["node", str(nidoai_cli_js), "serve"], env=env_policy_off, capture_output=True, text=True, check=True, timeout=5)
    assert "gateway_disabled" in gw_off.stdout and not stale_rt.exists(), (gw_off.stdout, stale_rt.exists())

    # AI ON (no policy disable), but 0 signed-in accounts & no running gateway -> status returns structured JSON (no fetch failed), ask & chat exit cleanly without fetch failed
    env_unsigned = {
        k: v for k, v in os.environ.items()
        if k not in ("NIDOAI_ENABLED", "NIDOAI_BASE_URL", "NIDOAI_GATEWAY_PORT", "NIDOAI_PORT", "NIDOAI_CLIENT_TOKEN")
    }
    unsigned_home = Path(sandbox_empty_home) / "unsigned"
    unsigned_cfg = unsigned_home / ".config"
    unsigned_nidoai = unsigned_home / ".nidoai"
    (unsigned_cfg / "ubuntu-nido").mkdir(parents=True, exist_ok=True)
    unsigned_nidoai.mkdir(parents=True, exist_ok=True)
    env_unsigned.update({
        "HOME": str(unsigned_home),
        "XDG_CONFIG_HOME": str(unsigned_cfg),
        "NIDOAI_HOME": str(unsigned_nidoai),
        "NIDOAI_PORT": "18999",
        "NIDOAI_GATEWAY_PORT": "18999",
    })
    st_unsigned = subprocess.run(["node", str(cli_mjs), "status"], env=env_unsigned, capture_output=True, text=True, check=True)
    st_u = json.loads(st_unsigned.stdout)
    assert st_u.get("ok") is True and st_u.get("gatewayReady") is False and st_u.get("aiReady") is False, st_u
    assert "fetch failed" not in (st_unsigned.stdout + st_unsigned.stderr).lower()

    ask_unsigned = subprocess.run(["node", str(cli_mjs), "ask", "--json", "hello"], env=env_unsigned, capture_output=True, text=True, check=False)
    assert ask_unsigned.returncode != 0
    ask_u_err = json.loads(ask_unsigned.stderr)
    assert ask_u_err.get("ok") is False and "chưa đăng nhập" in ask_u_err.get("error", "").lower()
    assert "fetch failed" not in ask_unsigned.stderr.lower()

    chat_unsigned = subprocess.run(["node", str(cli_mjs), "chat"], input="hello\nexit\n", env=env_unsigned, capture_output=True, text=True, check=False)
    assert chat_unsigned.returncode != 0
    assert "chưa đăng nhập" in chat_unsigned.stderr.lower() and "fetch failed" not in chat_unsigned.stderr.lower()

    # Verify SIGTERM to live nidoai serve cleans up runtime.json
    sig_proc = subprocess.Popen(
        ["node", str(nidoai_cli_js), "serve"],
        env={**env_unsigned, "NIDOAI_PORT": "18993", "NIDOAI_SECRET_STORE": "file"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        sig_rt = unsigned_nidoai / "runtime.json"
        import time as _t
        for _ in range(40):
            if sig_rt.is_file():
                break
            _t.sleep(0.1)
        assert sig_rt.is_file(), "Expected live nidoai serve to write runtime.json"
        sig_proc.terminate()
        sig_proc.wait(timeout=5)
        assert not sig_rt.exists(), "Expected SIGTERM shutdown to remove stale runtime.json"
    finally:
        if sig_proc.poll() is None:
            sig_proc.kill()
            sig_proc.wait(timeout=3)

    # Verify systemd socket-activation (LISTEN_FDS=2 TCP+UDS) + idle auto-sleep to 0 MB + wake re-auth
    import socket as _sock
    import urllib.error as _uerr
    import urllib.request as _ureq
    sa_home = Path(sandbox_empty_home) / "sa-home"
    sa_cfg = sa_home / ".config"
    sa_state = sa_home / ".nidoai"
    (sa_cfg / "ubuntu-nido").mkdir(parents=True, exist_ok=True)
    sa_state.mkdir(parents=True, exist_ok=True)
    sa_token = "nidoai_socket_activation_persistent_token_0123456789"
    (sa_cfg / "ubuntu-nido" / "ai-policy.json").write_text('{"aiEnabled":true,"setupCompleted":true}\n', encoding="utf-8")
    (sa_state / ".env.local").write_text(
        f"NIDOAI_ENABLED=1\nNIDOAI_CLIENT_TOKEN={sa_token}\nNIDOAI_PRIMARY_BACKEND=gemini\n",
        encoding="utf-8",
    )
    os.chmod(sa_state / ".env.local", 0o600)
    sa_uds_dir = Path(tempfile.mkdtemp(prefix="nido-sa-"))
    sa_uds_path = sa_uds_dir / "gw.sock"
    sa_tcp = _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM)
    sa_uds = _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM)
    try:
        sa_tcp.setsockopt(_sock.SOL_SOCKET, _sock.SO_REUSEADDR, 1)
        sa_tcp.bind(("127.0.0.1", 0))
        sa_tcp.listen(16)
        sa_port = sa_tcp.getsockname()[1]
        sa_uds.bind(str(sa_uds_path))
        sa_uds.listen(16)
        sa_env = {
            k: v for k, v in os.environ.items()
            if k not in ("NIDOAI_ENABLED", "NIDOAI_BASE_URL", "NIDOAI_GATEWAY_PORT", "NIDOAI_PORT", "NIDOAI_CLIENT_TOKEN", "NIDOAI_EPHEMERAL_TOKEN")
        }
        sa_env.update({
            "HOME": str(sa_home),
            "XDG_CONFIG_HOME": str(sa_cfg),
            "XDG_RUNTIME_DIR": str(sa_uds_dir),
            "NIDOAI_HOME": str(sa_state),
            "NIDOAI_SECRET_STORE": "file",
            "NIDOAI_IDLE_TIMEOUT_MS": "1000",
        })
        sa_tramp = (
            "import fcntl, os, sys; "
            "t, u = int(sys.argv[1]), int(sys.argv[2]); "
            "t2 = fcntl.fcntl(t, fcntl.F_DUPFD, 10); "
            "u2 = fcntl.fcntl(u, fcntl.F_DUPFD, 11); "
            "os.dup2(t2, 3); os.dup2(u2, 4); "
            "os.set_inheritable(3, True); os.set_inheritable(4, True); "
            "os.close(t2); os.close(u2); "
            "env = dict(os.environ, LISTEN_PID=str(os.getpid()), LISTEN_FDS='2'); "
            "os.execvpe(sys.argv[3], sys.argv[3:], env)"
        )
        for wake_round in (1, 2):
            sa_proc = subprocess.Popen(
                [sys.executable, "-c", sa_tramp, str(sa_tcp.fileno()), str(sa_uds.fileno()), "node", str(nidoai_cli_js), "serve"],
                pass_fds=(sa_tcp.fileno(), sa_uds.fileno()),
                env=sa_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                h_data = None
                for _ in range(40):
                    try:
                        with _ureq.urlopen(f"http://127.0.0.1:{sa_port}/healthz", timeout=1.0) as hr:
                            h_data = json.loads(hr.read().decode("utf-8"))
                            break
                    except (OSError, _uerr.URLError):
                        _t.sleep(0.05)
                assert h_data and h_data.get("status") == "ok" and h_data.get("socketActivated") is True, (wake_round, h_data)
                assert h_data.get("idleTimeoutMs") == 1000, h_data

                # Authenticated request succeeds on very first try with persistent 0600 token (zero 401 on wake)
                m_req = _ureq.Request(
                    f"http://127.0.0.1:{sa_port}/v1/models",
                    headers={"Authorization": f"Bearer {sa_token}"},
                )
                with _ureq.urlopen(m_req, timeout=2.0) as mr:
                    assert mr.status == 200

                # Inherited UDS listener also serves HTTP cleanly
                with _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM) as uc:
                    uc.settimeout(2.0)
                    uc.connect(str(sa_uds_path))
                    uc.sendall(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
                    u_resp = uc.recv(4096).decode("utf-8", errors="replace")
                    assert "200 OK" in u_resp and '"socketActivated":true' in u_resp, u_resp

                # Wait for idle auto-sleep (must exit cleanly with code 0 within 5s)
                sa_out, sa_err = sa_proc.communicate(timeout=5.0)
                assert sa_proc.returncode == 0 and "gateway_idle_sleep" in sa_out, (wake_round, sa_proc.returncode, sa_out, sa_err)

                # Systemd-owned UDS file MUST remain intact & sleeping runtime.json preserved for next wake
                assert sa_uds_path.exists(), "Socket-activated idle sleep must NEVER unlink systemd UDS path!"
                sa_rt = json.loads((sa_state / "runtime.json").read_text(encoding="utf-8"))
                assert sa_rt.get("pid") == 0 and sa_rt.get("socketActivated") is True and sa_rt.get("state") == "sleeping", sa_rt
                assert sa_rt.get("clientToken") == sa_token, "Sleeping runtime.json must preserve persistent clientToken"
                if wake_round == 1:
                    st_sleep = subprocess.run(["node", str(nidoai_cli_js), "status"], env=sa_env, capture_output=True, text=True, check=True)
                    st_sleep_j = json.loads(st_sleep.stdout)
                    assert st_sleep_j.get("activated") is True and st_sleep_j.get("state") == "sleeping" and st_sleep_j.get("processAlive") is False, st_sleep_j
            finally:
                if sa_proc.poll() is None:
                    sa_proc.kill()
                    sa_proc.wait(timeout=3)
    finally:
        sa_tcp.close()
        sa_uds.close()
        import shutil as _sh2
        _sh2.rmtree(sa_uds_dir, ignore_errors=True)
finally:
    import shutil as _sh
    _sh.rmtree(sandbox_empty_home, ignore_errors=True)
print("Verified Vietnamese Fontconfig XML, Sen Viet Telex+VNI sync self-test, AI OFF & unsigned-in guards.")
PY
cleanup_smoke
GW_PID=""
pass "Live nidoai-gateway <-> nidoagent-cli, nido-hub, and nidooffice smoke tests passed"

echo "=== 6. Layered Casper Updater, Live-Layer Reconciliation & CDROM Signature Tests ==="
python3 - "${ROOT_DIR}/iso-builder/scripts/update_install_sources.py" \
           "${ROOT_DIR}/iso-builder/scripts/reconcile_live_layer.py" \
           "${ROOT_DIR}/iso-builder/scripts/verify_cdrom_signature.py" \
           "${ROOT_DIR}/iso-builder/scripts/customize.sh" <<'PY'
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

upd_spec = importlib.util.spec_from_file_location("upd", sys.argv[1])
upd = importlib.util.module_from_spec(upd_spec)
upd_spec.loader.exec_module(upd)

# Fixture 1: Ubuntu 24.04 style
fixture_24 = """- default: true
  description:
    en: Minimal Ubuntu desktop
  id: ubuntu-desktop-minimal
  locale_support: locale-only
  name:
    en: Default selection
  path: minimal.squashfs
  size: 1111111
  type: fsimage
- description:
    en: Full desktop apps
  id: ubuntu-desktop
  name:
    en: Extended selection
  path: minimal.standard.squashfs
  size: 2222222
  type: fsimage-layered
"""
out_24 = upd.update_install_sources(fixture_24, "minimal.squashfs", 987654321, "Ubuntu-Nido Desktop")
assert "987654321" in out_24, "Updated size missing (24.04)"
assert "fsimage-layered" not in out_24, "Layered entry should be pruned (24.04)"
assert "Ubuntu-Nido Desktop" in out_24, "Display name not updated (24.04)"

# Fixture 2: Real Ubuntu 26.04 style with kernel header, trailing fsimage-layered entry, and version: 2 at EOF
fixture_26 = """kernel:
  default: linux-generic-hwe-24.04
sources:
- default: true
  description:
    en: A minimal but usable Ubuntu Desktop.
  id: ubuntu-desktop-minimal
  locale_support: langpack
  name:
    en: Ubuntu Desktop
  path: minimal.squashfs
  preinstalled_langs:
  - de
  - en
  - ''
  size: 1111111
  type: fsimage
  variant: desktop
  variations:
    minimal:
      path: minimal.squashfs
      size: 1111111
    minimal-enhanced-secureboot:
      path: minimal.enhanced-secureboot.squashfs
      size: 1111111
      snapd_system_label: enhanced-secureboot-desktop
- description:
    en: Full Ubuntu Desktop
  id: ubuntu-desktop-standard
  name:
    en: Standard Desktop
  path: minimal.standard.squashfs
  size: 2222222
  type: fsimage-layered
version: 2
"""
out_26 = upd.update_install_sources(fixture_26, "minimal.squashfs", 4080263168, "Ubuntu-Nido Desktop")
assert out_26.startswith("kernel:\n"), f"Header lost in 26.04 output: {out_26}"
assert "4080263168" in out_26, "Updated size missing (26.04)"
assert "fsimage-layered" not in out_26, "Layered entry must be pruned (26.04)"
assert "version: 2" in out_26.splitlines(), f"Top-level version: 2 lost in 26.04 output: {out_26}"
assert "locale_support: locale-only" in out_26, "locale_support must switch to locale-only"
assert "preinstalled_langs" not in out_26, "preinstalled_langs must be stripped"
assert "variations" not in out_26, "variations must be stripped"
assert "minimal.enhanced-secureboot.squashfs" not in out_26, "enhanced-secureboot variation must be stripped"
assert "Ubuntu-Nido Desktop" in out_26, "Display name not updated (26.04)"
assert "    vi: Ubuntu-Nido Desktop" in out_26, "Vietnamese display name missing in install-sources.yaml"
assert "    vi: Hệ điều hành NidoOS tinh gọn" in out_26, "Vietnamese description missing in install-sources.yaml"
assert "A minimal but usable Ubuntu Desktop." not in out_26, "Ubuntu description leaked in install-sources.yaml"
assert "NidoOS AI-Native Minimal Desktop." in out_26, "NidoOS description missing in install-sources.yaml"

# Unit test reconcile_live_layer.py without requiring root mknod
rec_spec = importlib.util.spec_from_file_location("rec", sys.argv[2])
rec = importlib.util.module_from_spec(rec_spec)
rec_spec.loader.exec_module(rec)

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    base_dir = root / "base"
    live_dir = root / "live"
    (base_dir / "var/lib/dpkg").mkdir(parents=True)
    (live_dir / "var/lib/dpkg/info").mkdir(parents=True)
    (live_dir / "etc").mkdir(parents=True)
    (live_dir / "usr/share/glib-2.0/schemas").mkdir(parents=True)

    (base_dir / "var/lib/dpkg/status").write_text(
        "Package: libc6\nStatus: install ok installed\nVersion: 2.39-nido\n\n"
        "Package: dracut\nStatus: install ok installed\nVersion: 110-11\n\n"
        "Package: dracut-core\nStatus: install ok installed\nVersion: 110-11\n\n"
        "Package: vielotus\nStatus: install ok installed\nVersion: 2.0.8\n\n"
        "Package: nidobox\nStatus: install ok installed\nVersion: 1.5.0\n\n"
        "Package: nido-hub\nStatus: install ok installed\nVersion: 0.1.0\n",
        encoding="utf-8",
    )
    (live_dir / "var/lib/dpkg/status").write_text(
        "Package: libc6\nStatus: install ok installed\nVersion: 2.39-stale\n\n"
        "Package: dracut\nStatus: install ok installed\nVersion: 110-11\n\n"
        "Package: casper\nStatus: install ok installed\nVersion: 26.04.2\n\n"
        "Package: libaio1t64\nStatus: install ok installed\nArchitecture: arm64\nVersion: 0.3.113\n",
        encoding="utf-8",
    )

    # Regular .list files represent packages added by minimal.standard.live.squashfs
    (live_dir / "var/lib/dpkg/info/casper.list").write_text("/usr/bin/casper\n", encoding="utf-8")
    (live_dir / "var/lib/dpkg/info/libaio1t64:arm64.list").write_text("/usr/lib/libaio.so\n", encoding="utf-8")
    # Simulate whiteout markers for dracut / dracut-core without needing root mknod
    wo_dracut = live_dir / "var/lib/dpkg/info/dracut.list"
    wo_dracut_core = live_dir / "var/lib/dpkg/info/dracut-core.list"
    wo_dracut.write_text("", encoding="utf-8")
    wo_dracut_core.write_text("", encoding="utf-8")

    # Stale monolithic caches inside live_delta
    stale_ld = live_dir / "etc/ld.so.cache"
    stale_schemas = live_dir / "usr/share/glib-2.0/schemas/gschemas.compiled"
    stale_locale = live_dir / "etc/default/locale"
    (live_dir / "etc/default").mkdir(parents=True)
    (live_dir / "var/cache/fontconfig").mkdir(parents=True)
    stale_fc = live_dir / "var/cache/fontconfig/deadbeef-le64.cache-9"
    stale_ld.write_bytes(b"stale-ld")
    stale_schemas.write_bytes(b"stale-schemas")
    stale_locale.write_text("LANG=C.UTF-8\n", encoding="utf-8")
    stale_fc.write_bytes(b"stale-fc")

    rem, add, unlinked = rec.reconcile_live_layer(
        base_dir,
        live_dir,
        whiteout_predicate=lambda p: p.name in ("dracut.list", "dracut-core.list"),
    )
    assert rem == 2 and add == 2 and unlinked == 4, f"Unexpected counts: {(rem, add, unlinked)}"
    assert not stale_ld.exists(), "Stale ld.so.cache was not unlinked"
    assert not stale_schemas.exists(), "Stale gschemas.compiled was not unlinked"
    assert not stale_locale.exists(), "Stale live etc/default/locale was not unlinked"
    assert not stale_fc.exists(), "Stale live var/cache/fontconfig cache was not unlinked"

    merged = (live_dir / "var/lib/dpkg/status").read_text(encoding="utf-8")
    assert "nidobox" in rec.PROTECTED_CUSTOM_PREFIXES, "nidobox missing from PROTECTED_CUSTOM_PREFIXES"
    assert "Version: 2.39-nido" in merged and "2.39-stale" not in merged, "Base libc6 should win"
    assert "Package: vielotus" in merged and "Package: nidobox" in merged and "Package: nido-hub" in merged, "Custom pkgs lost"
    assert "Package: casper" in merged and "Package: libaio1t64" in merged, "Live pkgs missing"
    assert "Package: dracut\n" not in merged and "Package: dracut-core\n" not in merged, "Whiteout pkgs not pruned"

    # Verify CLI --strip-overlay-xattrs runs cleanly
    subprocess.run(
        [sys.executable, sys.argv[2], "--strip-overlay-xattrs", str(live_dir)],
        check=True,
        capture_output=True,
        text=True,
    )

# Unit test verify_cdrom_signature.py with real ephemeral Ed25519 Deb822 inline Signed-By key
vcs_spec = importlib.util.spec_from_file_location("vcs", sys.argv[3])
vcs = importlib.util.module_from_spec(vcs_spec)
vcs_spec.loader.exec_module(vcs)

customize_txt = Path(sys.argv[4]).read_text(encoding="utf-8")
assert "stashed-cdrom-sources" in customize_txt, "customize.sh must stash cdrom.sources instead of deleting it"
assert "restore_and_verify_cdrom_sources" in customize_txt, "customize.sh must restore and verify cdrom.sources"
assert "APT::Update::Error-Mode=any" in customize_txt, "customize.sh must run offline chroot apt-get update gate on /cdrom"
assert "UnitMasked" in customize_txt, "customize.sh offline apt-get update gate must fail on UnitMasked DBus errors"
assert "test -f /usr/lib/nido-hub/self_test.py" in customize_txt, "customize.sh must verify nido-hub self_test.py"
assert 'Path(p).unlink' not in customize_txt, "customize.sh must never unlink /etc/apt/sources.list.d/*cdrom*"
utils_txt = (Path(sys.argv[4]).parent / "utils.sh").read_text(encoding="utf-8")
assert "squashfs/cdrom" in utils_txt, "utils.sh umount_chroot must safely unmount squashfs/cdrom"

import os, shutil
if shutil.which("gpg"):
    with tempfile.TemporaryDirectory(prefix="ncdt-", dir="/tmp" if Path("/tmp").is_dir() else None) as td:
        troot = Path(td)
        gnupg = troot / "gnupg"
        gnupg.mkdir(mode=0o700)
        genv = os.environ.copy()
        genv["GNUPGHOME"] = str(gnupg)
        subprocess.run(
            ["gpg", "--batch", "--passphrase", "", "--quick-generate-key",
             "NidoOS Test CDROM Key <test@nido-holdings.com>", "ed25519", "sign", "never"],
            env=genv, check=True, capture_output=True,
        )
        pub_asc = subprocess.run(
            ["gpg", "--batch", "--armor", "--export", "test@nido-holdings.com"],
            env=genv, check=True, capture_output=True, text=True,
        ).stdout

        iso_tree = troot / "iso"
        rootfs = troot / "rootfs"
        rel_file = iso_tree / "dists/resolute/Release"
        sig_file = iso_tree / "dists/resolute/Release.gpg"
        rel_file.parent.mkdir(parents=True)
        rel_file.write_text("Suite: resolute\nComponents: main\n", encoding="utf-8")
        subprocess.run(
            ["gpg", "--batch", "--yes", "--detach-sign", "--output", str(sig_file), str(rel_file)],
            env=genv, check=True, capture_output=True,
        )

        # Format Deb822 inline Signed-By block exactly like Ubuntu 26.04 cdrom.sources
        deb822_key_lines = []
        for ln in pub_asc.strip().splitlines():
            deb822_key_lines.append(" ." if not ln.strip() else " " + ln)
        cdrom_sources = rootfs / "etc/apt/sources.list.d/cdrom.sources"
        cdrom_sources.parent.mkdir(parents=True)
        cdrom_sources.write_text(
            "Types: deb\n"
            "URIs: file:/cdrom\n"
            "Suites: resolute\n"
            "Components: main restricted\n"
            "Signed-By:\n"
            + "\n".join(deb822_key_lines)
            + "\n",
            encoding="utf-8",
        )
        (rootfs / "etc/apt/trusted.gpg.d").mkdir(parents=True)

        assert vcs.verify_iso_cdrom_signatures(iso_tree, rootfs) == 1, "Expected valid cdrom.sources signature to pass"

        # Simulate the exact NO_PUBKEY bug (deleting cdrom.sources) and ensure verifier catches it
        cdrom_sources.unlink()
        failed_as_expected = False
        try:
            vcs.verify_iso_cdrom_signatures(iso_tree, rootfs)
        except RuntimeError:
            failed_as_expected = True
        assert failed_as_expected, "verify_cdrom_signature must fail when cdrom.sources is missing"

print("Verified update_install_sources.py (24.04 & 26.04), reconcile_live_layer.py, and verify_cdrom_signature.py cleanly.")
PY
pass "update_install_sources.py, reconcile_live_layer.py, and verify_cdrom_signature.py unit tests passed"

# Verify FAST_ISO=1, OUTPUT_DIR, BASE_ISO_CACHE_DIR, and local-arm64.sh --dry-run
bash -c '
  set -e
  SCRIPT_DIR="${1}/iso-builder"
  export TARGET_ARCH=arm64 UBUNTU_VERSION=26.04 FAST_ISO=1
  unset SQUASHFS_COMP
  # shellcheck disable=SC1091
  source "$SCRIPT_DIR/scripts/config.sh"
  [ "$SQUASHFS_COMP" = "zstd" ]
  [[ "${SQUASHFS_OPTS[*]}" == *"-Xcompression-level 1"* ]]
  FAST_ISO=0
  unset SQUASHFS_COMP
  # shellcheck disable=SC1091
  source "$SCRIPT_DIR/scripts/config.sh"
  [[ "${SQUASHFS_OPTS[*]}" == *"-Xcompression-level 6"* ]]
' _ "${ROOT_DIR}"

LOCAL_TEST_EXT="$(mktemp -d)"
bash "${ROOT_DIR}/iso-builder/scripts/local-arm64.sh" --help >/dev/null
DRY_OUT="$(bash "${ROOT_DIR}/iso-builder/scripts/local-arm64.sh" --ext-dir "$LOCAL_TEST_EXT" --dry-run)"
grep -q "FAST_ISO / Comp : 1 / zstd" <<< "$DRY_OUT"
rm -rf "$LOCAL_TEST_EXT"
pass "FAST_ISO=1 config and local-arm64.sh dry-run verification passed"

python3 "${ROOT_DIR}/scripts/validate_core_protection.py" --self-test
python3 "${ROOT_DIR}/scripts/validate_core_protection.py" --root "${ROOT_DIR}"
pass "Core Protection Manifest validator self-test and repo parity passed"

bash "${ROOT_DIR}/scripts/nido-baseline-collect.sh" --self-test
pass "Dual-arch baseline collector self-test passed"

NO_PROXY=127.0.0.1,localhost python3 "${ROOT_DIR}/tests/test_ai_policy_parity.py"
pass "Unified AI Policy cross-runtime parity and live transition passed"

python3 "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/bin/nido-recovery" --self-test
python3 "${ROOT_DIR}/tests/test_recovery_e2e.py"
pass "Nido Recovery standalone CLI, encrypted vault & Hub integration E2E passed"

python3 "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/bin/nido-snapshot" --self-test
python3 "${ROOT_DIR}/tests/test_btrfs_snapshot_pilot.py"
pass "Btrfs snapshot pilot CLI, APT hook safety & post-rollback reconciliation passed"

python3 "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-core-dpkg-guard" --self-test
python3 "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/bin/nido-security-verify" --self-test
pass "APT Pre-Install-Pkgs v2 anti-removal guard & 11-package core integrity audit passed"

PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/packages/nido-hub/files/usr/lib/nido-hub/core_api.py" --self-test
PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/scripts/export_nido_core_bundle.py" --self-test
PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/tests/test_cross_platform_core.py"
pass "Cross-platform Nido Core decoupling, air-gapped Core bundle, headless Core JSON API & 3-OS Platform Adapter suite passed"

PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/bin/nido-mail" --self-test
PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/tests/test_host_sdk_and_contracts.py"
pass "Host Contract v1 JSON schemas, thin SDKs, 3-OS/Mobile profiles & nido-mail / CLI --json contracts passed"

PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/ensure-apt-mirrors" --self-test
PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/tests/test_apt_mirror_guard.py"
pass "Dual-arch APT mirror guard, postinst/ISO hooks & nido-doctor/nido-snapshot audit parity passed"

PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT_DIR}/tests/test_nido_shell_extension.py"
pass "Nido Calm Shell GNOME 46-50 extension, GSettings schema, CSS, tray dedup & appearance assets passed"

echo "=== 7. Public Repo Hygiene, Secret & Binary Leak Audit ==="
python3 - "${ROOT_DIR}" <<'PY'
import re, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
assert (root / "LICENSE").is_file(), "Missing LICENSE file"
lic_text = (root / "LICENSE").read_text(encoding="utf-8")
assert "All Rights Reserved" in lic_text and "GNU GENERAL PUBLIC LICENSE" not in lic_text[:400], "LICENSE must be Proprietary"
assert (root / "THIRD_PARTY_PROVENANCE.md").is_file(), "Missing THIRD_PARTY_PROVENANCE.md"
assert (root / "CHANGELOG.md").is_file(), "Missing CHANGELOG.md"
assert (root / "CODE_OF_CONDUCT.md").is_file(), "Missing CODE_OF_CONDUCT.md"
assert (root / "CONTRIBUTING.md").is_file(), "Missing CONTRIBUTING.md"
assert (root / ".gitattributes").is_file(), "Missing .gitattributes"
assert (root / ".editorconfig").is_file(), "Missing .editorconfig"
assert (root / "iso-builder/LICENSE").is_file(), "Missing iso-builder/LICENSE"
assert (root / "docs/INCIDENTS.md").is_file(), "Missing docs/INCIDENTS.md"
sec_path = root / "docs/SECURITY.md"
assert sec_path.is_file(), "Missing docs/SECURITY.md"
assert "contact@nido-holdings.com" in sec_path.read_text(encoding="utf-8"), "docs/SECURITY.md must include private reporting contact"
assert (root / ".github/dependabot.yml").is_file(), "Missing .github/dependabot.yml"
assert (root / ".github/PULL_REQUEST_TEMPLATE.md").is_file(), "Missing .github/PULL_REQUEST_TEMPLATE.md"
assert (root / ".github/ISSUE_TEMPLATE/config.yml").is_file(), "Missing .github/ISSUE_TEMPLATE/config.yml"
readme_text = (root / "README.md").read_text(encoding="utf-8")
readme_vi_text = (root / "docs/README.vi.md").read_text(encoding="utf-8")
assert '<a href="docs/README.vi.md">' in readme_text, "README.md must use pure HTML <a> language switcher"
assert "GNU General Public License v3.0" not in readme_text, "README.md must not misstate license as GPL-3.0"
assert "GNU General Public License v3.0" not in readme_vi_text, "docs/README.vi.md must not misstate license as GPL-3.0"

# Query non-gitignored files (tracked + untracked-not-ignored)
res = subprocess.run(
    ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
    check=True,
    capture_output=True,
)
rel_paths = [p for p in res.stdout.decode("utf-8").split("\0") if p]
assert rel_paths, "No non-ignored files found in repo"
assert "AGENTS.md" not in rel_paths, "AGENTS.md must be gitignored from public repo"
assert not any(p == ".agents" or p.startswith(".agents/") for p in rel_paths), ".agents/ must be gitignored from public repo"
assert not any(p == ".vercel" or p.startswith(".vercel/") or "/.vercel/" in p for p in rel_paths), ".vercel/ must be gitignored from public repo"
assert not any(p == ".wrangler" or p.startswith(".wrangler/") for p in rel_paths), ".wrangler/ must be gitignored from public repo"

nido_vl_txt = (root / "packages/nido-ime-bridge/files/usr/bin/nido-vielotus-settings").read_text(encoding="utf-8")
assert "eduflows.app@gmail.com" not in nido_vl_txt, "Cross-project email must not appear in nido-vielotus-settings"

for wf_path in sorted((root / ".github/workflows").glob("*.yml")):
    wf_text = wf_path.read_text(encoding="utf-8")
    assert re.search(r"^permissions:", wf_text, re.M), f"{wf_path.relative_to(root)} must declare explicit top-level permissions:"
    for line_no, wf_line in enumerate(wf_text.splitlines(), 1):
        m_use = re.match(r"^\s*(?:-\s*)?uses:\s*([^\s#]+(?:/[^\s#@]+)@[^\s#]+)", wf_line)
        if m_use:
            ref = m_use.group(1)
            assert re.search(r"@[0-9a-f]{40}$", ref), f"{wf_path.relative_to(root)}:{line_no} unpinned action reference: {ref}"

forbidden_exts = (
    ".deb", ".dmg", ".pkg", ".iso", ".exe", ".msi", ".appimage",
    ".zip", ".tar.gz", ".p12", ".provisionprofile", ".mobileprovision",
    ".pem", ".key", ".pyc",
)
forbidden_tokens = (
    "/" + "Users/",
    "/" + "Volumes/",
    "SSD" + "128",
    "gh" + "o_",
    "gh" + "p_",
    "github_" + "pat_",
    "AIza" + "Sy",
    "sk-" + "proj-",
    "BEGIN " + "PRIVATE KEY",
    "BEGIN RSA " + "PRIVATE KEY",
)
forbidden_ci_tokens = (
    "cloud" + "flare",
    "zero-" + "cost",
    "0-" + "cost",
    "planned-" + "phase",
)

for rel in rel_paths:
    low = rel.lower()
    if any(low.endswith(ext) for ext in forbidden_exts):
        raise AssertionError(f"Forbidden binary/cert/artifact in git tree: {rel}")
    if low.endswith((".svg", ".png")):
        assert rel in readme_text, f"Orphan unembedded image in git tree: {rel}"
    p = root / rel
    if not p.is_file():
        continue
    if low.endswith((".jpg", ".jpeg", ".webp", ".png", ".svg")):
        assert p.stat().st_size <= 2 * 1024 * 1024, f"Oversized media asset (> 2 MiB) in git tree: {rel}"
    raw_bytes = p.read_bytes()
    if low.endswith((".sh", ".py", ".yml", ".yaml", ".chroot")) or "/DEBIAN/" in rel:
        assert b"\r\n" not in raw_bytes, f"CRLF line ending found in Linux/CI script: {rel}"
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        continue
    if rel != "tests/verify_repo.sh":
        assert "support@" + "nido-holdings.com" not in text, f"Deprecated support email found in {rel}; use contact@nido-holdings.com"
        assert "educenter-ai-" + "proxy" not in text, f"Deprecated cross-brand AI proxy URL found in {rel}; use ai-proxy.nido-holdings.com"
    for tok in forbidden_tokens:
        if tok in text:
            raise AssertionError(f"Forbidden local path or secret prefix '{tok}' found in {rel}")
    low_text = text.lower()
    for ctok in forbidden_ci_tokens:
        if ctok in low_text:
            raise AssertionError(f"Forbidden internal infra/roadmap detail '{ctok}' found in {rel}")

print(f"Audited {len(rel_paths)} non-ignored files: zero binaries, zero secrets, zero local paths, zero orphan assets.")
PY
pass "Public repo hygiene and leak audit passed"

echo ""
echo "✅ All ${PASS_COUNT} verification gates passed cleanly!"
