# NidoOS Dual-Arch Baseline & Audit Matrix (`amd64` + `arm64`)

**Collector Script:** [`scripts/nido-baseline-collect.sh`](../scripts/nido-baseline-collect.sh)
**Goal:** Đo đạc, quan sát và ghi nhận trung thực trạng thái NidoOS trên cả **2 kiến trúc chính thức (`arm64` và `amd64`)**, phân tách rạch ròi giữa **mã nguồn/CI**, **container Linux**, **VM thật**, và **phần cứng thật**.

---

## 1. Bảng trạng thái năng lực theo 4 tầng kiểm chứng

> **Quy tắc trung thực:** Không dùng kết quả đọc mã hay chạy container để đánh dấu `Verified` cho VM hay phần cứng thật. Ô nào chưa chạy trực tiếp trên mục tiêu đó phải giữ là `Pending`.

| Nhóm năng lực | Kiến trúc | Cơ chế trong Repo / `make check` | Linux Container (`ubuntu:24.04`) | VM thật (`VMware/QEMU`) | Phần cứng thật (Bare-metal) |
| --- | --- | --- | --- | --- | --- |
| Bảo vệ gói cốt lõi (11 `required-core`, không hạ cấp Office/NidoBox) | `arm64` | **Verified** (`validate_core_protection.py`, 16 gói) | **Verified** (`test_core_protection_lifecycle.sh`, 5/5) | **Partial** (`dpkg-query` 11/11 gói lõi có mặt; `apt-get -s remove nido-hub` bị chặn bởi phụ thuộc lõi; thử nâng cấp thật Pending) | Pending |
| Bảo vệ gói cốt lõi (11 `required-core`, không hạ cấp Office/NidoBox) | `amd64` | **Verified** (`validate_core_protection.py`, parity 2 arch) | **Verified** (`test_core_protection_lifecycle.sh`, 5/5) | Pending | Pending |
| Chính sách APT mirror (`arm64` giữ `ports.ubuntu.com`; `amd64` giữ `security.ubuntu.com`) | `arm64` / `amd64` | **Verified** (`test_apt_mirror_guard.py`, `ensure-apt-mirrors`, `nido-doctor`, `nido-snapshot` từng stanza, báo lỗi chỉ-đọc không nuốt lỗi, `nido-baseline-collect.sh`) | **Verified** (`arm64` & `amd64` trên `ubuntu:24.04`: kiểm tra lỗi chỉ-đọc ghi status JSON, phát hiện lỗi trước khi vá, tự phục hồi qua `postinst`, `policyCompliant=true`, `apt-get update` thật đạt) | `arm64`: **Verified nâng cấp trên VM 30/11 (`nido-hub 0.3.10`, `nido-desktop-settings 0.2.48`: tự sửa `ubuntu.sources`, `apt-get update` 48,1 MB, giữ qua reboot; cài mới từ ISO `arm64` Pending)**; `amd64`: Pending | Pending |
| Hợp đồng AI Policy thống nhất (Hub + Gateway + Host Bridge + Live transition) | `arm64` / `amd64` | **Verified** (`test_ai_policy_parity.py`, 14 fixtures + live) | **Verified** (`arm64` & `amd64`, user `nobody` + `chmod 000` + `.deb`) | `arm64`: **Verified** (`test_ai_policy_parity.py` với Node `v22.22.1`, Python & Host Bridge); `amd64`: Pending | Pending |
| Nido Recovery gọn nhẹ (Kiểm tra 4 nhóm, chặn sửa gói lõi, sao lưu theo luồng & `--encrypt-all`, pre-flight không ghi đè một phần, cứu hộ không cần Hub) | `arm64` / `amd64` | **Verified** (`nido-recovery --self-test`, `test_recovery_e2e.py` 12 MiB stream + `--encrypt-all` + pre-flight + conflict modes, `nido-hub self_test`) | **Verified** (`arm64` & `amd64` user `nobody` + OpenSSL 3.x: sao lưu luồng 8 MiB `--encrypt-all`, pre-flight giữ nguyên tệp gốc khi blob lỗi, khôi phục theo luồng SHA-256 đạt) | `arm64`: **Verified CLI/E2E trên VM (`12 MiB` streaming + `--encrypt-all` + OpenSSL `3.5.5` + pre-flight zero-overwrite + `diagnose 18 pass / 1 warn`; GTK4 UI & Live USB chroot Pending)**; `amd64`: Pending | Pending |
| Thử nghiệm Btrfs Snapshot & Rollback Pilot (Opt-in trên VM mới, giữ nguyên `ext4`, APT hook an toàn, xác minh `subvolid=5` + UUID + từ chối root sống, `btrfs subvolume delete`) | `arm64` / `amd64` | **Verified** (`nido-snapshot --self-test`, `test_btrfs_snapshot_pilot.py` gồm cả từ chối root sống/`fsUuid` và dọn clone lỗi không dùng `rmtree`) | **Verified** (`arm64` & `amd64`: no-op hook khi `apt-get` chạy thật + mock CLI/hook E2E; kernel host container không bật module `btrfs`) | `arm64`: **Verified no-op `ext4` + CLI/E2E** (`modinfo btrfs` sẵn sàng, chưa cài `btrfs-progs`; Btrfs subvolume thật, GRUB & rollback reboot Pending); `amd64`: Pending | Pending |
| Tách lớp Nido Core & Nido Suite đa nền tảng (`NidoCoreEngine` độc lập không chứa `app.py`/GTK4, `export_nido_core_bundle.py` chạy `python3 -I`, `core_api.py` JSON `apiVersion: 1`, `PlatformAdapter` 3 OS, AST guard & `windows-dpapi`) | `arm64` / `amd64` | **Verified** (`export_nido_core_bundle.py --self-test`, `core_api.py --self-test`, `test_cross_platform_core.py`, `nido-hub self_test` trên `.deb` Stage-1) | **Verified** (`arm64` & `amd64`, `root` & `nobody`: `.deb` Stage-1 `nido-hub --self-test` vi/en, `core_api.py`, `export_nido_core_bundle.py` dưới `python3 -I` & `test_cross_platform_core.py`) | `arm64`: **Verified** (`core_api.py`, `app.py --self-test` vi/en, `python3 -I` bundle & `test_cross_platform_core.py`); `amd64` & ứng dụng native macOS/Windows: Pending | Pending |
| Hệ thống khởi động `systemd-analyze`, Idle RAM @ T+60s, PSS/RSS | `arm64` / `amd64` | Không áp dụng | Collector verified (`baseline.json`/`.md`, no systemd in container) | `arm64`: **Measured (`N=1` TTY)**: `7.299s` boot, `1615.9 / 5896.0 MiB` RAM (`N=3` desktop cold-boot Pending); `amd64`: Pending | Pending |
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

---

## 4. Kết quả đo thực tế trên VM `arm64` (Ảnh VM cài sẵn 2026-11-30, đo ngày 2026-12-06)

> Phiên đo được thực hiện qua SSH TTY không phá hủy hệ thống (`N = 1`, VM được tắt mềm sạch sau khi đo). Đây là ảnh cài cũ trước khi hợp nhất các bản nâng cấp ISO mới nhất, giúp ghi nhận cả tình trạng thực tế lẫn các điểm cần khắc phục trên ảnh cài.

- **Môi trường khách:** `NidoOS 0.2.1 LTS` (`resolute`), kernel `7.0.0-44-generic` (`aarch64`), ảo hóa `vmware`, 4 vCPU, RAM `5896.0 MiB`, ZRAM `2947.5 MiB` (`zstd`).
- **Khởi động (`systemd-analyze`):** `182ms` kernel + `1.388s` initrd + `5.728s` userspace = **`7.299s`**, `0` systemd unit lỗi (System + User).
- **Bộ nhớ & Lưu trữ (phiên TTY):** `1615.9 MiB` used / `4280.1 MiB` available; đĩa gốc `/` `ext4` dùng `14509.9 MiB / 19046.2 MiB` (`76.2%`); `1785` gói APT (`16` gói `nido-*`), `8` snap nền tảng (`bare`, `core24`, `gnome-46-2404`, `gtk-common-themes`, `mesa-2404`, `prompting-client`, `snapd`).
- **Phát hiện thực tế trên VM cần lưu ý:**
  1. **APT Mirror (`policyCompliant: false` trên ảnh cũ 30/11 → đã vá 4 lớp trong repo):** Tệp `/etc/apt/sources.list.d/ubuntu.sources` trên bản VM cài ngày 2026-11-30 chứa `http://archive.ubuntu.com/ubuntu/` và `http://security.ubuntu.com/ubuntu/` thay vì `ports.ubuntu.com/ubuntu-ports` chuẩn `arm64` (trong khi `nido-doctor` trước đó chỉ kiểm tra tệp PackageKit/cdrom nên báo `PASS` giả). Đã triển khai cơ chế phòng thủ 4 lớp: (a) helper `/usr/libexec/ubuntu-nido/ensure-apt-mirrors` (`--check`/`--fix`), (b) tự phục hồi khi cài/nâng cấp `nido-desktop-settings` (`DEBIAN/postinst`) và khởi động lần đầu (`native-first-cleanup`), (c) chuẩn hóa & kiểm tra trong `iso-builder/scripts/customize.sh` + `repack.sh`, và (d) nâng cấp `nido-doctor` (`APT & PackageKit`) + sửa kiểm tra từng stanza trên `nido-snapshot` (`ubuntu:24.04` container `arm64` + `amd64` đã kiểm chứng phát hiện lỗi trước khi vá, tự sửa qua `postinst`, và `apt-get update` thật thành công; kiểm chứng lại trực tiếp trên VM/ISO `arm64` mới giữ `Pending`).
  2. **Trạng thái gói & AI trên VM cũ:** Gói tùy chọn `nidoagent-desktop` (`1.4.214-2`) ở trạng thái `iF` (cài dở), và `nido-doctor` báo `18 PASS / 1 WARN` (đã đăng nhập Nido Account nhưng token `nidoai-gateway` chưa đồng bộ trước khi khởi động lại gateway).
  3. **Hỗ trợ nhân Btrfs cho Giai đoạn 3:** Kernel `7.0.0-44-generic` **có sẵn mô-đun `btrfs`** (`modinfo btrfs` đạt), nhưng ảnh hiện tại chưa cài sẵn gói userspace `btrfs-progs` (đúng như thiết kế `Suggests: btrfs-progs`), và `nido-snapshot status --json` nhận diện an toàn `ext4Untouched=true`.
- **Kiểm thử không phá hủy chạy trực tiếp trên VM `arm64` (từ gói `.deb` mới giải nén tạm):**
  - `test_ai_policy_parity.py` (Node `v22.22.1`, Python, Host Bridge): đạt 14 fixtures + `chmod 000` + 6 trạng thái gateway sống.
  - `nido-recovery diagnose`, `repair-plan`, `--self-test` và `test_recovery_e2e.py`: đạt (`diagnose` trả về `18 passed / 1 warning / 0 errors`).
  - `nido-snapshot status`, `--self-test` và `test_btrfs_snapshot_pilot.py`: đạt (`ext4` giữ nguyên không chạm tới).
  - `core_api.py --self-test`, `app.py --self-test` (`vi`/`en`), `export_nido_core_bundle.py --self-test` (`python3 -I`) và `test_cross_platform_core.py`: đạt.

### 4.2 Kiểm chứng nâng cấp bản vá APT Mirror & Recovery mới trên VM `arm64` (2026-12-06)

> Chạy trực tiếp trên ảnh VM cài ngày `2026-11-30T05:46:02Z` (`NidoOS 0.2.1 LTS`, `resolute`, kernel `7.0.0-44-generic`, `aarch64`, OpenSSL `3.5.5`), có snapshot VMware `pre-mirror-patch-20261206` trước khi nâng cấp và đã tắt mềm sạch (`Total running VMs: 0`) sau khi thu thập xong bằng chứng.

- **Gói đã cài nâng cấp & SHA-256 khớp tuyệt đối:**
  - `nido-hub_0.3.10_all.deb` (`0.3.9` -> `0.3.10`, `ii`, SHA-256 `a242e91516d547befa316e497a5163cd3854847e76db800f9a1c1441871596c0`).
  - `nido-desktop-settings_0.2.48_all.deb` (`0.2.46` -> `0.2.48`, `ii`, SHA-256 `8878d6b9e70ff9d803d45979003a68f2b6b483df032d4bf36bde80c173309d2c`).
  - Giữ nguyên hiện trạng các gói còn lại trên ảnh VM (`nido-desktop 0.2.56` `ii`; gói tùy chọn cũ `nidoagent-desktop 1.4.214-2` giữ nguyên `iF`).
- **Diễn biến trước vá -> sau vá -> sau reboot:**
  1. **Trước vá (`boot_id` `d6ddafef-28f9-45d3-9adc-3dfa5e5a02cc`):** `nido-doctor` `0.2.46` báo `PASS` giả cho `APT & PackageKit`; bản mới chạy không cần root phát hiện ngay `FAIL` (`archive.ubuntu.com/ubuntu/` + `security.ubuntu.com/ubuntu/`). Ghi nhận `sudo apt-get update` trước vá cho thấy thượng nguồn Ubuntu `26.04` (`resolute`) có phục vụ chỉ mục `arm64` (`8.192 kB` / `15s`), nhưng chính sách NidoOS giữ cố định `arm64` ở `ports.ubuntu.com/ubuntu-ports` cho cả `24.04` và `26.04`.
  2. **Khi nâng cấp (`sudo dpkg -i`):** `postinst` tự động chuyển `/etc/apt/sources.list.d/ubuntu.sources` sang `http://ports.ubuntu.com/ubuntu-ports/`, ghi `/var/lib/ubuntu-nido/apt-mirror-fix-status.json` (`"ok": true`, `checkedAtUtc`: `2026-12-06T12:26:25Z`), và `sudo apt-get update` ngay sau nâng cấp tải trọn vẹn `48,1 MB` (`113` mục từ `ports.ubuntu.com`, `packages.mozilla.org`, `brave-browser-apt-release.s3.brave.com`, `apt.nido-holdings.com`, thoát `0`).
  3. **Sau reboot (`boot_id` mới `080db403-0080-460f-bced-76e24f9734af`, `systemd-analyze`: `7.232s`, `0` unit lỗi):** `ubuntu.sources` giữ nguyên `http://ports.ubuntu.com/ubuntu-ports/`, `ensure-apt-mirrors --check` thoát `0`, `nido-doctor --json --skip-self-tests` đạt `18 PASS / 1 WARN / 0 FAIL` (`APT & PackageKit: PASS ... mirrors ok`, `Package Integrity: PASS` `133 files across 13 manifests`), `nido-recovery diagnose` đạt `18 passed / 1 warning / 0 errors`, `apt-cache policy bash` trỏ `http://ports.ubuntu.com/ubuntu-ports resolute/main arm64`, và `nido-baseline-collect.sh` ghi nhận `policyCompliant: true` (`violations: []`). (Chưa chạy lại thêm một lần `sudo apt-get update` thứ hai sau reboot do `sudo` yêu cầu mật khẩu tương tác.)
- **Kiểm chứng bổ sung trên VM thật (`ubuntu 26.04`, `OpenSSL 3.5.5`):**
  - Test quyền chỉ-đọc `ensure-apt-mirrors` (`chmod 0555`): thoát `1`, ghi `errors` (`Permission denied`) vào JSON trạng thái.
  - `nido-recovery --self-test` + sao lưu luồng **12 MiB** (`--encrypt-all`) + `backup-verify` + pre-flight hỏng blob cuối (`writtenFiles == 0`, giữ nguyên tệp gốc) + khôi phục `--conflict-mode new-dir` khớp SHA-256: đạt.
  - `nido-snapshot --self-test` & `status --json` (`ext4Untouched: true`), và `nido-hub --self-test` (`vi`/`en`): đạt.
- **Phạm vi còn `Pending` chưa kết luận thay:** Cài mới từ ảnh ISO `arm64` cập nhật, toàn bộ quy trình trên VM `amd64` sạch, thử nghiệm Btrfs subvolume + rollback thật trên VM mới, đo desktop cold-boot `N=3`, kiểm thử tương tác GNOME/SenBoard/GTK4 UI, phần cứng thật (bare-metal), và ứng dụng native Windows/macOS.
