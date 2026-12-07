import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "iso-builder" / "scripts"))
import prune_snap_seed as pss  # noqa: E402


MULTILINE_SEED = """snaps:
  -
    name: core24
    channel: stable
    file: core24_1588.snap
  -
    name: snapd
    channel: stable
    file: snapd_26869.snap
  -
    name: bare
    channel: stable
    file: bare_5.snap
  -
    name: gnome-46-2404
    channel: stable/ubuntu-26.04
    file: gnome-46-2404_154.snap
  -
    name: gtk-common-themes
    channel: stable/ubuntu-26.04
    file: gtk-common-themes_1535.snap
  -
    name: mesa-2404
    channel: stable/ubuntu-26.04
    file: mesa-2404_1166.snap
  -
    name: prompting-client
    channel: 1/stable/ubuntu-26.04
    file: prompting-client_203.snap
  -
    name: desktop-security-center
    channel: 1/stable/ubuntu-26.04
    file: desktop-security-center_149.snap
  -
    name: firefox
    channel: stable/ubuntu-26.04
    file: firefox_8105.snap
  -
    name: snap-store
    channel: 2/stable/ubuntu-26.04
    file: snap-store_1368.snap
  -
    name: snapd-desktop-integration
    channel: stable/ubuntu-26.04
    file: snapd-desktop-integration_363.snap
  -
    name: thunderbird
    channel: stable/ubuntu-26.04
    file: thunderbird_1045.snap
"""

INLINE_LIVE_SEED = """snaps:
  - name: core24
    channel: stable
    file: core24_1588.snap
  - name: snapd
    channel: stable
    file: snapd_26869.snap
  - name: bare
    channel: stable
    file: bare_5.snap
  - name: snap-store
    channel: 2/stable/ubuntu-26.04
    file: snap-store_1368.snap
  - name: ubuntu-desktop-bootstrap
    channel: 26.04/stable
    classic: true
    file: ubuntu-desktop-bootstrap_590.snap
"""


def _touch(path: Path, content: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


class PruneSnapSeedTest(unittest.TestCase):
    def test_prune_base_rootfs_multiline_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _touch(root / "var/lib/snapd/seed/seed.yaml", MULTILINE_SEED.encode("utf-8"))
            for f in (
                "core24_1588.snap",
                "snapd_26869.snap",
                "bare_5.snap",
                "gnome-46-2404_154.snap",
                "gtk-common-themes_1535.snap",
                "mesa-2404_1166.snap",
                "prompting-client_203.snap",
                "desktop-security-center_149.snap",
                "firefox_8105.snap",
                "snap-store_1368.snap",
                "snapd-desktop-integration_363.snap",
                "thunderbird_1045.snap",
            ):
                _touch(root / "var/lib/snapd/seed/snaps" / f, f.encode("utf-8"))
                _touch(root / "var/lib/snapd/snaps" / f, f.encode("utf-8"))
            for a in (
                "snap-store_1368.assert",
                "firefox_8105.assert",
                "thunderbird_1045.assert",
                "desktop-security-center_149.assert",
                "snapd-desktop-integration_363.assert",
                "core24_1588.assert",
            ):
                _touch(root / "var/lib/snapd/seed/assertions" / a)

            _touch(root / "var/lib/snapd/state.json", b"{}")
            _touch(
                root / "var/lib/snapd/dbus-1/services/org.freedesktop.PackageKit.service",
                b"[D-BUS Service]\nName=org.freedesktop.PackageKit\nX-Snap=snap-store\n",
            )
            _touch(root / "var/lib/snapd/desktop/applications/snap-store_snap-store.desktop")
            _touch(root / "var/lib/snapd/desktop/applications/mimeinfo.cache")
            _touch(root / "snap/bin/snap-store")
            _touch(root / "snap/bin/snap-store.show-updates")
            _touch(root / "etc/systemd/user/snap.snap-store.packagekit-session-installer.service")
            _touch(root / r"etc/systemd/system/snap-snap\x2dstore-1368.mount")
            _touch(root / r"etc/systemd/system/multi-user.target.wants/snap-snap\x2dstore-1368.mount")
            _touch(root / "etc/systemd/system/snap-core24-1588.mount")

            removed, deleted = pss.prune_rootfs(root, reset_state=True)
            self.assertEqual(
                set(removed),
                {"snap-store", "desktop-security-center", "firefox", "thunderbird", "snapd-desktop-integration"},
            )
            self.assertGreater(deleted, 10)
            self.assertFalse((root / "var/lib/snapd/state.json").exists())
            self.assertFalse((root / "var/lib/snapd/dbus-1/services/org.freedesktop.PackageKit.service").exists())
            self.assertFalse((root / r"etc/systemd/system/snap-snap\x2dstore-1368.mount").exists())
            self.assertFalse((root / "snap/bin/snap-store").exists())
            self.assertTrue((root / "var/lib/snapd/seed/snaps/core24_1588.snap").is_file())
            self.assertTrue((root / "var/lib/snapd/seed/assertions/core24_1588.assert").is_file())
            self.assertTrue((root / "etc/systemd/system/snap-core24-1588.mount").is_file())

            pss.verify_rootfs(root)

            # Verify fails if any single unwanted artifact reappears
            _touch(root / "snap/bin/snap-store")
            with self.assertRaises(ValueError):
                pss.verify_rootfs(root)

    def test_inline_live_delta_preserves_classic_installer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            delta = Path(tmp)
            _touch(delta / "var/lib/snapd/seed/seed.yaml", INLINE_LIVE_SEED.encode("utf-8"))
            _touch(delta / "var/lib/snapd/seed/snaps/ubuntu-desktop-bootstrap_590.snap", b"inst")
            _touch(delta / "var/lib/snapd/apparmor/profiles/snap-update-ns.snap-store")

            removed, _ = pss.prune_rootfs(delta, require_installer=True, delta_only=True)
            self.assertEqual(removed, ["snap-store"])
            out_yaml = (delta / "var/lib/snapd/seed/seed.yaml").read_text(encoding="utf-8")
            self.assertIn("name: ubuntu-desktop-bootstrap", out_yaml)
            self.assertIn("classic: true", out_yaml)
            self.assertNotIn("snap-store", out_yaml)
            pss.verify_rootfs(delta, require_installer=True, delta_only=True)

            # Missing installer fails when --require-installer is requested
            (delta / "var/lib/snapd/seed/snaps/ubuntu-desktop-bootstrap_590.snap").unlink()
            with self.assertRaises(ValueError):
                pss.verify_rootfs(delta, require_installer=True, delta_only=True)

    def test_dedupe_live_delta_only_unlinks_identical_snaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "base"
            delta = root / "delta"
            _touch(base / "var/lib/snapd/snaps/core24_1588.snap", b"identical-core")
            _touch(delta / "var/lib/snapd/snaps/core24_1588.snap", b"identical-core")
            _touch(base / "var/lib/snapd/snaps/mesa-2404_1166.snap", b"old-mesa")
            _touch(delta / "var/lib/snapd/snaps/mesa-2404_1166.snap", b"new-mesa")
            _touch(delta / "var/lib/snapd/snaps/ubuntu-desktop-bootstrap_590.snap", b"live-only")

            cnt = pss.dedupe_live_delta(delta, base)
            self.assertEqual(cnt, 1)
            self.assertFalse((delta / "var/lib/snapd/snaps/core24_1588.snap").exists())
            self.assertTrue((delta / "var/lib/snapd/snaps/mesa-2404_1166.snap").is_file())
            self.assertTrue((delta / "var/lib/snapd/snaps/ubuntu-desktop-bootstrap_590.snap").is_file())


if __name__ == "__main__":
    unittest.main()
