---
name: nidoos-gnome-shell-design
description: >-
  Engineering, safety contract, and visual design guidelines for NidoOS
  first-party GNOME Shell customization (`nido-shell@nidoholdings.com`),
  system defaults, NidoHub appearance controls, and StitchMCP mockups.
---

# NidoOS GNOME Shell Design & Engineering Skill

Canonical spec & maturity status: `docs/DESIGN_SYSTEM.md`.

---

## 1. Strict Single-Source & Fail-Safe Contracts

1. **No duplicate AI policy or file writes in GNOME Shell:**
   - **NEVER** read/interpret `managed-policy.json` or write `~/.config/ubuntu-nido/ai-policy.json` directly inside `nido-shell` JS.
   - Always call `/usr/libexec/ubuntu-nido/nido-host-bridge ai-state` and `nido-host-bridge ai-set <true|false>` asynchronously (`Gio.Subprocess.communicate_utf8_async`), mapping the returned state through pure `aiStateModel.js` (`mapAiStateToUi`).
   - Any code changing AI state logic MUST pass `tests/test_ai_policy_parity.py` (personal, `managed-proxy` without `hubLocks`, exam lock, corrupt JSON, `chmod 000`, live gateway).
2. **Input Source Indicator Safety (`SenBoard`):**
   - **NEVER** read/write deprecated `org.gnome.desktop.input-sources current` from Shell or Hub (`App` uses `mru-sources` safely).
   - Bind `SenBoardIndicator` strictly to `Keyboard.getInputSourceManager()` (`currentSource`, `inputSources`, `src.activate(true)`).
   - **Keep the stock GNOME `keyboard` indicator visible** (`show-senboard-chip` defaults `false`; `extension.js` must NOT hide `Main.panel.statusArea.keyboard`) until live VM switching parity is verified on both `noble` (46) and `resolute` (50).
3. **NidoBox State & Dynamic Tray Handover:**
   - **NEVER** guess `nidobox/session.json` paths or invent `--record`/`--share`/`--cast` CLI flags.
   - Query `nidobox-tray --status-json` and execute only `nidobox-tray --action <name>` actions (`capture`, `open_nidobox`, `stop_drop`, `stop_live`, `stop_kvm`, `copy_drop_url`, `copy_cast_url`).
   - `nidobox-tray` must remain resident and automatically re-advertise its SNI/DBusMenu icon within seconds if `nido-shell` is disabled, `show-nidobox-pill` turns `false`, or GNOME Shell exits unexpectedly (`_should_advertise_sni`).
4. **Default-Enabled Shell with CLI Escape Hatch & Non-Destructive Helpers:**
   - `nido-shell@nidoholdings.com` and `show-nidobox-pill=true` are enabled by default in `00-ubuntu-nido-settings` (and `org.nidoholdings.shell.gschema.xml` for `show-nidobox-pill`). **NEVER** lock `enabled-extensions` in dconf locks so `gnome-extensions disable nido-shell@nidoholdings.com` / `nido-doctor` remains a safe recovery hatch.
   - Keep `read_nido_shell_enabled()` / `set_nido_shell_enabled()` in NidoHub preserving every other user extension in `org.gnome.shell enabled-extensions` / `disabled-extensions`, while keeping the normal NidoHub `Giao diện` UI clean (no `(Thử nghiệm)` switches or duplicate keyboard toggles).
5. **No Guessed App CLI Flags / Zero Duplicate Controls:**
   - Never invoke unverified app flags (like guessed `--new document` on `nidooffice-desktop`).
   - De-duplicate UI roles strictly: Nido Menu owns a symmetric 2×2 everyday launch grid (`NidoHub`, `NidoOffice`, `Trình duyệt`, `Tệp` — no default `Email` tile; optional mail apps live in NidoHub Apps), `Ứng dụng`, `Giao diện`, `Khôi phục`, `Tất cả ứng dụng` — NEVER duplicate `NidoBox` (already in right top bar) or Lock/Logout/Power/System Settings; theme supports Dark & Light modes across 3 Nido logo accent palettes (`jade`, `amber`, `slate`) and 4 WCAG-AAA text tones (`default`, `crisp`, `warm`, `tinted`) synced across `nido-shell`, GNOME `accent-color`/`Yaru-*`, and `~/.config/gtk-{3,4}.0/nido-theme.css`; bottom bar (`Nido Stage Capsule` / `Focus Rail`) strictly holds open/active apps only (`favorite-apps=@as []` — never bare `[]` in dconf keyfiles, `show-favorites=false`, `dock-fixed=false`); Quick Bar (`Super+K`) searches and closes on outside click; Quick Settings owns Lock/Power/Settings gear + quick `NidoAI` toggle; NidoHub owns full config.
6. **Clean NidoOS Branding, Settings About Logo & Wallpaper Catalog:**
   - **NEVER** `apt-get purge ubuntu-wallpapers` (`gnome-shell` hard-`Depends:` on it). Hide non-NidoOS `/usr/share/gnome-background-properties/*.xml` files via `dpkg-divert` into `/var/lib/ubuntu-nido/disabled/bg-*` and ship `nidoos-wallpapers.xml`.
   - Ubuntu compiles `gnome-control-center` with hardcoded `-Ddistributor_logo` / `-Ddark_mode_distributor_logo` (`.svg` on 26.04 `resolute`, `.png` on 24.04 `noble`), bypassing `os-release` `LOGO=`. Always divert & replace `/usr/share/pixmaps/ubuntu-logo-text{,-dark}.{svg,png}` in both `0900-nido-plymouth.hook.chroot` and `nido-desktop-settings/DEBIAN/postinst`.

---

## 2. GNOME Shell ESM & Accessibility Rules

1. **Window maximization (`get_maximized()` removed in GNOME 49):** use `compat.js:isWindowMaximized(win)`.
2. **`St.BoxLayout` orientation (`vertical` deprecated in GNOME 48, removed in 51):** use `compat.js:vBoxProps(extra)`.
3. **Quick Settings CSS classes:** style both `.quick-toggle-has-menu` (48–50) and `.quick-menu-toggle` (46–47).
4. **VM GPU guard:** keep `enable-blur` `false` by default and skip when `isSoftwareRenderer()` is true.
5. **Accessibility, `St` CSS Units & Small Screens:** set `accessible_name` on every interactive button/dot/tile, include visible `:focus` rings in `stylesheet.css`, and **NEVER use `%` length units** in `stylesheet.css` (GNOME Shell `St` logs `percentage lengths not currently supported`). Use `px` limits in CSS and compute responsive widths from `Main.layoutManager.primaryMonitor.width` in JS.
6. **Honest Claims Only:** `node --check` only validates ESM syntax, never GNOME runtime APIs. Document clearly in `docs/DESIGN_SYSTEM.md` whether each surface is Design Target (Stitch), Code Ready, VM Observed, or Test Verified.

---

## 3. Package Bump & Release Verification Rule

- Whenever shipping changes inside `packages/nido-*` (`DEBIAN/`, `files/`), bump the `.deb` `Version:` in `DEBIAN/control` (plus `nido-desktop` metapackage `Depends` + build scripts + test matrices) so existing systems receive reliable `apt` upgrades.
