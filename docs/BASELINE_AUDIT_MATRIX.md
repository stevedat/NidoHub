# NidoOS Dual-Arch Baseline & Audit Matrix (`amd64` + `arm64`)

**Collector Script:** [`scripts/nido-baseline-collect.sh`](../scripts/nido-baseline-collect.sh)
**Goal:** Đo đạc, quan sát và ghi nhận trung thực trạng thái NidoOS trên cả **2 kiến trúc chính thức (`arm64` và `amd64`)**, phân tách rạch ròi giữa **mã nguồn/CI**, **container Linux**, **VM thật**, và **phần cứng thật**.

---

## 1. Bảng trạng thái năng lực theo 4 tầng kiểm chứng

> **Quy tắc trung thực:** Không dùng kết quả đọc mã hay chạy container để đánh dấu `Verified` cho VM hay phần cứng thật. Ô nào chưa chạy trực tiếp trên mục tiêu đó phải giữ là `Pending`.

| Nhóm năng lực | Kiến trúc | Cơ chế trong Repo / `make check` | Linux Container (`ubuntu:24.04`) | VM thật (`VMware/QEMU`) | Phần cứng thật (Bare-metal) |
| --- | --- | --- | --- | --- | --- |
| Bảo vệ gói cốt lõi (11 `required-core`, không hạ cấp Office/NidoBox) | `arm64` | **Verified** (`validate_core_protection.py`, 16 gói) | **Verified** (`test_core_protection_lifecycle.sh`, 5/5) | **Partial** (`dpkg-query` 11/11 gói lõi có mặt; `apt-get -s remove nido-hub` bị chặn bởi phụ thuộc lõi; thử nâng cấp thật Pending) | Pending |
| Bảo vệ gói cốt lõi (11 `required-core`, không hạ cấp Office/NidoBox) | `amd64` | **Verified** (`validate_core_protection.py`, parity 2 arch) | **Verified** (`test_core_protection_lifecycle.sh`, 5/5) | **Partial** (QEMU `amd64`: 4/4 gói cài đặt có `Protected: yes`, `apt-get -s remove nido-hub` bị chặn `rc=100`, `validate_core_protection.py` đạt 16/16; hệ Desktop 11/11 & nâng cấp thật Pending) | Pending |
| Chính sách APT mirror (`arm64` giữ `ports.ubuntu.com`; `amd64` giữ `security.ubuntu.com`) | `arm64` / `amd64` | **Verified** (`test_apt_mirror_guard.py`, `ensure-apt-mirrors`, `nido-doctor`, `nido-snapshot` từng stanza, báo lỗi chỉ-đọc không nuốt lỗi, `nido-baseline-collect.sh`) | **Verified** (`arm64` & `amd64` trên `ubuntu:24.04`: kiểm tra lỗi chỉ-đọc ghi status JSON, phát hiện lỗi trước khi vá, tự phục hồi qua `postinst`, `policyCompliant=true`, `apt-get update` thật đạt) | `arm64`: **Verified nâng cấp trên VM 30/11** (§4.2); `amd64`: **Verified QEMU `resolute` VM 06/12 (`postinst` giữ `mirror.bizflycloud.vn` ở stanza 1 & tự sửa stanza `-security` về `security.ubuntu.com`, giữ nguyên vendor ngoài, kiểm tra chỉ-đọc `RO_RC=1`, `apt-get update` 33,6 MB & giữ qua reboot; cài mới từ ISO Desktop `amd64` Pending)** | Pending |
| Hợp đồng AI Policy thống nhất (Hub + Gateway + Host Bridge + Live transition) | `arm64` / `amd64` | **Verified** (`test_ai_policy_parity.py`, 14 fixtures + live) | **Verified** (`arm64` & `amd64`, user `nobody` + `chmod 000` + `.deb`) | `arm64`: **Verified** (`test_ai_policy_parity.py` với Node `v22.22.1`, Python & Host Bridge); `amd64`: **Verified** (QEMU `resolute`, Node `v22.22.1`, `test_ai_policy_parity.py` đạt 14 fixtures + live) | Pending |
| Nido Recovery gọn nhẹ (Kiểm tra 4 nhóm, chặn sửa gói lõi, sao lưu theo luồng & `--encrypt-all`, pre-flight không ghi đè một phần, cứu hộ không cần Hub) | `arm64` / `amd64` | **Verified** (`nido-recovery --self-test`, `test_recovery_e2e.py` 12 MiB stream + `--encrypt-all` + pre-flight + conflict modes, `nido-hub self_test`) | **Verified** (`arm64` & `amd64` user `nobody` + OpenSSL 3.x: sao lưu luồng 8 MiB `--encrypt-all`, pre-flight giữ nguyên tệp gốc khi blob lỗi, khôi phục theo luồng SHA-256 đạt) | `arm64`: **Verified CLI/E2E trên VM** (§4.2); `amd64`: **Verified CLI/E2E & loopback FAT32 (`vfat`) 64 MiB trên QEMU VM (`12 MiB` `--encrypt-all`, pre-flight zero-overwrite, `--conflict-mode` + cảnh báo `permissionsEnforced=false` trên `vfat`; GTK4 UI & Live USB chroot Pending)** | Pending |
| Thử nghiệm Btrfs Snapshot & Rollback Pilot (Opt-in trên VM mới, giữ nguyên `ext4`, APT hook an toàn, xác minh `subvolid=5` + UUID + từ chối root sống, `btrfs subvolume delete`) | `arm64` / `amd64` | **Verified** (`nido-snapshot --self-test`, `test_btrfs_snapshot_pilot.py` gồm cả từ chối root sống/`fsUuid` và dọn clone lỗi không dùng `rmtree`) | **Verified** (`arm64` & `amd64`: no-op hook khi `apt-get` chạy thật + mock CLI/hook E2E; kernel host container không bật module `btrfs`) | `arm64`: **Verified no-op `ext4` + Verified end-to-end 6 bước UEFI/GRUB2 Btrfs-root (`boot -> snapshot -> apt upgrade hook -> rescue subvolid=5 rollback-apply -> UEFI/GRUB2 reboot -> post-rollback-apt-check --apply`, mục §6)**; `amd64`: **Verified no-op `/` `ext4` + pilot Btrfs nhân thật trên `/dev/vdb` 8 GiB (`boot rollback qua GRUB/UEFI amd64` Pending)** | Pending |
| Tách lớp Nido Core & Nido Suite đa nền tảng (`NidoCoreEngine` độc lập không chứa `app.py`/GTK4, `export_nido_core_bundle.py` chạy `python3 -I`, `core_api.py` JSON `apiVersion: 1`, `PlatformAdapter` 3 OS, AST guard & `windows-dpapi`) | `arm64` / `amd64` | **Verified** (`export_nido_core_bundle.py --self-test`, `core_api.py --self-test`, `test_cross_platform_core.py`, `nido-hub self_test` trên `.deb` Stage-1) | **Verified** (`arm64` & `amd64`, `root` & `nobody`: `.deb` Stage-1 `nido-hub --self-test` vi/en, `core_api.py`, `export_nido_core_bundle.py` dưới `python3 -I` & `test_cross_platform_core.py`) | `arm64`: **Verified** (`core_api.py`, `app.py --self-test` vi/en, `python3 -I` bundle & `test_cross_platform_core.py`); `amd64`: **Verified** (QEMU `resolute`: `core_api.py`, `nido-hub --self-test` vi/en, `python3 -I` bundle & `test_cross_platform_core.py`; ứng dụng native macOS/Windows Pending) | Pending |
| Hệ thống khởi động `systemd-analyze`, Idle RAM @ T+60s, PSS/RSS | `arm64` / `amd64` | Không áp dụng | Collector verified (`baseline.json`/`.md`, no systemd in container) | `arm64`: **Measured (`N=1` TTY)**: `7.299s` boot, `1615.9 / 5896.0 MiB` RAM (`N=3` desktop cold-boot Pending); `amd64`: **Measured (`N=1` headless QEMU TCG server)**: `42.785s` boot, `439.6 / 1960.7 MiB` RAM (`N=3` desktop cold-boot Pending) | Pending |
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
   - [x] Chạy đủ 6 bước trong [`BTRFS_SNAPSHOT_DESIGN.md`](./BTRFS_SNAPSHOT_DESIGN.md) trên VM `arm64` (`resolute`, UEFI/GRUB2 Btrfs gốc, mục §6): `nido-snapshot enable`, hook APT `pre-upgrade`, rollback từ rescue `subvolid=5`, giữ nguyên `@home`, boot qua GRUB2/UEFI, và `post-rollback-apt-check --apply` trước khi `apt-get update` lại.
   - [ ] Lặp lại kiểm chứng boot rollback qua GRUB2/UEFI trên VM `amd64` cài mới (đĩa phụ `/dev/vdb` 8 GiB đã đạt; phần boot `/` Btrfs trên `amd64` và trên ISO Desktop vẫn `Pending`).

---

## 4. Kết quả đo thực tế trên VM `arm64` (Ảnh VM cài sẵn 2026-11-30, đo ngày 2026-12-06)

> Phiên đo được thực hiện qua SSH TTY không phá hủy hệ thống (`N = 1`, VM được tắt mềm sạch sau khi đo). Đây là ảnh cài cũ trước khi hợp nhất các bản nâng cấp ISO mới nhất, giúp ghi nhận cả tình trạng thực tế lẫn các điểm cần khắc phục trên ảnh cài.

- **Môi trường khách:** `NidoOS 0.2.1 LTS` (`resolute`), kernel `7.0.0-44-generic` (`aarch64`), ảo hóa `vmware`, 4 vCPU, RAM `5896.0 MiB`, ZRAM `2947.5 MiB` (`zstd`).
- **Khởi động (`systemd-analyze`):** `182ms` kernel + `1.388s` initrd + `5.728s` userspace = **`7.299s`**, `0` systemd unit lỗi (System + User).
- **Bộ nhớ & Lưu trữ (phiên TTY):** `1615.9 MiB` used / `4280.1 MiB` available; đĩa gốc `/` `ext4` dùng `14509.9 MiB / 19046.2 MiB` (`76.2%`); `1785` gói APT (`16` gói `nido-*`), `8` snap nền tảng (`bare`, `core24`, `gnome-46-2404`, `gtk-common-themes`, `mesa-2404`, `prompting-client`, `snapd`).
- **Phát hiện thực tế trên VM cần lưu ý:**
  1. **APT Mirror (`policyCompliant: false` trên ảnh cũ 30/11 → đã vá 4 lớp trong repo):** Tệp `/etc/apt/sources.list.d/ubuntu.sources` trên bản VM cài ngày 2026-11-30 chứa `http://archive.ubuntu.com/ubuntu/` và `http://security.ubuntu.com/ubuntu/` thay vì `ports.ubuntu.com/ubuntu-ports` chuẩn `arm64` (trong khi `nido-doctor` trước đó chỉ kiểm tra tệp PackageKit/cdrom nên báo `PASS` giả). Đã triển khai cơ chế phòng thủ 4 lớp: (a) helper `/usr/libexec/ubuntu-nido/ensure-apt-mirrors` (`--check`/`--fix`), (b) tự phục hồi khi cài/nâng cấp `nido-desktop-settings` (`DEBIAN/postinst`) và khởi động lần đầu (`native-first-cleanup`), (c) chuẩn hóa & kiểm tra trong `iso-builder/scripts/customize.sh` + `repack.sh`, và (d) nâng cấp `nido-doctor` (`APT & PackageKit`) + sửa kiểm tra từng stanza trên `nido-snapshot` (`ubuntu:24.04` container `arm64` + `amd64` đã kiểm chứng phát hiện lỗi trước khi vá, tự sửa qua `postinst`, và `apt-get update` thật thành công; nâng cấp trực tiếp trên VM `arm64` được kiểm chứng ở §4.2, còn cài mới từ ISO `arm64` giữ `Pending`).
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
- **Phạm vi còn `Pending` chưa kết luận thay:** Cài mới từ ảnh ISO `arm64` cập nhật, toàn bộ giao diện/cài ISO trên VM `amd64` (xem chi tiết phần VM headless QEMU `amd64` ở §5), boot rollback Btrfs qua GRUB/UEFI thật, đo desktop cold-boot `N=3`, kiểm thử tương tác GNOME/SenBoard/GTK4 UI, phần cứng thật (bare-metal), và ứng dụng native Windows/macOS.

---

## 5. Kiểm chứng trên VM `amd64` sạch (QEMU `x86_64` TCG, Ubuntu `26.04.1 LTS resolute`) + FAT32 & Btrfs `/dev/vdb` (2026-12-06)

> Chạy trên ảnh đám mây sạch chính thức `resolute-server-cloudimg-amd64.img` (SHA-256 `28e6cfe70a195c262710462f8047639f7948b48adcb4a3f1417fe1a53850ab6d`) qua **QEMU `11.1.3` (`qemu-system-x86_64`, TCG)** với 4 vCPU, RAM `1960.7 MiB`, kernel `7.0.0-44-generic` (`x86_64`), Python `3.14.4`, OpenSSL `3.5.5`, Node `v22.22.1`, `btrfs-progs v6.17.1`. Hệ điều hành gốc `/` dùng `ext4` trên `/dev/vda1` (`698` gói sau cài, `0` snap) và gắn thêm đĩa thưa 8 GiB `/dev/vdb` dành riêng cho pilot Btrfs. VM đã được tắt mềm sạch và xóa các tệp đĩa ảo tạm sau kiểm chứng.

- **4 gói `.deb` dựng từ cùng mã nguồn (`e86bf73`/`df92cde`, khác dấu thời gian đóng gói `ar`/`tar` so với bản chạy ở §4.2) & SHA-256 khớp tuyệt đối giữa host và VM:**
  - `nidoai-gateway_0.2.11_all.deb` (`ii`, `9260920e6e23748925014f0d050b2bc9423ef9054bb81d51569ab1a9e590f2a1`)
  - `nidoagent-cli_0.2.13_all.deb` (`ii`, `571ac8de3ea572c74c13e989cce53ed6d68c519241c54d634323125beec5b50c`)
  - `nido-hub_0.3.10_all.deb` (`ii`, `662911a99cc015efb55390cd07c37d885cd7348fc4bd2d821593ac6b5a80e3d7`)
  - `nido-desktop-settings_0.2.48_all.deb` (`ii`, `b4e1cb682ec2974ea4aa6a0a6020cf7c5ff3138861bfcb2dc43a12b2c22e63dc`)
- **Chính sách APT Mirror `amd64`, tự phục hồi & bền vững qua reboot:**
  1. Trước cài đặt, `mirror.bizflycloud.vn/ubuntu/dists/resolute/InRelease` phản hồi `HTTP 200 OK` (`135549` bytes). Cấy sẵn `ubuntu.sources` 2 stanza bị lỗi (`resolute` và `resolute-security` đều trỏ `https://mirror.bizflycloud.vn/ubuntu/`) cùng tệp vendor ngoài (`test-custom-vendor.sources`, SHA-256 `dffa698c125cc98cbe2ccc643366ea15b88be860010daf770eaa7f9761846129`).
  2. Khi chạy `sudo dpkg -i`, `postinst` tự động giữ stanza 1 ở `https://mirror.bizflycloud.vn/ubuntu/`, sửa stanza `resolute-security` về `http://security.ubuntu.com/ubuntu/`, giữ nguyên byte-từng-byte tệp vendor ngoài, và ghi `/var/lib/ubuntu-nido/apt-mirror-fix-status.json` (`"ok": true`, `arch: "amd64"`).
  3. `ensure-apt-mirrors --check --json`, `nido-doctor --skip-self-tests` (`APT & PackageKit: PASS ... mirrors ok`; `Package Integrity: PASS` `76 files across 4 manifests (signed=4)`), và `nido-snapshot check_apt_mirror_policy` (`compliant: true`, `violations: []`) đều đạt; kiểm thử quyền chỉ-đọc `chmod 0555` thoát `1` với `Permission denied` ghi vào JSON `errors`.
  4. `sudo apt-get update` lần 1 tải trọn vẹn **`33,6 MB` trong `16s`** (`mirror.bizflycloud.vn` + `security.ubuntu.com` + `apt.nido-holdings.com`, thoát `0`).
  5. **Sau `sudo reboot`** (`boot_id`: `b2f898b1-f99e-45c1-8073-d76a3bfe90d0` -> `b0f5f338-9128-442a-826e-06d593f1a2be`, `systemd-analyze`: **`42.785s`**, `0` unit lỗi, `439.6 / 1960.7 MiB` RAM): `ubuntu.sources` giữ nguyên sau reboot, `ensure-apt-mirrors --check`, `nido-doctor` (`APT & PackageKit: PASS`), `apt-cache policy bash`, `sudo apt-get update` lần 2 (`Hit` 4 suite + `apt.nido-holdings.com`, thoát `0`), và `nido-baseline-collect.sh` (`policyCompliant: true`, `violations: []`) đều đạt.
- **Bảo vệ gói lõi, AI Policy, Recovery (gồm loopback `FAT32`) & Nido Core (`Python 3.14.4`):**
  - 4/4 gói cài có `Protected: yes`, `apt-get -s remove nido-hub` bị chặn (`rc=100`), `validate_core_protection.py` và `test_ai_policy_parity.py` (Node `v22.22.1`) đều đạt.
  - `nido-recovery`: `--self-test`, `test_recovery_e2e.py`, sao lưu luồng **12 MiB** (`--encrypt-all`) + `backup-verify` + pre-flight blob cuối lỗi (`writtenFiles == 0`, giữ nguyên tệp gốc) + `--conflict-mode` (`error`/`new-dir`/`overwrite`) đều đạt.
  - **Ổ USB loopback `FAT32` (`vfat`, 64 MiB, `mkfs.fat 4.2`):** sao lưu thường báo đúng `"permissionsEnforced": false` kèm `permissionsWarning` hướng dẫn bật `--encrypt-all`; sao lưu `--encrypt-all` + `backup-verify` + `restore --verify` khớp `SHA-256`.
  - **Nido Core & bộ guard:** `core_api.py --self-test`, `nido-hub --self-test` (`vi_VN.UTF-8` & `en_US.UTF-8`), `export_nido_core_bundle.py --self-test` (`python3 -I`), `test_cross_platform_core.py`, và `test_apt_mirror_guard.py` (sau bản vá `_load_mod` đăng ký `sys.modules[name] = mod` cho `Python 3.14`) đều đạt.
- **Thử nghiệm Btrfs nhân Linux thật trên ổ phụ `/dev/vdb` (8 GiB, root `/` `ext4` giữ nguyên không chạm tới):**
  - `nido-snapshot status --json` trên `/` xác nhận `ext4Untouched: true`; `nido-snapshot --self-test` và `test_btrfs_snapshot_pilot.py` đạt.
  - Nạp mô-đun nhân `btrfs`, định dạng `/dev/vdb` (`UUID` `257ae8fe-249f-4504-85e3-bcd88c056e9a`), tạo subvolume `@`, `@home`, `@snapshots`, `@var_log`, `@var_cache`.
  - Chạy `enable --yes` và `create --reason pre-upgrade --label pilot-v1`: tạo thành công subvolume read-only `20261206T131408Z-pilot-v1` (ID `261`) với `fsUuid` khớp thực tế.
  - Kiểm chứng đủ **3 rào chắn từ chối (`exit 2`)**: (1) từ chối khi `@` đang là root sống (`live_root_active_use_rescue_environment`), (2) từ chối đích không phải `subvolid=5` đối chiếu `/proc/mounts`, (3) từ chối khi `fsUuid` sai (`fs_uuid_mismatch`).
  - Tháo các điểm gắn `/mnt/sim/*` để chỉ còn `/mnt/btrfs-top` (`subvolid=5`) trong `/proc/mounts` thật: chạy `rollback-apply --dry-run` và `rollback-apply --yes` (thoát `0`) — `@` mới (ID `262`, writable) khôi phục đúng trạng thái trước nâng cấp kèm `post-rollback-state.json` (`aptReconciled: false`), `@_broken_*` (ID `256`) giữ trạng thái lỗi, `@home` giữ nguyên dữ liệu sửa sau snapshot, và `@var_log/nido-snapshot.jsonl` ghi nhận `rollback-apply`.
  - Kiểm chứng phục hồi khi `btrfs subvolume snapshot` thất bại giữa chừng sau khi tạo subvolume đích: `nido-snapshot` tự dọn bằng `btrfs subvolume delete` (`usedSubvolumeDelete: true`, `movedAside: ""`), trả lại `@` gốc nguyên vẹn (`rollback_snapshot_clone_failed_reverted`).
- **Phạm vi còn `Pending` (không suy diễn từ VM đám mây không màn hình này):** Cài đặt từ ảnh **ISO Desktop `26.04`** đầy đủ (`amd64`/`arm64`), giao diện GNOME Wayland / Bottom Dock / App Grid / GTK4 NidoHub, bộ gõ **SenBoard**, đo cold-boot Desktop **`N=3`**, **rollback hệ thống Btrfs khởi động lại thật qua GRUB/UEFI trên `amd64`** (ở mục §5 là `/dev/vdb`, mục §6 là `arm64`), phần cứng thật (`bare-metal`), và ứng dụng native Windows/macOS.

## 6. Bằng chứng UEFI/GRUB2 Btrfs-Root VM Pilot (2026-12-06, `arm64` HVF)

Thử nghiệm khôi phục gốc Btrfs qua firmware UEFI + GRUB2 thật trên VM `qemu-system-aarch64 -accel hvf` với ảnh gốc `resolute-server-cloudimg-arm64.img` (SHA-256 `acb311a9343b123eab094ffd2bc21ba29dea96a39d40f24f0aff3feef1492a89`) và 4 gói `.deb` vừa build: `nido-desktop-settings_0.2.48_all.deb`, `nido-hub_0.3.10_all.deb`, `nidoagent-cli_0.2.13_all.deb`, `nidoai-gateway_0.2.11_all.deb`.

1. **Cấp phát & Cài GRUB2 UEFI trên bố cục Btrfs (`EFI_UUID=65BA-8774`, `BTRFS_UUID=cd6ad22c-ce66-4845-9c7c-3c730cb0c45e`):**
   - Phân vùng GPT với `@`, `@home`, `@snapshots`, `@var_log`, `@var_cache` (kernel `7.0.0-44-generic` trong `@/boot`, `initramfs` có module `btrfs`), cài GRUB2 EFI cho cả `/EFI/BOOT/` và `/EFI/ubuntu/` trỏ `search.fs_uuid cd6ad22c-ce66-4845-9c7c-3c730cb0c45e` tới `/@/boot/grub/grub.cfg` với `rootflags=subvol=@`.
2. **Khởi động thật lần 1 từ đĩa Btrfs (`boot_id=17dd430b-280f-4fa7-bf5b-fa0e670b00c4`, không gắn đĩa cứu hộ):**
   - `cmdline`: `BOOT_IMAGE=/@/boot/vmlinuz-7.0.0-44-generic root=UUID=cd6ad22c-ce66-4845-9c7c-3c730cb0c45e ro rootflags=subvol=@`.
   - `nido-snapshot status --json` báo `supported: true`, `ext4Untouched: false`, `layoutErrors: []`.
   - Chạy `nido-snapshot enable --yes`, tạo `SNAP_ID=20261206T135105Z-boot-pilot-v1`, ghi `/etc/nido-btrfs-boot-marker`=`state-v1-clean`.
   - Đột biến trạng thái: sửa marker thành `state-v2-broken-upgrade`, ghi `/home/nido/user-thesis.txt`=`v2-user-work-MUST-SURVIVE`, chạy `apt-get update && apt-get install -y tree` (hook `pre-upgrade` tự tạo thêm snapshot `20261206T135121Z-pre-upgrade`), xác minh `rollback-apply` từ chối root sống (`exit 2`, `LIVE_ROOT_REFUSED_OK`), và chạy `nido-recovery --self-test` + kiểm thử `--dry-run --encrypt-all` không tạo thư mục thừa (`PATCHED_ENCRYPT_ALL_NO_STRAY_DIR_OK`).
3. **Rollback ngoại tuyến từ VM cứu hộ trên `subvolid=5` (`/mnt/rescue-top`):**
   - `nido-snapshot rollback-apply --id 20261206T135105Z-boot-pilot-v1 --top-level-mount /mnt/rescue-top --dry-run --json` (`ok: true`) và `--yes --json` (`ok: true`): đổi `@` cũ (`ID 256`) thành `@_broken_20261206T135413Z`, clone snapshot vào `@` mới (`ID 263`), giữ nguyên `@home` (`ID 257`).
4. **Khởi động lại thật qua UEFI/GRUB2 vào `@` sau rollback (`boot_id=0915f603-c0d6-4e62-98f9-6129e5194ef1`):**
   - `findmnt`: `/` gắn `/dev/vda2[/@]` (`subvolid=263`), `/home` gắn `/dev/vda2[/@home]` (`subvolid=257`), `/.snapshots`, `/var/log`, `/var/cache`, `/boot/efi` đầy đủ.
   - `/etc/nido-btrfs-boot-marker` quay về `state-v1-clean`; `dpkg -s tree` không còn; `/home/nido/user-thesis.txt` vẫn là `v2-user-work-MUST-SURVIVE`.
   - `systemctl --failed`: `0` unit lỗi (`systemd-analyze`: `4.630s`).
   - `/var/lib/nido-recovery/post-rollback-state.json` chuyển từ `aptReconciled: false` sang `aptReconciled: true` sau `sudo /usr/bin/nido-snapshot post-rollback-apt-check --apply --json` (`reconciled: true`, `dpkgAuditOk: true`, `mirrorPolicy.compliant: true`), và `sudo apt-get update` trả mã thoát `0`.
