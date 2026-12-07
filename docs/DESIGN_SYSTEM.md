# NidoOS Design System — **Nido Calm Shell** (Obsidian & Jade Glass)

> Tài liệu thiết kế chuẩn cho **NidoOS Desktop UI** trên **GNOME Shell**, **GDM Login / Lock Screen**, **GTK4 / Libadwaita**, **NidoHub**, **NidoBox**, **NidoOffice**, và **SenBoard**.
> Xem bảng phân loại mức độ kiểm chứng ở **Mục 0** trước khi đưa bất kỳ thay đổi nào vào ISO mặc định.

---

## 0. Trạng thái kiểm chứng thực tế theo bề mặt

| Bề mặt | Trạng thái hiện tại | Phạm vi & Giới hạn thực tế |
|---|---|---|
| **GDM Login / Lock Screen** | **Đích thiết kế (Stitch)** + đã có dconf (`01-nidoos-logo`) | `01-nidoos-logo` hiện mới đặt logo, theme, font và màu nền qua dconf. Bố cục màn hình đăng nhập trong mockup Stitch là mục tiêu thị giác, **chưa có bằng chứng render thực tế giống mockup**. |
| **GNOME Shell Extension (`nido-shell@nidoholdings.com`)** | **Development Candidate — VM Verified (`0.2.55`, v7) trên `resolute` `arm64` (GNOME 50.1) + Test Verified** | Đã chạy kiểm chứng trên VMware `resolute` `arm64` (GNOME 50.1 headless Wayland, đa màn hình `1440×900` + `1280×720`, phóng chữ `1.4×`): `ACTIVE`, **0 lỗi JS**, **0 cảnh báo CSS `%`**. Xác nhận thực tế cho `0.2.55` (v7): Menu Nido góc trái không lặp `NidoBox` (`NidoHub` + 2×2 + 3 chip + `Tất cả ứng dụng`), Quick Bar bấm trong giữ mở / bấm ngoài đóng và gỡ `captured-event`, **Nido Stage Capsule** (`56×46` px tại `x=692,y=842`) & **Focus Rail** (`44×36` px tại `x=698,y=852`) gọn trong màn hình chính ở `text-scaling-factor=1.4`, fallback tắt/bật lại extension khôi phục đúng `Activities`, `dashtodockContainer` (`show-show-apps-button=true`) và mock SNI `com.nidoholdings.NidoBox`. Polling `NidoBoxIndicator` thích ứng `5s` (active/mở menu) / `30s` (nhàn rỗi) / `60s` (backoff sau >=2 lỗi), chống request chồng nhau (`_refreshInFlight`), timeout `4s` + `force_exit()`. **Chưa kiểm chứng (còn thiếu trước production):** `noble`/GNOME 46, `amd64` GUI, cài mới ISO candidate, stress-test Recovery và pilot máy thật. |
| **Nâng cấp gói `.deb` (`0.2.57`/`0.2.67` -> `0.2.58`/`0.2.68`, kèm `nido-hub 0.3.14`)** | **Development Candidate (`0.2.58`/`0.3.14`/`0.2.68`, `nido-shell` v9)** | `nidobox-tray` dùng khóa `flock` (`O_CLOEXEC`, `LOCK_EX|LOCK_NB`) trên `$XDG_RUNTIME_DIR/nidobox-tray.lock` trước khi nạp `gi` (hạ cấp an toàn nếu thiếu `XDG_RUNTIME_DIR` hoặc gặp lỗi `OSError` ngoài tranh chấp khóa; đã quan sát đúng 1 tiến trình `PID 74698` sau khi đăng nhập lại GDM). Bản `0.2.58` (v9) giữ cải tiến độ đục Stage Capsule (`0.84 → 0.94`), khoảng cách gạch chân teal dưới chữ tiếng Việt, gia cố ẩn `#dashtodockContainer` theo `startup-complete`/`sessionMode::updated`/`extension-state-changed`/`monitors-changed` trì hoãn, vá lỗi GJS `actor.constructor.$gtype` trong `GObject.signal_lookup`, và tách CI `ci-verify.yml` thành 3 job native/dual-arch (`amd64` + `arm64`). |
| **Hình nền & danh mục thuần NidoOS (`generate-assets.py` + `nidoos-wallpapers.xml`)** | **Tracked Provenance + VM Observed (`0.2.55`)** | 2 cặp đồ họa lụa `1920×1080` RGB (`NidoOS Lụa Ngọc`, `NidoOS Đá Xám`) + 2 cặp thiên nhiên Việt Nam `2560×1440` QHD progressive JPEG tối ưu (`Vịnh Ngọc Hạ Long`, `Rừng Thông Sương`, tổng 1,44 MiB, nghệ thuật tạo sinh gốc của Nido Holdings tại `1376×768` nâng tỉ lệ Lanczos). Đã theo dõi trong Git (`branding/wallpapers/*.jpg`), đối chiếu SHA-256 trong `THIRD_PARTY_PROVENANCE.md`, và `generate-assets.py` báo lỗi `FileNotFoundError` nếu thiếu asset trên bản clone sạch. |
| **NidoHub (`Giao diện` & First-Boot)** | **VM Observed & Test Verified (`0.3.14`, GTK4/`libadwaita`)** | Đã chạy thực tế `nido-hub nidohub://appearance` và `nido-hub --self-test` PASS trên VM `resolute` `arm64`: bộ chọn 3 chế độ **`Thanh tác vụ dưới`** (`Viên nang` / `Dải mảnh` / `Dock gọn`) cân chỉnh thẳng hàng, ghi `org.nidoholdings.shell bottom-bar-style`. Giữ nguyên helper `read_nido_shell_enabled` / `set_nido_shell_enabled`. |
| **Hợp đồng AI (`Nido Core` + `nido-host-bridge` + `aiStateModel.js`)** | **Đã đạt kiểm thử đối chiếu tự động & chạy thật trên VM (`0.2.50` vá cờ `--core-enabled`)** | Kiểm thử VM `0.2.49` phát hiện lỗi `nido-host-bridge ai-set` truyền nhầm `--enabled` thay vì `--core-enabled` sang `/usr/bin/nido-hub` và thiếu fallback `/usr/lib/nido-hub/core_api.py` trong `--self-test`. Đã vá trong `0.2.50` và thêm test wrapper `nido-hub` vào `tests/test_ai_policy_parity.py` (14 fixture, `chmod 000`, `managed-proxy`, `exam_mode`, JSON hỏng, gateway sống). |
| **Hợp đồng NidoBox & Tray recovery (`nidobox-tray`)** | **VM Verified (`0.2.55`, GNOME 50.1)** | `nidobox-tray` mở kết nối `Gio.DBusConnection` riêng (`set_exit_on_close(False)`), chỉ đăng ký SNI sau khi sở hữu `com.nidoholdings.NidoBoxTray`, và bàn giao khi `nido-shell` nhận quyền; đồng thời `NidoBoxIndicator` ẩn và khôi phục sạch SNI trùng lặp `com.nidoholdings.NidoBox` (gồm cả `.container`). Đo thực tế 7 lần `nidobox-tray --status-json` trên VM `arm64`: trung vị `23,1 ms` wall (`22,9–24,6 ms`), `22,9 ms` CPU, `18924 KiB` max RSS tiến trình con; polling thích ứng `30s` khi nhàn rỗi (`2 lần/phút` thay vì `12 lần/phút`), `5s` khi Drop/KVM chạy hoặc mở menu, `60s` backoff sau lỗi liên tiếp. |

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
- **Nido Menu (trái):** Chứa ô `NidoHub` toàn chiều rộng + lưới 2×2 ứng dụng thiết yếu (`NidoOffice`, `Email`, `Trình duyệt`, `Tệp`), dải 3 chip (`Ứng dụng`, `Giao diện`, `Khôi phục`), và nút `Tất cả ứng dụng` mở App Grid để thanh dưới hoàn toàn không ghim. **Không** lặp lại `NidoBox` (đã có biểu tượng riêng trên thanh trên góc phải) và **không** lặp lại `Cài đặt hệ thống`, `Khóa`, `Đăng xuất`, `Tắt máy` (đã có trong GNOME Quick Settings).
- **Thanh tác vụ dưới (`Nido Stage Capsule` / `Focus Rail`):** Chỉ chứa **ứng dụng đang mở / hoạt động** (`favorite-apps=@as []` — *bắt buộc có `@as` cho `dconf compile`*, `show-favorites=false`, `show-show-apps-button=true` để giữ nút App Grid khi fallback về dock gốc, `dock-fixed=false`). Khi trống cửa sổ, thu gọn thành dải thở `96×4px` (di chuột hiện `Tìm nhanh · Super+K`); ứng dụng đang focus mở rộng tại chỗ thành **Viên nang ngữ cảnh** (tên app rút gọn qua `shortAppName()` + gợi ý tài liệu/tab không trùng tên, không đảo vị trí chip); ứng dụng ở không gian khác hiển thị dạng chip mờ kèm số không gian sau đường kẻ `1px`; bấm ứng dụng nhiều cửa sổ (hoặc chuột phải) mở **Ngăn cửa sổ bật lên** (`Window Shelf`); cuộn chuột chuyển cửa sổ; tự né khi cửa sổ phóng to/chồng lấn. Chế độ `classic-dock` (hoặc khi tắt `nido-shell`) khôi phục `ubuntu-dock` không ghim kèm nút App Grid và nút `Activities`.
- **Quick Bar (`Super+K`, giữa):** Tìm kiếm nhanh ứng dụng hệ thống và lối tắt tên thống nhất (độ rộng tính bằng `px` theo `primaryMonitor.width`, không dùng `%` vì GNOME `St` CSS không hỗ trợ; bấm chuột ra ngoài card hoặc nhấn `Esc` đóng ngay qua `captured-event` có gỡ sạch khi đóng).
- **Quick Settings (phải):** Giữ Cài đặt hệ thống, Khóa/Nguồn gốc của GNOME và nút bật/tắt nhanh `NidoAI` (không nhét menu cấu hình rườm rà).
- **Khu vực khay phải:** Một biểu tượng `NidoBox` duy nhất (mặc định `show-nidobox-pill=true`; `nidobox-tray` tự nhường trên D-Bus và `NidoBoxIndicator` tự ẩn/khôi phục không phá hủy SNI `com.nidoholdings.NidoBox` khi app `nidobox --background` chạy) và một chỉ báo bàn phím duy nhất (mặc định giữ gốc GNOME, `show-senboard-chip=false`).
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

### Multi-Accent Logo Palettes & Text Tones (`org.nidoholdings.shell`)

Synced live across GNOME Shell (`nido-shell@nidoholdings.com`), GNOME `accent-color` / `Yaru-*` themes, `~/.config/gtk-{3,4}.0/nido-theme.css`, and NidoHub **Giao diện** settings (`Code Ready` / `Test Verified` WCAG AAA `>= 7.0:1`):

- **3 bảng màu logo (`accent-palette`):**
  - `jade` (**Ngọc bích**, mặc định): `#14B8A6` / `#0D9488` (`Yaru-prussiangreen`, `accent-color='teal'`).
  - `amber` (**Hổ phách**, vạch chéo & điểm sáng logo — không dùng cam Ubuntu `#E95420`): `#FBBF24` / `#D97706` (`Yaru-yellow`, `accent-color='yellow'`).
  - `slate` (**Khói bạc**, trụ phải & nền logo): `#CBD5E1` / `#475569` (`Yaru-blue`, `accent-color='slate'`).
- **4 sắc độ màu chữ (`text-tone`):** `default` (**Dịu mắt**), `crisp` (**Sắc nét**, `#FFFFFF` / `#020617`), `warm` (**Ấm áp**, `#F5EFE4` / `#292218`), `tinted` (**Theo màu nhấn** — `#D6F5F0`/`#0B3330`, `#FDECC8`/`#3B2308`, `#E2E8F0`/`#1E293B`).
- **GRUB2 `Monolith Horizon`:** Bố cục bất đối xứng Swiss editorial không viền hộp trên nền đen OLED (`#04070B` khớp Plymouth `#000000`), thanh chọn viền trái `3px` lục bảo→hổ phách, thanh đếm ngược mảnh `3px` sát đáy (`show_text = false`), timeout `2s` (máy cài) / `4s` (Live ISO).

---

## 3. Typography & Khả năng truy cập (Accessibility)

- **UI / Display / Labels:** `Be Vietnam Pro` (static TTFs only, `tnum` cho đồng hồ và số liệu).
- **Monospace:** `Noto Mono` (`10pt`).
- **Low-Text & Rõ ràng:** Sentence case; nhãn 1–4 từ tiếng Việt có dấu tự nhiên, không nhồi thuật ngữ kỹ thuật.
- **Khả năng truy cập & Màn hình nhỏ:**
  - Mọi nút/chấm workspace/indicator đều có `accessible_name` rõ nghĩa — không chỉ dựa vào màu sắc hay icon.
  - Có viền `:focus` rõ (`#14B8A6`) khi điều hướng bằng bàn phím.
  - Popover và Quick Bar dùng `max-width` theo `px` và tính độ rộng động theo `primaryMonitor.width` (GNOME Shell `St` CSS không hỗ trợ `%`), tránh tràn trên màn hình 1280×720 hoặc khi phóng chữ lớn. Mockup HiDPI không thay thế cho việc kiểm tra thực tế độ tương phản sáng/tối và phóng chữ trên GNOME thật.
