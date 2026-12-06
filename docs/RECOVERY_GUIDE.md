# Hướng dẫn Kiểm tra, Sửa chữa & Cứu hộ NidoOS (`amd64` + `arm64`)

Tài liệu này mô tả đầy đủ 3 đường khôi phục hệ thống NidoOS:
1. Từ **NidoHub** khi desktop vẫn hoạt động bình thường.
2. Từ **TTY / SSH / Recovery Mode** qua công cụ dòng lệnh độc lập [`nido-recovery`](../packages/nido-desktop-settings/files/usr/bin/nido-recovery) khi NidoHub hoặc GNOME không mở được.
3. Từ **Live USB NidoOS (`amd64` hoặc `arm64`)** bằng `chroot` khi hệ điều hành không boot được.

---

## 1. Từ NidoHub (Desktop đang mở được)

Mở **NidoHub → Cài đặt → Kiểm tra & khôi phục** (hoặc chạy `nidohub --page recovery` / mở `nidohub://recovery`):
- **Kiểm tra máy:** tách riêng **Đạt**, **Cảnh báo**, **Lỗi**, và **Chưa kiểm tra** (ví dụ các bước cần quyền root hoặc kết nối mạng sẽ không bị gộp nhầm là Đạt).
- **Sửa cài đặt ứng dụng:** chạy **Xem kế hoạch** trước (chỉ đọc), sau đó bấm **Sửa cài đặt** để xác nhận quản trị viên. Hệ thống tự động hủy nếu kế hoạch sửa làm gỡ bỏ bất kỳ gói cốt lõi nào trong [`CORE_PROTECTION_MANIFEST.md`](./CORE_PROTECTION_MANIFEST.md).
- **Tạo bản sao lưu & Thử khôi phục:** sao lưu chọn lọc `Documents`, `Desktop`, cấu hình NidoOS an toàn và danh sách ứng dụng ra ổ ngoài hoặc thư mục tùy chọn. Dữ liệu nhạy cảm (`.nidoai/.env.local`, `account-profile.json`) chỉ được đóng gói khi bạn chủ động bật tùy chọn kèm mật khẩu mã hóa riêng (`AES-256-CBC + HMAC-SHA256`).

---

## 2. Từ TTY / SSH / Recovery Mode (Độc lập với NidoHub)

Nhấn `Ctrl+Alt+F3` (hoặc chọn **Advanced options → Recovery Mode** ở menu GRUB) rồi đăng nhập:

### Kiểm tra sức khỏe hệ thống
```bash
nido-recovery diagnose --json
# Hoặc kiểm tra kèm trạng thái mạng / APT (với quyền root):
sudo nido-recovery diagnose --online --apt --json
```

### Xem trước kế hoạch sửa gói và thực thi an toàn
```bash
# 1. Xem trước tác động (không thay đổi hệ thống):
nido-recovery repair-plan --json

# 2. Thực thi sửa lỗi cài đặt dang dở (tự chặn nếu có nguy cơ gỡ gói cốt lõi):
sudo nido-recovery repair-apply --yes

# 3. Xem nhật ký kiểm tra & sửa chữa gần nhất:
nido-recovery history --limit 10
```

### Sao lưu & khôi phục dữ liệu người dùng từ dòng lệnh
```bash
# Sao lưu chuẩn (tự động loại trừ khóa cá nhân, token, .env, .ssh, .gnupg):
nido-recovery backup --dest /mnt/usb-backup --categories documents,nido_config,app_list --json

# Sao lưu kèm dữ liệu nhạy cảm có mã hóa (dùng file chứa mật khẩu 0600, không truyền mật khẩu trên tham số dòng lệnh):
nido-recovery backup --dest /mnt/usb-backup --categories documents,nido_config,app_list \
  --include-sensitive --passphrase-file /run/user/$(id -u)/bak.pass --json

# Kiểm tra tính toàn vẹn của bản sao lưu:
nido-recovery backup-verify --backup-dir /mnt/usb-backup/nido-backup --snapshot latest --json

# Thử khôi phục vào thư mục tạm có kiểm tra SHA-256 trước khi khôi phục thật:
nido-recovery restore --backup-dir /mnt/usb-backup/nido-backup --target-home /tmp/test-restore --verify --json

# Khôi phục vào thư mục $HOME thật:
nido-recovery restore --backup-dir /mnt/usb-backup/nido-backup --target-home "$HOME" --verify --json
```

---

## 3. Cứu hộ từ Live USB NidoOS (`chroot` cho ext4 + UEFI)

Khởi động từ USB cài đặt **NidoOS (`amd64` hoặc `arm64`)**, mở terminal và tìm phân vùng gốc + phân vùng EFI:

```bash
lsblk -f
```

Thay `/dev/nvme0n1p2` bằng phân vùng gốc `ext4` và `/dev/nvme0n1p1` bằng phân vùng EFI `vfat` của bạn:

```bash
sudo mkdir -p /mnt/nido-sys
sudo mount /dev/nvme0n1p2 /mnt/nido-sys
sudo mount /dev/nvme0n1p1 /mnt/nido-sys/boot/efi

for d in /dev /dev/pts /proc /sys /run; do
  sudo mount --bind "$d" "/mnt/nido-sys${d}"
done
sudo cp /etc/resolv.conf /mnt/nido-sys/etc/resolv.conf
```

Vào môi trường `chroot` để kiểm tra và sửa gói cốt lõi:

```bash
sudo chroot /mnt/nido-sys /bin/bash
```

Bên trong `chroot`:

```bash
# 1. Kiểm tra & hoàn tất gói bị gián đoạn giữa chừng:
nido-recovery repair-plan --json
nido-recovery repair-apply --yes

# 2. (Nếu gói Hub / Settings bị thiếu tệp) Cài lại sạch từ kho APT:
apt-get update
apt-get install --reinstall -y nido-desktop-settings nido-hub nido-desktop

# 3. Kiểm tra lại toàn bộ hệ thống & bootloader (nếu vừa sửa kernel/GRUB):
nido-doctor
# Nếu GRUB bị hỏng: update-initramfs -u && update-grub
exit
```

Tháo gắn sạch trước khi khởi động lại:

```bash
for d in /run /sys /proc /dev/pts /dev; do
  sudo umount "/mnt/nido-sys${d}"
done
sudo umount /mnt/nido-sys/boot/efi
sudo umount /mnt/nido-sys
sudo reboot
```

---

## 4. Ranh giới bảo mật & Chính sách tổ chức

- Thao tác `restore` **không bao giờ** ghi đè tệp chính sách quản trị do root quản lý dưới `/etc/ubuntu-nido/`.
- Khi máy đang bị khóa AI bởi tổ chức (`managed-policy.json` ở chế độ `disabled` / `managed-proxy`, `Exam Mode`, marker `/etc/ubuntu-nido/ai-disabled`, hoặc tệp policy lỗi/không đọc được), `nido-recovery restore` **tự động bỏ qua** `.config/ubuntu-nido/ai-policy.json` và `.nidoai/.env.local` để bản backup cũ từ máy cá nhân không thể bật lại AI trái phép.
- Mọi bản sao lưu chứa dữ liệu nhạy cảm (`--include-sensitive`) bắt buộc dùng mật khẩu dài tối thiểu 8 ký tự (truyền qua `--passphrase-fd` hoặc `--passphrase-file`), mã hóa AES-256-CBC PBKDF2 + thẻ xác thực HMAC-SHA256 trước khi ghi xuống đĩa.

---

## 5. Thử nghiệm Snapshot & Rollback Btrfs (Pilot VM mới — Opt-in)

> **Trạng thái:** Chỉ thử nghiệm trên **máy ảo cài mới (`amd64` + `arm64`)** có bố cục subvolume Btrfs chuẩn (`@`, `@home`, `@snapshots`). Toàn bộ hệ thống cài `ext4` hiện tại **giữ nguyên không đổi**.

- Tài liệu thiết kế và quy trình cứu hộ chi tiết: [`BTRFS_SNAPSHOT_DESIGN.md`](./BTRFS_SNAPSHOT_DESIGN.md).
- Kiểm tra trạng thái tương thích trên máy hiện tại (chỉ đọc):
  ```bash
  nido-snapshot status --json
  ```
- Quy tắc an toàn bắt buộc:
  1. Snapshot trên **cùng ổ đĩa vật lý** **không thay thế** bản sao lưu ngoài bằng `nido-recovery backup`.
  2. Thư mục `/home` (`@home`) được tách khỏi `@` nên rollback hệ điều hành **không xóa tài liệu hay tài khoản cá nhân**.
  3. Ngay sau khi khởi động lại từ bản rollback Btrfs, bắt buộc chạy `sudo nido-snapshot post-rollback-apt-check --apply` trước khi nâng cấp `apt` tiếp.
