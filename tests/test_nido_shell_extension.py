#!/usr/bin/env python3
"""Contract, schema, CSS, asset, accessibility, and integration tests for Nido Calm Shell."""

from __future__ import annotations

import ast
import hashlib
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
HOOK_0900 = ROOT / "iso-builder" / "config" / "hooks" / "live" / "0900-nido-plymouth.hook.chroot"

EXPECTED_JS_FILES = {
    "aiStateModel.js",
    "bottomStage.js",
    "compat.js",
    "ecosystemIndicators.js",
    "extension.js",
    "nidoMenu.js",
    "quickBar.js",
    "quickSettings.js",
    "stageModel.js",
}
EXPECTED_SCHEMA_KEYS = {
    "accent-palette",
    "text-tone",
    "bar-style",
    "bottom-bar-style",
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
        "NidoBottomStage",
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
    for req_dedup in ("com.nidoholdings.nidobox", "_suppressDuplicateAppIndicators", "_restoreSuppressedAppIndicators"):
        assert req_dedup in ind_src, f"NidoBoxIndicator must suppress/restore duplicate vendor SNI icon ({req_dedup})"

    qs_src = (EXT_DIR / "quickSettings.js").read_text(encoding="utf-8")
    assert "mapAiStateToUi" in qs_src and "queryAiStateAsync" in qs_src and "setAiEnabledAsync" in qs_src
    assert "NidoToolsQuickToggle" not in qs_src, "Quick Settings must stay minimal (no duplicated tools menu)"

    menu_src = (EXT_DIR / "nidoMenu.js").read_text(encoding="utf-8")
    for forbidden_dup in ("gnome-session-quit", "loginctl", "lock-session", "gnome-control-center"):
        assert forbidden_dup not in menu_src, (
            f"nidoMenu.js must NOT duplicate Quick Settings control: {forbidden_dup}"
        )
    assert "openNidoHub('apps')" in menu_src
    for forbidden_box in ("nidobox-symbolic", "runNidoBoxTrayAction", "'NidoBox'"):
        assert forbidden_box not in menu_src, (
            f"nidoMenu.js must NOT duplicate top-bar NidoBox indicator: {forbidden_box}"
        )
    for req_app in ("NidoHub", "NidoOffice", "firefox.desktop", "org.gnome.Nautilus.desktop"):
        assert req_app in menu_src, f"nidoMenu.js must launch {req_app} since bottom bar is unpinned"
    for forbidden_mail in ("co.hyprlab.Hylki.desktop", "org.gnome.Geary.desktop", "mail-unread-symbolic", "'Email'"):
        assert forbidden_mail not in menu_src, f"nidoMenu.js must omit default Email tile ({forbidden_mail})"
    assert "showApps" in menu_src, "nidoMenu.js footer must expose All Apps grid launcher"

    bs_src = (EXT_DIR / "bottomStage.js").read_text(encoding="utf-8")
    for req_tok in (
        "buildStageSnapshot",
        "collectSafeCloseTargets",
        "shouldShowCloseAllButton",
        "computeCycleTargetId",
        "computePopoverX",
        "doesWindowOverlapStage",
        "isLiveInstallerWindow",
        "addChrome",
        "removeChrome",
        "dashtodockContainer",
        "GLib.source_remove(this._rebuildTimerId)",
        "GLib.source_remove(this._dodgeTimerId)",
        "GLib.source_remove(this._liveDodgeId)",
        "GLib.source_remove(this._closeBatchId)",
        "computeStageSignature",
        "_scheduleLiveDodgeCheck",
        "nido-stage-shelf",
        "nido-stage-closeall-btn",
        "nido-shelf-danger-confirm",
        "_readProcComm",
    ):
        assert req_tok in bs_src, f"bottomStage.js missing required contract token: {req_tok}"

    qb_src = (EXT_DIR / "quickBar.js").read_text(encoding="utf-8")
    assert "primaryMonitor" in qb_src and "set_style(" in qb_src, (
        "quickBar.js must compute dynamic px width from primaryMonitor instead of CSS percentages"
    )
    assert "captured-event" in qb_src and "_disconnectOutsideClick" in qb_src, (
        "quickBar.js must close when clicking outside dialogLayout and clean up stage captured-event"
    )
    assert "shellReactive: false" in qb_src, "quickBar.js ModalDialog should use shellReactive: false for backdrop dismiss"

    # Accessibility: accessible_name across interactive widgets
    for fname in ("nidoMenu.js", "quickBar.js", "ecosystemIndicators.js", "quickSettings.js", "bottomStage.js"):
        assert "accessible_name" in (EXT_DIR / fname).read_text(encoding="utf-8"), (
            f"{fname} missing accessible_name on interactive controls"
        )

    # Functional Node.js ESM verification of pure stageModel.js
    if node_bin:
        with tempfile.TemporaryDirectory(prefix="nido-stage-model-") as td:
            mjs_path = Path(td) / "stageModel.mjs"
            mjs_path.write_text((EXT_DIR / "stageModel.js").read_text(encoding="utf-8"), encoding="utf-8")
            driver = Path(td) / "run.mjs"
            driver.write_text(
                """
import assert from 'node:assert/strict';
import {
  buildStageSnapshot,
  clipLabel,
  collectSafeCloseTargets,
  computeCycleTargetId,
  computePopoverX,
  computeStageSignature,
  doesWindowOverlapStage,
  extractContextSubtitle,
  isLiveInstallerWindow,
  isProtectedProcessName,
  normalizeBottomBarStyle,
  shortAppName,
  shouldShowCloseAllButton,
} from './stageModel.mjs';

assert.equal(normalizeBottomBarStyle('stage-capsule'), 'stage-capsule');
assert.equal(normalizeBottomBarStyle('focus-rail'), 'focus-rail');
assert.equal(normalizeBottomBarStyle('classic-dock'), 'classic-dock');
assert.equal(normalizeBottomBarStyle('unknown'), 'stage-capsule');

assert.equal(clipLabel('Short', 10), 'Short');
assert.equal(clipLabel('Very long title text here', 10).length <= 10, true);
assert.equal(shortAppName('NidoHub — Trung tâm điều khiển', 18), 'NidoHub');
assert.equal(extractContextSubtitle('NidoHub — Trung tâm điều khiển', 'NidoHub', 24), '');
assert.equal(extractContextSubtitle('NidoOffice', 'Bao-cao-Q4.docx — NidoOffice', 24), 'Bao-cao-Q4.docx');
assert.equal(extractContextSubtitle('Firefox', 'Firefox', 24), '');

// Empty state
const empty = buildStageSnapshot([], 0, null, new Map());
assert.equal(empty.mode, 'empty');
assert.equal(empty.currentApps.length, 0);
assert.equal(empty.otherWorkspaceApps.length, 0);

// Stable order across focus switches + multi-window grouping + cross-workspace ghosts + skipTaskbar filter
const order = new Map();
const wins = [
  {id: 1, appId: 'firefox.desktop', appName: 'Firefox', title: 'Docs — Firefox', workspaceIndex: 0, minimized: false, urgent: false, userTime: 100, isNormal: true},
  {id: 2, appId: 'org.gnome.Geary.desktop', appName: 'Geary', title: 'Inbox — Geary', workspaceIndex: 0, minimized: true, urgent: false, userTime: 90, isNormal: true},
  {id: 3, appId: 'firefox.desktop', appName: 'Firefox', title: 'NidoOS — Firefox', workspaceIndex: 0, minimized: false, urgent: false, userTime: 120, isNormal: true},
  {id: 4, appId: 'nidooffice.desktop', appName: 'NidoOffice', title: 'Plan.docx — NidoOffice', workspaceIndex: 1, minimized: false, urgent: true, userTime: 80, isNormal: true},
  {id: 5, appId: 'firefox.desktop', appName: 'Firefox', title: 'Other WS — Firefox', workspaceIndex: 2, minimized: false, urgent: false, userTime: 50, isNormal: true},
  {id: 6, appId: 'skip.desktop', appName: 'Skip', title: 'Overlay', workspaceIndex: 0, minimized: false, urgent: false, userTime: 200, isNormal: true, skipTaskbar: true},
];
const s1 = buildStageSnapshot(wins, 0, 1, order);
assert.equal(s1.mode, 'active');
assert.deepEqual(s1.currentApps.map(a => a.appId), ['firefox.desktop', 'org.gnome.Geary.desktop']);
assert.equal(s1.currentApps[0].windowCount, 2);
assert.equal(s1.currentApps[0].isFocused, true);
assert.equal(s1.currentApps[0].contextHint, 'Docs');
assert.equal(s1.currentApps[1].allMinimized, true);
// Firefox already on active WS must not duplicate in ghost list; only NidoOffice appears
assert.deepEqual(s1.otherWorkspaceApps.map(a => a.appId), ['nidooffice.desktop']);
assert.equal(s1.otherWorkspaceApps[0].workspaceIndex, 1);
assert.equal(s1.otherWorkspaceApps[0].hasUrgent, true);

// Changing focus to Geary keeps chip order stable (no jumping!)
const s2 = buildStageSnapshot(wins, 0, 2, order);
assert.deepEqual(s2.currentApps.map(a => a.appId), ['firefox.desktop', 'org.gnome.Geary.desktop']);
assert.equal(s2.currentApps[1].isFocused, true);

// Ghost-only workspace
const sGhost = buildStageSnapshot([wins[3]], 0, null, order);
assert.equal(sGhost.mode, 'ghost-only');
assert.equal(sGhost.otherWorkspaceApps.length, 1);

// Scroll cycling wraps cleanly
assert.equal(computeCycleTargetId(['1', '3', '2'], '1', 1), '3');
assert.equal(computeCycleTargetId(['1', '3', '2'], '1', -1), '2');
assert.equal(computeCycleTargetId(['1', '3', '2'], '2', 1), '1');
assert.equal(computeCycleTargetId([], '1', 1), null);

// Overlap detection & horizontal popover clamp
assert.equal(doesWindowOverlapStage({x: 400, y: 500, width: 400, height: 220}, {x: 500, y: 670, width: 280, height: 48}), true);
assert.equal(doesWindowOverlapStage({x: 100, y: 100, width: 400, height: 300}, {x: 500, y: 670, width: 280, height: 48}), false);
assert.equal(isLiveInstallerWindow({appId: 'ubuntu-desktop-bootstrap_ubuntu-desktop-bootstrap.desktop'}), true);
assert.equal(isLiveInstallerWindow({wmClass: 'ubuntu_bootstrap'}), true);
assert.equal(isLiveInstallerWindow({title: 'Dùng thử hoặc cài đặt NidoOS'}), true);
assert.equal(isLiveInstallerWindow({appId: 'org.gnome.Ptyxis.desktop', title: 'nido@nido: ~'}), false);
assert.equal(computePopoverX(20, 300, 0, 1280, 12), 12);
assert.equal(computePopoverX(1270, 300, 0, 1280, 12), 968);
assert.equal(computePopoverX(640, 300, 0, 1280, 12), 490);

// Close-All visibility rule: only when >= 2 normal windows exist
assert.equal(shouldShowCloseAllButton(empty), false);
assert.equal(shouldShowCloseAllButton(sGhost), false);
assert.equal(shouldShowCloseAllButton(buildStageSnapshot([wins[0]], 0, 1, new Map())), false);
assert.equal(shouldShowCloseAllButton(s1), true);
assert.equal(shouldShowCloseAllButton(buildStageSnapshot([wins[0], wins[2]], 0, 1, new Map())), true);

// Protected process detection
assert.equal(isProtectedProcessName('gnome-shell'), true);
assert.equal(isProtectedProcessName('/usr/bin/Xwayland'), true);
assert.equal(isProtectedProcessName('gsd-media-keys'), true);
assert.equal(isProtectedProcessName('nido-ibus-vielotus'), true);
assert.equal(isProtectedProcessName('nidoai-gateway'), true);
assert.equal(isProtectedProcessName('nidobox-tray'), true);
assert.equal(isProtectedProcessName('org.gnome.Shell.desktop'), true);
assert.equal(isProtectedProcessName('firefox'), false);
assert.equal(isProtectedProcessName('co.hyprlab.Hylki.desktop'), false);

// Safe close target filtering (graceful vs guarded force-close)
const closeWins = [
  {id: 'w1', pid: 2001, appId: 'firefox.desktop', wmClass: 'firefox', processName: 'firefox', workspaceIndex: 0, isNormal: true, canClose: true},
  {id: 'w2', pid: 2001, appId: 'firefox.desktop', wmClass: 'firefox', processName: 'firefox', workspaceIndex: 1, isNormal: true, canClose: true},
  {id: 'w3', pid: 2002, appId: 'co.hyprlab.Hylki.desktop', wmClass: 'hylki', processName: 'hylki', workspaceIndex: 0, isNormal: true, canClose: true},
  {id: 'w4', pid: 1000, appId: 'fake.desktop', wmClass: 'fake', processName: 'fake', workspaceIndex: 0, isNormal: true, canClose: true},
  {id: 'w5', pid: 1, appId: 'init.desktop', wmClass: 'init', processName: 'app', workspaceIndex: 0, isNormal: true, canClose: true},
  {id: 'w6', pid: 3001, appId: 'sneaky.desktop', wmClass: 'sneaky', processName: 'Xwayland', workspaceIndex: 0, isNormal: true, canClose: true},
  {id: 'w7', pid: 3002, appId: 'locked.desktop', wmClass: 'locked', processName: 'locked', workspaceIndex: 0, isNormal: true, canClose: false},
  {id: 'w8', pid: 3003, appId: 'sticky.desktop', wmClass: 'sticky', processName: 'sticky', workspaceIndex: 1, isSticky: true, isNormal: true, canClose: true},
  {id: 'w9', pid: 3004, appId: 'skip.desktop', wmClass: 'skip', processName: 'skip', workspaceIndex: 0, isNormal: true, skipTaskbar: true, canClose: true},
];
const gAll = collectSafeCloseTargets(closeWins, {scope: 'all', activeWorkspace: 0, force: false, shellPid: 1000});
assert.equal(gAll.targets.some(t => t.id === 'w1') && gAll.targets.some(t => t.id === 'w2'), true);
assert.equal(gAll.targets.some(t => t.id === 'w7'), false);
assert.equal(gAll.targets.some(t => t.id === 'w9'), false);
assert.deepEqual(gAll.skipped, [{id: 'w7', reason: 'cannot_close'}]);

const gCur = collectSafeCloseTargets(closeWins, {scope: 'current', activeWorkspace: 0, force: false, shellPid: 1000});
assert.equal(gCur.targets.some(t => t.id === 'w2'), false);
assert.equal(gCur.targets.some(t => t.id === 'w8'), true);

const fAll = collectSafeCloseTargets(closeWins, {scope: 'all', activeWorkspace: 0, force: true, shellPid: 1000});
// Dedupes pid 2001 (w1+w2 -> 1 kill), blocks shellPid 1000 (w4), init pid 1 (w5), Xwayland (w6); allows w7 (canClose=false is hung window)
assert.deepEqual(fAll.targets.map(t => t.pid), [2001, 2002, 3002, 3003]);
assert.deepEqual(fAll.skipped, [
  {id: 'w4', reason: 'shell_pid'},
  {id: 'w5', reason: 'invalid_pid'},
  {id: 'w6', reason: 'protected_system'},
]);

// Visual stage signature stability & sensitivity
const sigOpts = {style: 'stage-capsule', compact: true, showContextHint: true, maxCapsuleW: 1244};
const sigA = computeStageSignature(s1, sigOpts);
const sigB = computeStageSignature(buildStageSnapshot(wins, 0, 1, new Map(order)), sigOpts);
const sigFocus = computeStageSignature(s2, sigOpts);
const sigRail = computeStageSignature(s1, {...sigOpts, style: 'focus-rail'});
assert.equal(sigA, sigB);
assert.notEqual(sigA, sigFocus);
assert.notEqual(sigA, sigRail);
console.log('stageModel OK');
""",
                encoding="utf-8",
            )
            res = subprocess.run([node_bin, str(driver)], capture_output=True, text=True, check=False)
            assert res.returncode == 0, f"stageModel unit tests failed:\n{res.stderr or res.stdout}"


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
    assert key_defaults["accent-palette"] == "'jade'", key_defaults["accent-palette"]
    assert key_defaults["text-tone"] == "'default'", key_defaults["text-tone"]
    assert key_defaults["bottom-bar-style"] == "'stage-capsule'", (
        f"bottom-bar-style must default to 'stage-capsule', got {key_defaults['bottom-bar-style']}"
    )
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
    assert "bottom-bar-style='stage-capsule'" in dconf_txt
    assert "favorite-apps=@as []" in dconf_txt
    assert not re.search(r"^\s*[a-zA-Z0-9_-]+\s*=\s*\[\s*\]\s*$", dconf_txt, re.MULTILINE), (
        "dconf keyfiles require typed GVariant empty arrays (e.g. @as []), never bare []"
    )
    dconf_bin = shutil.which("dconf")
    if dconf_bin:
        with tempfile.TemporaryDirectory(prefix="nido-dconf-") as td_dc:
            res_dc = subprocess.run(
                [dconf_bin, "compile", str(Path(td_dc) / "local"), str(DCONF_DEFAULTS.parent)],
                capture_output=True,
                text=True,
                check=False,
            )
            assert res_dc.returncode == 0, f"dconf compile failed:\n{res_dc.stderr or res_dc.stdout}"
    assert "show-favorites=false" in dconf_txt
    assert "show-running=true" in dconf_txt
    assert "show-show-apps-button=true" in dconf_txt, (
        "Fallback dash-to-dock must keep show-show-apps-button=true so disabling nido-shell keeps App Grid reachable"
    )
    assert "dock-fixed=false" in dconf_txt
    assert "wallpaper-halong-light.jpg" in dconf_txt
    assert "wallpaper-halong.jpg" in dconf_txt

    gdm_txt = GDM_DEFAULTS.read_text(encoding="utf-8")
    assert "wallpaper-halong.jpg" in gdm_txt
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
        ("org.nidoholdings.shell", "bottom-bar-style"): "'focus-rail'",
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
    assert prefs["bottom_bar_style"] == "focus-rail"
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

    assert mod.apply_shell_ui_pref("bottom-bar-style", "classic-dock", runner=fake_runner) is True
    assert store[("org.nidoholdings.shell", "bottom-bar-style")] == "classic-dock"
    assert mod.apply_shell_ui_pref("bottom-bar-style", "invalid", runner=fake_runner) is True
    assert store[("org.nidoholdings.shell", "bottom-bar-style")] == "stage-capsule"

    assert mod.apply_shell_ui_pref("senboard_mode", "telex", runner=fake_runner) is True
    new_mru = store[("org.gnome.desktop.input-sources", "mru-sources")]
    new_src = store[("org.gnome.desktop.input-sources", "sources")]
    assert new_mru.startswith("[('ibus', 'nido-vielotus'),"), new_mru
    assert new_src.startswith("[('ibus', 'nido-vielotus'),"), new_src
    assert "('xkb', 'us')" in new_mru and "('ibus', 'nido-vielotus-vni')" in new_mru

    # Verify atomic config.env sync for senboard_mode & senboard_lang
    with tempfile.TemporaryDirectory(prefix="nido-ob-ime-") as td_ime:
        vl_cfg = Path(td_ime) / "config.env"
        vl_cfg.write_text('# keep comment\nINPUT_METHOD="telex"\nTYPING_LANGUAGE="vi"\nENABLED_LANGUAGES="vi,en,es"\n', encoding="utf-8")
        assert mod.apply_shell_ui_pref("senboard_mode", "vni", runner=fake_runner, vielotus_cfg=vl_cfg) is True
        txt_vni = vl_cfg.read_text(encoding="utf-8")
        assert '# keep comment' in txt_vni and 'INPUT_METHOD="vni"' in txt_vni, txt_vni
        assert store[("org.gnome.desktop.input-sources", "sources")].startswith("[('ibus', 'nido-vielotus-vni'),")

        assert mod.apply_shell_ui_pref("senboard_lang", "fr", runner=fake_runner, vielotus_cfg=vl_cfg) is True
        txt_fr = vl_cfg.read_text(encoding="utf-8")
        assert 'TYPING_LANGUAGE="fr"' in txt_fr and 'ENABLED_LANGUAGES="fr,vi,en,es"' in txt_fr, txt_fr
        prefs_fr = mod.read_shell_ui_prefs(runner=fake_runner, vielotus_cfg=vl_cfg)
        assert prefs_fr["senboard_lang"] == "fr", prefs_fr

        # Unsupported language maps safely to 'en'
        assert mod.apply_shell_ui_pref("senboard_lang", "ja", runner=fake_runner, vielotus_cfg=vl_cfg) is True
        assert 'TYPING_LANGUAGE="en"' in vl_cfg.read_text(encoding="utf-8")

    # Verify onboarding privacy opt-in defaults, bottom-bar + 8-language SenBoard pickers, and optional Hylki switch
    assert 'ob_tel_default = (\n                    False\n                    if not ob_tel_init.get("consentAsked")' in app_src, (
        "Onboarding telemetry switch must default to opt-in (False) before consentAsked"
    )
    assert 'ob_crash_default = (\n                    False\n                    if not ob_tel_init.get("consentAsked")' in app_src, (
        "Onboarding crash-report switch must default to opt-in (False) before consentAsked"
    )
    for req_ob in ("SenBoard Global Keyboard", "SENBOARD_LANG_OPTIONS", "ob_install_hylki_switch", '"bottom-bar-style"'):
        assert req_ob in app_src, f"Onboarding missing expected token: {req_ob}"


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

    # Validate 2 curated QHD (2560x1440) adaptive nature wallpaper pairs (optimized progressive JPEG)
    halong_dark = BG_DIR / "wallpaper-halong.jpg"
    halong_light = BG_DIR / "wallpaper-halong-light.jpg"
    highlands_dark = BG_DIR / "wallpaper-highlands.jpg"
    highlands_light = BG_DIR / "wallpaper-highlands-light.jpg"
    for d_p, l_p in ((halong_dark, halong_light), (highlands_dark, highlands_light)):
        assert d_p.is_file(), f"Missing nature dark wallpaper {d_p}"
        assert l_p.is_file(), f"Missing nature light wallpaper {l_p}"
        assert d_p.stat().st_size < 700_000, f"{d_p.name} not optimized ({d_p.stat().st_size} bytes)"
        assert l_p.stat().st_size < 700_000, f"{l_p.name} not optimized ({l_p.stat().st_size} bytes)"
        with Image.open(d_p) as d_img:
            assert d_img.size == (2560, 1440) and d_img.mode == "RGB"
            assert d_img.info.get("progressive") is not None, f"{d_p.name} should be progressive JPEG"
            d_luma = ImageStat.Stat(d_img.convert("L")).mean[0]
            d_top = ImageStat.Stat(d_img.crop((0, 0, 2560, 96)).convert("L")).mean[0]
        with Image.open(l_p) as l_img:
            assert l_img.size == (2560, 1440) and l_img.mode == "RGB"
            assert l_img.info.get("progressive") is not None, f"{l_p.name} should be progressive JPEG"
            l_luma = ImageStat.Stat(l_img.convert("L")).mean[0]
        assert d_luma < 95 and d_top < 85, f"{d_p.name} dark tone too bright (mean={d_luma:.1f}, top={d_top:.1f})"
        assert l_luma > 145, f"{l_p.name} light tone too dark (mean={l_luma:.1f})"
        assert l_luma - d_luma > 70, f"{d_p.name}/{l_p.name} day-night contrast too narrow"

    # Validate NidoOS-only GNOME background properties XML catalog
    assert BG_XML.is_file(), f"Missing {BG_XML}"
    xml_tree = ET.parse(BG_XML)
    xml_root = xml_tree.getroot()
    assert xml_root.tag == "wallpapers"
    wp_entries = xml_root.findall("wallpaper")
    assert len(wp_entries) == 4, f"Expected 4 adaptive NidoOS wallpapers (2 silk + 2 nature), got {len(wp_entries)}"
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
        "wallpaper-halong.jpg",
        "wallpaper-halong-light.jpg",
        "wallpaper-highlands.jpg",
        "wallpaper-highlands-light.jpg",
    }, referenced

    # Ensure Ubuntu wallpaper catalogs, /etc/issue & Settings -> About distributor logos (.svg/.png) are diverted cleanly
    postinst_txt = SETTINGS_POSTINST.read_text(encoding="utf-8")
    h0100_txt = HOOK_0100.read_text(encoding="utf-8")
    h0110_txt = HOOK_0110.read_text(encoding="utf-8")
    h0900_txt = HOOK_0900.read_text(encoding="utf-8")
    assert "nidoos-wallpapers.xml" in postinst_txt and "/var/lib/ubuntu-nido/disabled/bg-" in postinst_txt
    assert "nidoos-wallpapers.xml" in h0110_txt and "/var/lib/ubuntu-nido/disabled/bg-" in h0110_txt
    assert "/etc/issue" in postinst_txt and "/etc/issue.net" in postinst_txt
    assert "/etc/issue" in h0100_txt and "/etc/issue.net" in h0100_txt
    for about_logo in (
        "/usr/share/pixmaps/ubuntu-logo-text.svg",
        "/usr/share/pixmaps/ubuntu-logo-text-dark.svg",
        "/usr/share/pixmaps/ubuntu-logo-text.png",
        "/usr/share/pixmaps/ubuntu-logo-text-dark.png",
        "distributor-logo.svg",
    ):
        assert about_logo in postinst_txt, f"postinst missing Settings -> About logo diversion for {about_logo}"
        assert about_logo in h0900_txt, f"0900 hook missing Settings -> About logo diversion for {about_logo}"
    assert "gnome-ubuntu-certified-panel.desktop" in postinst_txt
    assert "gnome-ubuntu-certified-panel.desktop" in h0110_txt
    assert "systemd-hostnamed.service" in postinst_txt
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
        pix = Path(td) / "pixmaps"
        pix_written = gen_mod.generate_desktop_pixmaps(pix)
        assert {p.name for p in pix_written} == {
            "nidoos-logo.png",
            "nidoos-logo-text.svg",
            "nidoos-logo-text-dark.svg",
            "nidoos-logo-text.png",
            "nidoos-logo-text-dark.png",
        }
        with Image.open(pix / "nidoos-logo-text-dark.png") as wm_im:
            assert wm_im.size == (360, 120) and wm_im.mode == "RGBA"
        with Image.open(pix / "nidoos-logo-text.png") as wm_l:
            assert wm_l.size == (360, 120) and wm_l.mode == "RGBA"


def _extract_postinst_divert_helpers() -> str:
    txt = SETTINGS_POSTINST.read_text(encoding="utf-8")
    begin = "# --- NIDO_DIVERT_HELPERS_BEGIN ---"
    end = "# --- NIDO_DIVERT_HELPERS_END ---"
    assert begin in txt and end in txt, "postinst missing NIDO_DIVERT_HELPERS markers"
    return txt[txt.index(begin) : txt.index(end) + len(end)]


def test_postinst_dpkg_divert_safety() -> None:
    """P1 regression: never delete or overwrite originals when dpkg-divert fails, conflicts, or lacks a backup."""
    helpers = _extract_postinst_divert_helpers()
    for hook in (
        ROOT / "iso-builder/config/hooks/live/0100-nido-gnome-setup.hook.chroot",
        HOOK_0110,
        ROOT / "iso-builder/config/hooks/live/0150-vielotus-im.hook.chroot",
        HOOK_0900,
    ):
        htxt = hook.read_text(encoding="utf-8")
        assert "dpkg-divert --truename" in htxt, f"{hook.name} must use locale-independent dpkg-divert --truename"
        assert "dpkg-divert --local --rename --add" not in htxt or "if ! err=" in htxt, (
            f"{hook.name} must check dpkg-divert exit status"
        )
        assert not re.search(r"dpkg-divert[^\n]*(--add|--remove)[^\n]*\|\|\s*true", htxt), (
            f"{hook.name} must never swallow dpkg-divert --add/--remove failures with || true"
        )

    postinst_txt = SETTINGS_POSTINST.read_text(encoding="utf-8")
    assert "dpkg-divert --truename" in postinst_txt
    assert not re.search(r"dpkg-divert[^\n]*(--add|--remove)[^\n]*\|\|\s*true", postinst_txt), (
        "postinst must never ignore dpkg-divert --add/--remove errors with || true"
    )

    # Stateful stub dpkg-divert supporting normal add/rename/no-rename, forced failure,
    # broken silent no-op rename, and conflicting third-party diversion lookup.
    stub_src = """#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path

db_path = Path(os.environ["STUB_DIVERT_DB"])
mode = os.environ.get("STUB_DIVERT_MODE", "ok")
db = json.loads(db_path.read_text()) if db_path.exists() else {}
args = sys.argv[1:]

if "--truename" in args:
    if mode == "empty_truename":
        sys.exit(1)
    dst = args[args.index("--truename") + 1]
    print(db.get(dst, dst))
    sys.exit(0)

if "--add" in args:
    if mode == "fail_add":
        print("dpkg-divert: error: simulated lock/permission failure", file=sys.stderr)
        sys.exit(2)
    dst = args[args.index("--add") + 1]
    div = args[args.index("--divert") + 1] if "--divert" in args else f"{dst}.distrib"
    if dst in db and db[dst] != div:
        print(f"dpkg-divert: error: '{dst}' clashes with '{db[dst]}'", file=sys.stderr)
        sys.exit(2)
    rename = "--rename" in args and "--no-rename" not in args
    if rename and mode != "broken_rename" and (os.path.lexists(dst)):
        if os.path.lexists(div):
            print(f"dpkg-divert: error: target '{div}' already exists", file=sys.stderr)
            sys.exit(2)
        os.makedirs(os.path.dirname(div), exist_ok=True)
        shutil.move(dst, div)
    db[dst] = div
    db_path.write_text(json.dumps(db))
    sys.exit(0)

if "--remove" in args:
    dst = args[args.index("--remove") + 1]
    div = db.pop(dst, None)
    if div and "--rename" in args and os.path.lexists(div) and not os.path.lexists(dst):
        shutil.move(div, dst)
    db_path.write_text(json.dumps(db))
    sys.exit(0)

sys.exit(1)
"""
    with tempfile.TemporaryDirectory(prefix="nido-divert-test-") as td:
        tdir = Path(td)
        bin_dir = tdir / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "dpkg-divert"
        stub.write_text(stub_src, encoding="utf-8")
        stub.chmod(0o755)
        helper_sh = tdir / "helpers.sh"
        helper_sh.write_text(helpers + "\n", encoding="utf-8")
        db_file = tdir / "diverts.json"
        disabled_dir = tdir / "disabled"
        disabled_dir.mkdir()

        def run_sh(cmd: str, mode: str = "ok") -> subprocess.CompletedProcess[str]:
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
            env["STUB_DIVERT_DB"] = str(db_file)
            env["STUB_DIVERT_MODE"] = mode
            env["NIDO_DISABLED_DIR"] = str(disabled_dir)
            return subprocess.run(
                ["sh", "-eu", "-c", f'. "{helper_sh}"\n{cmd}'],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

        # 1. Normal _nido_divert_disable moves original to backup and hides target
        cat_ok = tdir / "ubuntu-wallpapers.xml"
        cat_ok.write_text("<wallpapers>orig</wallpapers>", encoding="utf-8")
        cat_ok_div = disabled_dir / "bg-ubuntu-wallpapers.xml"
        r1 = run_sh(f'_nido_divert_disable "{cat_ok}" "{cat_ok_div}"')
        assert r1.returncode == 0, r1.stderr
        assert not cat_ok.exists()
        assert cat_ok_div.read_text(encoding="utf-8") == "<wallpapers>orig</wallpapers>"

        # 2. Failed dpkg-divert --add MUST preserve original wallpaper catalog untouched
        cat_fail = tdir / "jammy-wallpapers.xml"
        cat_fail.write_text("<wallpapers>keep-me</wallpapers>", encoding="utf-8")
        cat_fail_div = disabled_dir / "bg-jammy-wallpapers.xml"
        r2 = run_sh(f'_nido_divert_disable "{cat_fail}" "{cat_fail_div}"', mode="fail_add")
        assert r2.returncode != 0
        assert cat_fail.read_text(encoding="utf-8") == "<wallpapers>keep-me</wallpapers>"
        assert "WARNING:" in r2.stderr and "dpkg-divert failed" in r2.stderr

        # 3. Conflicting foreign diversion MUST preserve original wallpaper catalog untouched
        cat_conf = tdir / "resolute-wallpapers.xml"
        cat_conf.write_text("<wallpapers>foreign</wallpapers>", encoding="utf-8")
        db_data = json.loads(db_file.read_text())
        db_data[str(cat_conf)] = str(tdir / "other-pkg.xml.divert")
        db_file.write_text(json.dumps(db_data))
        r3 = run_sh(f'_nido_divert_disable "{cat_conf}" "{disabled_dir / "bg-resolute.xml"}"')
        assert r3.returncode != 0
        assert cat_conf.read_text(encoding="utf-8") == "<wallpapers>foreign</wallpapers>"
        assert "conflicting dpkg-divert target" in r3.stderr

        # 4. Broken silent rename (diversion recorded, backup missing) MUST NOT rm -f original
        cat_brk = tdir / "broken-wallpapers.xml"
        cat_brk.write_text("<wallpapers>must-survive</wallpapers>", encoding="utf-8")
        r4 = run_sh(f'_nido_divert_disable "{cat_brk}" "{disabled_dir / "bg-broken.xml"}"', mode="broken_rename")
        assert r4.returncode != 0
        assert cat_brk.read_text(encoding="utf-8") == "<wallpapers>must-survive</wallpapers>"
        assert "missing after rename" in r4.stderr

        # 5. _nido_divert_brand failure preserves original logo; success replaces atomically with backup
        nido_logo = tdir / "nidoos-logo-text.svg"
        nido_logo.write_text("<svg>NidoOS</svg>", encoding="utf-8")
        ub_logo = tdir / "ubuntu-logo-text.svg"
        ub_logo.write_text("<svg>Ubuntu</svg>", encoding="utf-8")
        r5a = run_sh(f'_nido_divert_brand "{nido_logo}" "{ub_logo}" "ubuntu-logo-text.svg" 1', mode="fail_add")
        assert r5a.returncode != 0
        assert ub_logo.read_text(encoding="utf-8") == "<svg>Ubuntu</svg>"
        r5b = run_sh(f'_nido_divert_brand "{nido_logo}" "{ub_logo}" "ubuntu-logo-text.svg" 1', mode="ok")
        assert r5b.returncode == 0, r5b.stderr
        assert ub_logo.read_text(encoding="utf-8") == "<svg>NidoOS</svg>"
        assert (disabled_dir / "brand-ubuntu-logo-text.svg").read_text(encoding="utf-8") == "<svg>Ubuntu</svg>"

        # 6. _nido_divert_brand honors existing ISO-hook `.distrib` diversion & updates cleanly
        ub_ply = tdir / "plymouth-ubuntu-logo.png"
        ub_ply_dist = tdir / "plymouth-ubuntu-logo.png.distrib"
        ub_ply_dist.write_bytes(b"ORIG_PNG")
        ub_ply.write_bytes(b"OLD_NIDO_PNG")
        db_data = json.loads(db_file.read_text())
        db_data[str(ub_ply)] = str(ub_ply_dist)
        db_file.write_text(json.dumps(db_data))
        r6 = run_sh(f'_nido_divert_brand "{nido_logo}" "{ub_ply}" "plymouth-ubuntu-logo.png" 1')
        assert r6.returncode == 0, r6.stderr
        assert ub_ply.read_text(encoding="utf-8") == "<svg>NidoOS</svg>"
        assert ub_ply_dist.read_bytes() == b"ORIG_PNG"

        # 7. _nido_divert_brand refuses to overwrite when foreign third-party diversion exists
        ub_for = tdir / "foreign-logo.svg"
        ub_for.write_text("<svg>Vendor</svg>", encoding="utf-8")
        db_data = json.loads(db_file.read_text())
        db_data[str(ub_for)] = str(tdir / "vendor.svg.keep")
        db_file.write_text(json.dumps(db_data))
        r7 = run_sh(f'_nido_divert_brand "{nido_logo}" "{ub_for}" "foreign-logo.svg" 1')
        assert r7.returncode != 0
        assert ub_for.read_text(encoding="utf-8") == "<svg>Vendor</svg>"

        # 8. _nido_divert_brand with always=1 when upstream absent originally: records .absent & allows upgrade
        ub_abs = tdir / "ubuntu-logo-text.png"
        r8a = run_sh(f'_nido_divert_brand "{nido_logo}" "{ub_abs}" "ubuntu-logo-text.png" 1')
        assert r8a.returncode == 0, r8a.stderr
        assert ub_abs.read_text(encoding="utf-8") == "<svg>NidoOS</svg>"
        assert (disabled_dir / "brand-ubuntu-logo-text.png.absent").is_file()
        nido_logo_v2 = tdir / "nidoos-logo-text-v2.svg"
        nido_logo_v2.write_text("<svg>NidoOS-v2</svg>", encoding="utf-8")
        r8b = run_sh(f'_nido_divert_brand "{nido_logo_v2}" "{ub_abs}" "ubuntu-logo-text.png" 1')
        assert r8b.returncode == 0, r8b.stderr
        assert ub_abs.read_text(encoding="utf-8") == "<svg>NidoOS-v2</svg>"


def test_polling_backoff_and_timeout_contracts() -> None:
    """Verify compat.js enforces subprocess timeout + force_exit and NidoBoxIndicator avoids fixed 5s polling."""
    compat_txt = (EXT_DIR / "compat.js").read_text(encoding="utf-8")
    assert "DEFAULT_COMMAND_TIMEOUT_MS" in compat_txt
    assert "timeoutMs = DEFAULT_COMMAND_TIMEOUT_MS" in compat_txt
    assert "force_exit" in compat_txt
    assert "childCancellable" in compat_txt
    assert "GLib.source_remove(timeoutId)" in compat_txt
    assert "exitCode: 124" in compat_txt

    eco_txt = (EXT_DIR / "ecosystemIndicators.js").read_text(encoding="utf-8")
    assert "NIDOBOX_POLL_ACTIVE_SEC = 5" in eco_txt
    assert "NIDOBOX_POLL_IDLE_SEC = 30" in eco_txt
    assert "NIDOBOX_POLL_BACKOFF_SEC = 60" in eco_txt
    assert "this._refreshInFlight" in eco_txt
    assert "this._consecutiveFailures" in eco_txt
    assert "this._scheduleNextPoll()" in eco_txt
    assert "_statusSignature(" in eco_txt
    assert "timeout_add_seconds(GLib.PRIORITY_DEFAULT, 5," not in eco_txt, (
        "NidoBoxIndicator must use adaptive polling instead of unconditional 5s GLib.SOURCE_CONTINUE timer"
    )
    # GJS regression: `$gtype` exists on constructors/classes, NEVER on GObject instances (e.g. `actor.$gtype` -> undefined)
    for js_file in sorted(EXT_DIR.glob("*.js")):
        js_txt = js_file.read_text(encoding="utf-8")
        bad_gtype = re.findall(r"\b([a-z_][a-zA-Z0-9_]*)\.\$gtype\b", js_txt)
        bad_gtype = [tok for tok in bad_gtype if tok != "constructor"]
        assert not bad_gtype, f"{js_file.name}: use obj.constructor.$gtype instead of instance.$gtype ({bad_gtype})"


def test_wallpaper_provenance_and_fail_fast() -> None:
    """Verify all 4 QHD nature wallpapers are recorded with matching SHA-256 digests and fail fast when missing."""
    prov_txt = (ROOT / "THIRD_PARTY_PROVENANCE.md").read_text(encoding="utf-8")
    gen_script = ROOT / "branding" / "generate-assets.py"
    spec = importlib.util.spec_from_file_location("nido_gen_assets_prov", gen_script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    wp_dir = ROOT / "branding" / "wallpapers"
    for fname in mod.NATURE_WALLPAPER_FILES:
        fpath = wp_dir / fname
        assert fpath.is_file(), f"Missing tracked wallpaper source: {fpath}"
        digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
        assert f"branding/wallpapers/{fname}" in prov_txt, f"THIRD_PARTY_PROVENANCE.md missing {fname}"
        assert digest in prov_txt, f"THIRD_PARTY_PROVENANCE.md SHA-256 mismatch for {fname}: expected {digest}"

    orig_dir = mod.NATURE_WALLPAPERS_DIR
    with tempfile.TemporaryDirectory(prefix="nido-wp-missing-") as td:
        mod.NATURE_WALLPAPERS_DIR = Path(td)
        try:
            raised = False
            try:
                mod.generate_all(Path(td) / "out")
            except FileNotFoundError:
                raised = True
            assert raised, "generate_all() must raise FileNotFoundError when branding/wallpapers/*.jpg is missing"
        finally:
            mod.NATURE_WALLPAPERS_DIR = orig_dir


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1, l2 = _rel_luminance(fg_hex), _rel_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_theme_palettes_text_tones_and_wcag_contrast() -> None:
    """Verify 3 logo accent palettes, 4 text tones, Light/Dark CSS, WCAG AAA contrast & GTK sync."""
    schema_txt = SCHEMA_FILE.read_text(encoding="utf-8")
    for tok in (
        'name="accent-palette"',
        'value="jade"',
        'value="amber"',
        'value="slate"',
        'name="text-tone"',
        'value="default"',
        'value="crisp"',
        'value="warm"',
        'value="tinted"',
    ):
        assert tok in schema_txt, f"Missing schema token {tok}"

    css_txt = (EXT_DIR / "stylesheet.css").read_text(encoding="utf-8")
    for cls in (
        ".nido-light",
        ".nido-accent-amber",
        ".nido-accent-slate",
        ".nido-text-crisp",
        ".nido-text-warm",
        ".nido-text-tinted",
    ):
        assert cls in css_txt, f"Missing shell CSS selector {cls}"
    assert "#e95420" not in css_txt.lower(), "Forbidden Ubuntu orange leaked into stylesheet.css"

    ext_txt = (EXT_DIR / "extension.js").read_text(encoding="utf-8")
    assert "changed::color-scheme" in ext_txt and "nido-accent-" in ext_txt and "nido-text-" in ext_txt

    gtk4_sys = (ROOT / "packages/nido-desktop-settings/files/etc/xdg/gtk-4.0/gtk.css").read_text(encoding="utf-8")
    assert "background-color: @accent_bg_color;" in gtk4_sys, "Global gtk.css must use @accent_bg_color"

    sys.path.insert(0, str(ROOT / "packages/nido-hub/files/usr/lib/nido-hub"))
    import app as hub_app  # type: ignore

    # Verify WCAG AAA (>= 7.0:1) contrast for every primary text tone across Dark & Light canvases
    for scheme, bg_hex, default_fg in (
        ("prefer-dark", "#121B24", "#EDF3F2"),
        ("default", "#EFF4F3", "#0F172A"),
    ):
        for acc in ("jade", "amber", "slate"):
            for tone in ("default", "crisp", "warm", "tinted"):
                tok = hub_app.resolve_theme_colors(scheme, acc, tone)
                fg = tok["fg_color"] or default_fg
                cr = _contrast_ratio(fg, bg_hex)
                assert cr >= 7.0, f"Low contrast {cr:.2f}:1 for ({scheme}, {acc}, {tone}) fg={fg} bg={bg_hex}"
                assert tok["accent_bg"].lower() != "#e95420"
                assert tok["accent_color"].lower() != "#e95420"

    # Verify apply_shell_ui_pref syncs GNOME keys + idempotent gtk-{3,4}.0/nido-theme.css without clobbering custom CSS
    store: dict[tuple[str, str], str] = {
        ("org.gnome.desktop.interface", "color-scheme"): "'prefer-dark'",
        ("org.nidoholdings.shell", "accent-palette"): "'jade'",
        ("org.nidoholdings.shell", "text-tone"): "'default'",
    }

    def _runner(argv: list[str]) -> tuple[int, str]:
        if argv[1] == "get":
            return (0, store[(argv[2], argv[3])]) if (argv[2], argv[3]) in store else (1, "")
        if argv[1] == "set":
            store[(argv[2], argv[3])] = argv[4]
            return (0, "")
        return (1, "")

    with tempfile.TemporaryDirectory(prefix="nido-gtk-theme-") as td:
        cfg_dir = Path(td)
        g4 = cfg_dir / "gtk-4.0"
        g4.mkdir(parents=True)
        (g4 / "gtk.css").write_text("/* user custom */\nlabel.demo { color: red; }\n", encoding="utf-8")

        assert hub_app.apply_shell_ui_pref("accent-palette", "amber", runner=_runner, config_dir=cfg_dir) is True
        assert store[("org.nidoholdings.shell", "accent-palette")] == "amber"
        assert store[("org.gnome.desktop.interface", "accent-color")] == "yellow"
        assert store[("org.gnome.desktop.interface", "gtk-theme")] == "Yaru-yellow-dark"

        assert hub_app.apply_shell_ui_pref("text-tone", "tinted", runner=_runner, config_dir=cfg_dir) is True
        tcss_dark = (g4 / "nido-theme.css").read_text(encoding="utf-8")
        assert "@define-color accent_bg_color #D97706;" in tcss_dark
        assert "@define-color window_fg_color #FDECC8;" in tcss_dark
        assert (cfg_dir / "gtk-3.0" / "nido-theme.css").is_file()

        assert hub_app.apply_shell_ui_pref("color_scheme", "default", runner=_runner, config_dir=cfg_dir) is True
        assert store[("org.gnome.desktop.interface", "gtk-theme")] == "Yaru-yellow"
        tcss_light = (g4 / "nido-theme.css").read_text(encoding="utf-8")
        assert "@define-color window_fg_color #3B2308;" in tcss_light

        assert hub_app.apply_shell_ui_pref("accent-palette", "slate", runner=_runner, config_dir=cfg_dir) is True
        assert store[("org.gnome.desktop.interface", "accent-color")] == "slate"
        assert store[("org.gnome.desktop.interface", "gtk-theme")] == "Yaru-blue"

        assert hub_app.apply_shell_ui_pref("text-tone", "default", runner=_runner, config_dir=cfg_dir) is True
        assert "window_fg_color" not in (g4 / "nido-theme.css").read_text(encoding="utf-8")

        # Idempotent single @import line + custom user CSS preserved
        user_gtk = (g4 / "gtk.css").read_text(encoding="utf-8")
        assert user_gtk.count('@import url("nido-theme.css");') == 1, user_gtk
        assert "/* user custom */" in user_gtk and "label.demo" in user_gtk, user_gtk


def main() -> int:
    test_metadata_and_js_contracts()
    test_gsettings_schema_and_defaults()
    test_stylesheets()
    test_nidobox_tray_contract_and_recovery()
    test_nidohub_appearance_and_extension_preservation()
    test_wallpapers_and_symbolic_icons()
    test_postinst_dpkg_divert_safety()
    test_polling_backoff_and_timeout_contracts()
    test_wallpaper_provenance_and_fail_fast()
    test_theme_palettes_text_tones_and_wcag_contrast()
    ext_js = (
        Path(__file__).resolve().parent.parent
        / "packages/nido-desktop-settings/files/usr/share/gnome-shell/extensions/nido-shell@nidoholdings.com/extension.js"
    ).read_text(encoding="utf-8")
    assert "_panelDestroyed" in ext_js and "Main.panel.connect('destroy'" in ext_js, (
        "extension.js must guard Main.panel disposal on GNOME Shell teardown"
    )
    assert "_isPanelAlive()" in ext_js and "this._enabled = false;" in ext_js
    print("OK: Nido Calm Shell contracts, theme palettes/text tones (WCAG AAA), dpkg-divert P1 safety, adaptive polling, wallpaper provenance, default-on layout, zero-% CSS, deduplication, tray handover & branding hygiene verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
