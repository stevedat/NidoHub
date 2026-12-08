# Kiến trúc Nido Core & Nido Suite Đa Nền Tảng (Linux / macOS / Windows)

**Mục tiêu:** Giữ **NidoOS (`amd64` + `arm64`)** là hệ điều hành desktop hoàn chỉnh dựa trên Ubuntu LTS + GNOME, đồng thời tách rạch ròi logic lõi dùng chung (**Nido Core**) khỏi chi tiết hệ điều hành (`systemd`, `APT/dpkg`, `Polkit`, `GNOME Settings`) để có thể tái sử dụng sạch sẽ cho bộ ứng dụng **Nido Suite** trên **macOS** và **Windows**.

---

## 1. Phân tách 3 lớp kiến trúc

| Lớp | Vai trò trên NidoOS (Linux) | Vai trò trên Windows / macOS (`Nido Suite`) | Mô-đun đại diện trong repo |
| --- | --- | --- | --- |
| **1. Nền hệ điều hành** | Kernel Linux, driver, khởi động, bảo mật, `APT/dpkg`, `systemd --user`, GNOME Wayland | Hệ điều hành bản địa (`macOS` / `Windows`), quyền OS, installer `.dmg` / `.exe` | Ubuntu LTS, [`nido-desktop-settings`](../packages/nido-desktop-settings/) |
| **2. Nido Core** | Hợp đồng AI Policy (`fail-closed`), Nido Account SSO/Quota, NidoAI Gateway HTTP/SSE, `Host Contract v1`, KB trợ lý, lõi thuần [`NidoCoreEngine`](../packages/nido-hub/files/usr/lib/nido-hub/core_engine.py), và giao diện kết nối nền tảng (`PlatformAdapter`) | Dùng chung **nguyên vẹn** bundle 7 mô-đun độc lập (không chứa `app.py` hay GTK4) cho AI Policy, Nido Account, AI Gateway client/routing và Secret Store qua [`export_nido_core_bundle.py`](../scripts/export_nido_core_bundle.py) | [`core_engine.py`](../packages/nido-hub/files/usr/lib/nido-hub/core_engine.py), [`platform_adapter.py`](../packages/nido-hub/files/usr/lib/nido-hub/platform_adapter.py), [`managed_policy.py`](../packages/nido-hub/files/usr/lib/nido-hub/managed_policy.py), [`nido_account.py`](../packages/nido-hub/files/usr/lib/nido-hub/nido_account.py), [`agent_accounts.py`](../packages/nido-hub/files/usr/lib/nido-hub/agent_accounts.py) |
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

## 3. Giao thức Nido Core Headless JSON API (`core_api.py`, `apiVersion: 1`)

Để shell giao diện bản địa trên macOS / Windows (hoặc công cụ kiểm thử tự động) gọi trực tiếp vào **Nido Core** mà **không phải import GTK4 / Libadwaita**, mô-đun [`core_api.py`](../packages/nido-hub/files/usr/lib/nido-hub/core_api.py) cung cấp tập lệnh JSON có phiên bản hóa (`apiVersion: 1`), có thể gọi qua `python3 app.py --core-json <command>` hoặc trực tiếp qua `dispatch_core_command(...)`:

| Lệnh (`command`) | Mục đích | Đầu ra chính & bảo đảm bảo mật |
| --- | --- | --- |
| `capabilities` | Truy vấn nền tảng, edition (`nidoos-distro` / `nido-suite-standalone`), đường dẫn `PlatformPaths`, `secretStoreMode` | Khóa bí mật không bao giờ xuất hiện; phân tách tính năng Linux-only |
| `host-contract` / `host-contract-export` | Trả về hoặc ghi nguyên tử descriptor `Host Contract v1` ra tệp `--out` | Đồng bộ đường dẫn `ai-policy.json`, `.env.local`, `runtime.json`, `managed-policy.json` |
| `ai-status` / `ai-set` | Đọc trạng thái AI + onboarding hoặc bật/tắt AI có kiểm tra chính sách tổ chức | Từ chối `ai-set --enabled true` (mã thoát `2`, `ai_policy_locked`) khi tổ chức hoặc marker `ai-disabled` khóa AI |
| `account-status` | Đọc hồ sơ tài khoản Nido Account & quota | Qua bộ lọc đệ quy `redact_secrets` (ẩn mọi token / secret) |
| `apps-status` | Kiểm tra cài đặt các app Nido Suite (`dpkg-query` trên Linux, `.app` trên macOS, thư mục `NidoSuite` trên Windows) | Không phụ thuộc `APT` trên macOS/Windows |
| `settings-panel-plan` | Lập lệnh mở bảng cài đặt hệ thống theo allowlist `ALLOWED_SETTINGS_PANELS` | Chặn path traversal / panel lạ trên cả 3 OS |
| `suite-health` | Tổng hợp nhanh `capabilities`, `ai`, `apps` và `hostContract` | Dùng một lời gọi chuẩn khi khởi động shell ngoài |

Mọi `managed_policy.py` mặc định đồng bộ 3 OS (`default_managed_policy_path`, `default_ai_disabled_marker_path`) nhưng vẫn giữ `linux` làm mặc định khi không chỉ định nền tảng để tương thích ngược tuyệt đối với `NidoOS`.

### Đóng gói Nido Core độc lập (`scripts/export_nido_core_bundle.py`)

Tệp [`export_nido_core_bundle.py`](../scripts/export_nido_core_bundle.py) xuất riêng **đúng 7 mô-đun lõi** (`i18n.py`, `managed_policy.py`, `platform_adapter.py`, `agent_accounts.py`, `nido_account.py`, `core_engine.py`, `core_api.py`), kèm launcher `nido-core` và `manifest.json` kiểm tra SHA-256 — loại bỏ hoàn toàn `app.py`, `gi`/GTK4, `app_store.py`, `recovery_manager.py`, và đã được xác minh chạy trong chế độ cô lập `python3 -I` bên ngoài thư mục repo.

---

## 4. Ma trận hiện trạng trung thực (Giai đoạn 4)

| Hạng mục | Trạng thái hiện tại | Bằng chứng / Ghi chú |
| --- | --- | --- |
| Tách lõi thuần `NidoCoreEngine` (`core_engine.py`) khỏi `app.py` / GTK4 / `systemd` / `APT` / `xdg-open` | **Verified (Repo CI, `python3 -I` air-gap, `.deb` Stage-1 & Linux Container `arm64`/`amd64`)** | AST guard trên `app.py`, `core_engine.py`, `core_api.py`, `export_nido_core_bundle.py --self-test` và container `ubuntu:24.04` cả 2 kiến trúc dưới `root` & `nobody` |
| Giao thức `core_api.py` (`apiVersion: 1`) & `managed_policy.py` 3 OS | **Verified (Repo CI, `.deb` Stage-1 & Linux Container `arm64`/`amd64`)** | Kiểm chứng đủ 9 lệnh JSON không cần GTK4, lọc `redact_secrets`, và khóa fail-closed theo `ai-disabled` trên cả `arm64` & `amd64` |
| Hợp đồng `PlatformPaths`, `DesktopIntegrationAdapter`, `Host Contract` 3 OS | **Verified (Mocked & Headless)** | Kiểm chứng đường dẫn XDG/macOS/Windows, `ALLOWED_SETTINGS_PANELS` và `NoopServiceAdapter` |
| `NidoSecretStore` 3 hệ điều hành (`libsecret`, `Keychain`, `DPAPI`) | **Verified (Mock runner parity)** | Kiểm chứng giao thức truyền bí mật qua `stdin` cho cả 3 backend |
| Shell giao diện bản địa macOS/Windows (không GTK4) & bộ cài `.dmg`/`.exe` | **Pending** | UI hiện tại của NidoHub (`run_gtk_app`) vẫn dùng GTK4/Libadwaita trên Linux; chưa build hay thử nghiệm thực tế trên Windows hoặc dịch vụ `launchd`/DPAPI sống |

---

## 5. Mobile Readiness & Remote Gateway Boundary (`ios` / `android`)

`platform_adapter.py` và `core_api.py` hỗ trợ hai hồ sơ di động đọc-chỉ (`ios`, `android`) với edition `nido-mobile-client`:

- **Transport & TLS:** `build_host_contract_descriptor()` chỉ phát transport `["https-remote", "uri-scheme"]` kèm `"requireTls": true` và `ai.defaultPort = null` (không dò loopback localhost trên di động).
- **Adapter an toàn:** `MobileServiceAdapter`, `MobilePackageAdapter`, và `MobileDesktopAdapter` trả trạng thái không hỗ trợ daemon cục bộ / quản trị gói Linux (`supported: False`, không gọi `systemctl`/`dpkg`/`xdg-open`).
- **Tài khoản & Gateway từ xa:** Ứng dụng di động dùng thin SDK (`sdk/js/nido_host.mjs` / `sdk/python/nido_host.py`) kết nối qua `https://` với token phiên riêng; tuyệt đối không gắn token loopback cục bộ hoặc fallback `http://` không mã hóa.
- **Ứng dụng tùy chọn:** `core_api.py apps-status` giữ nguyên đúng 5 app mặc định (`DEFAULT_SUITE_APP_IDS`), đồng thời liệt kê `hylki` trong trường `optionalApps` để đồng bộ với desktop/suite khi có cài đặt.
