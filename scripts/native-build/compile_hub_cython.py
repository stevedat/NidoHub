#!/usr/bin/env python3
"""Stage 2 native Cython compiler for NidoOS proprietary Python packages.

Compiles closed-source Python modules into stripped, hidden-visibility ELF `.so` extensions
inside Ubuntu 26.04 Linux containers (`amd64` & `arm64`) while installing minimal 3–7 line
proxy shims so direct CLI execution, `import`, and `importlib.util.spec_from_file_location`
work identically with zero plaintext business logic shipped to end users.

Supported targets:
- `hub`        : all 17 `nido-hub` modules (15 helpers + `app.py` + `self_test.py`)
- `fleet`      : all 6 `nido-fleet-agent` modules (`agent`, `cli`, `crypto_utils`, `inventory`, `local_ai_broker`, `policy_applier`)
- `kb`         : PA4 Hybrid RAG engine `nido_kb.py` (`nido-desktop-settings`)
- `office-cli` : OOXML engine `engine.py` (`nidooffice-cli`)
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HUB_CORE_MODULES = (
    "i18n.py",
    "nido_account.py",
    "agent_accounts.py",
    "app_store.py",
    "ai_discovery.py",
    "assistant_actions.py",
    "assistant_tools.py",
    "managed_policy.py",
    "markdown_render.py",
    "office_formatter.py",
    "printer_probe.py",
    "recovery_manager.py",
    "platform_adapter.py",
    "core_engine.py",
    "core_api.py",
    "app.py",
    "self_test.py",
)

HUB_EXECUTABLE_SHIMS = {"app.py": "main"}

FLEET_MODULES = (
    "agent.py",
    "cli.py",
    "crypto_utils.py",
    "inventory.py",
    "local_ai_broker.py",
    "policy_applier.py",
)

FLEET_EXECUTABLE_SHIMS = {"cli.py": "main"}

KB_MODULES = ("nido_kb.py",)
KB_EXECUTABLE_SHIMS = {"nido_kb.py": "main"}

OFFICE_CLI_MODULES = ("engine.py",)
OFFICE_CLI_EXECUTABLE_SHIMS = {"engine.py": "main"}


def _write_proxy_shim(
    shim_path: Path,
    native_name: str,
    entry_func: str | None = None,
) -> None:
    """Write a minimal loader shim preserving `import`, `spec_from_file_location`, and CLI execution."""
    if entry_func:
        code = (
            "#!/usr/bin/env python3\n"
            "import importlib as _i, os as _o, sys as _s\n"
            "_d = _o.path.dirname(_o.path.realpath(__file__))\n"
            "if _d not in _s.path:\n"
            "    _s.path.insert(0, _d)\n"
            f"_m = _i.import_module({native_name!r})\n"
            "if __name__ == '__main__':\n"
            f"    raise SystemExit(getattr(_m, {entry_func!r})())\n"
            "globals().update({k: v for k, v in _m.__dict__.items() if k != '__name__'})\n"
            "_s.modules[__name__] = _m\n"
        )
        shim_path.write_text(code, encoding="utf-8")
        shim_path.chmod(0o755)
    else:
        code = (
            "import importlib as _i, os as _o, sys as _s\n"
            "_d = _o.path.dirname(_o.path.realpath(__file__))\n"
            "if _d not in _s.path:\n"
            "    _s.path.insert(0, _d)\n"
            f"_m = _i.import_module({native_name!r})\n"
            "globals().update({k: v for k, v in _m.__dict__.items() if k != '__name__'})\n"
            "_s.modules[__name__] = _m\n"
        )
        shim_path.write_text(code, encoding="utf-8")
        shim_path.chmod(0o644)


def compile_modules_to_so(
    src_dir: Path,
    out_dir: Path,
    modules: tuple[str, ...] = HUB_CORE_MODULES,
    executable_shims: dict[str, str] | None = None,
    pkg_label: str = "nido_hub_native",
    dry_run: bool = False,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    generated_sos: list[Path] = []
    exec_map = executable_shims or {}

    if dry_run:
        for mod_file in modules:
            mod_name = mod_file[:-3]
            native_name = f"_{mod_name}_native"
            print(f"[DRY-RUN] Cythonize {mod_file} -> {native_name}.cpython-*.so (stripped ELF)")
            print(f"[DRY-RUN] Generate thin loader shim {mod_file} -> sys.modules[__name__] = {native_name}")
        return generated_sos

    try:
        from Cython.Build import cythonize  # type: ignore
        from Cython.Compiler import Options as CythonOptions  # type: ignore
        from setuptools import Extension, setup  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Cython & setuptools are required for Stage 2 native compilation. Run inside Dockerfile.native."
        ) from exc

    CythonOptions.docstrings = False
    CythonOptions.emit_code_comments = False

    with tempfile.TemporaryDirectory(prefix=f"nido-cython-{pkg_label}-") as td:
        build_root = Path(td)
        ext_modules = []
        jobs = min(4, max(1, os.cpu_count() or 1))
        for stale_so in out_dir.glob("_*_native*.so"):
            stale_so.unlink(missing_ok=True)
        for mod_file in modules:
            mod_src = src_dir / mod_file
            mod_name = mod_file[:-3]
            native_name = f"_{mod_name}_native"
            pyx_path = build_root / f"{native_name}.pyx"
            pyx_path.write_text(mod_src.read_text(encoding="utf-8"), encoding="utf-8")
            ext_modules.append(
                Extension(
                    name=native_name,
                    sources=[str(pyx_path)],
                    extra_compile_args=[
                        "-O2",
                        "-g0",
                        "-fvisibility=hidden",
                        f"-ffile-prefix-map={build_root}=/nido-src",
                    ],
                )
            )

        orig_argv = sys.argv[:]
        try:
            sys.argv = [
                "compile_hub_cython.py",
                "build_ext",
                "--parallel",
                str(jobs),
                "--build-lib",
                str(out_dir),
                "--build-temp",
                str(build_root / "tmp"),
            ]
            setup(
                name=pkg_label,
                ext_modules=cythonize(
                    ext_modules,
                    nthreads=jobs,
                    compiler_directives={
                        "language_level": "3",
                        "embedsignature": False,
                        "annotation_typing": False,
                    },
                ),
            )
        finally:
            sys.argv = orig_argv

    strip_bin = shutil.which("strip")
    for so_path in sorted(out_dir.glob("_*_native*.so")):
        if strip_bin:
            subprocess.run([strip_bin, "--strip-unneeded", str(so_path)], check=True)
        so_path.chmod(0o644)
        generated_sos.append(so_path)

    for mod_file in modules:
        mod_name = mod_file[:-3]
        native_name = f"_{mod_name}_native"
        _write_proxy_shim(out_dir / mod_file, native_name, entry_func=exec_map.get(mod_file))

    return generated_sos


def _record_python_abi(stage_root: Path) -> None:
    abi_file = stage_root / ".python-abi"
    abi_file.write_text(f"{sys.version_info.major}.{sys.version_info.minor}\n", encoding="utf-8")


def _print_elf_summary(generated_sos: list[Path]) -> None:
    file_bin = shutil.which("file")
    for so_path in generated_sos:
        if file_bin:
            info = subprocess.check_output([file_bin, "-b", str(so_path)], text=True).strip()
            print(f"    {so_path.name} ({so_path.stat().st_size} bytes): {info}")


def populate_native_stage(repo: Path, extra_stage: Path, verify: bool = True) -> list[Path]:
    hub_pkg = repo / "packages/nido-hub"
    hub_lib = hub_pkg / "files/usr/lib/nido-hub"
    lib_out = extra_stage / "usr/lib/nido-hub"
    generated_sos = compile_modules_to_so(
        hub_lib,
        lib_out,
        modules=HUB_CORE_MODULES,
        executable_shims=HUB_EXECUTABLE_SHIMS,
        pkg_label="nido_hub_native",
        dry_run=False,
    )

    # Ensure branding icons are generated into stage
    icons_dir = extra_stage / "usr/share/icons/hicolor"
    icons_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, str(repo / "branding/generate-assets.py"), "--hub-icon-dir", str(icons_dir)],
        check=True,
    )

    _record_python_abi(extra_stage)

    if verify:
        print(f"==> Verifying {len(generated_sos)} compiled nido-hub Cython .so modules via app.py --self-test...")
        verify_env = os.environ.copy()
        rec_src = repo / "packages/nido-desktop-settings/files/usr/bin/nido-recovery"
        kb_mod_src = repo / "packages/nido-desktop-settings/files/usr/lib/nido-agent"
        kb_apps_src = repo / "packages/nido-desktop-settings/files/usr/share/nido-agent/apps"
        if rec_src.is_file():
            verify_env.setdefault("NIDO_RECOVERY_BIN", str(rec_src))
        if kb_mod_src.is_dir():
            verify_env.setdefault("NIDO_KB_MODULE_DIR", str(kb_mod_src))
        if kb_apps_src.is_dir():
            verify_env.setdefault("NIDO_KB_APPS_DIR", str(kb_apps_src))
        subprocess.run([sys.executable, str(lib_out / "app.py"), "--self-test"], env=verify_env, check=True)
        _print_elf_summary(generated_sos)

    return generated_sos


def populate_fleet_stage(repo: Path, extra_stage: Path, verify: bool = True) -> list[Path]:
    src_dir = repo / "packages/nido-fleet-agent/files/usr/lib/nido-fleet-agent"
    lib_out = extra_stage / "usr/lib/nido-fleet-agent"
    generated_sos = compile_modules_to_so(
        src_dir,
        lib_out,
        modules=FLEET_MODULES,
        executable_shims=FLEET_EXECUTABLE_SHIMS,
        pkg_label="nido_fleet_native",
        dry_run=False,
    )
    init_src = src_dir / "__init__.py"
    if init_src.is_file():
        shutil.copy2(init_src, lib_out / "__init__.py")
        (lib_out / "__init__.py").chmod(0o644)

    _record_python_abi(extra_stage)

    if verify:
        print(f"==> Verifying {len(generated_sos)} compiled nido-fleet-agent Cython .so modules via cli.py self-test...")
        subprocess.run([sys.executable, str(lib_out / "cli.py"), "self-test"], check=True)
        _print_elf_summary(generated_sos)

    return generated_sos


def populate_kb_stage(repo: Path, extra_stage: Path, verify: bool = True) -> list[Path]:
    src_dir = repo / "packages/nido-desktop-settings/files/usr/lib/nido-agent"
    lib_out = extra_stage / "usr/lib/nido-agent"
    generated_sos = compile_modules_to_so(
        src_dir,
        lib_out,
        modules=KB_MODULES,
        executable_shims=KB_EXECUTABLE_SHIMS,
        pkg_label="nido_kb_native",
        dry_run=False,
    )

    _record_python_abi(extra_stage)

    if verify:
        print("==> Verifying compiled nido_kb Cython .so (CLI --help & spec_from_file_location)...")
        subprocess.run([sys.executable, str(lib_out / "nido_kb.py"), "--help"], check=True, stdout=subprocess.DEVNULL)
        probe = (
            "import importlib.util\n"
            f"spec = importlib.util.spec_from_file_location('nido_kb', {str(lib_out / 'nido_kb.py')!r})\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "assert hasattr(mod, 'NidoKBIndex') and hasattr(mod, 'UserMemoryStore') and hasattr(mod, 'main'), dir(mod)\n"
        )
        subprocess.run([sys.executable, "-c", probe], check=True)
        _print_elf_summary(generated_sos)

    return generated_sos


def populate_office_cli_stage(repo: Path, extra_stage: Path, verify: bool = True) -> list[Path]:
    src_dir = repo / "packages/nidooffice-cli/files/usr/lib/nidooffice-cli"
    lib_out = extra_stage / "usr/lib/nidooffice-cli"
    generated_sos = compile_modules_to_so(
        src_dir,
        lib_out,
        modules=OFFICE_CLI_MODULES,
        executable_shims=OFFICE_CLI_EXECUTABLE_SHIMS,
        pkg_label="nidooffice_cli_native",
        dry_run=False,
    )

    _record_python_abi(extra_stage)

    if verify:
        print("==> Verifying compiled nidooffice-cli engine Cython .so (--help)...")
        subprocess.run([sys.executable, str(lib_out / "engine.py"), "--help"], check=True, stdout=subprocess.DEVNULL)
        _print_elf_summary(generated_sos)

    return generated_sos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile NidoOS proprietary Python modules into native stripped ELF .so extensions."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
    )
    parser.add_argument("--arch", choices=("amd64", "arm64"), required=True)
    parser.add_argument(
        "--target",
        choices=("hub", "fleet", "kb", "office-cli", "all"),
        default="hub",
        help="Which Python package(s) to compile (default: hub).",
    )
    parser.add_argument("--out-deb", type=Path, default=None)
    parser.add_argument(
        "--stage-only",
        type=Path,
        default=None,
        help="Output compiled native stage tree here (for --target=all, parent arch dir containing per-pkg stage subdirs).",
    )
    parser.add_argument("--gpg-key", default=os.environ.get("APT_GPG_KEY", ""))
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    repo = args.repo_root.resolve()
    hub_pkg = repo / "packages/nido-hub"
    hub_lib = hub_pkg / "files/usr/lib/nido-hub"

    if args.dry_run:
        if args.target in ("hub", "all"):
            compile_modules_to_so(hub_lib, repo / "packages/nido-hub/stage", modules=HUB_CORE_MODULES, dry_run=True)
            target_label = args.out_deb or args.stage_only or (repo / f"packages/dist/native/nido-hub_0.3.9_{args.arch}.deb")
            print(f"[DRY-RUN] Would assemble Architecture={args.arch} native .deb -> {target_label}")
        if args.target in ("fleet", "all"):
            compile_modules_to_so(
                repo / "packages/nido-fleet-agent/files/usr/lib/nido-fleet-agent",
                repo / "packages/nido-fleet-agent/stage",
                modules=FLEET_MODULES,
                dry_run=True,
            )
            print(f"[DRY-RUN] Would assemble Architecture={args.arch} native .deb -> nido-fleet-agent_0.1.6_{args.arch}.deb")
        if args.target in ("kb", "all"):
            compile_modules_to_so(
                repo / "packages/nido-desktop-settings/files/usr/lib/nido-agent",
                repo / "packages/nido-desktop-settings/stage",
                modules=KB_MODULES,
                dry_run=True,
            )
            print(f"[DRY-RUN] Would assemble Architecture={args.arch} native .deb -> nido-desktop-settings_0.2.71_{args.arch}.deb")
        if args.target in ("office-cli", "all"):
            compile_modules_to_so(
                repo / "packages/nidooffice-cli/files/usr/lib/nidooffice-cli",
                repo / "packages/nidooffice-cli/stage",
                modules=OFFICE_CLI_MODULES,
                dry_run=True,
            )
            print(f"[DRY-RUN] Would assemble Architecture={args.arch} native .deb -> nidooffice-cli_0.2.5_{args.arch}.deb")
        return 0

    if args.stage_only is not None:
        stage_dir = args.stage_only.resolve()
        verify = not args.skip_verify
        if args.target == "all":
            stage_dir.mkdir(parents=True, exist_ok=True)
            for sub, fn in (
                ("nido-hub-stage", populate_native_stage),
                ("nido-fleet-stage", populate_fleet_stage),
                ("nido-kb-stage", populate_kb_stage),
                ("nidooffice-cli-stage", populate_office_cli_stage),
            ):
                dst = stage_dir / sub
                if dst.exists():
                    shutil.rmtree(dst)
                dst.mkdir(parents=True, exist_ok=True)
                fn(repo, dst, verify=verify)
            return 0

        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        stage_dir.mkdir(parents=True, exist_ok=True)
        dispatch = {
            "hub": populate_native_stage,
            "fleet": populate_fleet_stage,
            "kb": populate_kb_stage,
            "office-cli": populate_office_cli_stage,
        }
        dispatch[args.target](repo, stage_dir, verify=verify)
        return 0

    if args.out_deb is None:
        parser.error("Either --out-deb or --stage-only is required")

    with tempfile.TemporaryDirectory(prefix="nido-hub-native-") as td:
        work_pkg = Path(td) / "nido-hub-native"
        shutil.copytree(hub_pkg, work_pkg, ignore=shutil.ignore_patterns("stage", "__pycache__"))
        ctrl = work_pkg / "DEBIAN/control"
        py_maj, py_min = sys.version_info.major, sys.version_info.minor
        ctrl_text = ctrl.read_text(encoding="utf-8").replace("Architecture: all", f"Architecture: {args.arch}")
        ctrl_text = ctrl_text.replace(
            "Depends: python3,",
            f"Depends: python3 (>= {py_maj}.{py_min}), python3 (<< {py_maj}.{py_min + 1}),",
        )
        ctrl.write_text(ctrl_text, encoding="utf-8")

        extra_stage = Path(td) / "stage"
        populate_native_stage(repo, extra_stage, verify=not args.skip_verify)
        abi_marker = extra_stage / ".python-abi"
        if abi_marker.exists():
            abi_marker.unlink()

        for mod_file in HUB_CORE_MODULES:
            raw_py = work_pkg / "files/usr/lib/nido-hub" / mod_file
            if raw_py.exists():
                raw_py.unlink()

        deb_builder = repo / "scripts/build_deb_portable.py"
        cmd = [
            sys.executable,
            str(deb_builder),
            "--source-dir",
            str(work_pkg),
            "--extra-files",
            str(extra_stage),
            "--integrity-manifest",
            "--output",
            str(args.out_deb),
        ]
        if args.gpg_key:
            cmd.extend(["--gpg-key", args.gpg_key])
        subprocess.run(cmd, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
