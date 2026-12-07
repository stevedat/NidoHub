# NidoOS Core Protection Manifest & Dependency Map (`amd64` + `arm64`)

**Status:** Active (`schemaVersion: 1`, `NidoOS v0.2.0`)
**Machine Manifest:** [`docs/core-protection-manifest.json`](./core-protection-manifest.json)
**Validator:** [`scripts/validate_core_protection.py`](../scripts/validate_core_protection.py)

---

## 1. Bảo vệ đa lớp (4-Layer Protection Model)

NidoOS bảo vệ các thành phần cốt lõi khỏi thao tác gỡ nhầm qua NidoHub, `apt autoremove`, hoặc `apt remove` / `dpkg --remove` thông thường theo 4 lớp độc lập:

| Lớp | Cơ chế | Nơi cấu hình | Phạm vi & Giới hạn thực tế |
| --- | --- | --- | --- |
| **Layer 1** | **NidoHub Polkit Helper** | [`nido-pkg-helper`](../packages/nido-hub/files/usr/libexec/nido-hub/nido-pkg-helper) (`PROTECTED_PACKAGES`) | Chặn mọi thao tác `remove-apt` từ NidoHub UI/CLI và chặn nâng cấp nếu `apt-get -s` định gỡ gói lõi. |
| **Layer 2** | **APT NeverAutoRemove** | [`50-nidoos-never-autoremove`](../packages/nido-desktop-settings/files/etc/apt/apt.conf.d/50-nidoos-never-autoremove) | Ngăn `apt autoremove` xóa gói lõi ngay cả khi người dùng gỡ một gói cấp trên không cần thiết. |
| **Layer 3** | **Debian `Protected: yes`** | `DEBIAN/control` của các gói NidoOS | Làm `apt` / `dpkg` coi gói là phần thiết yếu; chặn `apt remove <pkg>` nếu không xác nhận tường minh. |
| **Layer 4** | **`DEBIAN/prerm` Core Guard** | `DEBIAN/prerm` kiểm tra `NIDOOS_FORCE_REMOVE_CORE` | Trả về exit code `1` khi `remove` / `purge` nếu không truyền `NIDOOS_FORCE_REMOVE_CORE=1`. **Không** chặn `upgrade`/`reinstall`. |

> **Giới hạn cần ghi nhận trung thực:** 4 lớp trên bảo vệ người dùng cuối và quy trình APT/Hub thông thường. Chúng **không** ngăn được quản trị viên có quyền `root` cố tình chạy `sudo NIDOOS_FORCE_REMOVE_CORE=1 dpkg --remove --force-remove-protected ...` hoặc sửa trực tiếp cây hệ thống. Chính sách **không hạ cấp bảo vệ** đối với `nidooffice-desktop`, `nidooffice-cli`, và `nidobox` được khóa bắt buộc trong validator (`required-core`).

---

## 2. Danh mục 16 gói NidoOS (`amd64` & `arm64`)

### 2.1 Nhóm `required-core` (11 gói — Bắt buộc giữ nguyên bảo vệ)

| Gói | Vai trò | Nguồn | NeverAutoRemove | PkgHelper | `Protected: yes` | `prerm` Guard | Ghi chú / Khoảng trống đã biết |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `nido-desktop` | `core-meta` | `repo-all` | Có | Có | Có | Có | Meta-package neo toàn bộ desktop NidoOS. |
| `nido-desktop-settings` | `core-settings` | `repo-all` | Có | Có | Có | Có | Cung cấp `50-nidoos-never-autoremove`, dconf, GRUB, host contract. |
| `nido-hub` | `core-ui` | `repo-all` | Có | Có | Có | Có | Trung tâm điều khiển & cài đặt ứng dụng. |
| `nido-ime-bridge` | `core-ime` | `repo-native-and-vendor` | Có | Có | Có | Có | Cầu nối IBus <-> SenBoard (`vielotus`). |
| `nidoai-gateway` | `core-ai` | `repo-all` | Có | Có | Có | Có | Gateway AI cục bộ `127.0.0.1:18090`. |
| `nidoagent-cli` | `core-ai` | `repo-all` | Có | Có | Có | Có | Agent runtime CLI nền. |
| `nidooffice-cli` | `core-office` | `repo-all` | Có | Có | Có | Có | Giữ nguyên bảo vệ `required-core`. |
| `nidooffice-desktop` | `core-office` | `repo-all` | Có | Có | Có | Có | Giữ nguyên bảo vệ `required-core`. |
| `nido-browser-companion` | `core-browser` | `vendor-deb` | Có | Có | Có | Có | Đạt chuẩn đầy đủ 4 lớp trên cả `amd64` & `arm64`. |
| `nidobox` | `core-app` | `vendor-deb` | Có | Có | Không | Có (có điều kiện `/etc/nido-release`) | Gói universal Linux cố ý bỏ `Protected: yes` để distro ngoài vẫn gỡ được; trên NidoOS có `prerm` guard + NeverAutoRemove + Depends của `nido-desktop`. |
| `vielotus` | `core-ime` | `vendor-deb` | Có | Có | Không | Không | **Khoảng trống đã biết:** vendor `.deb` hiện chưa có `Protected: yes` và `prerm` guard; được bảo vệ gián tiếp qua `50-nidoos-never-autoremove`, `nido-pkg-helper`, và reverse-Depends từ `nido-desktop` & `nido-ime-bridge`. |

### 2.2 Nhóm `optional` (5 gói — Cho phép cài/gỡ linh hoạt)

| Gói | Vai trò | Nguồn | NeverAutoRemove | PkgHelper | `Protected: yes` | `prerm` Guard | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `nidocut` | `optional-app` | `vendor-deb` | Không | Không | Không | Không | Ứng dụng tùy chọn trong kho APT. |
| `nidoagent-desktop` | `optional-app` | `repo-all` | Không | Không | Không | Không | Giao diện desktop tùy chọn trong kho APT. |
| `hylki` | `optional-app` | `vendor-deb` | Không | Không | Không | Không | Ứng dụng email desktop tùy chọn (cài qua NidoHub / APT; ISO mặc định chỉ kèm Himalaya CLI v2.2.1). |
| `nido-fleet-agent` | `optional-fleet` | `repo-all` | Không | Không | Không | Không | Có `prerm` chỉ để dừng service trước khi gỡ. |
| `nido-fleet-server` | `optional-fleet` | `repo-all` | Không | Không | Không | Không | Có `prerm` chỉ để dừng service trước khi gỡ. |

---

## 3. Chuỗi phụ thuộc giữa Ubuntu `24.04 (noble)` và `26.04 (resolute)`

Các gói được khai báo alternative dependencies để chạy đồng nhất trên cả hai bản LTS và cả hai kiến trúc `amd64` / `arm64`:

| Thành phần | Ubuntu `24.04 (noble)` | Ubuntu `26.04 (resolute)` | Khai báo trong `DEBIAN/control` |
| --- | --- | --- | --- |
| Trình phát video mặc định | `totem` | `showtime` | `showtime \| totem` (`nido-desktop`) |
| Lịch / Data Server | `evolution-data-server (<< 3.56~)` | `evolution-ews-core` | `evolution-ews-core \| evolution-data-server (<< 3.56~)` |
| Terminal gợi ý | `gnome-terminal` | `ptyxis` | `ptyxis \| gnome-terminal` |
| GLib runtime (IME) | `libglib2.0-0t64` | `libglib2.0-0t64` | `libglib2.0-0t64 \| libglib2.0-0` |
| GTK3 / Accessibility runtime | `*t64` packages | `*t64` packages | `libgtk-3-0t64 \| libgtk-3-0`, `libatk1.0-0t64 \| libatk1.0-0`, `libasound2t64 \| libasound2` |
| GStreamer / Office OCR | `ffmpeg`, `tesseract-ocr-vie` | `ffmpeg`, `tesseract-ocr-vie` | Cài cố định trên cả 2 LTS (giữ `gnome-calendar`; bỏ cài sẵn `geary`, ISO chỉ cài mặc định `himalaya` CLI v2.2.1, `hylki` tùy chọn) |

---

## 4. Quy trình nâng cấp, cài lại & khôi phục có kiểm soát

1. **Kiểm tra trạng thái gói lõi:**
   ```bash
   dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\t${Status}\n' \
     nido-desktop nido-desktop-settings nido-hub nidoai-gateway nidoagent-cli \
     nidooffice-cli nidooffice-desktop nidobox vielotus nido-ime-bridge nido-browser-companion
   ```
2. **Hoàn tất gói bị gián đoạn / nửa cấu hình (unpacked / half-configured):**
   ```bash
   sudo dpkg --configure -a
   sudo apt-get install -f -y
   ```
   Hoặc chạy qua NidoHub privileged helper: `pkexec /usr/libexec/nido-hub/nido-pkg-helper --action repair-apt`.
3. **Cài lại sạch (reinstall) một gói lõi khi file hệ thống bị thiếu:**
   ```bash
   sudo apt-get install --reinstall -y nido-hub nido-desktop-settings
   ```
4. **Kiểm chứng tính toàn vẹn sau sửa chữa:**
   ```bash
   nido-doctor --json
   ```

---

## 5. Trạng thái kiểm chứng theo 4 tầng (`arm64` & `amd64`)

| Hạng mục | Repo CI (`make check`) | Linux Container (`arm64`) | Linux Container (`amd64`) | VM thật (`arm64` / `amd64`) | Phần cứng thật |
| --- | --- | --- | --- | --- | --- |
| Đối chiếu manifest, `NeverAutoRemove`, `PROTECTED_PACKAGES`, `.deb` `amd64`/`arm64` | **Verified** (`validate_core_protection.py`, 16 gói) | N/A | N/A | N/A | N/A |
| Cài mới + cài lại (`reinstall`) không bị `prerm` chặn nhầm | N/A | **Verified** (`ubuntu:24.04`, 6 gói lõi testable) | **Verified** (`ubuntu:24.04`, 6 gói lõi testable) | Pending | Pending |
| Chặn gỡ nhầm (`apt-get remove`, `dpkg --remove`, `Protected`, `prerm`, `nido-pkg-helper`) | **Verified** (`nido-hub self_test`) | **Verified** (`apt-get`, `dpkg`, `nidobox` prerm, helper) | **Verified** (`apt-get`, `dpkg`, `nidobox` prerm, helper) | Pending | Pending |
| Phục hồi gói `unpacked`/dang dở qua `dpkg --configure -a && apt-get install -f` | N/A | **Verified** (`ubuntu:24.04`) | **Verified** (`ubuntu:24.04`) | Pending | Pending |
| Nâng cấp hoàn chỉnh cả ISO & Reboot thật | N/A | Không áp dụng (container) | Không áp dụng (container) | Pending | Pending |
