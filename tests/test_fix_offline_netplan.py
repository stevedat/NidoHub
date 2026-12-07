#!/usr/bin/env python3
"""Unit tests for `/usr/libexec/ubuntu-nido/fix-offline-netplan`."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = (
    REPO_ROOT
    / "packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/fix-offline-netplan"
)
UNIT_PATH = (
    REPO_ROOT
    / "packages/nido-desktop-settings/files/usr/lib/systemd/system/nido-offline-netplan-fix.service"
)


def _load_module():
    loader = importlib.machinery.SourceFileLoader("fix_offline_netplan", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


MOD = _load_module()


class TestFixOfflineNetplan(unittest.TestCase):
    def test_exact_subiquity_offline_stub_gets_dhcp4(self) -> None:
        raw = (
            "# This is the network config written by 'subiquity'\n"
            "network:\n"
            "  ethernets:\n"
            "    enp2s0:\n"
            "      match:\n"
            "        macaddress: 00:0c:29:5b:56:d7\n"
            "      set-name: enp2s0\n"
            "  version: 2\n"
        )
        updated, patched = MOD.patch_netplan_text(raw)
        self.assertEqual(patched, ["enp2s0"])
        expected = (
            "# This is the network config written by 'subiquity'\n"
            "network:\n"
            "  ethernets:\n"
            "    enp2s0:\n"
            "      match:\n"
            "        macaddress: 00:0c:29:5b:56:d7\n"
            "      set-name: enp2s0\n"
            "      dhcp4: true\n"
            "  version: 2\n"
        )
        self.assertEqual(updated, expected)
        # Running a second time is strictly a no-op.
        self.assertEqual(MOD.patch_netplan_text(updated), (updated, []))

    def test_empty_inline_brace_stub_and_mixed_static_nic(self) -> None:
        raw = (
            "# This is the network config written by 'subiquity'\n"
            "network:\n"
            "  version: 2\n"
            "  ethernets:\n"
            "    enp1s0: {}\n"
            "    enp2s0:\n"
            "      addresses: [10.20.0.10/24]\n"
            "    enp3s0:\n"
            "      optional: true\n"
            "      wakeonlan: false\n"
        )
        updated, patched = MOD.patch_netplan_text(raw)
        self.assertEqual(patched, ["enp1s0", "enp3s0"])
        self.assertIn("    enp1s0:\n      dhcp4: true\n", updated)
        self.assertIn("    enp2s0:\n      addresses: [10.20.0.10/24]\n", updated)
        self.assertEqual(updated.count("dhcp4: true"), 2)

    def test_preserves_static_and_explicit_dhcp4_false_and_ipv6(self) -> None:
        for snippet in (
            "      dhcp4: false\n",
            "      dhcp6: true\n",
            "      addresses:\n        - 192.168.54.10/24\n",
            "      link-local: []\n",
            "      routes:\n        - to: default\n          via: 192.168.54.1\n",
        ):
            raw = (
                "# This is the network config written by 'subiquity'\n"
                "network:\n"
                "  ethernets:\n"
                "    enp2s0:\n"
                f"{snippet}"
                "  version: 2\n"
            )
            self.assertEqual(MOD.patch_netplan_text(raw), (raw, []), snippet)

    def test_preserves_bridge_bond_and_vlan_members(self) -> None:
        raw = (
            "# This is the network config written by 'subiquity'\n"
            "network:\n"
            "  ethernets:\n"
            "    eth0:\n"
            "      match:\n"
            "        macaddress: aa:bb:cc:dd:ee:01\n"
            "    eth1:\n"
            "      match:\n"
            "        macaddress: aa:bb:cc:dd:ee:02\n"
            "    eth2:\n"
            "      match:\n"
            "        macaddress: aa:bb:cc:dd:ee:03\n"
            "    eth3:\n"
            "      match:\n"
            "        macaddress: aa:bb:cc:dd:ee:04\n"
            "  bridges:\n"
            "    br0:\n"
            "      interfaces: [eth0]\n"
            "  bonds:\n"
            "    bond0:\n"
            "      interfaces:\n"
            "        - eth1\n"
            "  vlans:\n"
            "    vlan10:\n"
            "      id: 10\n"
            "      link: eth2\n"
            "  version: 2\n"
        )
        updated, patched = MOD.patch_netplan_text(raw)
        self.assertEqual(patched, ["eth3"])
        self.assertEqual(updated.count("dhcp4: true"), 1)

    def test_ignores_non_subiquity_and_nm_all_files(self) -> None:
        custom = (
            "# Custom hand-crafted netplan file\n"
            "network:\n"
            "  ethernets:\n"
            "    enp2s0:\n"
            "      set-name: enp2s0\n"
            "  version: 2\n"
        )
        self.assertEqual(MOD.patch_netplan_text(custom), (custom, []))

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            nm = d / "01-network-manager-all.yaml"
            # Even if marker appeared in 01-network-manager-all.yaml, filename is skipped.
            nm_txt = (
                "# This is the network config written by 'subiquity'\n"
                "network:\n"
                "  ethernets:\n"
                "    enp2s0: {}\n"
            )
            nm.write_text(nm_txt, encoding="utf-8")
            nm.chmod(0o600)
            rc, changed = MOD.process_netplan_dir(d, run_generate=False)
            self.assertEqual(rc, 0)
            self.assertEqual(changed, [])
            self.assertEqual(nm.read_text(encoding="utf-8"), nm_txt)

    def test_preserves_0600_mode_and_reverts_on_netplan_generate_failure(self) -> None:
        raw = (
            "# This is the network config written by 'subiquity'\n"
            "network:\n"
            "  ethernets:\n"
            "    enp2s0:\n"
            "      match:\n"
            "        macaddress: 00:0c:29:5b:56:d7\n"
            "      set-name: enp2s0\n"
            "  version: 2\n"
        )
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            cfg = d / "00-installer-config.yaml"
            cfg.write_text(raw, encoding="utf-8")
            cfg.chmod(0o644)  # Clamped down to 0600

            fake_fail = mock.Mock(returncode=1, stderr="simulated parse error", stdout="")
            with (
                mock.patch.object(MOD.shutil, "which", return_value="/usr/sbin/netplan"),
                mock.patch.object(MOD.subprocess, "run", return_value=fake_fail) as mrun,
            ):
                rc, changed = MOD.process_netplan_dir(d, run_generate=True)
            self.assertEqual(rc, 1)
            self.assertEqual(changed, [])
            self.assertEqual(cfg.read_text(encoding="utf-8"), raw)
            self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o600)
            mrun.assert_called_once()

            fake_ok = mock.Mock(returncode=0, stderr="", stdout="")
            with (
                mock.patch.object(MOD.shutil, "which", return_value="/usr/sbin/netplan"),
                mock.patch.object(MOD.subprocess, "run", return_value=fake_ok),
            ):
                rc2, changed2 = MOD.process_netplan_dir(d, run_generate=True)
            self.assertEqual(rc2, 0)
            self.assertEqual(len(changed2), 1)
            self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o600)
            self.assertIn("      dhcp4: true\n", cfg.read_text(encoding="utf-8"))

    def test_systemd_unit_guards_live_session_and_ordering(self) -> None:
        txt = UNIT_PATH.read_text(encoding="utf-8")
        self.assertIn("ConditionPathExists=!/snap/ubuntu-desktop-bootstrap", txt)
        self.assertIn("ConditionPathExists=!/run/casper-md5check.json", txt)
        self.assertIn("Before=network-pre.target NetworkManager.service systemd-networkd.service", txt)
        self.assertIn("ExecStart=/usr/libexec/ubuntu-nido/fix-offline-netplan", txt)
        self.assertIn("WantedBy=multi-user.target", txt)


if __name__ == "__main__":
    unittest.main()
