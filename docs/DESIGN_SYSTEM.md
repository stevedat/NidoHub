# NidoOS Design System — **Nido Calm Shell** (Obsidian & Jade Glass)

> Tài liệu thiết kế chuẩn cho **NidoOS Desktop UI** trên **GNOME Shell**, **GDM Login / Lock Screen**, **GTK4 / Libadwaita**, **NidoHub**, **NidoBox**, **NidoOffice**, và **SenBoard**.
> Xem bảng phân loại mức độ kiểm chứng ở **Mục 0** trước khi đưa bất kỳ thay đổi nào vào ISO mặc định.

---

## 0. Trạng thái kiểm chứng thực tế theo bề mặt

| Bề mặt | Trạng thái hiện tại | Phạm vi & Giới hạn thực tế |
|---|---|---|
| **GDM Login / Lock Screen** | **Đích thiết kế (Stitch)** + đã có dconf (`01-nidoos-logo`) | `01-nidoos-logo` hiện mới đặt logo, theme, font và màu nền qua dconf. Bố cục màn hình đăng nhập trong mockup Stitch là mục tiêu thị giác, **chưa có bằng chứng render thực tế giống mockup**. |
| **GNOME Shell Extension (`nido-shell@nidoholdings.com`)** | **Đã đạt kiểm chứng runtime headless trên `resolute` `arm64` (GNOME 50.1) — vẫn opt-in (TẮT mặc định trong ISO)** | Đã chạy thực tế trong `gnome-shell 50.1` (`mutter 50.1`, `aarch64`, `--headless --wayland --virtual-monitor 1280x720`): `enable()` -> `ACTIVE`, `disable()` sạch, `show-nidobox-pill` + `show-senboard-chip` (`Keyboard.getInputSourceManager()`), chuyển `floating-pills`/`solid`, `enable-blur` (bị chặn an toàn trên software renderer), sáng/tối, `text-scaling-factor 1.25` — **0 lỗi JS / 0 cảnh báo CSS từ `nido-shell`**. **Chưa kiểm chứng:** quan sát thị giác trực tiếp sau re-login (`Super+K`, click Nido Menu, Quick Settings, `Super+Space` per-window, khóa màn hình) và **Ubuntu 24.04 (`noble`) / GNOME 46 + `amd64`** (Bước 4). |
| **Nâng cấp gói `.deb` (`0.2.48`/`0.3.10`/`0.2.58` -> `0.2.49` -> `0.2.50`)** | **Đã đạt kiểm thử nâng cấp thật trên VM `resolute` `arm64`** | `apt-get install` nâng cấp trơn tru không cần force; giữ nguyên `nido-shell` tắt mặc định và giữ nguyên extension khác của người dùng (`synthetic-user-ext@example.test`). Lưu ý Wayland: khi nâng cấp giữa phiên, `gnome-shell` chỉ nhận extension mới sau khi đăng nhập lại. |
| **Hình nền & biểu tượng SVG (`generate-assets.py`)** | **Đã đạt kiểm thử tĩnh & cài thực tế trên VM** | `wallpaper.png` (tối), `wallpaper-light.png` (sáng) `1920×1080` RGB và 5 SVG monochrome cài đúng đường dẫn trên VM. |
| **NidoHub (`Giao diện` & First-Boot)** | **Đã chạy thật GTK4/`libadwaita 1.9.1` trên VM `resolute` `arm64`** | `nido-hub nidohub://appearance` khởi chạy trên `wayland-0` với **0 traceback / 0 cảnh báo GTK**. `set_nido_shell_enabled` giữ nguyên extension khác trên GSettings thật. Chưa soi ảnh chụp trực tiếp trên màn hình GNOME thật (sáng/tối, phóng chữ, màn hình nhỏ). |
| **Hợp đồng AI (`Nido Core` + `nido-host-bridge` + `aiStateModel.js`)** | **Đã đạt kiểm thử đối chiếu tự động & chạy thật trên VM (`0.2.50` vá cờ `--core-enabled`)** | Kiểm thử VM `0.2.49` phát hiện lỗi `nido-host-bridge ai-set` truyền nhầm `--enabled` thay vì `--core-enabled` sang `/usr/bin/nido-hub` và thiếu fallback `/usr/lib/nido-hub/core_api.py` trong `--self-test`. Đã vá trong `0.2.50` và thêm test wrapper `nido-hub` vào `tests/test_ai_policy_parity.py` (14 fixture, `chmod 000`, `managed-proxy`, `exam_mode`, JSON hỏng, gateway sống). |
| **Hợp đồng NidoBox & Tray recovery (`nidobox-tray`)** | **Đã đạt kiểm chứng thật trên D-Bus phiên GNOME 50.1 (`resolute` `arm64`)** | Xác minh `com.nidoholdings.NidoBoxTray` trên D-Bus thật: `true` -> `false` khi `nido-shell` ghi PID thật, **tự khôi phục `true`** khi `disable()` extension, khi xóa owner file, **và khi `SIGKILL` GNOME Shell** (PID chết). |

---

## 1. Phân tách trách nhiệm kiến trúc & Chống trùng lặp UI

| Lớp | Trách nhiệm duy nhất | Quy tắc an toàn |
|---|---|---|
| **GNOME Shell (`nido-shell`)** | Hiển thị trạng thái ngắn và lối tắt thao tác thường dùng. **Opt-in**, mặc định tắt trong ISO cho đến khi VM pass đủ `noble` + `resolute`. | Không tự đọc/ghi `ai-policy.json`, tài khoản hay logic khôi phục. Nếu extension tắt hoặc lỗi, desktop gốc và chỉ báo gốc (bàn phím, tray `nidobox-tray`) tự động hoạt động bình thường. |
| **NidoHub** | Nơi cấu hình đầy đủ (gồm bật/tắt thử nghiệm Shell + **Khôi phục giao diện gốc**), tài khoản, ứng dụng và Recovery. | Giải thích rõ trạng thái, nguyên nhân lỗi chính sách/hệ thống và bước tiếp theo. |
| **Nido Core / Host Contract (`nido-host-bridge`)** | Nguồn sự thật duy nhất cho trạng thái AI (`ai-state`), bật/tắt AI (`ai-set`), năng lực ứng dụng và lời gọi hành động. | Shell, Hub và app nhận cùng một kết quả; mọi trạng thái khóa (`managed-proxy`, `exam_mode`, `ai-disabled`, policy hỏng) đều fail-closed. |
| **Ứng dụng Nido (`NidoOffice`, `NidoBox`, `SenBoard`)** | Thực thi tác vụ chuyên biệt và công bố trạng thái/hành động qua hợp đồng ổn định. | Shell không đoán tham số CLI hay đọc file nội bộ chưa được chuẩn hóa. |
| **Nido Recovery** | Kiểm tra, sao lưu, sửa chữa và khôi phục độc lập khi Hub hoặc Shell không chạy. | Snapshot Btrfs tiếp tục đi theo luồng pilot riêng. |

### Quy tắc chống trùng lặp giữa các bề mặt Shell
- **Nido Menu (trái):** Mở ứng dụng & đích đến thường dùng (`NidoHub`, `NidoOffice`, `NidoBox`, `Giao diện`, `Kiểm tra & khôi phục`, `Cài đặt hệ thống`) + khóa/đăng xuất/tắt máy. Không lặp lại danh sách tạo tệp chưa kiểm chứng CLI.
- **Quick Bar (`Super+K`, giữa):** Tìm kiếm nhanh ứng dụng hệ thống và lối tắt tên thống nhất.
- **Quick Settings (phải):** Chỉ giữ trạng thái và nút bật/tắt nhanh (`NidoAI`), không nhét menu cấu hình rườm rà.
- **Tên gọi thống nhất:** Mọi nơi dùng chung một tên (`Giao diện`, `Kiểm tra & khôi phục`, `Chụp & OCR`, `Hỏi NidoAI`).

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
  - Popover và Quick Bar dùng `max-width` linh hoạt (thay vì chiều rộng cứng gây tràn trên màn hình 1280×720 hoặc khi phóng chữ lớn). Mockup HiDPI không thay thế cho việc kiểm tra thực tế độ tương phản sáng/tối và phóng chữ trên GNOME thật.
