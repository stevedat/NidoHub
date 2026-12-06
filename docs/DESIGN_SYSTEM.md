# NidoOS Design System — **Nido Calm Shell** (Obsidian & Jade Glass)

> Single source of truth for NidoOS desktop visual identity across **GNOME Shell (`46–50`)**, **GDM Login / Lock Screen**, **GTK4 / Libadwaita (`1.9`)**, **NidoHub**, **NidoBox**, **NidoOffice**, and **SenBoard**.

---

## 1. Philosophy & Aesthetic Point of View

- **Calm Obsidian & Jade Glass:** A quiet, cool slate-obsidian canvas paired with restrained jade-teal accents and razor-sharp `1px` specular hairline rims — never flat black `#000000`, never acid-neon green, and zero Ubuntu orange (`#E95420`).
- **Low-Text Discipline:** Every surface favors recognizable iconography, spatial grouping, and 1–4 word sentence-case labels over explanatory paragraphs.
- **Native Upstream Longevity:** Built strictly on upstream GNOME Shell (`46–50`) ESM APIs and Libadwaita rather than fighting the platform or bundling heavy third-party extensions.
- **VM & Low-RAM Graceful:** Crisp translucent glass tints render smoothly at 60fps even on software renderers (`llvmpipe`/`softpipe`); backdrop blur is strictly opt-in and auto-guarded off on software GPUs.

---

## 2. Color Tokens

### Dark Mode (Default — `prefer-dark`)

| Token | Hex / Value | Role |
|---|---|---|
| `bg.canvas` | `#0B1117` | Base desktop / deep window backdrop |
| `bg.surface` | `#121B24` | Top bar pills (`rgba(18, 27, 36, 0.80)`), dock, popovers, cards |
| `bg.raised` | `#192531` | Hover states, secondary interactive tiles, input fields |
| `border.rim` | `rgba(215, 234, 230, 0.09)` | Crisp `1px` specular hairline around pills, cards, menus |
| `border.rim-strong` | `rgba(215, 234, 230, 0.16)` | Focused input, elevated modal pill |
| `accent.primary` | `#14B8A6` | Active focus ring, active pills, dot indicators, checked switches |
| `accent.fill` | `#0D9488` | Solid primary CTA button fill, Quick Settings active toggle |
| `accent.soft` | `rgba(20, 184, 166, 0.16)` | Tinted chip/badge background |
| `text.primary` | `#EDF3F2` | Primary headings, labels, active icons |
| `text.secondary` | `#8FA5A3` | Subtle subtitles, inactive icons, secondary metadata |
| `status.ok` | `#34D399` | Ready / AI online / verified state |
| `status.warn` | `#FBBF24` | Attention needed / setup required / paused |
| `status.danger` | `#F87171` | Destructive action / critical error / exam lock |

### Light Mode Pair (`default`)

| Token | Hex / Value | Role |
|---|---|---|
| `bg.canvas` | `#EFF4F3` | Base soft mist-slate backdrop |
| `bg.surface` | `#FFFFFF` | Top bar pills (`rgba(255, 255, 255, 0.84)`), cards, popovers |
| `bg.raised` | `#E3ECEA` | Hover states, secondary tiles |
| `border.rim` | `rgba(11, 17, 23, 0.08)` | Hairline borders |
| `accent.primary` | `#0D9488` | Active tint, checked toggles, CTA fill |
| `text.primary` | `#0E1A1E` | Primary ink |
| `text.secondary` | `#4D6466` | Secondary ink |

---

## 3. Typography

- **UI / Display / Labels:** `Be Vietnam Pro` (static TTFs only, zero variable `wght` clashes with Vietnamese diacritics).
- **Clock & Numeric Counters:** `Be Vietnam Pro` with `font-feature-settings: "tnum" 1` (`tabular-nums`).
- **Monospace / Paths / Codes:** `Noto Mono` (`10pt`).
- **Type Restraint:**
  - Strict **sentence case** everywhere — no ALL-CAPS eyebrows (`SYSTEM`, `AI ENGINE`).
  - No ` · ` middle-dot stuffing inside row titles or buttons.
  - Menu & tile labels: **1–3 words** (`Tài liệu`, `Chụp OCR`, `Gửi LAN`, `Khôi phục`).
  - Settings row titles: **≤ 5 words**; subtitles: **max 1 short sentence** (omit subtitle whenever title + control is self-explanatory).
  - Zero engineering jargon in end-user strings (never print ports, protocols, package tools, or internal daemon names).

---

## 4. Spatial Geometry & Radii

| Surface | Radius | Padding / Height |
|---|---|---|
| Top Bar outer margin (floating mode) | — | `6px` top, `10px` left/right, `32px` pill height |
| Top Bar islands (Left / Center / Right) | `999px` | `3px 6px` internal padding, `1px` specular rim |
| Top Bar maximized state (`nido-maximized`) | `0px` | Seamless full-width `#0B1117` bar, `0px` margin |
| Popover Menus & Quick Settings | `18px` | `12px` outer padding, `8px` grid gap |
| Floating Quick Bar (`Super+K`) | `20px` | `580px` width, upper-center anchor |
| Quick Settings Pill Toggles | `14px` | Native GNOME 50 grid (`2` columns) |
| Compact Action Tiles (Nido Menu / NidoBox) | `12px` | `10px 12px` padding, 2-column grid |
| Floating Bottom Dock | `18px` | `40px` icon max, `6` core pinned apps max |
| Control Center Window (`NidoHub`) | Native Libadwaita | Default `980×700`, min `740×540`, `Adw.Clamp(860)` |
| First-Boot Wizard (`NidoHub`) | Native Libadwaita | Focused `Adw.Clamp(760)` |

---

## 5. Desktop Shell Architecture (`nido-shell@nidoholdings.com`)

### A. 3-Island Floating Top Bar
```
[ (N)  ● • • ]            [ 14:30  CN 06/12  🔍 ]            [ VI·T  [Box]  ● 📶 🔊 🔋 ]
  Left Island                 Center Island                        Right Island
```
- **Left Island:**
  - **Nido Glyph (`nidoos-symbolic`):** Opens compact 2-column icon-tile menu:
    - Core apps: `NidoHub`, `NidoOffice`, `NidoBox`
    - Quick create strip: `Tài liệu`, `Bảng tính`, `Trình chiếu`
    - System tiles: `Giao diện`, `Khôi phục`, `Cài đặt`
    - Quiet footer icons: `Khóa`, `Đăng xuất`, `Tắt máy`
  - **Workspace Dots:** Pill for active workspace (`18×6px` jade `#14B8A6`), dot for inactive (`6×6px` muted). Replaces stock "Activities" label.
- **Center Island:**
  - Native `24h` clock + short weekday (`tabular-nums`).
  - Subtle **Quick Bar** icon (`nido-search-symbolic`) — launches **Nido Quick Bar** (`Super+K`).
- **Right Island (Unified Ecosystem Capsule):**
  - **SenBoard Chip:** Compact monochrome pill (`VI·T` / `VI·V` / `EN`) — click opens input switcher (`Telex`, `VNI`, `Tiếng Anh`, `Cài đặt SenBoard`), replacing redundant flag/text clutter.
  - **NidoBox Indicator:** Single quiet `nidobox-symbolic` glyph (shows tiny active jade dot when Cast/LAN session is live). Left-click opens 2×2 action tiles: `Chụp OCR`, `Quay hình`, `Gửi LAN`, `Mở NidoBox`. Owns `$XDG_RUNTIME_DIR/nido-shell-nidobox-owned` so standalone `nidobox-tray` suppresses duplicate icons automatically.
  - **System Capsule:** Native Wi-Fi / Sound / Battery icons plus a tiny `6px` **NidoAI** status indicator dot (`jade` = ready, `amber` = paused/locked, `muted` = off).

### B. Nido Quick Bar (`Super+K`)
- Instant single-input floating launcher pill (`580px` wide) directly inside GNOME Shell (zero GTK cold-start latency).
- Filters in real time across:
  1. **NidoOffice:** `Tài liệu mới`, `Bảng tính mới`, `Trình chiếu mới`
  2. **NidoBox:** `Chụp & OCR`, `Gửi tệp LAN`, `Màn hình phụ`
  3. **SenBoard:** `Gõ Telex`, `Gõ VNI`, `Cài đặt bộ gõ`
  4. **NidoOS:** `Giao diện`, `Khôi phục`, `Kho ứng dụng`
  5. **Installed desktop apps** (`Shell.AppSystem`)
  6. **Fallback:** `Hỏi NidoAI` → launches NidoHub Assistant

### C. Native GNOME 50 Quick Settings Tiles
- **`NidoAI` (`QuickMenuToggle`):** Fail-closed policy toggle synced with `/etc/ubuntu-nido/ai-disabled`, `/etc/ubuntu-nido/managed-policy.json`, and `~/.config/ubuntu-nido/ai-policy.json`. Shows `Bật` / `Tắt` / `Bị khóa` (non-reactive when locked by organization or exam mode).
- **`Nido` (`QuickMenuToggle` — subtitle `Tạo nhanh`):** Compact menu hosting NidoOffice creation, NidoBox capture/LAN, SenBoard settings, Appearance, and Recovery.

### D. Floating Bottom Dock (`6` Pinned Apps Max)
- `Firefox` · `Tệp` · `Thư` · `NidoOffice` · `NidoHub` · `NidoBox` (no terminal in default dock; 1-page App Grid organized into `Hệ thống`, `Tiện ích`, `Đa phương tiện`).
- Surface: `#121B24` at `0.78` opacity, `1px` specular rim, single jade dot running indicator.

### E. Wallpaper & GDM Lock Screen
- **Dark Wallpaper (`wallpaper.png`, `1920×1080`):** Layered atmospheric obsidian-to-deep-jade silk curves with 4×4 Bayer ordered dithering (zero 8-bit banding, zero giant logo sticker pasted in the center).
- **Light Wallpaper (`wallpaper-light.png`, `1920×1080`):** Soft mist-slate-to-pale-jade companion curves for Light mode.
- **GDM Login / Lock Screen:** Matching dark atmospheric backdrop, clean centered avatar, single frosted password pill, small NidoOS emblem, subtle `VI·T` indicator.

---

## 6. NidoHub & First-Boot Unification

- **Settings Sidebar (`Giao diện & Thanh menu` — `nidohub://appearance`):**
  - Compact choice pills for **Chế độ màu** (`Tối` / `Sáng`) and **Thanh menu** (`Nổi 3 cụm` / `Liền mạch`).
  - Clean toggle switches bound live to `org.nidoholdings.shell` (`Mờ nền kính`, `Chấm không gian`, `Tìm nhanh Super+K`, `Tạo nhanh NidoOffice`, `NidoBox`, `SenBoard`, `Nút NidoAI`).
  - Horizontal 4-tile **Ứng dụng Nido** strip (`NidoOffice`, `NidoBox`, `SenBoard`, `Khôi phục`) with direct 1-click launch / settings.
- **First-Boot Welcome (3 Quiet Steps):**
  1. Compact visual bar for **Giao diện** (`Tối` / `Sáng`), **Thanh menu** (`Nổi` / `Liền`), and **Bộ gõ** (`Telex` / `VNI`) right above the **Trợ lý AI** choice (`Bật AI` vs `Ngoại tuyến`).
  2. One-click account sign-in (only when AI is ON).
  3. Clean ready screen showing the 4 core capabilities + primary `Bắt đầu dùng` button.
