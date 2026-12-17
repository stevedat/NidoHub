import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import iso_release_manifest as irm  # noqa: E402


AMD64_SHA = "a" * 64
ARM64_SHA = "b" * 64


def _write_meta(meta_dir: Path, arch: str, sha: str, size_bytes: int = 2_000_000_000) -> None:
    meta_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "arch": arch,
        "filename": f"NidoOS-desktop-{arch}.iso",
        "sha256": sha,
        "size_bytes": size_bytes,
    }
    (meta_dir / f"NidoOS-desktop-{arch}.json").write_text(json.dumps(payload), encoding="utf-8")


class IsoReleaseManifestTest(unittest.TestCase):
    def test_validate_release_id_rejects_reserved_and_unsafe(self) -> None:
        for bad in ("", "latest", "Latest", "staging", "candidates", "../escape", "a/b", "foo..bar", "-bad"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    irm.validate_release_id(bad)

        for good in ("v0.2.1", "v0.2.1-20261207-1455c9f", "2026.12.07_rc1"):
            with self.subTest(good=good):
                self.assertEqual(irm.validate_release_id(good), good)

    def test_require_dual_arch_rejects_partial_builds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write_meta(meta, "arm64", ARM64_SHA)
            with self.assertRaises(ValueError):
                irm.build_manifest(
                    release_id="v0.2.1-rc1",
                    version="0.2.1",
                    ubuntu_version="26.04",
                    commit_sha="1455c9f",
                    build_run_id="999",
                    prefix="releases/v0.2.1-rc1",
                    public_base="https://cdn.example.test",
                    meta_dir=meta,
                    out_manifest=root / "release-manifest.json",
                    out_sums=root / "SHA256SUMS.txt",
                    require_dual_arch=True,
                )

    def test_dual_arch_manifest_pointer_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write_meta(meta, "arm64", ARM64_SHA, 2_100_000_001)
            _write_meta(meta, "amd64", AMD64_SHA, 2_200_000_002)

            manifest_path = root / "release-manifest.json"
            sums_path = root / "SHA256SUMS.txt"
            manifest = irm.build_manifest(
                release_id="v0.2.1-20261207-1455c9f",
                version="0.2.1",
                ubuntu_version="26.04",
                commit_sha="1455c9f4c65b",
                build_run_id="47760271999",
                prefix="releases/v0.2.1-20261207-1455c9f",
                public_base="https://cdn.example.test/",
                meta_dir=meta,
                out_manifest=manifest_path,
                out_sums=sums_path,
                require_dual_arch=True,
            )

            self.assertTrue(manifest["complete_dual_arch"])
            self.assertEqual(
                sums_path.read_text(encoding="utf-8"),
                f"{AMD64_SHA}  NidoOS-desktop-amd64.iso\n{ARM64_SHA}  NidoOS-desktop-arm64.iso\n",
            )
            irm.verify_sums(sums_path=sums_path, manifest_path=manifest_path, require_dual_arch=True)

            prev_ptr = root / "prev-latest.json"
            prev_ptr.write_text(json.dumps({"release_id": "v0.2.0"}), encoding="utf-8")
            ptr_path = root / "latest.json"
            pointer = irm.build_pointer(
                manifest_path=manifest_path,
                out_pointer=ptr_path,
                previous_pointer_path=prev_ptr,
            )
            self.assertEqual(pointer["channel"], "latest")
            self.assertEqual(pointer["release_id"], "v0.2.1-20261207-1455c9f")
            self.assertEqual(pointer["previous_release_id"], "v0.2.0")
            self.assertEqual(
                pointer["manifest_url"],
                "https://cdn.example.test/releases/v0.2.1-20261207-1455c9f/release-manifest.json",
            )
            self.assertEqual(
                pointer["artifacts"]["amd64"]["url"],
                "https://cdn.example.test/releases/v0.2.1-20261207-1455c9f/NidoOS-desktop-amd64.iso",
            )
            irm.verify_pointer(
                pointer_path=ptr_path,
                manifest_path=manifest_path,
                expected_release_id="v0.2.1-20261207-1455c9f",
                expected_prefix="releases/v0.2.1-20261207-1455c9f",
            )

    def test_verify_pointer_rejects_tampered_manifest_or_missing_arch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write_meta(meta, "amd64", AMD64_SHA, 2_200_000_002)
            _write_meta(meta, "arm64", ARM64_SHA, 2_100_000_001)
            manifest_path = root / "release-manifest.json"
            sums_path = root / "SHA256SUMS.txt"
            ptr_path = root / "latest.json"
            irm.build_manifest(
                release_id="v0.2.1-20261217-7284aae",
                version="0.2.1",
                ubuntu_version="26.04",
                commit_sha="7284aae",
                build_run_id="49984576796",
                prefix="releases/v0.2.1-20261217-7284aae",
                public_base="https://cdn.example.test",
                meta_dir=meta,
                out_manifest=manifest_path,
                out_sums=sums_path,
                require_dual_arch=True,
            )
            irm.build_pointer(manifest_path=manifest_path, out_pointer=ptr_path)

            # Wrong expected release_id
            with self.assertRaises(ValueError):
                irm.verify_pointer(
                    pointer_path=ptr_path,
                    manifest_path=manifest_path,
                    expected_release_id="v0.2.1-other",
                )

            # Tampered pointer missing arm64
            bad_ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
            del bad_ptr["artifacts"]["arm64"]
            bad_ptr_path = root / "bad-latest.json"
            bad_ptr_path.write_text(json.dumps(bad_ptr), encoding="utf-8")
            with self.assertRaises(ValueError):
                irm.verify_pointer(pointer_path=bad_ptr_path, manifest_path=manifest_path)

            # Tampered manifest bytes -> manifest_sha256 mismatch
            manifest_path.write_text(manifest_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                irm.verify_pointer(pointer_path=ptr_path, manifest_path=manifest_path)

    def test_promote_workflow_uses_verify_pointer_not_missing_key(self) -> None:
        wf = Path(__file__).resolve().parents[1] / ".github/workflows/promote-iso.yml"
        text = wf.read_text(encoding="utf-8")
        self.assertIn("verify_pointer(", text)
        self.assertNotIn('ptr.get("complete_dual_arch")', text)
        self.assertIn('- "release_prefix"', text)
        self.assertIn('elif [ "${SOURCE_MODE}" = "release_prefix" ]; then', text)

    def test_build_workflow_tag_summary_uses_release_prefix(self) -> None:
        wf = Path(__file__).resolve().parents[1] / ".github/workflows/build-iso.yml"
        text = wf.read_text(encoding="utf-8")
        self.assertIn("source_mode=release_prefix", text)

    def test_build_pointer_rejects_non_immutable_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write_meta(meta, "amd64", AMD64_SHA)
            _write_meta(meta, "arm64", ARM64_SHA)
            manifest_path = root / "release-manifest.json"
            sums_path = root / "SHA256SUMS.txt"
            irm.build_manifest(
                release_id="v0.2.1-rc1",
                version="0.2.1",
                ubuntu_version="26.04",
                commit_sha="1455c9f",
                build_run_id="999",
                prefix="latest",
                public_base="https://cdn.example.test",
                meta_dir=meta,
                out_manifest=manifest_path,
                out_sums=sums_path,
                require_dual_arch=True,
            )
            with self.assertRaises(ValueError):
                irm.build_pointer(manifest_path=manifest_path, out_pointer=root / "latest.json")

    def test_build_pointer_rejects_staging_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write_meta(meta, "amd64", AMD64_SHA)
            _write_meta(meta, "arm64", ARM64_SHA)
            manifest_path = root / "release-manifest.json"
            sums_path = root / "SHA256SUMS.txt"
            manifest = irm.build_manifest(
                release_id="run-47764555030-2ded7d5",
                version="0.2.1",
                ubuntu_version="26.04",
                commit_sha="2ded7d5",
                build_run_id="47764555030",
                prefix="staging/run-47764555030-2ded7d5",
                public_base="https://cdn.example.test",
                meta_dir=meta,
                out_manifest=manifest_path,
                out_sums=sums_path,
                require_dual_arch=True,
            )
            self.assertEqual(manifest["prefix"], "staging/run-47764555030-2ded7d5")
            with self.assertRaises(ValueError):
                irm.build_pointer(manifest_path=manifest_path, out_pointer=root / "latest.json")

    def test_verify_sums_rejects_digest_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write_meta(meta, "amd64", AMD64_SHA)
            _write_meta(meta, "arm64", ARM64_SHA)
            manifest_path = root / "release-manifest.json"
            sums_path = root / "SHA256SUMS.txt"
            irm.build_manifest(
                release_id="v0.2.1-rc1",
                version="0.2.1",
                ubuntu_version="26.04",
                commit_sha="1455c9f",
                build_run_id="999",
                prefix="releases/v0.2.1-rc1",
                public_base="https://cdn.example.test",
                meta_dir=meta,
                out_manifest=manifest_path,
                out_sums=sums_path,
                require_dual_arch=True,
            )
            sums_path.write_text(
                f"{'c' * 64}  NidoOS-desktop-amd64.iso\n{ARM64_SHA}  NidoOS-desktop-arm64.iso\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                irm.verify_sums(sums_path=sums_path, manifest_path=manifest_path, require_dual_arch=True)

    def test_package_manifest_metadata_propagates_to_manifest_and_pointer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            meta.mkdir(parents=True, exist_ok=True)
            for arch, iso_sha, mf_sha, count in (
                ("amd64", AMD64_SHA, "1" * 64, 1842),
                ("arm64", ARM64_SHA, "2" * 64, 1810),
            ):
                (meta / f"NidoOS-desktop-{arch}.json").write_text(
                    json.dumps(
                        {
                            "arch": arch,
                            "filename": f"NidoOS-desktop-{arch}.iso",
                            "sha256": iso_sha,
                            "size_bytes": 2_000_000_000,
                            "package_manifest_filename": f"NidoOS-desktop-{arch}.manifest",
                            "package_manifest_sha256": mf_sha,
                            "package_count": count,
                        }
                    ),
                    encoding="utf-8",
                )
            manifest_path = root / "release-manifest.json"
            sums_path = root / "SHA256SUMS.txt"
            ptr_path = root / "latest.json"
            manifest = irm.build_manifest(
                release_id="v0.2.1",
                version="0.2.1",
                ubuntu_version="26.04",
                commit_sha="7284aae",
                build_run_id="50000",
                prefix="releases/v0.2.1",
                public_base="https://cdn.example.test",
                meta_dir=meta,
                out_manifest=manifest_path,
                out_sums=sums_path,
                require_dual_arch=True,
            )
            self.assertEqual(
                manifest["artifacts"]["amd64"]["package_manifest_url"],
                "https://cdn.example.test/releases/v0.2.1/NidoOS-desktop-amd64.manifest",
            )
            self.assertEqual(manifest["artifacts"]["amd64"]["package_count"], 1842)
            pointer = irm.build_pointer(manifest_path=manifest_path, out_pointer=ptr_path)
            self.assertEqual(
                pointer["artifacts"]["arm64"]["package_manifest_url"],
                "https://cdn.example.test/releases/v0.2.1/NidoOS-desktop-arm64.manifest",
            )
            irm.verify_pointer(pointer_path=ptr_path, manifest_path=manifest_path, expected_release_id="v0.2.1")


if __name__ == "__main__":
    unittest.main()
