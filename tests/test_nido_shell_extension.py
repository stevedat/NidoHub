#!/usr/bin/env python3
"""Static, schema, CSS, asset, and integration tests for Nido Calm Shell (Huong B)."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "usr"
    / "share"
    / "gnome-shell"
    / "extensions"
    / "nido-shell@nidoholdings.com"
)
SCHEMA_FILE = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "usr"
    / "share"
    / "glib-2.0"
    / "schemas"
    / "org.nidoholdings.shell.gschema.xml"
)
GTK4_CSS = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "etc"
    / "xdg"
    / "gtk-4.0"
    / "gtk.css"
)
DCONF_DEFAULTS = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "etc"
    / "dconf"
    / "db"
    / "local.d"
    / "00-ubuntu-nido-settings"
)
GDM_DEFAULTS = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "etc"
    / "dconf"
    / "db"
    / "gdm.d"
    / "01-nidoos-logo"
)
NIDOBOX_TRAY = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "usr"
    / "libexec"
    / "ubuntu-nido"
    / "nidobox-tray"
)
HUB_DIR = ROOT / "packages" / "nido-hub" / "files" / "usr" / "lib" / "nido-hub"
BG_DIR = (
    ROOT
    / "iso-builder"
    / "config"
    / "includes.chroot"
    / "usr"
    / "share"
    / "backgrounds"
    / "ubuntu-nido"
)

EXPECTED_JS_FILES = {
    "compat.js",
    "ecosystemIndicators.js",
    "extension.js",
    "nidoMenu.js",
    "quickBar.js",
    "quickSettings.js",
}
EXPECTED_SCHEMA_KEYS = {
    "bar-style",
    "enable-blur",
    "show-workspace-dots",
    "show-quick-bar-button",
    "show-quick-create",
    "show-nidobox-pill",
    "show-senboard-chip",
    "show-ai-quick-toggle",
    "compact-dock",
    "quickbar-shortcut",
}
EXPECTED_SYMBOLIC_SVGS = {
    "nidobox-symbolic.svg",
    "nidoai-symbolic.svg",
    "nidooffice-symbolic.svg",
    "senboard-symbolic.svg",
    "nido-search-symbolic.svg",
}


def _strip_css_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)


def _check_balanced_braces(css_path: Path) -> str:
    raw = css_path.read_text(encoding="utf-8")
    cleaned = _strip_css_comments(raw)
    depth = 0
    for ch in cleaned:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            assert depth >= 0, f"Unmatched '}}' in {css_path}"
    assert depth == 0, f"Unclosed '{{' (depth={depth}) in {css_path}"
    assert "#e95420" not in raw.lower(), f"Forbidden Ubuntu orange #E95420 in {css_path}"
    return raw


def test_metadata_and_js_esm() -> None:
    meta_path = EXT_DIR / "metadata.json"
    assert meta_path.is_file(), f"Missing {meta_path}"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta.get("uuid") == "nido-shell@nidoholdings.com", meta
    assert meta.get("settings-schema") == "org.nidoholdings.shell", meta
    versions = set(meta.get("shell-version") or [])
    for ver in ("46", "47", "48", "49", "50"):
        assert ver in versions, f"metadata.json missing GNOME Shell {ver}: {versions}"

    actual_js = {p.name for p in EXT_DIR.glob("*.js")}
    missing = EXPECTED_JS_FILES - actual_js
    assert not missing, f"Missing extension JS files: {sorted(missing)}"

    node_bin = shutil.which("node")
    if node_bin:
        with tempfile.TemporaryDirectory(prefix="nido-shell-esm-") as td:
            td_path = Path(td)
            for js_file in sorted(EXT_DIR.glob("*.js")):
                mjs = td_path / (js_file.stem + ".mjs")
                mjs.write_text(js_file.read_text(encoding="utf-8"), encoding="utf-8")
                res = subprocess.run(
                    [node_bin, "--check", str(mjs)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                assert res.returncode == 0, (
                    f"ESM syntax error in {js_file.name}:\n{res.stderr or res.stdout}"
                )

    compat_src = (EXT_DIR / "compat.js").read_text(encoding="utf-8")
    assert "is_maximized" in compat_src, "compat.js must guard GNOME 49+ win.is_maximized()"
    assert "Clutter.Orientation.VERTICAL" in compat_src, (
        "compat.js must use Clutter.Orientation.VERTICAL for GNOME 48-50"
    )

    for js_file in sorted(EXT_DIR.glob("*.js")):
        src = js_file.read_text(encoding="utf-8")
        if js_file.name != "compat.js":
            assert ".get_maximized(" not in src, (
                f"{js_file.name} must call compat.isWindowMaximized(), not .get_maximized()"
            )
            assert not re.search(r"new\s+St\.BoxLayout\s*\(\s*\{[^}]*\bvertical\s*:\s*true", src, re.DOTALL), (
                f"{js_file.name} must use vBoxProps() instead of deprecated St.BoxLayout vertical: true"
            )

    ext_src = (EXT_DIR / "extension.js").read_text(encoding="utf-8")
    for token in (
        "export default class NidoShellExtension extends Extension",
        "enable()",
        "disable()",
        "addKeybinding",
        "removeKeybinding",
        "quickbar-shortcut",
        "addExternalIndicator",
        "releaseNidoBoxOwnership()",
    ):
        assert token in ext_src, f"extension.js missing expected contract token: {token}"


def test_gsettings_schema() -> None:
    assert SCHEMA_FILE.is_file(), f"Missing {SCHEMA_FILE}"
    tree = ET.parse(SCHEMA_FILE)
    root = tree.getroot()
    schema_el = root.find("schema")
    assert schema_el is not None, "Missing <schema> root child"
    assert schema_el.attrib.get("id") == "org.nidoholdings.shell"
    assert schema_el.attrib.get("path") == "/org/nidoholdings/shell/"

    keys = {el.attrib.get("name") for el in schema_el.findall("key")}
    assert keys == EXPECTED_SCHEMA_KEYS, (
        f"Schema keys mismatch: got {sorted(keys)}, expected {sorted(EXPECTED_SCHEMA_KEYS)}"
    )

    compiler = shutil.which("glib-compile-schemas")
    if compiler:
        res = subprocess.run(
            [compiler, "--strict", "--dry-run", str(SCHEMA_FILE.parent)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"glib-compile-schemas failed:\n{res.stderr or res.stdout}"


def test_stylesheets_and_dconf() -> None:
    shell_css = _check_balanced_braces(EXT_DIR / "stylesheet.css")
    assert ".quick-toggle-has-menu" in shell_css, "Missing GNOME 48+ .quick-toggle-has-menu styling"
    assert ".quick-menu-toggle" in shell_css, "Missing GNOME 46-47 .quick-menu-toggle styling"
    assert "nido-maximized" in shell_css, "Missing maximized solid-bar transition selector"
    assert "nido-floating-bar" in shell_css, "Missing floating top bar selector"

    _check_balanced_braces(GTK4_CSS)

    dconf_txt = DCONF_DEFAULTS.read_text(encoding="utf-8")
    assert "nido-shell@nidoholdings.com" in dconf_txt, "dconf missing nido-shell extension"
    assert "[org/nidoholdings/shell]" in dconf_txt, "dconf missing [org/nidoholdings/shell] block"
    assert "wallpaper-light.png" in dconf_txt, "dconf missing wallpaper-light.png light URI"
    assert "wallpaper.png" in dconf_txt, "dconf missing wallpaper.png dark URI"

    gdm_txt = GDM_DEFAULTS.read_text(encoding="utf-8")
    assert "wallpaper.png" in gdm_txt, "GDM defaults missing dark wallpaper.png"
    assert "Be Vietnam Pro" in gdm_txt, "GDM defaults missing Be Vietnam Pro font"


def test_nidobox_tray_ownership_dedup() -> None:
    assert NIDOBOX_TRAY.is_file(), f"Missing {NIDOBOX_TRAY}"
    src = NIDOBOX_TRAY.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(NIDOBOX_TRAY))
    fn_node = next(
        (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_is_owned_by_nido_shell"),
        None,
    )
    assert fn_node is not None, "nidobox-tray missing _is_owned_by_nido_shell()"
    assert "--force" in src, "nidobox-tray must support --force override"

    ns: dict[str, object] = {"os": os, "Path": Path}
    mini_mod = ast.Module(body=[fn_node], type_ignores=[])
    exec(compile(mini_mod, str(NIDOBOX_TRAY), "exec"), ns)
    check_fn = ns["_is_owned_by_nido_shell"]
    assert callable(check_fn)

    with tempfile.TemporaryDirectory(prefix="nido-rt-") as td:
        rt = Path(td)
        assert check_fn(rt) is False, "Absent owner file must return False"
        owner = rt / "nido-shell-nidobox-owned"
        owner.write_text(f"{os.getpid()}\n", encoding="utf-8")
        assert check_fn(rt) is True, "Live current PID must return True"
        owner.write_text("99999999\n", encoding="utf-8")
        assert check_fn(rt) is False, "Dead PID must return False"
        owner.write_text("not-a-pid\n", encoding="utf-8")
        assert check_fn(rt) is False, "Malformed PID must return False"
        owner.write_text("0\n", encoding="utf-8")
        assert check_fn(rt) is False, "Zero PID must return False"


def test_nidohub_appearance_helpers() -> None:
    hub_str = str(HUB_DIR)
    added = False
    if hub_str not in sys.path:
        sys.path.insert(0, hub_str)
        added = True
    try:
        mod_name = "nido_hub_app_shell_test"
        spec = importlib.util.spec_from_file_location(mod_name, HUB_DIR / "app.py")
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    finally:
        if added and hub_str in sys.path:
            sys.path.remove(hub_str)

    ai_uri = mod.parse_nido_uri("nidohub://ai")
    assert isinstance(ai_uri, dict) and len(ai_uri) == 6, (
        f"nidohub://ai must keep exact 6-key dict contract, got {ai_uri}"
    )

    app_uri = mod.parse_nido_uri("nidohub://appearance")
    assert isinstance(app_uri, dict), f"nidohub://appearance returned {app_uri}"
    assert app_uri.get("page") == "settings", app_uri
    assert app_uri.get("focus_appearance") is True, app_uri
    assert mod.wants_appearance_focus("appearance") is True
    assert mod.wants_appearance_focus("theme") is True
    assert mod.wants_appearance_focus("settings") is False

    fake_values = {
        ("org.gnome.desktop.interface", "color-scheme"): "'default'",
        ("org.nidoholdings.shell", "bar-style"): "'solid'",
        ("org.nidoholdings.shell", "enable-blur"): "true",
        ("org.nidoholdings.shell", "show-workspace-dots"): "false",
        ("org.nidoholdings.shell", "compact-dock"): "true",
        ("org.gnome.desktop.input-sources", "current"): "uint32 1",
    }

    def fake_get(cmd: list[str]) -> tuple[int, str]:
        assert cmd[1] == "get"
        val = fake_values.get((cmd[2], cmd[3]))
        return (0, val) if val is not None else (1, "")

    prefs = mod.read_shell_ui_prefs(runner=fake_get)
    assert prefs["color_scheme"] == "default", prefs
    assert prefs["bar_style"] == "solid", prefs
    assert prefs["enable-blur"] is True, prefs
    assert prefs["show-workspace-dots"] is False, prefs
    assert prefs["show-quick-bar-button"] is True, prefs
    assert prefs["senboard_mode"] == "vni", prefs

    calls: list[list[str]] = []

    def fake_set(cmd: list[str]) -> tuple[int, str]:
        calls.append(cmd)
        return (0, "")

    assert mod.apply_shell_ui_pref("color_scheme", "prefer-dark", runner=fake_set) is True
    assert mod.apply_shell_ui_pref("bar-style", "floating-pills", runner=fake_set) is True
    assert mod.apply_shell_ui_pref("enable-blur", True, runner=fake_set) is True
    assert mod.apply_shell_ui_pref("senboard_mode", "vni", runner=fake_set) is True
    assert mod.apply_shell_ui_pref("unknown-key", "x", runner=fake_set) is False
    assert calls == [
        ["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-dark"],
        ["gsettings", "set", "org.nidoholdings.shell", "bar-style", "floating-pills"],
        ["gsettings", "set", "org.nidoholdings.shell", "enable-blur", "true"],
        ["gsettings", "set", "org.gnome.desktop.input-sources", "current", "1"],
    ], calls


def test_wallpapers_and_symbolic_icons() -> None:
    from PIL import Image, ImageStat

    dark_path = BG_DIR / "wallpaper.png"
    light_path = BG_DIR / "wallpaper-light.png"
    assert dark_path.is_file(), f"Missing generated {dark_path} (run make assets first)"
    assert light_path.is_file(), f"Missing generated {light_path} (run make assets first)"

    with Image.open(dark_path) as d_img:
        assert d_img.size == (1920, 1080), f"Unexpected dark wallpaper size: {d_img.size}"
        assert d_img.mode == "RGB", f"Unexpected dark wallpaper mode: {d_img.mode}"
        dark_luma = ImageStat.Stat(d_img.convert("L")).mean[0]

    with Image.open(light_path) as l_img:
        assert l_img.size == (1920, 1080), f"Unexpected light wallpaper size: {l_img.size}"
        assert l_img.mode == "RGB", f"Unexpected light wallpaper mode: {l_img.mode}"
        light_luma = ImageStat.Stat(l_img.convert("L")).mean[0]

    assert dark_luma < 60, f"Dark wallpaper too bright (mean luma={dark_luma:.1f})"
    assert light_luma > 180, f"Light wallpaper too dark (mean luma={light_luma:.1f})"
    assert light_luma - dark_luma > 120, (
        f"Dark/light luminance separation too small: dark={dark_luma:.1f}, light={light_luma:.1f}"
    )

    gen_mod_name = "nido_generate_assets_test"
    spec = importlib.util.spec_from_file_location(gen_mod_name, ROOT / "branding" / "generate-assets.py")
    assert spec and spec.loader
    gen_mod = importlib.util.module_from_spec(spec)
    sys.modules[gen_mod_name] = gen_mod
    spec.loader.exec_module(gen_mod)

    with tempfile.TemporaryDirectory(prefix="nido-icons-") as td:
        hicolor = Path(td) / "hicolor"
        written = gen_mod.generate_desktop_icons(hicolor)
        assert len(written) == len(EXPECTED_SYMBOLIC_SVGS) * 2
        for subdir in ("status", "apps"):
            found = {p.name for p in (hicolor / "scalable" / subdir).glob("*.svg")}
            assert found == EXPECTED_SYMBOLIC_SVGS, f"{subdir} mismatch: {found}"
            for p in (hicolor / "scalable" / subdir).glob("*.svg"):
                txt = p.read_text(encoding="utf-8")
                assert "<svg" in txt and "</svg>" in txt, f"Invalid SVG: {p}"


def main() -> int:
    test_metadata_and_js_esm()
    test_gsettings_schema()
    test_stylesheets_and_dconf()
    test_nidobox_tray_ownership_dedup()
    test_nidohub_appearance_helpers()
    test_wallpapers_and_symbolic_icons()
    print("OK: Nido Calm Shell extension, schema, CSS, tray dedup, NidoHub appearance & assets verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
