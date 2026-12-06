# NidoOS Dual-Arch Baseline & Audit Matrix (`amd64` + `arm64`)

**Collector Script:** [`scripts/nido-baseline-collect.sh`](../scripts/nido-baseline-collect.sh)
**Goal:** Đo đạc, quan sát và ghi nhận trung thực trạng thái NidoOS trên cả **2 kiến trúc chính thức (`arm64` và `amd64`)**, phân tách rạch ròi giữa **mã nguồn/CI**, **container Linux**, **VM thật**, và **phần cứng thật**.

---

## 1. Bảng trạng thái năng lực theo 4 tầng kiểm chứng

> **Quy tắc trung thực:** Không dùng kết quả đọc mã hay chạy container để đánh dấu `Verified` cho VM hay phần cứng thật. Ô nào chưa chạy trực tiếp trên mục tiêu đó phải giữ là `Pending`.

| Nhóm năng lực | Kiến trúc | Cơ chế trong Repo / `make check` | Linux Container (`ubuntu:24.04`) | VM thật (`VMware/QEMU`) | Phần cứng thật (Bare-metal) |
| --- | --- | --- | --- | --- | --- |
| Bảo vệ gói cốt lõi (11 `required-core`, không hạ cấp Office/NidoBox) | `arm64` | **Verified** (`validate_core_protection.py`, 16 gói) | **Verified** (`test_core_protection_lifecycle.sh`, 5/5) | Pending | Pending |
| Bảo vệ gói cốt lõi (11 `required-core`, không hạ cấp Office/NidoBox) | `amd64` | **Verified** (`validate_core_protection.py`, parity 2 arch) | **Verified** (`test_core_protection_lifecycle.sh`, 5/5) | Pending | Pending |
| Chính sách APT mirror (`arm64` giữ `ports.ubuntu.com`; `amd64` giữ `security.ubuntu.com`) | `arm64` / `amd64` | **Verified** (`nido-baseline-collect.sh --self-test`) | **Verified** (`arm64` & `amd64`, `policyCompliant=true`) | Pending | Pending |
| Hợp đồng AI Policy thống nhất (Hub + Gateway + Host Bridge + Live transition) | `arm64` / `amd64` | **Verified** (`test_ai_policy_parity.py`, 14 fixtures + live) | **Verified** (`arm64` & `amd64`, user `nobody` + `chmod 000` + `.deb`) | Pending | Pending |
| Nido Recovery gọn nhẹ (Kiểm tra 4 nhóm, xem/chặn sửa gói lõi, sao lưu gia tăng mã hóa, thử khôi phục, cứu hộ không cần Hub) | `arm64` / `amd64` | **Verified** (`nido-recovery --self-test`, `test_recovery_e2e.py`, `nido-hub self_test`) | **Verified** (`arm64` & `amd64`: cứu hộ CLI không cần Hub + OpenSSL 3.x vault user `nobody`) | Pending (GTK4 UI & Live USB chroot) | Pending |
| Thử nghiệm Btrfs Snapshot & Rollback Pilot (Opt-in trên VM mới, giữ nguyên `ext4`, APT hook an toàn, kiểm soát dung lượng, đối soát APT sau rollback) | `arm64` / `amd64` | **Verified** (`nido-snapshot --self-test`, `test_btrfs_snapshot_pilot.py`) | **Verified** (`arm64` & `amd64`: no-op hook khi `apt-get` chạy thật + mock CLI/hook E2E; kernel host container không bật module `btrfs`) | Pending (`btrfs` subvolume thật, GRUB/UEFI & `post-rollback-apt-check` sau boot) | Pending |
| Tách lớp Nido Core & Nido Suite đa nền tảng (`NidoCoreEngine` độc lập không chứa `app.py`/GTK4, `export_nido_core_bundle.py` chạy `python3 -I`, `core_api.py` JSON `apiVersion: 1`, `PlatformAdapter` 3 OS, AST guard & `windows-dpapi`) | `arm64` / `amd64` | **Verified** (`export_nido_core_bundle.py --self-test`, `core_api.py --self-test`, `test_cross_platform_core.py`, `nido-hub self_test` trên `.deb` Stage-1) | **Verified** (`arm64` & `amd64`, `root` & `nobody`: `.deb` Stage-1 `nido-hub --self-test` vi/en, `core_api.py`, `export_nido_core_bundle.py` dưới `python3 -I` & `test_cross_platform_core.py`) | Pending (UI/installer macOS & Windows bản địa ngoài scope Linux VM) | Pending |
| Hệ thống khởi động `systemd-analyze`, Idle RAM @ T+60s, PSS/RSS | `arm64` / `amd64` | Không áp dụng | Collector verified (`baseline.json`/`.md`, no systemd in container) | Pending | Pending |
| GNOME Wayland, Dock, App Grid, Bộ gõ SenBoard (`vielotus` Telex/VNI, `Super+Space`) | `arm64` / `amd64` | Kiểm tra cấu hình dconf/gschema | Không áp dụng | Pending | Pending |
| Cài đặt ISO Live, White-label installer, Onboarding sau cài, Nâng cấp & Recovery | `arm64` / `amd64` | Kiểm tra hooks & scripts | Không áp dụng | Pending | Pending |

---

## 2. Quy trình đo đạc chuẩn (Standardized Measurement Protocol)

### 2.1 Quy tắc lặp & điều kiện đo
- Mỗi cấu hình (`arm64` VM, `amd64` VM, `amd64` bare-metal nếu có) đo **tối thiểu `N = 3` lần khởi động lạnh (`cold boot`)**, ghi nhận **median** và **min–max**.
- Không chạy tác vụ nền nặng (APT upgrade, biên dịch, build) trong khi đo idle baseline.
- Lệnh thu thập chuẩn (chạy sau khi vào desktop và chờ ổn định 60 giây):
  ```bash
  bash scripts/nido-baseline-collect.sh \
    --target vm \
    --iso-label "NidoOS-v0.2.0-resolute-$(dpkg --print-architecture)" \
    --run-id 1 \
    --out-dir "./baseline-$(dpkg --print-architecture)-run1"
  ```

### 2.2 Định nghĩa điểm bắt đầu / kết thúc (`Start` -> `End`)

| Chỉ số | Điểm bắt đầu (`T0`) | Điểm kết thúc (`T1`) | Cách đo chuẩn |
| --- | --- | --- | --- |
| **Cold Boot -> GDM Login** | Bật nguồn VM/máy | `graphical.target` đạt trạng thái ready & hiển thị màn hình đăng nhập GDM | Đọc `systemd-analyze` (`firmware + loader + kernel + initrd + userspace`) từ `baseline.json` |
| **Login -> Desktop Ready** | Nhấn Enter sau khi nhập mật khẩu GDM | Top bar, Bottom dock, wallpaper NidoOS xuất hiện và phản hồi `Super` / click chuột đầu tiên | Bấm giờ ngoài + kiểm tra `systemctl --user status` không có unit failed |
| **Idle Memory Footprint @ T+60s** | Đúng 60 giây sau khi desktop ready, chưa mở thêm ứng dụng | Kết thúc lấy mẫu `/proc` | Trường `memory` (`memUsedApproxMiB`, `groupMemoryMiB`, `top25Processes`) trong `baseline.json` |
| **Cold App Launch** (`NidoHub`, `NidoOffice`, `NidoBox`, `Files`, `Geary`) | Mở sau `sync && echo 3 \| sudo tee /proc/sys/vm/drop_caches` (hoặc sau boot mới) | Cửa sổ chính vẽ xong nội dung và nhận tiêu điểm bàn phím | Ghi nhận thời gian mở lần 1 (cold) và lần 2 (warm) |
| **Live Storage & Snap Footprint** | Desktop đã cài xong | Kết thúc quét đĩa | Trường `disk.rootFs`, `snaps.snapdDiskMiB`, `packages` trong `baseline.json` |

---

## 3. Danh sách kiểm chứng thủ công (Manual Observation Checklist)

Những hạng mục dưới đây **không thể chứng minh chỉ bằng script CLI hay container** và phải tick thủ công trên VM/máy thật:

1. **Bộ gõ tiếng Việt (`SenBoard / VieLotus`):**
   - [ ] Chuyển qua lại bộ gõ bằng `Super+Space` ổn định trên Wayland & X11.
   - [ ] Gõ Telex và VNI tiếng Việt có dấu hoạt động đúng (không nuốt chữ, không kẹt focus) trong: GNOME Shell search, NidoHub, NidoOffice, NidoBox, Firefox/hộp thoại mật khẩu.
2. **NidoHub & NidoAI Onboarding:**
   - [ ] Trong Live ISO session, onboarding AI được ẩn đúng quy tắc; sau khi cài xong vào hệ thống thật mới bật onboarding ở lần đăng nhập đầu tiên.
   - [ ] Chuyển đổi AI ON/OFF trong NidoHub phản ánh tức thì ở Gateway & các app (`NidoBox`, `NidoOffice`).
3. **Ứng dụng cốt lõi & Tài liệu:**
   - [ ] `NidoOffice`: mở, sửa, lưu DOCX/XLSX/PPTX, xuất PDF, hộp thoại in (`CUPS`).
   - [ ] `NidoBox`: khởi chạy sạch qua desktop/URI/tray, kết nối AI theo Host Contract v1, không phụ thuộc cứng đường dẫn riêng của OS.
   - [ ] `Geary` & `GNOME Calendar`: mở sạch không lỗi crash khi chưa cấu hình tài khoản; không treo `evolution-alarm-notify`.
4. **Mạng, Cập nhật & Phục hồi sự cố:**
   - [ ] Kết nối mạng (Ethernet/Wi-Fi), `sudo apt-get update`, UFW profile (`NidoKVM 54322/tcp`, `NidoCast 54323/udp`).
   - [ ] Kiểm chứng `nido-doctor --json` sau boot, sau `apt upgrade`, và thử nghiệm chặn gỡ nhầm gói lõi trên hệ thống đã cài đầy đủ.
5. **Btrfs Snapshot Pilot (chỉ VM cài mới `arm64` + `amd64`, không áp dụng cho `ext4`):**
   - [ ] Chạy đủ 6 bước trong [`BTRFS_SNAPSHOT_DESIGN.md`](./BTRFS_SNAPSHOT_DESIGN.md): `nido-snapshot enable`, hook APT `pre-upgrade`, rollback từ Live USB `subvolid=5`, giữ nguyên `@home`, boot qua GRUB/UEFI, và `post-rollback-apt-check --apply` trước khi `apt upgrade` lại.
