#!/usr/bin/env python3
"""Deploy APT metadata to Pages while serving `/pool/*.deb` from an R2 bucket."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PAGES_MAX_FILE_BYTES = 25 * 1024 * 1024
USER_AGENT = "nido-apt-deploy/1.0"
CONTENT_TYPE_DEB = "application/vnd.debian.binary-package"
CACHE_CONTROL_IMMUTABLE = "public, max-age=31536000, immutable"


def list_pool_debs(repo_dir: Path) -> list[tuple[str, Path]]:
    """Return sorted `(r2_key, file_path)` pairs for `pool/**/*.deb`, rejecting AppleDouble."""
    sidecars = sorted(p.relative_to(repo_dir).as_posix() for p in repo_dir.rglob("._*"))
    if sidecars:
        raise ValueError(f"Refusing to deploy AppleDouble sidecar file(s): {', '.join(sidecars[:5])}")

    pool_dir = repo_dir / "pool"
    if not pool_dir.is_dir():
        return []

    items: list[tuple[str, Path]] = []
    for deb_path in sorted(pool_dir.rglob("*.deb")):
        if deb_path.is_file():
            rel_key = deb_path.relative_to(repo_dir).as_posix()
            items.append((rel_key, deb_path))
    return items


def _remote_deb_matches(base_url: str, rel_key: str, expected_size: int) -> bool:
    url = f"{base_url.rstrip('/')}/{rel_key.lstrip('/')}"
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                return False
            origin_hdr = (resp.headers.get("X-Nido-Pool-Origin") or "").strip().lower()
            clen = (resp.headers.get("Content-Length") or "").strip()
            return origin_hdr == "r2" and clen.isdigit() and int(clen) == expected_size
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
        return False


def _upload_one_deb(bucket: str, rel_key: str, deb_path: Path) -> str:
    cmd = [
        "wrangler",
        "r2",
        "object",
        "put",
        f"{bucket}/{rel_key}",
        "--file",
        str(deb_path),
        "--remote",
        "--content-type",
        CONTENT_TYPE_DEB,
        "--cache-control",
        CACHE_CONTROL_IMMUTABLE,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(f"Failed to upload {rel_key} to {bucket}: {detail}")
    return rel_key


def stage_pages_publish_dir(repo_dir: Path, pages_assets_dir: Path, stage_dir: Path) -> int:
    """Copy Pages metadata (`dists/`, `ubuntu-nido.asc`, `_headers`, worker) excluding `pool/`."""
    sidecars = sorted(p.relative_to(repo_dir).as_posix() for p in repo_dir.rglob("._*"))
    if sidecars:
        raise ValueError(f"Refusing to stage AppleDouble sidecar file(s): {', '.join(sidecars[:5])}")

    worker_src = pages_assets_dir / "_worker.js"
    routes_src = pages_assets_dir / "_routes.json"
    if not worker_src.is_file() or not routes_src.is_file():
        raise FileNotFoundError(f"Missing _worker.js or _routes.json in {pages_assets_dir}")

    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    for entry in sorted(repo_dir.iterdir()):
        if entry.name == "pool" or entry.name.startswith("._"):
            continue
        dst = stage_dir / entry.name
        if entry.is_dir():
            shutil.copytree(entry, dst, ignore=shutil.ignore_patterns("._*"))
        elif entry.is_file():
            shutil.copy2(entry, dst)

    shutil.copy2(worker_src, stage_dir / "_worker.js")
    shutil.copy2(routes_src, stage_dir / "_routes.json")

    for req_dir in ("dists",):
        if not (stage_dir / req_dir).is_dir():
            raise FileNotFoundError(f"Staged Pages directory missing {req_dir}/")
    for req_file in ("ubuntu-nido.asc", "_worker.js", "_routes.json"):
        if not (stage_dir / req_file).is_file():
            raise FileNotFoundError(f"Staged Pages directory missing {req_file}")
    if (stage_dir / "pool").exists():
        raise AssertionError("Staged Pages directory must not contain pool/")

    file_count = 0
    for item in stage_dir.rglob("*"):
        if item.is_file():
            file_count += 1
            sz = item.stat().st_size
            if sz > PAGES_MAX_FILE_BYTES:
                raise ValueError(
                    f"Staged Pages file {item.relative_to(stage_dir)} is {sz} bytes (> 25 MiB cap)"
                )
    return file_count


def deploy_apt_r2(
    repo_dir: Path,
    *,
    project_name: str,
    r2_bucket: str,
    branch: str = "main",
    pages_assets_dir: Path,
    skip_existing_url: str = "",
    workers: int = 4,
    upload_only: bool = False,
    dry_run: bool = False,
) -> None:
    pool_debs = list_pool_debs(repo_dir)
    if not pool_debs:
        raise FileNotFoundError(f"No pool/**/*.deb files found in {repo_dir}")

    to_upload: list[tuple[str, Path]] = []
    skipped = 0
    for rel_key, deb_path in pool_debs:
        if skip_existing_url and _remote_deb_matches(
            skip_existing_url, rel_key, deb_path.stat().st_size
        ):
            skipped += 1
            continue
        to_upload.append((rel_key, deb_path))

    if dry_run:
        print(
            f"[DRY-RUN] bucket={r2_bucket} project={project_name} branch={branch} "
            f"total={len(pool_debs)} upload={len(to_upload)} skip={skipped}"
        )
        for rel_key, deb_path in to_upload:
            print(f"  put {r2_bucket}/{rel_key} ({deb_path.stat().st_size} B)")
        with tempfile.TemporaryDirectory(prefix="nido-apt-dry-") as td:
            count = stage_pages_publish_dir(repo_dir, pages_assets_dir, Path(td) / "publish")
            print(f"[DRY-RUN] staged {count} Pages asset(s) (pool/ excluded).")
        return

    if to_upload:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {
                ex.submit(_upload_one_deb, r2_bucket, rel_key, deb_path): rel_key
                for rel_key, deb_path in to_upload
            }
            for fut in as_completed(futs):
                uploaded_key = fut.result()
                print(f"[R2] uploaded {r2_bucket}/{uploaded_key}")
    print(f"[R2] pool sync complete (uploaded={len(to_upload)}, skipped={skipped}, total={len(pool_debs)}).")

    if upload_only:
        return

    tmp_root = Path(tempfile.mkdtemp(prefix="nido-apt-pages-"))
    try:
        publish_dir = tmp_root / "publish"
        count = stage_pages_publish_dir(repo_dir, pages_assets_dir, publish_dir)
        print(f"[Pages] staged {count} file(s) (dists + GPG + _worker.js + _routes.json); deploying...")
        cmd = [
            "wrangler",
            "pages",
            "deploy",
            str(publish_dir),
            f"--project-name={project_name}",
            f"--branch={branch}",
            "--commit-dirty=true",
        ]
        res = subprocess.run(cmd, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"wrangler pages deploy exited with {res.returncode}")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def run_self_test() -> int:
    with tempfile.TemporaryDirectory(prefix="nido-apt-r2-test-") as td:
        root = Path(td)
        repo = root / "apt-repo"
        pages_assets = root / "apt-pages"
        pages_assets.mkdir()
        (pages_assets / "_worker.js").write_text("export default { async fetch() { return new Response('ok'); } };\n", encoding="utf-8")
        (pages_assets / "_routes.json").write_text('{"version":1,"include":["/pool/*"],"exclude":[]}\n', encoding="utf-8")

        (repo / "dists" / "resolute" / "main" / "binary-arm64").mkdir(parents=True)
        (repo / "dists" / "resolute" / "Release").write_text("Origin: Ubuntu-Nido\n", encoding="utf-8")
        (repo / "dists" / "resolute" / "main" / "binary-arm64" / "Packages").write_text("Package: demo\n", encoding="utf-8")
        (repo / "ubuntu-nido.asc").write_text("-----BEGIN PGP PUBLIC KEY BLOCK-----\n", encoding="utf-8")
        (repo / "_headers").write_text("/*\n  X-Content-Type-Options: nosniff\n", encoding="utf-8")

        deb_dir = repo / "pool" / "main" / "n" / "nido-demo"
        deb_dir.mkdir(parents=True)
        (deb_dir / "nido-demo_1.0.0_all.deb").write_bytes(b"!<arch>\ndemo")

        debs = list_pool_debs(repo)
        assert len(debs) == 1 and debs[0][0] == "pool/main/n/nido-demo/nido-demo_1.0.0_all.deb", debs

        stage_dir = root / "stage"
        cnt = stage_pages_publish_dir(repo, pages_assets, stage_dir)
        assert cnt == 6, f"Expected 6 staged files, got {cnt}"
        assert not (stage_dir / "pool").exists()
        assert (stage_dir / "_worker.js").is_file() and (stage_dir / "_routes.json").is_file()
        assert (stage_dir / "ubuntu-nido.asc").is_file() and (stage_dir / "_headers").is_file()

        sidecar = deb_dir / "._nido-demo_1.0.0_all.deb"
        sidecar.write_bytes(b"appledouble")
        try:
            try:
                list_pool_debs(repo)
                raise AssertionError("Expected AppleDouble rejection")
            except ValueError:
                pass
        finally:
            sidecar.unlink()

        oversized = repo / "dists" / "resolute" / "big.bin"
        with open(oversized, "wb") as fh:
            fh.truncate(PAGES_MAX_FILE_BYTES + 1)
        try:
            try:
                stage_pages_publish_dir(repo, pages_assets, root / "stage-oversize")
                raise AssertionError("Expected 25 MiB static file guard failure")
            except ValueError:
                pass
        finally:
            oversized.unlink()

    print("deploy_apt_r2 self-test passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    default_assets = Path(__file__).resolve().parent / "apt-pages"
    parser = argparse.ArgumentParser(description="Upload APT pool/*.deb to R2 and deploy Pages metadata.")
    parser.add_argument("--repo-dir", type=Path, help="Path to generated apt-repo directory")
    parser.add_argument("--project-name", default="ubuntu-nido-apt")
    parser.add_argument("--r2-bucket", default="nidoos-apt-pool")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--pages-assets-dir", type=Path, default=default_assets)
    parser.add_argument("--skip-existing-url", default="", help="Base URL for HEAD skip-unchanged optimization")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--upload-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()
    if not args.repo_dir:
        parser.error("--repo-dir is required unless --self-test is set")

    deploy_apt_r2(
        args.repo_dir.resolve(),
        project_name=args.project_name.strip(),
        r2_bucket=args.r2_bucket.strip(),
        branch=args.branch.strip(),
        pages_assets_dir=args.pages_assets_dir.resolve(),
        skip_existing_url=args.skip_existing_url.strip(),
        workers=args.workers,
        upload_only=args.upload_only,
        dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
