# Kiến trúc Nido Core & Nido Suite Đa Nền Tảng (Linux / macOS / Windows)

**Mục tiêu:** Giữ **NidoOS (`amd64` + `arm64`)** là hệ điều hành desktop hoàn chỉnh dựa trên Ubuntu LTS + GNOME, đồng thời tách rạch ròi logic lõi dùng chung (**Nido Core**) khỏi chi tiết hệ điều hành (`systemd`, `APT/dpkg`, `Polkit`, `GNOME Settings`) để có thể tái sử dụng sạch sẽ cho bộ ứng dụng **Nido Suite** trên **macOS** và **Windows**.

---

## 1. Phân tách 3 lớp kiến trúc

| Lớp | Vai trò trên NidoOS (Linux) | Vai trò trên Windows / macOS (`Nido Suite`) | Mô-đun đại diện trong repo |
| --- | --- | --- | --- |
| **1. Nền hệ điều hành** | Kernel Linux, driver, khởi động, bảo mật, `APT/dpkg`, `systemd --user`, GNOME Wayland | Hệ điều hành bản địa (`macOS` / `Windows`), quyền OS, installer `.dmg` / `.exe` | Ubuntu LTS, [`nido-desktop-settings`](../packages/nido-desktop-settings/) |
| **2. Nido Core** | Hợp đồng AI Policy (`fail-closed`), Nido Account SSO/Quota, NidoAI Gateway HTTP/SSE, `Host Contract v1`, KB trợ lý, và giao diện kết nối nền tảng (`PlatformAdapter`) | Dùng chung **nguyên vẹn** logic AI Policy, Nido Account, AI Gateway client/routing và Secret Store qua [`platform_adapter.py`](../packages/nido-hub/files/usr/lib/nido-hub/platform_adapter.py) | [`platform_adapter.py`](../packages/nido-hub/files/usr/lib/nido-hub/platform_adapter.py), [`managed_policy.py`](../packages/nido-hub/files/usr/lib/nido-hub/managed_policy.py), [`nido_account.py`](../packages/nido-hub/files/usr/lib/nido-hub/nido_account.py), [`agent_accounts.py`](../packages/nido-hub/files/usr/lib/nido-hub/agent_accounts.py) |
| **3. NidoHub & Ứng dụng** | Giao diện GTK4 / Libadwaita điều khiển hệ thống, kho ứng dụng, driver, in ấn, cứu hộ | Cài độc lập `NidoOffice`, `NidoBox`, `NidoCut`, `NidoAgent`, `SenBoard` với shell giao diện bản địa *(đang chuẩn bị, chưa đóng gói `.dmg`/`.exe`)* | [`app.py`](../packages/nido-hub/files/usr/lib/nido-hub/app.py), [`APP_INTEGRATION_CONTRACT.md`](./APP_INTEGRATION_CONTRACT.md) |

---

## 2. Biên giới Adapter chuẩn (`platform_adapter.py`)

`NidoHubBackend` không còn gọi trực tiếp `systemctl`, `dpkg-query`, `apt-get`, `pkexec`, `xdg-open` hay `gnome-control-center`. Mọi tương tác OS đi qua 5 giao diện chuẩn:

| Thành phần Adapter | Linux / NidoOS (`nidoos-distro`) | macOS (`nido-suite-standalone`) | Windows (`nido-suite-standalone`) |
| --- | --- | --- | --- |
| **`PlatformPaths`** | `~/.config/ubuntu-nido`, `~/.nidoai`, `/etc/ubuntu-nido/managed-policy.json` | `~/Library/Application Support/NidoSuite`, `~/Library/Application Support/NidoAI` | `%APPDATA%/NidoSuite`, `%LOCALAPPDATA%/NidoAI`, `%PROGRAMDATA%/NidoSuite/managed-policy.json` |
| **`ServiceManagerAdapter`** | `LinuxSystemdServiceAdapter` (`systemctl --user`) | `MacOSLaunchdServiceAdapter` (`launchctl` nếu có plist) | `WindowsServiceAdapter` (tác vụ user bản địa, không dùng `systemctl`) |
| **`PackageManagerAdapter`** | `LinuxAptPackageAdapter` (`dpkg-query`, `nido-pkg-helper` + `pkexec`) | `MacOSBundlePackageAdapter` (kiểm tra `.app` trong `/Applications` & `~/Applications`; khóa thao tác quản trị hệ điều hành Linux) | `WindowsSuitePackageAdapter` (kiểm tra `%ProgramFiles%/NidoSuite` & `%LOCALAPPDATA%/Programs/NidoSuite`; khóa thao tác OS Linux) |
| **`DesktopIntegrationAdapter`** | `LinuxGnomeDesktopAdapter` (`xdg-open`, `gnome-control-center` allowlist) | `MacOSDesktopAdapter` (`open`, `x-apple.systempreferences:*` allowlist) | `WindowsDesktopAdapter` (`cmd /c start`, kiểm tra URL `http/https`, `ms-settings:*` allowlist) |
| **`NidoSecretStore`** | `linux-libsecret` (`secret-tool` qua stdin) / fallback `0600` | `macos-keychain` (`security -i` qua stdin) / fallback `0600` | `windows-dpapi` (`ProtectedData::CurrentUser`, nhận bí mật qua stdin) / fallback `0600` |

### Rào chắn chống tái phụ thuộc trong CI (Static AST Guard)

Tệp kiểm thử [`tests/test_cross_platform_core.py`](../tests/test_cross_platform_core.py) phân tích cây cú pháp `AST` của lớp `NidoHubBackend` trong [`app.py`](../packages/nido-hub/files/usr/lib/nido-hub/app.py) ở mỗi lần chạy `make check` và **bắt buộc thất bại** nếu bất kỳ chuỗi cứng `systemctl`, `dpkg-query`, `apt-get`, `pkexec`, `gnome-control-center`, `xdg-open` hoặc `/usr/libexec/nido-hub/nido-pkg-helper` nào quay lại lớp logic lõi.

---

## 3. Ma trận hiện trạng trung thực (Giai đoạn 4)

| Hạng mục | Trạng thái hiện tại | Bằng chứng / Ghi chú |
| --- | --- | --- |
| Tách logic lõi `NidoHubBackend` khỏi `systemd` / `APT` / `GNOME` | **Verified (Repo CI & gói `.deb` Stage-1); Linux Container `arm64`/`amd64` Pending** | AST guard + headless tests với `darwin` & `win32` adapters trong [`test_cross_platform_core.py`](../tests/test_cross_platform_core.py); kiểm chứng trên gói `.deb` Stage-1 thành công, chưa chạy container vì daemon Docker/Kiri đang tắt |
| Hợp đồng `PlatformPaths`, `DesktopIntegrationAdapter`, `Host Contract` 3 OS | **Verified (Mocked & Headless)** | Kiểm chứng đường dẫn XDG/macOS/Windows, `ALLOWED_SETTINGS_PANELS` và `NoopServiceAdapter` |
| `NidoSecretStore` 3 hệ điều hành (`libsecret`, `Keychain`, `DPAPI`) | **Verified (Mock runner parity)** | Kiểm chứng giao thức truyền bí mật qua `stdin` cho cả 3 backend |
| Shell giao diện bản địa macOS/Windows (không GTK4) & bộ cài `.dmg`/`.exe` | **Pending** | UI hiện tại của NidoHub (`run_gtk_app`) vẫn dùng GTK4/Libadwaita trên Linux; chưa build hay thử nghiệm thực tế trên Windows hoặc dịch vụ `launchd`/DPAPI sống |
