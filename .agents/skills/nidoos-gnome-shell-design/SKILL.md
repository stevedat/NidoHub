---
name: nidoos-gnome-shell-design
description: >-
  Engineering and visual design guidelines for NidoOS first-party GNOME Shell
  customization (`nido-shell@nidoholdings.com`, GNOME 46–50 ESM), GDM/GTK4
  tokens, ecosystem top-bar integration (NidoHub, NidoBox, NidoOffice,
  SenBoard), and background StitchMCP design workflows.
---

# NidoOS GNOME Shell Design & Engineering Skill

Use this skill whenever designing, extending, styling, or testing `nido-shell@nidoholdings.com`, system `dconf` defaults, GDM lockscreen styling, `/etc/xdg/gtk-4.0/gtk.css`, or wallpaper/symbolic assets in NidoOS.

Canonical visual specification: `docs/DESIGN_SYSTEM.md`.

---

## 1. GNOME Shell 46–50 ESM Compatibility Rules

Ubuntu 26.04 LTS (`resolute`) ships **GNOME Shell 50.1** and Ubuntu 24.04 LTS (`noble`) ships **GNOME Shell 46**. Every file under `packages/nido-desktop-settings/files/usr/share/gnome-shell/extensions/nido-shell@nidoholdings.com/` **MUST** work across `["46", "47", "48", "49", "50"]`:

1. **Window maximization (`get_maximized()` removed in GNOME 49):**
   - Never call `win.get_maximized()` directly. Always call `isWindowMaximized(win)` from `compat.js` (`win.is_maximized()` first, fallback to `win.get_maximized() === Meta.MaximizeFlags.BOTH`).
2. **`St.BoxLayout` orientation (`vertical` deprecated in GNOME 48, removed in 51):**
   - Never pass raw `{ vertical: true }` directly. Use `vBoxProps(extra)` from `compat.js` (`Clutter.Orientation.VERTICAL` when available).
3. **Quick Settings CSS classes (renamed in GNOME 48):**
   - Style **both** `.quick-toggle-has-menu` (GNOME 48–50) and `.quick-menu-toggle` (GNOME 46–47) in `stylesheet.css`.
   - Register custom `SystemIndicator` instances with `Main.panel.statusArea.quickSettings.addExternalIndicator(indicator)`.
4. **System GSettings schema (zero committed compiled binaries):**
   - Install `org.nidoholdings.shell.gschema.xml` into `/usr/share/glib-2.0/schemas/` so `postinst` compiles it via `glib-compile-schemas`. Never commit `gschemas.compiled`.
5. **Non-blocking Shell main loop:**
   - Never run slow synchronous commands inside GNOME Shell. Launch apps/actions with `spawnDetached(argv)` (`Gio.Subprocess` / `GLib.spawn_async`).
6. **VM / Low-RAM GPU blur guard:**
   - Keep `enable-blur` `false` by default; even when toggled on, skip expensive blur shaders if `isSoftwareRenderer()` detects `llvmpipe`/`softpipe`.
7. **Strict `enable()` / `disable()` symmetry:**
   - Disconnect every signal (`window_manager`, `display`, `workspace_manager`, `settings`, `Gio.FileMonitor`), remove every style class (`nido-floating-bar`, `nido-solid-bar`, `nido-maximized`, `nido-compact-dock`, `nido-blur`), unbind `Main.wm.removeKeybinding('quickbar-shortcut')`, restore visibility of any hidden stock indicator (`activities`, `keyboard`), destroy every custom actor, and unlink `$XDG_RUNTIME_DIR/nido-shell-nidobox-owned`.

---

## 2. Ecosystem Top-Bar Integration Contract

- **One first-party extension only:** Never bundle heavy third-party extensions (`dash-to-panel`, `blur-my-shell`, etc.).
- **Zero duplicate tray icons:** `nido-shell` writes its PID to `$XDG_RUNTIME_DIR/nido-shell-nidobox-owned` on `enable()` and removes it on `disable()`. Standalone `nidobox-tray` checks `_is_owned_by_nido_shell()` and yields cleanly when active.
- **Fail-closed AI Policy (`NidoAI` Quick Toggle):** Evaluate `/etc/ubuntu-nido/ai-disabled` → `/etc/ubuntu-nido/managed-policy.json` (lock when `examMode.active`, `ai.mode == "disabled"`, unreadable, or malformed JSON) → `~/.config/ubuntu-nido/ai-policy.json` (`aiEnabled`). Set `reactive = false` whenever locked.
- **Low-text labeling:** All top-bar chips, menu tiles, and Quick Settings labels must be sentence case, 1–3 words, and support both Vietnamese (`vi`) and English (`en`) via `compat.js:tr()`.

---

## 3. Background StitchMCP Visual Design Workflow

When redesigning or evolving desktop surfaces, run **StitchMCP** inside a background subagent (`EnableMCPTools: true, EnableWriteTools: true`) so engineering never blocks on image generation:

1. Ensure `docs/DESIGN_SYSTEM.md` reflects the exact tokens and layout contract.
2. Create or open a Stitch project (`create_project`).
3. Upload `docs/DESIGN_SYSTEM.md` (`upload_design_md` with single-line base64) and create its design system (`create_design_system_from_design_md` if a screen instance exists; otherwise let the first `generate_screen_from_text` generate one and reuse its `designSystem` asset ID for subsequent screens).
4. Generate `DESKTOP` screens (`modelId: "GEMINI_3_8_FLASH"`) sequentially to preserve visual consistency. **Never retry** a timed-out `generate_screen_from_text`; poll `get_screen` every 30s instead.
5. Download screenshots with `download_file` (`screenshot.name`) into the conversation artifact directory (`<artifactDir>/stitch/*.png` — **never** commit downloaded PNGs into Git).
6. Inspect every saved PNG with `read_file`, refine `stylesheet.css`, `NIDO_HUB_CSS`, and `branding/generate-assets.py`, then validate with `python3 tests/test_nido_shell_extension.py` and `make check`.

---

## 4. Verification Checklist

- `python3 tests/test_nido_shell_extension.py` (ESM `node --check`, GNOME 50 API checks, XML schema validation, CSS brace & `#E95420` check, tray dedup, wallpaper dimensions, `nidohub://appearance` URI check).
- `NO_PROXY=127.0.0.1,localhost PYTHONDONTWRITEBYTECODE=1 make check` (all repo gates clean, 0 ShellCheck warnings, 0 Gate 7 leaks).
- Preserve all `tests/verify_repo.sh` required keys in `00-ubuntu-nido-settings` (`gtk-theme`, `icon-theme`, `accent-color='teal'`, `dock-position='BOTTOM'`, `favorite-apps` without terminal, SenBoard `ibus` sources).
