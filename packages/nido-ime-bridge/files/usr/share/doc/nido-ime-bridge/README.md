# nido-ime-bridge

Native zero-underline IBus bridge and NidoOS-customized Bento Settings UI for **Sen Việt (VieLotusIM v2.0.11+)** on NidoOS.

## Architecture
- Dynamically loads `/usr/lib/libVieLotusCAPI.so.0` from the unmodified upstream `vielotus` (>= 2.0.11) package via `dlopen()`.
- Never invokes IBus preedit APIs (`update_preedit_text` / `show_preedit_text`), eliminating Wayland `zwp_text_input_v3` underlines across GTK4, Firefox, Chromium/Electron (NidoOffice), and terminals.
- Ships `/usr/bin/nido-vielotus-settings` (diverted safely over `/usr/bin/vielotus-settings` via `dpkg-divert`), bringing the full v2.0.11 Bento GTK3 UI (bilingual VI–EN switcher, single-instance window, Launch-at-Login card, Macro Editor, App Rules Editor, Feedback sheet, Doctor) with NidoOS Teal-Slate theming (`Be Vietnam Pro`), `nido-vielotus` engine protection, and Backspace pipeline tuning.
- Shares `~/.config/vielotus/config.env`, `~/.config/vielotus/macros.json`, and `~/.config/vielotus/typing-modes.yml` directly with upstream `vielotus`.

## Key Capabilities (v0.2.7 / VieLotusIM v2.0.11 Parity + NidoOS Wayland Hardening)
- **Zero-Overhead VieLotus Diagnostic Lab Trace Spool:** Compatible with `vielotus-lab` (`/tmp/org.vielotus.inputmethod.lab-traces-<uid>/active.flag` → `events.log`, 30-min TTL, `0700`/`0600` perms, ~2ns monotonic check when inactive, hard-blocked on PASSWORD/PIN fields and password managers, Wayland proxy-aware `target=<app>` matching).
- **Mutter 50.1 Wayland `/dev/uinput` Virtual Keyboard Tier-2 & Clean Surrounding Cache:** Works around upstream Mutter 50.1 dropping `ibus_engine_forward_key_event()` (`clutter_event_key_new()` rejecting `source_device == NULL`) by automatically routing Tier-2 BackSpace bursts and deferred Enter/Tab keys through a process-wide `/dev/uinput` virtual keyboard (`KEY_ESC..127` for `udev` `ID_INPUT_KEYBOARD=1`, press+release echo-barrier sync) whenever `/dev/uinput` is accessible (`70-nido-uinput.rules` `uaccess` ACL). Also maintains a monotonic client-only `NidoSurCache` immune to `libibus`'s `ibus_engine_delete_surrounding_text()` stale `selection_anchor_pos` bug during rapid multi-diacritic typing.
- **Wayland `zwp_text_input_v3` Coalesced Single-Commit Pipeline & Self-Induced Reset Guard:** Coalesces queued fast keystrokes into a single `commit_text` per Mutter `.done()` cycle, defers boundary control keys (Enter/Tab) cleanly after commit, enforces non-blocking pre-BS settle after `commit_text` so `wl_keyboard.key` never overtakes `zwp_text_input_v3`, detects hidden GTK3/Firefox URL-bar inline autocomplete via Space-Clear, auto-heals broken Tier-1 `delete_surrounding_text`, ignores client-induced `reset()` bursts during synthetic BackSpace delivery, and guards canvas editors (e.g. NidoOffice Excel) against false surrounding-text resets.
- **Zero-Underline Mid-Word & Existing-Word Adoption:** Safely adopts surrounding Vietnamese words when adding diacritics mid-word (`đư|c + r -> đử|c`) or at word end (`chao| + f -> chào|`) without enabling underlined preedit, while keeping English words (`hello| + s -> hellos`) untouched.
- **Post-Commit BackSpace Rehydration & Mouse-Click Cursor Guard:** Preserves tone editing right after space + backspace (`được␣⌫⌫⌫ực`) while resetting composition when the cursor moves elsewhere.
- **Bilingual VI–EN IBus Menu & Two-Way Telex/VNI Sync:** Instant hot-reload when toggling settings from `vielotus-settings` or the GNOME IBus top-bar menu (`UI_LANGUAGE=auto|vi|en`).
- **VNI Numpad Literal Digits, XKB Combining-Mark NFC Normalization, Per-App `typing-modes.yml` (`passthrough`), and Full Inline/Fenced Developer Mode FSM.**

## Optional NidoOS Tuning (`~/.config/vielotus/config.env`)
- `NIDO_BS_BACKEND=auto|forward|uinput` (default: `auto` — self-verifying & self-healing 0ms `delete_surrounding_text` first, Space-Clear for URL-bar autocomplete, then `/dev/uinput` virtual keyboard with press+release echo-barrier synchronization, falling back to `forward_key_event` only if `/dev/uinput` is unavailable; `uinput` always uses `/dev/uinput`; `forward` forces legacy `ibus_engine_forward_key_event`).
- `NIDO_BS_DELAY_US=22000` (microseconds between synthetic BackSpace burst and coalesced commit on non-surrounding-text clients; default `22000`, range `0..100000`).
- `NIDO_IME_TRACE=0|1` (default: `0`; when `1`, writes diagnostic event trace to `$XDG_RUNTIME_DIR/nido-ime-trace.log`).
