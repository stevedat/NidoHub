#!/usr/bin/env python3
"""Zero-Touch Mass Deployment Generator for NidoOS School Labs & Enterprise Fleets.

Generates production-ready artifacts from a single NidoOS ISO base:
1. `autoinstall` : Touchless USB Subiquity `autoinstall.yaml`
2. `pxe`       : ProxyDHCP `dnsmasq.conf` + iPXE menu + per-MAC autoinstall folders
3. `clone-kit` : `apt-cacher-ng` LAN cache config + Golden PC `nido-sysprep` helper
4. `identity`  : Mode A (shared reset + SMB/WebDAV mount) & Mode B (SSSD/AD/FreeIPA + quota)
"""

from __future__ import annotations

import argparse
import csv
import ipaddress
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

SAFE_USERNAME_RE = re.compile(r"^[a-z][a-z0-9._-]{1,30}$")
SAFE_HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9.-]{0,62}$")
SAFE_GROUP_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SAFE_SSH_KEY_RE = re.compile(
    r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521)\s+[A-Za-z0-9+/=]{16,}(\s+[^\r\n]*)?$"
)
SAFE_URL_RE = re.compile(r"^https?://[A-Za-z0-9._:\-\[\]/]+$")
MAC_RE = re.compile(r"^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$")
RESERVED_USERS = frozenset({"root", "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news", "uucp", "proxy", "www-data", "backup", "nobody", "gdm"})


def validate_username(name: str) -> str:
    val = name.strip()
    if not SAFE_USERNAME_RE.match(val) or val in RESERVED_USERS or val.startswith("systemd-"):
        raise ValueError(f"Invalid or reserved Linux username: {name!r}")
    return val


def validate_ssh_pubkey(key: str) -> str:
    val = key.strip()
    if "\n" in val or "\r" in val or not SAFE_SSH_KEY_RE.match(val):
        raise ValueError("Invalid SSH public key format (expected single-line ssh-ed25519/ssh-rsa/ecdsa key).")
    return val


def validate_url(url: str, *, allow_empty: bool = False) -> str:
    val = url.strip().rstrip("/")
    if not val and allow_empty:
        return ""
    if not SAFE_URL_RE.match(val):
        raise ValueError(f"Unsafe or malformed URL: {url!r}")
    return val


def _yaml_quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def generate_autoinstall(
    *,
    hostname: str,
    admin_user: str,
    ssh_pubkey: str,
    server_url: str,
    enroll_token: str,
    group_hint: str = "lab-default",
    student_user: str = "hocsinh",
    student_password_hash: str = "!",
    apt_cache_url: str = "",
    apt_repo_url: str = "https://apt.nido-holdings.com",
    allow_ssh_from: list[str] | None = None,
    timezone: str = "Asia/Ho_Chi_Minh",
    allow_insecure_http: bool = False,
) -> str:
    """Generate a validated Subiquity `autoinstall.yaml` (cloud-init autoinstall schema v1)."""
    host_clean = hostname.strip()
    if not SAFE_HOSTNAME_RE.match(host_clean):
        raise ValueError(f"Invalid hostname: {hostname!r}")
    admin_clean = validate_username(admin_user)
    pub_clean = validate_ssh_pubkey(ssh_pubkey)
    srv_clean = validate_url(server_url)
    if srv_clean.startswith("http://") and not allow_insecure_http:
        raise ValueError("Fleet Server URL in autoinstall must use https:// (pass allow_insecure_http=True only for dev).")
    repo_clean = validate_url(apt_repo_url)
    cache_clean = validate_url(apt_cache_url, allow_empty=True)
    grp_clean = group_hint.strip()
    if not SAFE_GROUP_RE.match(grp_clean):
        raise ValueError(f"Invalid fleet group name: {group_hint!r}")
    tok_clean = enroll_token.strip()
    if not tok_clean or any(c.isspace() for c in tok_clean):
        raise ValueError("Invalid enrollment token.")

    stu_clean = validate_username(student_user) if student_user else ""
    ssh_cidrs = [c.strip() for c in (allow_ssh_from or []) if c.strip()]
    for cidr in ssh_cidrs:
        ipaddress.ip_network(cidr, strict=False)

    pending_json = json.dumps(
        {"serverUrl": srv_clean, "enrollToken": tok_clean, "groupHint": grp_clean},
        ensure_ascii=False,
    )

    late_cmds: list[str] = []
    if cache_clean:
        late_cmds.append(
            "printf 'Acquire::http::Proxy \"%s\";\\nAcquire::https::Proxy \"DIRECT\";\\n' "
            f"{shlex.quote(cache_clean)} > /target/etc/apt/apt.conf.d/60-nido-fleet-proxy"
        )

    late_cmds.extend(
        [
            "curtin in-target --target=/target -- apt-get update",
            "curtin in-target --target=/target -- env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nido-fleet-agent openssh-server",
            "mkdir -p /target/etc/ubuntu-nido/fleet && chmod 0700 /target/etc/ubuntu-nido/fleet",
            f"printf '%s\\n' {shlex.quote(pending_json)} > /target/etc/ubuntu-nido/fleet/pending-enroll.json",
            "chmod 0600 /target/etc/ubuntu-nido/fleet/pending-enroll.json",
            "curtin in-target --target=/target -- systemctl enable nido-fleet-firstboot.service nido-session-reset.service",
            f"rm -f /target/etc/ssh/sshd_config.d/50-nido-fleet.conf && printf 'PasswordAuthentication no\\nKbdInteractiveAuthentication no\\nPubkeyAuthentication yes\\nPermitRootLogin no\\nAllowUsers %s\\n' {shlex.quote(admin_clean)} > /target/etc/ssh/sshd_config.d/50-nido-fleet.conf",
        ]
    )

    if stu_clean:
        late_cmds.extend(
            [
                f"curtin in-target --target=/target -- id -u {shlex.quote(stu_clean)} >/dev/null 2>&1 || curtin in-target --target=/target -- useradd -m -s /bin/bash -G audio,video,plugdev {shlex.quote(stu_clean)}",
                f"curtin in-target --target=/target -- passwd -d {shlex.quote(stu_clean)} >/dev/null 2>&1 || true"
                if student_password_hash == ""
                else f"curtin in-target --target=/target -- usermod -L {shlex.quote(stu_clean)} >/dev/null 2>&1 || true",
                f"mkdir -p /target/var/lib/nido-edu && rm -rf /target/var/lib/nido-edu/skel-golden && cp -a /target/etc/skel /target/var/lib/nido-edu/skel-golden",
            ]
        )

    fw_args = ["--force", "--profile", "lab"]
    for cidr in ssh_cidrs:
        fw_args.extend(["--allow-ssh-from", cidr])
    late_cmds.append(
        f"curtin in-target --target=/target -- /usr/libexec/ubuntu-nido/configure-firewall {' '.join(shlex.quote(a) for a in fw_args)} || true"
    )

    lines = [
        "#cloud-config",
        "autoinstall:",
        "  version: 1",
        "  locale: vi_VN.UTF-8",
        "  keyboard:",
        "    layout: us",
        f"  timezone: {_yaml_quote(timezone)}",
        "  identity:",
        f"    hostname: {_yaml_quote(host_clean)}",
        f"    username: {_yaml_quote(admin_clean)}",
        "    password: \"!\"",
        "  ssh:",
        "    install-server: true",
        "    allow-pw: false",
        "    authorized-keys:",
        f"      - {_yaml_quote(pub_clean)}",
        "  storage:",
        "    layout:",
        "      name: lvm",
        "      sizing-policy: all",
        "  updates: security",
        "  apt:",
    ]
    if cache_clean:
        lines.extend(
            [
                "    proxy:",
                f"      http: {_yaml_quote(cache_clean)}",
            ]
        )
    lines.extend(
        [
            "    sources:",
            "      nidoos:",
            f"        source: {_yaml_quote(f'deb {repo_clean} resolute main')}",
            "  late-commands:",
        ]
    )
    for cmd in late_cmds:
        lines.append(f"    - {_yaml_quote(cmd)}")

    return "\n".join(lines) + "\n"


def generate_pxe_bundle(
    *,
    out_dir: Path,
    server_ip: str,
    subnet_cidr: str,
    iso_http_url: str,
    autoinstall_template_kwargs: dict[str, Any],
    mac_csv_path: Path | None = None,
) -> dict[str, Any]:
    """Generate ProxyDHCP dnsmasq + iPXE + per-MAC autoinstall HTTP directory tree."""
    ipaddress.ip_address(server_ip)
    net = ipaddress.ip_network(subnet_cidr, strict=False)
    iso_clean = validate_url(iso_http_url)

    out_dir.mkdir(parents=True, exist_ok=True)
    tftp_dir = out_dir / "tftp"
    http_dir = out_dir / "http"
    tftp_dir.mkdir(exist_ok=True)
    http_dir.mkdir(exist_ok=True)

    # ProxyDHCP configuration: coexists safely with school router DHCP
    dnsmasq_conf = "\n".join(
        [
            "# NidoOS ProxyDHCP + TFTP configuration (safe alongside existing school DHCP server)",
            f"dhcp-range={net.network_address},proxy,{net.netmask}",
            "dhcp-no-override",
            "pxe-service=X86PC, \"NidoOS PXE Boot (BIOS)\", ipxe.pxe",
            "pxe-service=X86-64_EFI, \"NidoOS PXE Boot (UEFI x64)\", ipxe.efi",
            "pxe-service=ARM64_EFI, \"NidoOS PXE Boot (UEFI ARM64)\", snponly-arm64.efi",
            "dhcp-match=set:ipxe,175",
            f"dhcp-boot=tag:ipxe,http://{server_ip}:8088/boot.ipxe",
            "enable-tftp",
            f"tftp-root={tftp_dir}",
            "log-dhcp",
        ]
    ) + "\n"
    (out_dir / "dnsmasq.conf").write_text(dnsmasq_conf, encoding="utf-8")

    boot_ipxe = "\n".join(
        [
            "#!ipxe",
            "set menu-timeout 5000",
            f"set base-url http://{server_ip}:8088",
            "menu NidoOS Zero-Touch Lab Network Installer",
            "item install-mac Auto-install NidoOS by MAC inventory",
            "item shell Drop to iPXE shell",
            "choose --timeout ${menu-timeout} --default install-mac target || goto install-mac",
            "goto ${target}",
            "",
            ":install-mac",
            "set mac-slug ${mac:hexhyp}",
            f"kernel ${{base-url}}/vmlinuz initrd=initrd ip=dhcp url={iso_clean} autoinstall ds=nocloud-net;s=${{base-url}}/hosts/${{mac-slug}}/ ---",
            "initrd ${base-url}/initrd",
            "boot",
            "",
            ":shell",
            "shell",
        ]
    ) + "\n"
    (http_dir / "boot.ipxe").write_text(boot_ipxe, encoding="utf-8")

    # Default host profile + per-MAC directories
    hosts_generated: list[str] = []
    hosts_dir = http_dir / "hosts"
    hosts_dir.mkdir(exist_ok=True)
    default_dir = hosts_dir / "default"
    default_dir.mkdir(exist_ok=True)
    (default_dir / "meta-data").write_text("instance-id: nidoos-default\n", encoding="utf-8")
    (default_dir / "user-data").write_text(
        generate_autoinstall(**autoinstall_template_kwargs),
        encoding="utf-8",
    )

    if mac_csv_path and mac_csv_path.is_file():
        with mac_csv_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                mac = (row.get("mac") or "").strip().lower()
                if not MAC_RE.match(mac):
                    raise ValueError(f"Invalid MAC address in inventory CSV: {mac!r}")
                mac_slug = mac.replace(":", "-")
                host = (row.get("hostname") or "").strip()
                grp = (row.get("group") or autoinstall_template_kwargs.get("group_hint") or "lab-default").strip()
                kw = dict(autoinstall_template_kwargs, hostname=host, group_hint=grp)
                mdir = hosts_dir / mac_slug
                mdir.mkdir(exist_ok=True)
                (mdir / "meta-data").write_text(f"instance-id: nidoos-{mac_slug}\nlocal-hostname: {host}\n", encoding="utf-8")
                (mdir / "user-data").write_text(generate_autoinstall(**kw), encoding="utf-8")
                hosts_generated.append(mac_slug)

    serve_sh = "\n".join(
        [
            "#!/usr/bin/env bash",
            "set -euo pipefail",
            'DIR="$(cd "$(dirname "$0")" && pwd)"',
            'echo "Extract /casper/vmlinuz and /casper/initrd from NidoOS ISO into ${DIR}/http/"',
            'echo "Place ipxe.pxe, ipxe.efi, snponly-arm64.efi in ${DIR}/tftp/"',
            'python3 -m http.server 8088 --directory "${DIR}/http" &',
            'HTTP_PID=$!',
            'trap "kill $HTTP_PID 2>/dev/null || true" EXIT',
            'exec dnsmasq --no-daemon --conf-file="${DIR}/dnsmasq.conf"',
        ]
    ) + "\n"
    serve_path = out_dir / "serve-pxe.sh"
    serve_path.write_text(serve_sh, encoding="utf-8")
    serve_path.chmod(0o755)

    return {
        "outDir": str(out_dir),
        "dnsmasqConf": str(out_dir / "dnsmasq.conf"),
        "bootIpxe": str(http_dir / "boot.ipxe"),
        "hostsGenerated": hosts_generated,
    }


def generate_clone_and_cache_bundle(
    *,
    out_dir: Path,
    cache_port: int = 3142,
    server_url: str = "https://fleet.school.local",
    enroll_token: str = "TOKEN_HERE",
    group_hint: str = "lab-01",
    cache_url: str = "http://192.168.10.2:3142",
) -> dict[str, Any]:
    """Generate apt-cacher-ng LAN config + Golden PC preparation script for Clonezilla/FOG."""
    out_dir.mkdir(parents=True, exist_ok=True)
    srv_clean = validate_url(server_url)
    cache_clean = validate_url(cache_url)

    acng_conf = "\n".join(
        [
            "# NidoOS Lab Local APT Cache (apt-cacher-ng)",
            f"Port: {int(cache_port)}",
            "CacheDir: /var/cache/apt-cacher-ng",
            "LogDir: /var/log/apt-cacher-ng",
            "BindAddress: 0.0.0.0",
            "PassThroughPattern: ^(apt\\.nido-holdings\\.com|ubuntu-nido-apt\\.pages\\.dev):443$",
            "ExThreshold: 14",
            "MaxStandbyConThreads: 16",
            "LocalDirs: acng-doc /usr/share/doc/apt-cacher-ng",
        ]
    ) + "\n"
    (out_dir / "acng.conf").write_text(acng_conf, encoding="utf-8")

    (out_dir / "60-nido-fleet-proxy").write_text(
        f'Acquire::http::Proxy "{cache_clean}";\nAcquire::https::Proxy "DIRECT";\n',
        encoding="utf-8",
    )

    prep_sh = "\n".join(
        [
            "#!/usr/bin/env bash",
            "set -euo pipefail",
            "# Run on Golden PC immediately before capturing Clonezilla / FOG multicast image",
            "if [ \"$(id -u)\" -ne 0 ]; then echo 'Run as root (sudo).' >&2; exit 1; fi",
            "apt-get clean",
            "rm -rf /tmp/* /var/tmp/* /home/*/.cache/* /home/*/.local/share/nido-hub/*",
            "find /home -maxdepth 3 \\( -name '.env' -o -name '.env.local' -o -name '*.key' \\) -delete 2>/dev/null || true",
            "if [ -d /etc/skel ]; then rm -rf /var/lib/nido-edu/skel-golden && mkdir -p /var/lib/nido-edu && cp -a /etc/skel /var/lib/nido-edu/skel-golden; fi",
            f"nido-sysprep --enroll-server {shlex.quote(srv_clean)} --enroll-token {shlex.quote(enroll_token.strip())} --group {shlex.quote(group_hint.strip())}",
            "systemctl enable nido-fleet-firstboot.service nido-session-reset.service",
            "echo 'Golden PC prepared safely. Power off NOW and capture disk image.'",
        ]
    ) + "\n"
    prep_path = out_dir / "prepare-golden-pc.sh"
    prep_path.write_text(prep_sh, encoding="utf-8")
    prep_path.chmod(0o755)
    return {
        "outDir": str(out_dir),
        "acngConf": str(out_dir / "acng.conf"),
        "prepareScript": str(prep_path),
    }


def generate_identity_bundle(
    *,
    out_dir: Path,
    domain: str = "school.local",
    realm: str = "SCHOOL.LOCAL",
    ldap_uri: str = "ldaps://dc01.school.local",
    search_base: str = "dc=school,dc=local",
    smb_submit_share: str = "//fileserver.school.local/NopBai",
) -> dict[str, Any]:
    """Generate Mode A (Shared Reset + SMB submission mount) & Mode B (SSSD/AD + pam_mkhomedir)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    # Mode A: systemd automount + mount for shared lab submission directory
    mode_a_dir = out_dir / "mode-a-shared-reset"
    mode_a_dir.mkdir(exist_ok=True)
    (mode_a_dir / "mnt-nopbai.mount").write_text(
        "\n".join(
            [
                "[Unit]",
                "Description=Mount School Lab Student Submission Share",
                "After=network-online.target",
                "",
                "[Mount]",
                f"What={smb_submit_share}",
                "Where=/mnt/nopbai",
                "Type=cifs",
                "Options=guest,vers=3.0,iocharset=utf8,file_mode=0664,dir_mode=0775",
                "",
                "[Install]",
                "WantedBy=multi-user.target",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (mode_a_dir / "mnt-nopbai.automount").write_text(
        "\n".join(
            [
                "[Unit]",
                "Description=Automount Student Submission Share",
                "",
                "[Automount]",
                "Where=/mnt/nopbai",
                "TimeoutIdleSec=300",
                "",
                "[Install]",
                "WantedBy=multi-user.target",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Mode B: SSSD AD/FreeIPA + pam_mkhomedir + quota template
    mode_b_dir = out_dir / "mode-b-central-identity"
    mode_b_dir.mkdir(exist_ok=True)
    sssd_conf = "\n".join(
        [
            "[sssd]",
            f"domains = {domain.strip()}",
            "config_file_version = 2",
            "services = nss, pam",
            "",
            f"[domain/{domain.strip()}]",
            "id_provider = ldap",
            "auth_provider = krb5",
            f"krb5_realm = {realm.strip().upper()}",
            f"ldap_uri = {ldap_uri.strip()}",
            f"ldap_search_base = {search_base.strip()}",
            "ldap_id_use_start_tls = True",
            "cache_credentials = True",
            "override_homedir = /home/%u",
            "default_shell = /bin/bash",
            "fallback_homedir = /home/%u",
        ]
    ) + "\n"
    sssd_path = mode_b_dir / "sssd.conf"
    sssd_path.write_text(sssd_conf, encoding="utf-8")
    sssd_path.chmod(0o600)

    (mode_b_dir / "enable-central-identity.sh").write_text(
        "\n".join(
            [
                "#!/usr/bin/env bash",
                "set -euo pipefail",
                "DEBIAN_FRONTEND=noninteractive apt-get install -y sssd-ldap sssd-krb5 libpam-sss libnss-sss quota cifs-utils",
                "pam-auth-update --enable mkhomedir",
                "install -m 0600 sssd.conf /etc/sssd/sssd.conf",
                "systemctl enable --now sssd.service",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "outDir": str(out_dir),
        "modeADir": str(mode_a_dir),
        "modeBDir": str(mode_b_dir),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="NidoOS Zero-Touch Mass Deployment Generator")
    sub = p.add_subparsers(dest="cmd", required=True)

    pa = sub.add_parser("autoinstall", help="Generate Subiquity autoinstall.yaml")
    pa.add_argument("--hostname", required=True)
    pa.add_argument("--admin-user", default="admin-lab")
    pa.add_argument("--ssh-pubkey", required=True)
    pa.add_argument("--server", required=True)
    pa.add_argument("--token", required=True)
    pa.add_argument("--group", default="lab-default")
    pa.add_argument("--student-user", default="hocsinh")
    pa.add_argument("--apt-cache", default="")
    pa.add_argument("--allow-ssh-from", action="append", default=[])
    pa.add_argument("--allow-insecure-http", action="store_true")
    pa.add_argument("--out", type=Path, required=True)

    px = sub.add_parser("pxe", help="Generate ProxyDHCP + iPXE LAN boot bundle")
    px.add_argument("--out-dir", type=Path, required=True)
    px.add_argument("--server-ip", required=True)
    px.add_argument("--subnet", required=True)
    px.add_argument("--iso-url", required=True)
    px.add_argument("--admin-user", default="admin-lab")
    px.add_argument("--ssh-pubkey", required=True)
    px.add_argument("--fleet-server", required=True)
    px.add_argument("--token", required=True)
    px.add_argument("--group", default="lab-default")
    px.add_argument("--mac-csv", type=Path, default=None)

    pc = sub.add_parser("clone-kit", help="Generate apt-cacher-ng + Clonezilla sysprep kit")
    pc.add_argument("--out-dir", type=Path, required=True)
    pc.add_argument("--server", required=True)
    pc.add_argument("--token", required=True)
    pc.add_argument("--group", default="lab-01")
    pc.add_argument("--cache-url", default="http://192.168.10.2:3142")

    pi = sub.add_parser("identity", help="Generate Mode A (Shared Reset) & Mode B (SSSD/AD) bundles")
    pi.add_argument("--out-dir", type=Path, required=True)
    pi.add_argument("--domain", default="school.local")
    pi.add_argument("--ldap-uri", default="ldaps://dc01.school.local")
    pi.add_argument("--search-base", default="dc=school,dc=local")
    pi.add_argument("--smb-share", default="//fileserver.school.local/NopBai")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "autoinstall":
        yaml_txt = generate_autoinstall(
            hostname=args.hostname,
            admin_user=args.admin_user,
            ssh_pubkey=args.ssh_pubkey,
            server_url=args.server,
            enroll_token=args.token,
            group_hint=args.group,
            student_user=args.student_user,
            apt_cache_url=args.apt_cache,
            allow_ssh_from=args.allow_ssh_from,
            allow_insecure_http=bool(args.allow_insecure_http),
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(yaml_txt, encoding="utf-8")
        print(json.dumps({"ok": True, "out": str(args.out)}))
        return 0
    if args.cmd == "pxe":
        res = generate_pxe_bundle(
            out_dir=args.out_dir,
            server_ip=args.server_ip,
            subnet_cidr=args.subnet,
            iso_http_url=args.iso_url,
            autoinstall_template_kwargs={
                "hostname": "lab-pc-pxe",
                "admin_user": args.admin_user,
                "ssh_pubkey": args.ssh_pubkey,
                "server_url": args.fleet_server,
                "enroll_token": args.token,
                "group_hint": args.group,
            },
            mac_csv_path=args.mac_csv,
        )
        print(json.dumps({"ok": True, **res}, indent=2))
        return 0
    if args.cmd == "clone-kit":
        res = generate_clone_and_cache_bundle(
            out_dir=args.out_dir,
            server_url=args.server,
            enroll_token=args.token,
            group_hint=args.group,
            cache_url=args.cache_url,
        )
        print(json.dumps({"ok": True, **res}, indent=2))
        return 0
    if args.cmd == "identity":
        res = generate_identity_bundle(
            out_dir=args.out_dir,
            domain=args.domain,
            ldap_uri=args.ldap_uri,
            search_base=args.search_base,
            smb_submit_share=args.smb_share,
        )
        print(json.dumps({"ok": True, **res}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
