# Thiết kế Thử nghiệm Snapshot & Rollback Btrfs trên NidoOS (Pilot VM Mới — `amd64` + `arm64`)

> **Trạng thái hiện tại:** **Thử nghiệm (Opt-in Pilot)** dành riêng cho **máy ảo cài mới (`amd64` và `arm64`)**.
> - Các bản cài `ext4` hiện tại **được giữ nguyên 100%**, không ép chuyển đổi hệ thống tệp.
> - Trên `ext4`, Live ISO, hoặc máy chưa bật `ENABLED=1` trong `/etc/ubuntu-nido/snapshot.conf`, công cụ [`nido-snapshot`](../packages/nido-desktop-settings/files/usr/bin/nido-snapshot) và hook APT [`80-nidoos-btrfs-snapshot`](../packages/nido-desktop-settings/files/etc/apt/apt.conf.d/80-nidoos-btrfs-snapshot) thoát êm dưới dạng **no-op an toàn**.
> - **Lưu ý trung thực:** Snapshot Btrfs trên **cùng ổ đĩa vật lý** **KHÔNG** thay thế sao lưu ngoài ([`nido-recovery backup`](./RECOVERY_GUIDE.md)) khi ổ cứng hỏng vật lý, mất điện làm lỗi metadata hoặc phân vùng EFI/GPT bị ghi đè. Chưa được phép khẳng định "rollback hoàn chỉnh" cho đến khi kiểm thử xong cả luồng **GRUB/UEFI + kernel + initramfs + APT** trên VM thật cho cả `amd64` và `arm64`.

---

## 1. Bố cục Subvolume chuẩn cho Pilot Btrfs

Áp dụng khi cài mới trên VM thử nghiệm (`amd64` UEFI hoặc `arm64` UEFI). Không dùng bố cục Btrfs phẳng (chỉ có 1 subvolume `/` chứa luôn `/home`).

| Subvolume / Phân vùng | Điểm gắn (`Mountpoint`) | Tùy chọn gắn khuyến nghị | Được snapshot khi nâng cấp? | Hành vi khi Rollback `@` |
| --- | --- | --- | --- | --- |
| Phân vùng EFI (`vfat` / FAT32) | `/boot/efi` | `umask=0077` | **Không** (tệp nhị phân UEFI riêng) | Giữ nguyên trên EFI; kiểm tra lại khi phiên bản kernel/GRUB thay đổi |
| `@` | `/` | `subvol=@,compress=zstd:1,noatime,space_cache=v2` | **Có** (chụp `read-only` trước APT) | Bị thay thế bằng bản clone ghi được từ snapshot mục tiêu (`@` cũ đổi tên thành `@_broken_<ts>`) |
| `@home` | `/home` | `subvol=@home,compress=zstd:1,noatime,space_cache=v2` | **Không** (loại trừ hoàn toàn) | **Giữ nguyên 100%** tài liệu cá nhân, cấu hình người dùng, cơ sở dữ liệu ứng dụng |
| `@snapshots` | `/.snapshots` | `subvol=@snapshots,compress=zstd:1,noatime,space_cache=v2` | **Không** (chính là kho chứa snapshot) | **Giữ nguyên** để không mất lịch sử snapshot sau rollback |
| `@var_log` | `/var/log` | `subvol=@var_log,compress=zstd:1,noatime,space_cache=v2` | **Không** | **Giữ nguyên** nhật ký lỗi nâng cấp, `nido-snapshot.jsonl` và `nido-recovery` log để chẩn đoán |
| `@var_cache` | `/var/cache` | `subvol=@var_cache,compress=zstd:1,noatime,space_cache=v2` | **Không** | Tránh phình dung lượng snapshot vì cache gói `.deb`; cần `apt-get clean` sau rollback |

> **Cảnh báo nếu tách riêng `/boot` (`ext4`):** Nếu bộ cài tách `/boot` khỏi `@`, snapshot `@` không chứa ảnh kernel (`vmlinuz`) và `initrd.img`. Trong trường hợp kernel thay đổi giữa snapshot cũ và `@` hiện tại, [`nido-snapshot rollback-plan`](../packages/nido-desktop-settings/files/usr/bin/nido-snapshot) tự động gắn cờ `kernelDelta=true` / `separateBoot=true` để yêu cầu vào `chroot` chạy `update-initramfs -u && update-grub` sau khi xoay subvolume.

---

## 2. Ranh giới Rollback ↔ Dữ liệu người dùng & Hệ thống

| Thành phần | Thuộc subvolume | Bị quay lui khi rollback `@`? | Tác động thực tế & lưu ý an toàn |
| --- | --- | --- | --- |
| Gói hệ thống (`/usr`, `/lib`, `/var/lib/dpkg/status`) | `@` | **Có** | Quay về đúng tập gói, thư viện và trạng thái `dpkg` tại thời điểm chụp snapshot |
| Cấu hình hệ thống (`/etc`, dịch vụ `systemd`, cấu hình APT) | `@` | **Có** | Khôi phục `/etc`; nếu máy thuộc tổ chức có chính sách AI quản trị (`/etc/ubuntu-nido/managed-policy.json`), kiểm tra lại trạng thái policy sau boot |
| Tài liệu người dùng (`~/Documents`, `~/Desktop`, tệp cá nhân) | `@home` | **Không** | Giữ nguyên hoàn toàn công việc đã tạo sau thời điểm snapshot |
| Tài khoản & khóa cá nhân (`~/.ssh`, `~/.gnupg`, `~/.config`) | `@home` | **Không** | Không mất phiên đăng nhập/khóa cá nhân; lưu ý cấu hình AI của user không bị rollback nhưng gói/binary ở `/usr` và `/etc` vẫn tuân thủ Hợp đồng AI Policy hợp nhất |
| Dữ liệu/CSDL ứng dụng trong `$HOME` (`~/.local/share`, `NidoOffice`, `NidoBox`, `Geary` local cache) | `@home` | **Không** | Dữ liệu người dùng an toàn; nếu phiên bản ứng dụng ở `@` quay về bản cũ hơn cấu trúc DB mới ở `@home`, cần kiểm tra tương thích ngược trước khi mở |
| Cơ sở dữ liệu dịch vụ hệ thống (`/var/lib/*` ngoài `dpkg` nếu nằm trong `@`) | `@` | **Có** | Quay về trạng thái thời điểm snapshot; sao lưu ngoài trước nếu chạy dịch vụ server trên máy |
| Nhật ký hệ thống & khôi phục (`/var/log`) | `@var_log` | **Không** | Log `apt`, `dpkg` và `nido-snapshot.jsonl` còn nguyên để đối chiếu lỗi gây rollback |

**Nguyên tắc an toàn bắt buộc:** `nido-snapshot` **từ chối kích hoạt** (`enable`) hoặc tạo snapshot nếu phát hiện Btrfs phẳng (`/` không phải `@`, hoặc `/home` và `/.snapshots` chưa tách subvolume riêng).

---

## 3. Dự phòng dung lượng (`Headroom`), Giới hạn lưu & Xử lý khi thiếu chỗ

Btrfs dễ gặp trạng thái chỉ-đọc (`ENOSPC`) nếu phân bổ hết block trống hoặc metadata chunks khi giữ quá nhiều snapshot delta. Thiết kế đặt các chốt chặn cứng:

1. **Ngưỡng dự phòng mặc định:**
   - `MIN_FREE_PERCENT=20` (sàn cứng tối thiểu cho phép trong cấu hình: **`10%`**) **VÀ**
   - `MIN_FREE_GIB=4` (sàn cứng tối thiểu cho phép: **`1.0 GiB`**).
   - Hệ thống chỉ cho phép tạo snapshot mới khi thỏa đồng thời **cả hai** điều kiện `freePercent >= MIN_FREE_PERCENT` và `freeGiB >= MIN_FREE_GIB`.
2. **Giới hạn số lượng snapshot (`Retention`):**
   - `MAX_SNAPSHOTS=5` (dành cho snapshot tự động `pre-upgrade`, kẹp an toàn `1..50`). Khi sắp đạt ngưỡng và headroom đủ, `nido-snapshot create` chỉ giữ các bản mới nhất và xoay vòng bản `pre-upgrade` cũ nhất trước khi tạo bản mới.
   - `MAX_MANUAL_SNAPSHOTS=3` (dành cho snapshot thủ công `manual` / có nhãn `--pinned`). Snapshot `pinned` **không bao giờ bị xóa tự động** bởi luồng `pre-upgrade`.
   - Tuyệt đối không dùng Btrfs `qgroups` mặc định trong giai đoạn pilot vì chi phí hiệu năng metadata khi nâng cấp gói lớn.
3. **Ứng xử khi sắp hết dung lượng (`skipped_low_space`):**
   - **Không xóa nhầm snapshot hiện có** nếu sau đó vẫn không đạt headroom (tránh mất cả snapshot cũ lẫn không tạo được bản mới).
   - Ở chế độ mặc định (`APT_HOOK_STRICT=0`), hook [`nido-apt-pre-snapshot`](../packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-apt-pre-snapshot) ghi cảnh báo rõ ràng vào log/stderr và trả mã thoát `0` để **không chặn các bản vá bảo mật khẩn cấp của `apt`**.
   - Quản trị viên cần kiểm soát chặt có thể đặt `APT_HOOK_STRICT=1` trong `/etc/ubuntu-nido/snapshot.conf` để dừng nâng cấp APT khi không thể tạo snapshot.

---

## 4. Quy trình Cứu hộ & Khôi phục từ Snapshot (Live USB / Rescue)

Vì không được ghi đè lên subvolume `@` đang gắn sống ở `/`, thao tác `rollback-apply` thực hiện từ **Live USB NidoOS (`amd64` hoặc `arm64`)** hoặc môi trường cứu hộ ngoài:

```bash
# 1. Xem thông tin snapshot và phát hiện lệch kernel / kiến trúc / phân vùng /boot:
nido-snapshot rollback-plan --id <SNAPSHOT_ID> --json

# 2. Boot Live USB (cùng kiến trúc amd64 hoặc arm64), gắn top-level Btrfs volume (subvolid=5):
sudo mkdir -p /mnt/btrfs-top
sudo mount -o subvolid=5 /dev/<btrfs-root-partition> /mnt/btrfs-top

# 3. Chạy thử (dry-run) rồi áp dụng hoán đổi an toàn:
sudo nido-snapshot rollback-apply --id <SNAPSHOT_ID> --top-level-mount /mnt/btrfs-top --dry-run --json
sudo nido-snapshot rollback-apply --id <SNAPSHOT_ID> --top-level-mount /mnt/btrfs-top --yes --json
```

Cơ chế nguyên tử trong `rollback-apply`:
- **Xác minh tiền điều kiện (`verify_rollback_top_level_mount`) trước cả `--dry-run`:** xác nhận `--top-level-mount` thật sự được gắn `btrfs` ở `subvolid=5` (`subvol=/`), từ chối nếu `/` đang chạy từ cùng Btrfs `@` (yêu cầu môi trường cứu hộ Live USB), đối chiếu `fsUuid` của filesystem nếu đã lưu trong snapshot, và xác nhận `@`, `@home`, `@snapshots`, lẫn snapshot đích đều là Btrfs subvolume hợp lệ.
- Kiểm tra chéo kiến trúc (`snapshotArch == hostArch`), từ chối path traversal hoặc thao tác nhầm `--top-level-mount /`.
- Đổi tên `/mnt/btrfs-top/@` hiện tại thành `@_broken_<YYYYMMDDTHHMMSSZ>` để giữ làm bằng chứng khẩn cấp.
- Chạy `btrfs subvolume snapshot /mnt/btrfs-top/@snapshots/<ID>/snapshot /mnt/btrfs-top/@` (tạo bản ghi được mới cho `@`).
- **Tự hồi phục khi lỗi:** Nếu lệnh `btrfs subvolume snapshot` thất bại (kể cả lỗi giữa chừng đã tạo `@` dở), công cụ dọn `@` dở bằng `btrfs subvolume delete` (không bao giờ dùng xóa cây đệ quy thô trên subvolume; nếu xóa không được sẽ đổi tên sang `@_failed_clone_<ts>`) rồi **tự động đổi tên `@_broken_<ts>` quay lại thành `@`** để máy không bao giờ bị mất thư mục gốc.
- Ghi dấu `/var/lib/nido-recovery/post-rollback-state.json` (`aptReconciled: false`) bên trong `@` mới phục vụ đối soát sau khi khởi động lại.
- Nếu `rollback-plan` báo lệch phiên bản kernel hoặc có `/boot` tách riêng, mount `@` mới + `/boot` + `/boot/efi`, vào `chroot` chạy `update-initramfs -u && update-grub` trước khi `umount` và `reboot`.

---

## 5. Liên kết Snapshot ↔ APT & Nâng cấp lại sau Rollback

Khi quay lui về một snapshot cũ hơn vài ngày/tuần, trạng thái gói và danh sách kho trên đĩa dễ gặp 4 vấn đề sau:
1. **`Valid-Until` trong `/var/lib/apt/lists/*InRelease` đã hết hạn:** Khi `apt-get update` hoặc cài thêm gói, APT có thể báo lỗi chữ ký/hết hạn do metadata cũ trong snapshot.
2. **Đứt gãy giữa `@var_cache` (ngoài snapshot) và `/var/lib/dpkg/status` (trong snapshot):** Cache gói `.deb` ở `/var/cache/apt/archives` thuộc phiên bản mới hơn hoặc đang tải dở.
3. **Thiếu mô-đun kernel (`/lib/modules/$(uname -r)`):** Xảy ra nếu `/boot` tách riêng nhưng kernel trong `@` thuộc bản cũ hơn.
4. **Quy tắc Mirror hai kiến trúc:** `arm64` **bắt buộc** giữ `ports.ubuntu.com/ubuntu-ports`; `amd64` **không bao giờ** ghi đè `security.ubuntu.com`.

**Bước bắt buộc ngay sau khi khởi động lại từ bản rollback:**

```bash
# Kiểm tra Valid-Until, mirror policy, /lib/modules và trạng thái dpkg:
sudo nido-snapshot post-rollback-apt-check --json

# Làm sạch cache & danh sách partial cũ, đồng bộ lại APT index và kiểm tra lại hệ thống:
sudo nido-snapshot post-rollback-apt-check --apply --json
sudo nido-doctor --json
```

Lệnh `--apply` thực hiện tuần tự: xóa tệp dở trong `/var/lib/apt/lists/partial/`, chạy `apt-get clean`, chạy `apt-get update` để làm mới chữ ký & `Valid-Until`, chạy `dpkg --audit`, kiểm tra `mirrorPolicy` theo kiến trúc máy, và chỉ đánh dấu `aptReconciled: true` khi tất cả kiểm tra đạt sạch. Sau khi hoàn tất và đã xác minh hệ thống ổn định, người dùng có thể giải phóng `@_broken_<ts>` thủ công sau khi chắc chắn không còn cần lấy thêm tệp hệ thống nào từ trạng thái lỗi.

---

## 6. Quy trình Kiểm thử Pilot trên VM thật (`amd64` + `arm64`)

> Mục tiêu cho bước thử nghiệm trên VM: chỉ chuyển ô `VM thật` trong [`BASELINE_AUDIT_MATRIX.md`](./BASELINE_AUDIT_MATRIX.md) từ `Pending` sang `Verified` khi **tất cả** 6 bước dưới đây chạy đạt trên **cả VM `amd64` và VM `arm64`**.

1. **Cài mới VM với Btrfs subvolumes chuẩn:** Kiểm tra `nido-snapshot status --json` trả về `supported: true`, `homeSeparateSubvol: true`, `snapshotsSeparateSubvol: true`, `enabled: false`.
2. **Kích hoạt Opt-in:** Sao chép/bật cấu hình qua `sudo nido-snapshot enable --yes` và tạo 1 snapshot mốc `sudo nido-snapshot create --reason manual --label vm-gold --pinned`.
3. **Tạo dữ liệu người dùng & kiểm tra hook APT:** Tạo tệp thử nghiệm trong `~/Documents/verify-keep.txt`, chạy `sudo apt-get update && sudo apt-get install -y <test-pkg>` để xác nhận [`80-nidoos-btrfs-snapshot`](../packages/nido-desktop-settings/files/etc/apt/apt.conf.d/80-nidoos-btrfs-snapshot) tự tạo 1 snapshot `pre-upgrade` trước khi giải nén gói.
4. **Cố tình làm lỗi hệ thống (`@`) + giữ tài liệu ở `@home`:** Ví dụ gỡ/làm sai cấu hình không lõi trong `/etc` hoặc nâng cấp kernel/gói thử rồi ghi thêm `~/Documents/after-snap.txt`.
5. **Boot Live USB & chạy Rollback:** Thực hiện mục 4 (`rollback-plan` -> `rollback-apply` từ `subvolid=5`), kiểm tra GRUB/UEFI boot vào được desktop/TTY, `/etc` quay lại trạng thái mốc, và **cả hai tệp** `verify-keep.txt` lẫn `after-snap.txt` trong `@home` vẫn còn nguyên vẹn.
6. **Kiểm tra APT sau Rollback & Giới hạn dung lượng:** Chạy `sudo nido-snapshot post-rollback-apt-check --apply --json`, chạy `sudo apt-get upgrade`, kiểm tra tiếp ngưỡng giữ chỗ (`< 20%` hoặc `< 4 GiB` -> `skipped_low_space` nhưng APT không gãy), và đối chiếu sao lưu ngoài `nido-recovery backup --verify`.
