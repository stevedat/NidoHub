#!/usr/bin/env python3
"""Contract, schema, CSS, asset, accessibility, and integration tests for Nido Calm Shell."""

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
BG_XML = (
    ROOT
    / "packages"
    / "nido-desktop-settings"
    / "files"
    / "usr"
    / "share"
    / "gnome-background-properties"
    / "nidoos-wallpapers.xml"
)
SETTINGS_POSTINST = ROOT / "packages" / "nido-desktop-settings" / "DEBIAN" / "postinst"
HOOK_0100 = ROOT / "iso-builder" / "config" / "hooks" / "live" / "0100-nido-gnome-setup.hook.chroot"
HOOK_0110 = ROOT / "iso-builder" / "config" / "hooks" / "live" / "0110-nido-minimal-prune.hook.chroot"

EXPECTED_JS_FILES = {
    "aiStateModel.js",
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


def test_metadata_and_js_contracts() -> None:
    meta_path = EXT_DIR / "metadata.json"
    assert meta_path.is_file(), f"Missing {meta_path}"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta.get("uuid") == "nido-shell@nidoholdings.com", meta
    assert meta.get("settings-schema") == "org.nidoholdings.shell", meta
    versions = set(meta.get("shell-version") or [])
    for ver in ("46", "48", "49", "50"):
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
    assert "Clutter.Orientation.VERTICAL" in compat_src
    assert "nido-host-bridge" in compat_src, "compat.js must delegate AI state/actions to nido-host-bridge"
    assert "'ai-state'" in compat_src and "'ai-set'" in compat_src
    assert "'--status-json'" in compat_src and "'--action'" in compat_src
    # Must NOT maintain a duplicate policy writer inside Shell
    assert "evaluateAiPolicyFailClosed" not in compat_src
    assert "setUserAiEnabled" not in compat_src
    assert "nidooffice-desktop', '--new'" not in compat_src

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
    assert "_setStockActorHidden('keyboard'" not in ext_src, (
        "extension.js must NOT hide stock GNOME keyboard indicator until VM-verified"
    )

    ind_src = (EXT_DIR / "ecosystemIndicators.js").read_text(encoding="utf-8")
    assert "getInputSourceManager" in ind_src, "SenBoardIndicator must use GNOME InputSourceManager"
    assert "get_uint('current')" not in ind_src and "set_uint('current'" not in ind_src, (
        "SenBoardIndicator must not rely on deprecated org.gnome.desktop.input-sources current key"
    )
    assert "session.json" not in ind_src, "NidoBoxIndicator must not invent session.json"
    assert "'--record'" not in ind_src and "'--share'" not in ind_src and "'--cast'" not in ind_src, (
        "NidoBoxIndicator must dispatch verified nidobox-tray actions, not guessed CLI flags"
    )
    assert "GLib.source_remove(this._pollId)" in ind_src, "NidoBoxIndicator must clean up poll timer"

    qs_src = (EXT_DIR / "quickSettings.js").read_text(encoding="utf-8")
    assert "mapAiStateToUi" in qs_src and "queryAiStateAsync" in qs_src and "setAiEnabledAsync" in qs_src
    assert "NidoToolsQuickToggle" not in qs_src, "Quick Settings must stay minimal (no duplicated tools menu)"

    menu_src = (EXT_DIR / "nidoMenu.js").read_text(encoding="utf-8")
    for forbidden_dup in ("gnome-session-quit", "loginctl", "lock-session", "gnome-control-center"):
        assert forbidden_dup not in menu_src, (
            f"nidoMenu.js must NOT duplicate Quick Settings control: {forbidden_dup}"
        )
    assert "openNidoHub('apps')" in menu_src

    qb_src = (EXT_DIR / "quickBar.js").read_text(encoding="utf-8")
    assert "primaryMonitor" in qb_src and "set_style(" in qb_src, (
        "quickBar.js must compute dynamic px width from primaryMonitor instead of CSS percentages"
    )

    # Accessibility: accessible_name across interactive widgets
    for fname in ("nidoMenu.js", "quickBar.js", "ecosystemIndicators.js", "quickSettings.js"):
        assert "accessible_name" in (EXT_DIR / fname).read_text(encoding="utf-8"), (
            f"{fname} missing accessible_name on interactive controls"
        )


def test_gsettings_schema_and_defaults() -> None:
    assert SCHEMA_FILE.is_file(), f"Missing {SCHEMA_FILE}"
    tree = ET.parse(SCHEMA_FILE)
    root = tree.getroot()
    schema_el = root.find("schema")
    assert schema_el is not None, "Missing <schema> root child"
    assert schema_el.attrib.get("id") == "org.nidoholdings.shell"
    assert schema_el.attrib.get("path") == "/org/nidoholdings/shell/"

    key_defaults = {}
    for el in schema_el.findall("key"):
        key_defaults[el.attrib.get("name")] = (el.findtext("default") or "").strip()
    assert set(key_defaults.keys()) == EXPECTED_SCHEMA_KEYS, key_defaults
    assert key_defaults["show-nidobox-pill"] == "true", "show-nidobox-pill must default true (unified indicator)"
    assert key_defaults["show-senboard-chip"] == "false", "show-senboard-chip must default false (single keyboard indicator)"

    compiler = shutil.which("glib-compile-schemas")
    if compiler:
        res = subprocess.run(
            [compiler, "--strict", "--dry-run", str(SCHEMA_FILE.parent)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"glib-compile-schemas failed:\n{res.stderr or res.stdout}"

    dconf_txt = DCONF_DEFAULTS.read_text(encoding="utf-8")
    en_line = next((ln for ln in dconf_txt.splitlines() if ln.startswith("enabled-extensions=")), "")
    assert "'nido-shell@nidoholdings.com'" in en_line, (
        f"nido-shell must be enabled by default in 00-ubuntu-nido-settings: {en_line}"
    )
    # Keep enabled-extensions unlocked so CLI gnome-extensions disable remains a safe fallback
    locks_dir = DCONF_DEFAULTS.parent / "locks"
    if locks_dir.is_dir():
        for lf in locks_dir.iterdir():
            if lf.is_file():
                assert "/org/gnome/shell/enabled-extensions" not in lf.read_text(encoding="utf-8"), (
                    f"{lf.name} must not lock enabled-extensions (preserve CLI recovery hatch)"
                )
    assert "show-nidobox-pill=true" in dconf_txt
    assert "show-senboard-chip=false" in dconf_txt
    assert "wallpaper-light.png" in dconf_txt
    assert "wallpaper.png" in dconf_txt

    gdm_txt = GDM_DEFAULTS.read_text(encoding="utf-8")
    assert "wallpaper.png" in gdm_txt
    assert "Be Vietnam Pro" in gdm_txt


def test_stylesheets() -> None:
    shell_css = _check_balanced_braces(EXT_DIR / "stylesheet.css")
    assert ".quick-toggle-has-menu" in shell_css, "Missing GNOME 48+ .quick-toggle-has-menu styling"
    assert ".quick-menu-toggle" in shell_css, "Missing GNOME 46-47 .quick-menu-toggle styling"
    assert "nido-maximized" in shell_css, "Missing maximized solid-bar transition selector"
    assert "nido-floating-bar" in shell_css, "Missing floating top bar selector"
    assert ":focus" in shell_css, "Missing keyboard :focus styling"
    assert "max-width" in shell_css, "Missing small-screen max-width safeguard"
    assert ".nido-ai-dot-managed" in shell_css
    assert "margin-left:" in shell_css and "margin-right:" in shell_css, (
        "Floating outer pills (#panelLeft/#panelRight) must use explicit horizontal margin"
    )
    cleaned_shell_css = _strip_css_comments(shell_css)
    pct_matches = re.findall(r"[^;{}\n]*:\s*[^;{}\n]*\d+(?:\.\d+)?%", cleaned_shell_css)
    assert not pct_matches, (
        f"GNOME Shell St CSS does not support percentage lengths (logs runtime warnings): {pct_matches}"
    )
    _check_balanced_braces(GTK4_CSS)


def test_nidobox_tray_contract_and_recovery() -> None:
    assert NIDOBOX_TRAY.is_file(), f"Missing {NIDOBOX_TRAY}"
    src = NIDOBOX_TRAY.read_text(encoding="utf-8")
    assert "--force" in src and "--status-json" in src and "--action" in src
    for req_tok in ("new_for_address_sync", "set_exit_on_close(False)", "close_sync(", "NewStatus", "Passive"):
        assert req_tok in src, (
            f"nidobox-tray must disconnect its dedicated D-Bus connection cleanly ({req_tok}) so ubuntu-appindicators drops ghost icons"
        )

    tree = ast.parse(src, filename=str(NIDOBOX_TRAY))
    want_fns = {"_is_owned_by_nido_shell", "_should_advertise_sni"}
    picked = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want_fns]
    assert len(picked) == len(want_fns), "Missing ownership/recovery helpers in nidobox-tray"

    ns: dict[str, object] = {"os": os, "Path": Path}
    mini_mod = ast.Module(body=picked, type_ignores=[])
    exec(compile(mini_mod, str(NIDOBOX_TRAY), "exec"), ns)
    is_owned = ns["_is_owned_by_nido_shell"]
    should_adv = ns["_should_advertise_sni"]

    with tempfile.TemporaryDirectory(prefix="nido-rt-") as td:
        rt = Path(td)
        assert is_owned(rt) is False
        assert should_adv(False, force=False) is True
        owner = rt / "nido-shell-nidobox-owned"
        owner.write_text(f"{os.getpid()}\n", encoding="utf-8")
        assert is_owned(rt) is True
        assert should_adv(True, force=False) is False
        assert should_adv(True, force=True) is True
        # Dead/killed Shell PID automatically restores tray ownership
        owner.write_text("99999999\n", encoding="utf-8")
        assert is_owned(rt) is False
        assert should_adv(False, force=False) is True

    res_st = subprocess.run(
        [sys.executable, str(NIDOBOX_TRAY), "--status-json"],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(res_st.stdout)
    assert payload.get("ok") is True and "drop" in payload and "kvm" in payload, payload


def test_nidohub_appearance_and_extension_preservation() -> None:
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
    assert isinstance(app_uri, dict) and app_uri.get("page") == "settings" and app_uri.get("focus_appearance") is True
    assert mod.wants_appearance_focus("appearance") is True
    assert mod.wants_appearance_focus("theme") is True
    assert mod.wants_appearance_focus("settings") is False

    # Preserve unrelated user extensions when enabling/disabling nido-shell
    store: dict[tuple[str, str], str] = {
        ("org.gnome.shell", "enabled-extensions"): "['ubuntu-dock@ubuntu.com', 'custom@user.org']",
        ("org.gnome.shell", "disabled-extensions"): "['nido-shell@nidoholdings.com', 'old@other.org']",
        ("org.gnome.desktop.interface", "color-scheme"): "'default'",
        ("org.nidoholdings.shell", "bar-style"): "'solid'",
        ("org.nidoholdings.shell", "enable-blur"): "true",
        ("org.nidoholdings.shell", "show-workspace-dots"): "false",
        ("org.gnome.desktop.input-sources", "mru-sources"): "[('ibus', 'nido-vielotus-vni'), ('ibus', 'nido-vielotus'), ('xkb', 'us')]",
    }

    def fake_runner(cmd: list[str]) -> tuple[int, str]:
        assert cmd[0] == "gsettings"
        op, schema, key = cmd[1], cmd[2], cmd[3]
        if op == "get":
            return (0, store[(schema, key)]) if (schema, key) in store else (1, "")
        if op == "set":
            store[(schema, key)] = cmd[4]
            return (0, "")
        return (1, "")

    assert mod.read_nido_shell_enabled(runner=fake_runner) is False
    assert mod.set_nido_shell_enabled(True, runner=fake_runner) is True
    assert mod.read_nido_shell_enabled(runner=fake_runner) is True
    en_after = mod.parse_gsettings_str_list(store[("org.gnome.shell", "enabled-extensions")])
    dis_after = mod.parse_gsettings_str_list(store[("org.gnome.shell", "disabled-extensions")])
    assert "custom@user.org" in en_after and "ubuntu-dock@ubuntu.com" in en_after
    assert "nido-shell@nidoholdings.com" in en_after and "nido-shell@nidoholdings.com" not in dis_after
    assert "old@other.org" in dis_after

    assert mod.set_nido_shell_enabled(False, runner=fake_runner) is True
    assert mod.read_nido_shell_enabled(runner=fake_runner) is False
    en_restored = mod.parse_gsettings_str_list(store[("org.gnome.shell", "enabled-extensions")])
    assert en_restored == ["ubuntu-dock@ubuntu.com", "custom@user.org"], en_restored

    prefs = mod.read_shell_ui_prefs(runner=fake_runner)
    assert prefs["color_scheme"] == "default"
    assert prefs["bar_style"] == "solid"
    assert prefs["enable-blur"] is True
    assert prefs["show-workspace-dots"] is False
    assert prefs["show-nidobox-pill"] is True
    assert prefs["show-senboard-chip"] is False
    assert prefs["senboard_mode"] == "vni"

    app_src = (HUB_DIR / "app.py").read_text(encoding="utf-8")
    assert "shell_optin_row" not in app_src and "restore_stock_btn" not in app_src, (
        "NidoHub Appearance UI must not expose experimental Shell opt-in / duplicate restore controls"
    )
    assert "(Thử nghiệm)" not in app_src, "Remove stale experimental labels from NidoHub Appearance UI"

    assert mod.apply_shell_ui_pref("senboard_mode", "telex", runner=fake_runner) is True
    new_mru = store[("org.gnome.desktop.input-sources", "mru-sources")]
    assert new_mru.startswith("[('ibus', 'nido-vielotus'),"), new_mru
    assert "('xkb', 'us')" in new_mru and "('ibus', 'nido-vielotus-vni')" in new_mru


def test_wallpapers_and_symbolic_icons() -> None:
    from PIL import Image, ImageStat

    dark_path = BG_DIR / "wallpaper.png"
    light_path = BG_DIR / "wallpaper-light.png"
    slate_dark_path = BG_DIR / "wallpaper-slate.png"
    slate_light_path = BG_DIR / "wallpaper-slate-light.png"
    for p in (dark_path, light_path, slate_dark_path, slate_light_path):
        assert p.is_file(), f"Missing generated {p} (run make assets first)"

    for d_p, l_p in ((dark_path, light_path), (slate_dark_path, slate_light_path)):
        with Image.open(d_p) as d_img:
            assert d_img.size == (1920, 1080) and d_img.mode == "RGB"
            dark_luma = ImageStat.Stat(d_img.convert("L")).mean[0]
        with Image.open(l_p) as l_img:
            assert l_img.size == (1920, 1080) and l_img.mode == "RGB"
            light_luma = ImageStat.Stat(l_img.convert("L")).mean[0]
        assert dark_luma < 60, f"{d_p.name} too bright (mean luma={dark_luma:.1f})"
        assert light_luma > 180, f"{l_p.name} too dark (mean luma={light_luma:.1f})"
        assert light_luma - dark_luma > 120

    assert dark_path.read_bytes() != slate_dark_path.read_bytes(), "Slate wallpaper must differ from Jade"

    # Validate NidoOS-only GNOME background properties XML catalog
    assert BG_XML.is_file(), f"Missing {BG_XML}"
    xml_tree = ET.parse(BG_XML)
    xml_root = xml_tree.getroot()
    assert xml_root.tag == "wallpapers"
    wp_entries = xml_root.findall("wallpaper")
    assert len(wp_entries) == 2, f"Expected 2 adaptive NidoOS wallpapers, got {len(wp_entries)}"
    referenced = set()
    for wp in wp_entries:
        fn = (wp.findtext("filename") or "").strip()
        fn_dark = (wp.findtext("filename-dark") or "").strip()
        assert fn.startswith("/usr/share/backgrounds/ubuntu-nido/"), fn
        assert fn_dark.startswith("/usr/share/backgrounds/ubuntu-nido/"), fn_dark
        referenced.add(Path(fn).name)
        referenced.add(Path(fn_dark).name)
    assert referenced == {
        "wallpaper.png",
        "wallpaper-light.png",
        "wallpaper-slate.png",
        "wallpaper-slate-light.png",
    }, referenced

    # Ensure Ubuntu wallpaper catalogs & /etc/issue are diverted cleanly (never purge ubuntu-wallpapers!)
    postinst_txt = SETTINGS_POSTINST.read_text(encoding="utf-8")
    h0100_txt = HOOK_0100.read_text(encoding="utf-8")
    h0110_txt = HOOK_0110.read_text(encoding="utf-8")
    assert "nidoos-wallpapers.xml" in postinst_txt and "/var/lib/ubuntu-nido/disabled/bg-" in postinst_txt
    assert "nidoos-wallpapers.xml" in h0110_txt and "/var/lib/ubuntu-nido/disabled/bg-" in h0110_txt
    assert "/etc/issue" in postinst_txt and "/etc/issue.net" in postinst_txt
    assert "/etc/issue" in h0100_txt and "/etc/issue.net" in h0100_txt
    assert "'ubuntu-wallpapers'" not in h0110_txt, (
        "NEVER purge ubuntu-wallpapers in 0110 (gnome-shell hard-Depends on it)"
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
    test_metadata_and_js_contracts()
    test_gsettings_schema_and_defaults()
    test_stylesheets()
    test_nidobox_tray_contract_and_recovery()
    test_nidohub_appearance_and_extension_preservation()
    test_wallpapers_and_symbolic_icons()
    print("OK: Nido Calm Shell contracts, default-on layout, zero-% CSS, deduplication, tray handover, NidoOS wallpapers & branding hygiene verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
