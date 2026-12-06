# NidoOS Design System — **Nido Calm Shell** (Obsidian & Jade Glass)

> Tài liệu thiết kế chuẩn cho **NidoOS Desktop UI** trên **GNOME Shell**, **GDM Login / Lock Screen**, **GTK4 / Libadwaita**, **NidoHub**, **NidoBox**, **NidoOffice**, và **SenBoard**.
> Xem bảng phân loại mức độ kiểm chứng ở **Mục 0** trước khi đưa bất kỳ thay đổi nào vào ISO mặc định.

---

## 0. Trạng thái kiểm chứng thực tế theo bề mặt

| Bề mặt | Trạng thái hiện tại | Phạm vi & Giới hạn thực tế |
|---|---|---|
| **GDM Login / Lock Screen** | **Đích thiết kế (Stitch)** + đã có dconf (`01-nidoos-logo`) | `01-nidoos-logo` hiện mới đặt logo, theme, font và màu nền qua dconf. Bố cục màn hình đăng nhập trong mockup Stitch là mục tiêu thị giác, **chưa có bằng chứng render thực tế giống mockup**. |
| **GNOME Shell Extension (`nido-shell@nidoholdings.com`)** | **Bật mặc định (`0.2.51`), đã xác minh chạy thật trên `resolute` `arm64` (GNOME 50.1) — giữ fallback CLI** | Đã chạy thực tế trên cả phiên GUI Wayland thật (`wayland-0`, GNOME 50.1) lẫn phiên headless (`1280×720`): `ACTIVE`, 0 lỗi JS; đã vá cảnh báo `St` CSS `%` (`quickBar.js` tính `width` theo `px` động từ `primaryMonitor.width`). Bật mặc định trong `00-ubuntu-nido-settings` (không khóa dconf để `gnome-extensions disable` / `nido-doctor` luôn khôi phục được). **Chưa kiểm chứng:** **Ubuntu 24.04 (`noble`) / GNOME 46 + `amd64`** và pilot máy thật (Bước 4–5). |
| **Nâng cấp gói `.deb` (`0.2.48`/`0.3.10`/`0.2.58` -> `0.2.51`/`0.3.13`/`0.2.61` -> `0.2.52`/`0.2.62`)** | **Đã xác minh nâng cấp & chạy GUI thật tới `0.2.51`/`0.3.13`/`0.2.61` trên VM `resolute` `arm64`; `0.2.52` vá ghost tray D-Bus & lề pill** | `apt-get install` nâng cấp trơn tru không cần force; `0.2.51` đã chạy `ACTIVE` (0 JS error, 0 cảnh báo CSS `%`). Ảnh chụp thanh trên phát hiện ghost icon `nidobox-tray` do `ubuntu-appindicators` định danh bằng unique bus name (`:1.xx`); đã vá trong `0.2.52` bằng kết nối D-Bus riêng đóng bằng `close_sync(None)`. |
| **Hình nền & danh mục thuần NidoOS (`generate-assets.py` + `nidoos-wallpapers.xml`)** | **Đã xác minh cài thực tế trên VM `resolute` `arm64` (`0.2.51`)** | Hai cặp thích ứng sáng/tối `1920×1080` RGB: `NidoOS Lụa Ngọc` (`wallpaper*.png`) và `NidoOS Đá Xám` (`wallpaper-slate*.png`), cùng 5 SVG monochrome. Trên VM, `/usr/share/gnome-background-properties/` chỉ còn `nidoos-wallpapers.xml`; `bg-resolute-wallpapers.xml` & `bg-ubuntu-wallpapers.xml` đã divert sang `/var/lib/ubuntu-nido/disabled/` (không purge `ubuntu-wallpapers` vì `gnome-shell` `Depends:` cứng). |
| **NidoHub (`Giao diện` & First-Boot)** | **Đã chạy thật GTK4/`libadwaita 1.9.1` trên VM `resolute` `arm64` (`0.3.12`); `0.3.13` tinh gọn UI** | Bỏ công tắc bật/tắt thử nghiệm & nhãn `(Thử nghiệm)` khỏi UI thường; giữ 1 chỉ báo bàn phím duy nhất (gốc GNOME); thêm chọn nhanh `Thanh menu: Nổi / Liền` vào First-Boot. Giữ nguyên helper `read_nido_shell_enabled` / `set_nido_shell_enabled` cho CLI và kiểm thử. |
| **Hợp đồng AI (`Nido Core` + `nido-host-bridge` + `aiStateModel.js`)** | **Đã đạt kiểm thử đối chiếu tự động & chạy thật trên VM (`0.2.50` vá cờ `--core-enabled`)** | Kiểm thử VM `0.2.49` phát hiện lỗi `nido-host-bridge ai-set` truyền nhầm `--enabled` thay vì `--core-enabled` sang `/usr/bin/nido-hub` và thiếu fallback `/usr/lib/nido-hub/core_api.py` trong `--self-test`. Đã vá trong `0.2.50` và thêm test wrapper `nido-hub` vào `tests/test_ai_policy_parity.py` (14 fixture, `chmod 000`, `managed-proxy`, `exam_mode`, JSON hỏng, gateway sống). |
| **Hợp đồng NidoBox & Tray recovery (`nidobox-tray`)** | **Đã vá & xác minh `RegisteredStatusNotifierItems` trên D-Bus phiên GNOME 50.1 (`0.2.52`)** | `nidobox-tray` mở kết nối `Gio.DBusConnection` riêng (`set_exit_on_close(False)`), chỉ đăng ký SNI sau khi sở hữu `com.nidoholdings.NidoBoxTray`, và phát `NewStatus("Passive")` + `close_sync(None)` khi `nido-shell` nhận quyền để `ubuntu-appindicators` xóa ngay unique bus name `:1.xx` (hết trùng 2 icon và hết lỗi `/MenuBar`). Tự mở lại kết nối và khôi phục icon khi `disable()` extension hoặc `SIGKILL` GNOME Shell. |

---

## 1. Phân tách trách nhiệm kiến trúc & Chống trùng lặp UI

| Lớp | Trách nhiệm duy nhất | Quy tắc an toàn |
|---|---|---|
| **GNOME Shell (`nido-shell`)** | Hiển thị trạng thái ngắn và lối tắt thao tác thường dùng. **Bật mặc định** (`0.2.51`), không khóa dconf để giữ đường thoát CLI an toàn (`gnome-extensions disable`). | Không tự đọc/ghi `ai-policy.json`, tài khoản hay logic khôi phục. Nếu extension tắt hoặc lỗi, desktop gốc và chỉ báo gốc (bàn phím, tray `nidobox-tray`) tự động hoạt động bình thường. |
| **NidoHub** | Nơi cấu hình đầy đủ (gồm giao diện, thanh menu, dock), tài khoản, ứng dụng và Recovery. | Giải thích rõ trạng thái, nguyên nhân lỗi chính sách/hệ thống và bước tiếp theo. |
| **Nido Core / Host Contract (`nido-host-bridge`)** | Nguồn sự thật duy nhất cho trạng thái AI (`ai-state`), bật/tắt AI (`ai-set`), năng lực ứng dụng và lời gọi hành động. | Shell, Hub và app nhận cùng một kết quả; mọi trạng thái khóa (`managed-proxy`, `exam_mode`, `ai-disabled`, policy hỏng) đều fail-closed. |
| **Ứng dụng Nido (`NidoOffice`, `NidoBox`, `SenBoard`)** | Thực thi tác vụ chuyên biệt và công bố trạng thái/hành động qua hợp đồng ổn định. | Shell không đoán tham số CLI hay đọc file nội bộ chưa được chuẩn hóa. |
| **Nido Recovery** | Kiểm tra, sao lưu, sửa chữa và khôi phục độc lập khi Hub hoặc Shell không chạy. | Snapshot Btrfs tiếp tục đi theo luồng pilot riêng. |

### Quy tắc chống trùng lặp giữa các bề mặt Shell
- **Nido Menu (trái):** Chỉ chứa ứng dụng & đích đến lõi của NidoOS (`NidoHub`, `NidoOffice`, `NidoBox`, `Ứng dụng`, `Giao diện`, `Kiểm tra & khôi phục`). **Không** lặp lại `Cài đặt hệ thống`, `Khóa`, `Đăng xuất`, `Tắt máy` (đã có trong GNOME Quick Settings).
- **Quick Bar (`Super+K`, giữa):** Tìm kiếm nhanh ứng dụng hệ thống và lối tắt tên thống nhất (độ rộng tính bằng `px` theo `primaryMonitor.width`, không dùng `%` vì GNOME `St` CSS không hỗ trợ).
- **Quick Settings (phải):** Giữ Cài đặt hệ thống, Khóa/Nguồn gốc của GNOME và nút bật/tắt nhanh `NidoAI` (không nhét menu cấu hình rườm rà).
- **Khu vực khay phải:** Một biểu tượng `NidoBox` duy nhất (mặc định `show-nidobox-pill=true`, `nidobox-tray` tự nhường/tự hồi phục trên D-Bus) và một chỉ báo bàn phím duy nhất (mặc định giữ gốc GNOME, `show-senboard-chip=false`).
- **Tên gọi thống nhất:** Mọi nơi dùng chung một tên (`Ứng dụng`, `Giao diện`, `Kiểm tra & khôi phục`, `Chụp & OCR`, `Hỏi NidoAI`).

---

## 2. Color Tokens (Calm Obsidian & Jade Glass)

### Dark Mode (`prefer-dark`)

| Token | Hex / Value | Role |
|---|---|---|
| `bg.canvas` | `#0B1117` | Base desktop / deep window backdrop |
| `bg.surface` | `#121B24` | Top bar pills (`rgba(18, 27, 36, 0.80)`), dock, popovers, cards |
| `bg.raised` | `#192531` | Hover states, secondary interactive tiles, input fields |
| `border.rim` | `rgba(215, 234, 230, 0.09)` | Crisp `1px` specular hairline around pills, cards, menus |
| `border.rim-strong` | `rgba(215, 234, 230, 0.16)` | Focused input, elevated modal pill |
| `accent.primary` | `#14B8A6` | Active focus ring (`2px`), active pills, dot indicators, checked switches |
| `accent.fill` | `#0D9488` | Solid primary CTA button fill, Quick Settings active toggle |
| `text.primary` | `#EDF3F2` | Primary headings, labels, active icons |
| `text.secondary` | `#8FA5A3` | Subtitles, inactive icons, secondary metadata |
| `status.ok` | `#34D399` | Ready / AI online / verified state |
| `status.warn` | `#FBBF24` | Attention needed / locked / paused |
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

## 3. Typography & Khả năng truy cập (Accessibility)

- **UI / Display / Labels:** `Be Vietnam Pro` (static TTFs only, `tnum` cho đồng hồ và số liệu).
- **Monospace:** `Noto Mono` (`10pt`).
- **Low-Text & Rõ ràng:** Sentence case; nhãn 1–4 từ tiếng Việt có dấu tự nhiên, không nhồi thuật ngữ kỹ thuật.
- **Khả năng truy cập & Màn hình nhỏ:**
  - Mọi nút/chấm workspace/indicator đều có `accessible_name` rõ nghĩa — không chỉ dựa vào màu sắc hay icon.
  - Có viền `:focus` rõ (`#14B8A6`) khi điều hướng bằng bàn phím.
  - Popover và Quick Bar dùng `max-width` theo `px` và tính độ rộng động theo `primaryMonitor.width` (GNOME Shell `St` CSS không hỗ trợ `%`), tránh tràn trên màn hình 1280×720 hoặc khi phóng chữ lớn. Mockup HiDPI không thay thế cho việc kiểm tra thực tế độ tương phản sáng/tối và phóng chữ trên GNOME thật.
