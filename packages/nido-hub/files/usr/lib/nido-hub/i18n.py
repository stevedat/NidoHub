#!/usr/bin/env python3
"""Central i18n and UI language preference helpers for NidoHub."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

VALID_LANG_MODES = ("auto", "vi", "en")

_LANG_OVERRIDE: str | None = None
_PREF_CACHE: tuple[str, float, str] | None = None


def hub_prefs_path() -> Path:
    """Return path to per-user NidoHub preferences JSON."""
    cfg_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(cfg_home) if cfg_home else (Path.home() / ".config")
    return base / "ubuntu-nido" / "hub-prefs.json"


def _normalize_lang_code(raw: str | None) -> str | None:
    val = (raw or "").strip().lower()
    if val in ("vi", "en"):
        return val
    if val.startswith("vi"):
        return "vi"
    if val.startswith("en"):
        return "en"
    return None


def detect_system_lang(env: Mapping[str, str] | None = None) -> str:
    """Detect effective UI language ('vi' or 'en') using GNU gettext precedence."""
    src = os.environ if env is None else env
    lc_all = (src.get("LC_ALL") or "").strip()
    if lc_all:
        head = lc_all.split(":", 1)[0].split(".", 1)[0].split("@", 1)[0].strip().lower()
        if not head or head in ("c", "posix") or head.startswith("vi"):
            return "vi"
        return "en"

    # GNU gettext / GNOME Region & Language precedence: LANGUAGE > LC_MESSAGES > LANG
    for key in ("LANGUAGE", "LC_MESSAGES", "LANG"):
        raw = (src.get(key) or "").strip()
        if not raw:
            continue
        parts = raw.split(":") if key == "LANGUAGE" else [raw]
        for part in parts:
            head = part.split(".", 1)[0].split("@", 1)[0].strip().lower()
            if not head:
                continue
            if head in ("c", "posix"):
                if key == "LANGUAGE":
                    continue
                return "vi"
            if head.startswith("vi"):
                return "vi"
            return "en"
    return "vi"


def get_lang_preference() -> str:
    """Return persisted preference ('auto', 'vi', or 'en')."""
    global _PREF_CACHE
    path = hub_prefs_path()
    try:
        st = path.stat()
        key = str(path)
        if _PREF_CACHE is not None and _PREF_CACHE[0] == key and _PREF_CACHE[1] == st.st_mtime:
            return _PREF_CACHE[2]
        data = json.loads(path.read_text(encoding="utf-8"))
        mode = str((data or {}).get("lang") or "auto").strip().lower()
        if mode not in VALID_LANG_MODES:
            mode = "auto"
        _PREF_CACHE = (key, st.st_mtime, mode)
        return mode
    except Exception:
        return "auto"


def set_lang_preference(mode: str) -> str:
    """Persist language preference ('auto', 'vi', or 'en') cleanly."""
    global _PREF_CACHE, _LANG_OVERRIDE
    norm = (mode or "auto").strip().lower()
    if norm not in VALID_LANG_MODES:
        raise ValueError(f"Unsupported language mode: {mode!r}")
    path = hub_prefs_path()
    data: dict[str, object] = {}
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
    except Exception:
        data = {}
    data["lang"] = norm
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    try:
        st = path.stat()
        _PREF_CACHE = (str(path), st.st_mtime, norm)
    except OSError:
        _PREF_CACHE = None
    _LANG_OVERRIDE = norm if norm in ("vi", "en") else None
    return norm


def set_lang(lang: str | None) -> None:
    """Temporarily override active UI language in-process (or clear with None)."""
    global _LANG_OVERRIDE
    if lang is None or str(lang).strip().lower() == "auto":
        _LANG_OVERRIDE = None
        return
    norm = _normalize_lang_code(str(lang))
    if norm is None:
        raise ValueError(f"Unsupported language: {lang!r}")
    _LANG_OVERRIDE = norm


def get_lang() -> str:
    """Return active UI language ('vi' or 'en')."""
    env_lang = _normalize_lang_code(os.environ.get("NIDO_HUB_LANG"))
    if env_lang in ("vi", "en"):
        return env_lang
    if _LANG_OVERRIDE in ("vi", "en"):
        return _LANG_OVERRIDE
    pref = get_lang_preference()
    if pref in ("vi", "en"):
        return pref
    return detect_system_lang()


def is_en() -> bool:
    """Return True when active UI language is English."""
    return get_lang() == "en"


def tx(vi: str, en: str) -> str:
    """Return English or Vietnamese string according to active UI language."""
    return en if is_en() else vi


VI_TO_EN: dict[str, str] = {
    # Navigation & core sections
    "Trợ lý": "Assistant",
    "Ứng dụng": "Apps",
    "Cài đặt": "Settings",
    "Đang tải Trợ lý...": "Loading Assistant...",
    "Đang tải Ứng dụng...": "Loading Apps...",
    "Đang tải Cài đặt...": "Loading Settings...",

    # Providers & AI accounts
    "Tài khoản Nido": "Nido Account",
    "Tài khoản Nido (Nido AI)": "Nido Account (Nido AI)",
    "Tài khoản Nido (Khuyên dùng)": "Nido Account (Recommended)",
    "Tài khoản Nido (dùng chung NidoOffice & NidoAgent) hoặc ít nhất 1 tài khoản trợ lý bên dưới": "Sign in to Nido Account (shared across NidoOffice & NidoAgent) or at least 1 assistant account below",
    "Đã đăng nhập": "Signed in",
    "Miễn phí (Free)": "Free",
    "Đăng nhập một lần cho NidoOffice, NidoAgent và sao lưu cài đặt NidoOS.": "Single sign-on for NidoOffice, NidoAgent, and NidoOS settings backup.",
    "Dùng chung cho NidoOffice, Trợ lý NidoAgent và đồng bộ cài đặt NidoOS.": "Shared across NidoOffice, NidoAgent, and NidoOS settings sync.",
    "Tùy chọn đăng nhập bằng tài khoản Google, ChatGPT hoặc Claude.": "Optional sign-in with Google, ChatGPT, or Claude.",
    "Tài khoản AI khác": "Other AI Accounts",
    "Đã kết nối": "Connected",
    "Đã kết nối ✓": "Connected ✓",
    "Chưa kết nối": "Not connected",
    "Đã sẵn sàng — bấm Đăng nhập để kết nối qua trình duyệt.": "Ready — click Sign in to connect via browser.",
    "Chưa cài đặt — bấm Tải về để cài đặt ứng dụng.": "Not installed — click Download to install.",
    "Chưa kết nối — bấm để cài đặt và đăng nhập qua trình duyệt.": "Not connected — click to install and sign in via browser.",
    "Đăng nhập": "Sign in",
    "Đăng nhập ngay": "Sign in now",
    "Đăng nhập / Đăng ký": "Sign in / Sign up",
    "Đăng nhập Tài khoản Nido": "Sign in to Nido Account",
    "Tạo tài khoản": "Create account",
    "Đăng xuất": "Sign out",
    "Đang đăng xuất...": "Signing out...",
    "Đang mở đăng nhập...": "Opening sign-in...",
    "Gửi lại xác nhận": "Resend verification",
    "Cài & đăng nhập": "Install & Sign in",
    "Tải về": "Download",

    # AI Mode, Onboarding & Routing
    "AI ĐANG TẮT": "AI IS OFF",
    "AI đang tắt": "AI Off",
    "AI sẵn sàng": "AI Ready",
    "Chưa bật AI": "AI Not Set",
    "Chưa kết nối AI": "AI Not Connected",
    "Chưa kết nối tài khoản AI": "No AI Account Connected",
    "Chưa đăng nhập tài khoản AI": "No AI Account Signed In",
    "Chưa bật": "Not set",
    "Sẵn sàng": "Ready",
    "Đang tắt": "Off",
    "Trợ lý AI": "AI Assistant",
    "Trợ lý AI trên NidoOS": "NidoOS AI Assistant",
    "Trợ lý AI đang tắt": "AI Assistant is off",
    "Trợ lý AI đang tắt trên NidoOS": "AI Assistant is turned off on NidoOS",
    "Trợ lý AI đang tắt trên NidoOS — bật công tắc bên dưới khi bạn muốn sử dụng.": "AI Assistant is off on NidoOS — turn on the switch below when needed.",
    "Bật Trợ lý AI": "Enable AI Assistant",
    "Bật AI để dùng trợ lý và soạn thảo thông minh, hoặc tắt để giữ máy gọn nhẹ như máy tính truyền thống.": "Enable AI for chat and smart drafting, or turn off for a classic lightweight desktop.",
    "Bật để dùng AI trong NidoOffice, NidoBox và NidoAgent; tắt để máy chạy hoàn toàn ngoại tuyến.": "Enable AI across NidoOffice, NidoBox, and NidoAgent; turn off to stay offline.",
    "Bật hoặc tắt AI và kết nối ít nhất 1 tài khoản khi bật": "Turn AI on or off and connect at least 1 account when enabled",
    "Khi bật, cần đăng nhập ít nhất 1 tài khoản AI bên dưới": "When on, at least 1 AI account below is required",
    "Thiết lập Trợ lý AI": "Set Up AI Assistant",
    "Trình thiết lập AI lần đầu": "First-Run AI Setup",
    "Mở lại màn hình hướng dẫn chọn chế độ AI và đăng nhập tài khoản.": "Reopen the guided AI mode and account setup assistant.",
    "Chưa hoàn tất thiết lập AI": "AI setup incomplete",
    "Chế độ AI yêu cầu đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý (Google/Gemini, ChatGPT, Claude) hoặc chọn Tắt AI trước khi vào màn hình chính.": "AI mode requires signing in to a Nido Account or at least 1 assistant account (Google/Gemini, ChatGPT, Claude), or turning AI Off before continuing.",
    "Quay lại thiết lập": "Back to setup",
    "Tắt AI & Thoát": "Turn AI Off & Exit",
    "Hoàn tất": "Finish",
    "Hoàn tất & Bắt đầu dùng NidoOS": "Finish & Start Using NidoOS",
    "Hoàn tất & Vào màn hình chính": "Finish & Continue",
    "Hoàn tất (Cần ≥ 1 tài khoản AI)": "Finish (Requires ≥ 1 AI Account)",
    "Hoàn tất (Tắt AI)": "Finish (AI Off)",
    "BẮT BUỘC — 0/1 TÀI KHOẢN": "REQUIRED — 0/1 ACCOUNT",
    "Chế độ AI đang TẮT — bấm 'Hoàn tất (Tắt AI)' để vào thẳng màn hình chính. Bạn có thể bật lại AI bất cứ lúc nào trong NidoHub.": "AI is OFF — click 'Finish (AI Off)' to continue. You can re-enable AI anytime in NidoHub.",
    "Chế độ AI đang BẬT: bắt buộc đăng nhập ít nhất 1 tài khoản (Tài khoản Nido, Google/Gemini, ChatGPT hoặc Claude) trước khi hoàn tất, hoặc gạt công tắc sang TẮT AI.": "AI is ON: sign in to at least 1 account (Nido Account, Google/Gemini, ChatGPT, or Claude) to continue, or switch AI OFF.",
    "Đang chuẩn bị trình thiết lập Trợ lý AI...": "Preparing AI Assistant setup...",
    "Đang hoàn tất thiết lập...": "Completing setup...",
    "Chỉ áp dụng sau khi bạn bấm Hoàn tất. Bạn có thể thay đổi bất cứ lúc nào trong Cài đặt.": "Applies after clicking Finish. You can change this anytime in Settings.",
    "Chế độ tắt AI": "AI Off Mode",
    "Chế độ ưu tiên AI": "AI Priority Mode",
    "Nguồn AI ưu tiên": "Preferred AI Source",
    "Nhà cung cấp ưu tiên": "Preferred provider",
    "Mở NidoHub để bật AI và đăng nhập tài khoản khi cần dùng.": "Open NidoHub anytime to enable AI and sign in.",
    "Máy chạy gọn nhẹ ở chế độ desktop truyền thống, không khởi chạy dịch vụ AI.": "Runs lightly as a classic desktop without starting background AI services.",
    "Tính toán, lịch, nhắc việc, ghi chú và mở web vẫn hoạt động bình thường. Bật AI để trò chuyện và tạo tài liệu thông minh.": "Calculator, calendar, reminders, notes, and web launch still work. Enable AI for chat and smart documents.",
    "Tính toán, xem lịch, đặt nhắc việc, ghi chú và mở web vẫn hoạt động trực tiếp trên máy.": "Calculator, calendar, reminders, notes, and web launch work locally with zero AI.",
    "Trạng thái ứng dụng AI": "AI App Status",
    "Bấm vào từng mục để xem chi tiết cấu hình.": "Click any item to inspect configuration details.",
    "Nhận diện ảnh": "Image OCR",
    "Đang kiểm tra trạng thái Trợ lý AI...": "Checking AI Assistant status...",
    "Chưa có tài khoản nào được kết nối.": "No accounts connected yet.",
    "Vui lòng đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý (Google/Gemini, ChatGPT, Claude).": "Please sign in to Nido Account or at least 1 assistant account (Google/Gemini, ChatGPT, Claude).",
    "Vui lòng đăng nhập ≥ 1 tài khoản AI hoặc gạt công tắc sang TẮT AI rồi bấm Hoàn tất.": "Please sign in to ≥ 1 AI account or switch AI OFF before finishing.",
    "Bạn có thể bật lại bất cứ lúc nào": "You can turn it back on anytime",
    "Đã tắt trên NidoOS — bật lại Trợ lý AI ở mục trên khi cần.": "Turned off on NidoOS — enable AI Assistant above when needed.",
    "Đã BẬT chế độ AI trên NidoOS.": "Enabled AI mode on NidoOS.",
    "Đã TẮT chế độ AI trên NidoOS (có thể bật lại bất cứ lúc nào trong NidoHub).": "Turned off AI mode on NidoOS (re-enable anytime in NidoHub).",

    # Connection Keys, Offline AI & Advanced Settings
    "Tùy chọn nâng cao": "Advanced Options",
    "Nâng cao & Hệ thống": "Advanced & System",
    "Không bắt buộc nếu bạn đã đăng nhập tài khoản ở trên.": "Optional if you already signed in above.",
    "Dùng cho đọc ảnh thông minh và dự phòng kết nối": "Used for smart OCR and fallback",
    "Khóa Google Gemini": "Google Gemini key",
    "Khóa OpenAI": "OpenAI key",
    "Khóa Anthropic": "Anthropic key",
    "Khóa Anthropic Claude": "Anthropic Claude key",
    "Lấy khóa": "Get key",
    "Lấy khóa Google Gemini miễn phí": "Get free Google Gemini key",
    "Mở AI Studio": "Open AI Studio",
    "Mở Google AI Studio trên trình duyệt để tạo khóa dùng cho nhận diện ảnh và soạn thảo.": "Open Google AI Studio in your browser to create a key for OCR and drafting.",
    "Mở Google AI Studio trên trình duyệt nếu bạn muốn tạo khóa dự phòng": "Open Google AI Studio in browser for a backup key",
    "Đã mở Google AI Studio trong trình duyệt.": "Opened Google AI Studio in browser.",
    "Lưu & kiểm tra": "Save & Verify",
    "Kiểm tra kết nối": "Test connection",
    "Tải và chạy mô hình trực tiếp trên máy tính khi không có mạng.": "Download and run models locally on your PC offline.",
    "Ngưng dùng": "Deactivate",
    "Kích hoạt": "Activate",
    "Tải & bật": "Download & Enable",
    "Tải": "Download",
    "Giải phóng RAM": "Free RAM",
    "Đang giải phóng...": "Freeing RAM...",
    "Đang chuyển...": "Switching...",
    "Đang cài...": "Installing...",
    "Đang bật...": "Enabling...",
    "Đang có tác vụ cài đặt/cập nhật khác chạy.": "Another install or update task is already running.",
    "Khuyên dùng": "Recommended",
    "Hỗ trợ ảnh": "Vision",
    "Đang dùng": "Active",
    "Đã cài": "Installed",
    "Đã tải trên máy · Hỗ trợ ảnh (OCR) & văn bản": "Downloaded locally · Supports Vision OCR & text",
    "Đã tải trên máy · Xử lý văn bản & lệnh": "Downloaded locally · Supports text & commands",
    "Hệ thống & Tài khoản máy": "System & Device Accounts",
    "Email, ổ đĩa đám mây, người dùng máy tính và cấu hình phần cứng.": "Email, cloud drives, local users, and hardware profile.",
    "Email & Đám mây": "Email & Cloud Drives",
    "Kết nối hộp thư Hylki / Geary Mail, Google Drive, OneDrive và Lịch.": "Connect Hylki / Geary Mail, Google Drive, OneDrive, and Calendar.",
    "Người dùng máy tính": "Local Users",
    "Đổi mật khẩu đăng nhập, ảnh đại diện hoặc thêm tài khoản mới.": "Change password, avatar, or add user accounts.",
    "Cấu hình máy": "Hardware Profile",
    "Quản lý": "Manage",
    "Mở cài đặt": "Open settings",
    "Mở Cài đặt": "Open Settings",
    "Mở hướng dẫn": "Open Guide",
    "Cài đặt hệ thống": "System Settings",

    # Settings Backup / Privacy / Telemetry / Feedback
    "Đồng bộ & sao lưu cài đặt": "Sync & Backup Settings",
    "Lưu hoặc khôi phục bảng gõ tắt SenBoard, tùy chọn NidoBox và cấu hình AI.": "Export or restore SenBoard macros, NidoBox preferences, and AI settings.",
    "Sao lưu cài đặt ra tệp": "Backup Settings to File",
    "Xuất bảng gõ tắt SenBoard, tùy chọn NidoBox và cài đặt AI (không bao gồm mật khẩu hay khóa).": "Export SenBoard macros, NidoBox options, and AI settings (passwords and keys excluded).",
    "Sao lưu...": "Backup...",
    "Khôi phục cài đặt từ tệp": "Restore Settings from File",
    "Nạp lại hồ sơ cài đặt NidoOS đã sao lưu trước đó.": "Load a previously exported NidoOS settings archive.",
    "Khôi phục...": "Restore...",
    "Lưu bản sao lưu cài đặt NidoOS": "Save NidoOS Settings Backup",
    "Chọn tệp sao lưu cài đặt NidoOS": "Select NidoOS Settings Backup File",
    "Cần đăng nhập Tài khoản Nido để gắn hồ sơ sao lưu vào tài khoản.": "Sign in to Nido Account to associate backup profiles with your account.",
    "Quyền riêng tư & Báo lỗi": "Privacy & Error Reporting",
    "Quyền riêng tư & Cải thiện NidoOS": "Privacy & NidoOS Improvement",
    "Kiểm soát thống kê ẩn danh và gửi phản hồi trực tiếp cho đội ngũ NidoOS.": "Manage anonymous usage stats and send feedback directly to the NidoOS team.",
    "Thống kê thiết bị ẩn danh": "Anonymous device statistics",
    "Dữ liệu thống kê thiết bị ẩn danh": "Anonymous Device Statistics",
    "Dữ liệu thống kê hằng ngày": "Daily Active Statistics",
    "Gửi tín hiệu đếm máy hoạt động hằng ngày bằng mã ngẫu nhiên đổi mỗi tháng, không thu thập dữ liệu cá nhân.": "Sends a daily active ping with a monthly rotating random ID and zero personal data.",
    "Đếm máy hoạt động hằng ngày bằng mã ngẫu nhiên đổi mỗi tháng, không thu thập dữ liệu cá nhân.": "Counts daily active devices using a monthly rotating ID with zero personal data.",
    "Tự động báo lỗi ứng dụng NidoOS": "Automatic NidoOS crash reports",
    "Tự động gửi báo lỗi ứng dụng NidoOS": "Send NidoOS crash reports automatically",
    "Chỉ gửi báo cáo lỗi đã ẩn thông tin cá nhân khi các ứng dụng NidoOS gặp sự cố bất thường.": "Sends redacted crash reports only when NidoOS apps hit unexpected errors.",
    "Chỉ gửi chi tiết kỹ thuật đã ẩn thông tin cá nhân khi ứng dụng NidoOS gặp sự cố.": "Sends redacted technical details only when NidoOS apps crash.",
    "Xem chính xác thông tin ẩn danh trước khi gửi đi.": "Inspect the exact anonymized payload before sending.",
    "Xem dữ liệu": "View Payload",
    "Đã cập nhật tùy chọn quyền riêng tư NidoOS.": "Updated NidoOS privacy preferences.",
    "Không lưu được tùy chọn quyền riêng tư.": "Could not save privacy preferences.",
    "Báo lỗi & Góp ý cho NidoOS": "Report a Bug or Send Feedback",
    "Gửi mô tả sự cố kèm nhật ký chẩn đoán đã ẩn thông tin cá nhân.": "Send issue details with redacted diagnostic logs.",
    "Báo lỗi hệ thống": "System bug report",
    "Tương thích phần cứng / Driver": "Hardware / Driver compatibility",
    "Cài đặt & Kho ứng dụng": "Settings & App Store",
    "Đề xuất tính năng mới": "Feature request",
    "Góp ý khác": "Other feedback",
    "Phân loại": "Category",
    "Tiêu đề ngắn": "Short subject",
    "Email liên hệ (không bắt buộc)": "Contact email (optional)",
    "Mô tả chi tiết lỗi hoặc góp ý": "Detailed description of the issue or feedback",
    "Đính kèm nhật ký chẩn đoán đã ẩn thông tin cá nhân": "Attach redacted diagnostic logs",
    "Tự động che email, thư mục cá nhân, khóa bảo mật và địa chỉ mạng nội bộ.": "Automatically redacts emails, home paths, tokens, and private network addresses.",
    "Xem trước & Gửi báo cáo": "Preview & Submit Report",
    "Bạn có thể kiểm tra nhật ký đã lọc trước khi gửi.": "You can review redacted logs before submitting.",
    "Xem nhật ký": "View Logs",
    "Đang lọc nhật ký...": "Redacting logs...",
    "Nhật ký chẩn đoán (đã ẩn thông tin cá nhân)": "Redacted Diagnostic Logs",
    "Gửi báo cáo": "Submit Report",
    "Vui lòng nhập tiêu đề ngắn gọn (tối thiểu 2 ký tự).": "Please enter a short subject (at least 2 characters).",
    "Vui lòng mô tả chi tiết hơn (tối thiểu 10 ký tự).": "Please provide more details (at least 10 characters).",

    # Fleet & Policy Management
    "Quản trị": "Managed",
    "Quản trị tổ chức và phòng máy": "Organization & Lab Fleet Management",
    "Kết nối máy vào máy chủ trường học hoặc doanh nghiệp để nhận chính sách tự động.": "Enroll this PC with your school or company fleet server to sync policies automatically.",
    "Tổ chức / Trường học": "Organization / School",
    "Tổ chức": "Organization",
    "Cá nhân": "Personal",
    "Nội bộ": "Internal",
    "Trạng thái kết nối": "Connection status",
    "Chưa kết nối tới máy chủ quản trị.": "Not enrolled in an organization server.",
    "Đồng bộ ngay": "Sync now",
    "Đang đồng bộ...": "Syncing...",
    "Ghi nhận trạng thái đồng bộ": "Sync acknowledgement",
    "Đã bật ghi nhận đồng bộ cài đặt.": "Enabled settings sync acknowledgement.",
    "Đã tắt ghi nhận đồng bộ cài đặt.": "Disabled settings sync acknowledgement.",
    "Bị khóa trong Chế độ Thi": "Locked in Exam Mode",
    "Chế độ Thi": "Exam Mode",
    "Chế độ Thi đang bật — AI bị khóa bởi quản trị viên.": "Exam Mode is active — AI is locked by administrator.",
    "Chế độ Thi đang bật — quản trị viên đã khóa Trợ lý AI.": "Exam Mode is active — administrator locked AI Assistant.",
    "Tệp chính sách quản trị bị lỗi hoặc không đọc được — AI bị khóa tắt an toàn (chạy nido-doctor để kiểm tra).": "Managed policy file is invalid or unreadable — AI is safely locked off (run nido-doctor to inspect).",
    "Chính sách tổ chức/trường học đang tắt Trợ lý AI trên máy này.": "Organization/school policy disables AI Assistant on this PC.",
    "Cấu hình Trợ lý AI đang được quản trị bởi tổ chức.": "AI Assistant configuration is managed by your organization.",
    "Cấu hình AI đang được quản trị viên khóa theo chính sách tổ chức.": "AI configuration is locked by administrator policy.",
    "Tắt theo chính sách tổ chức": "Disabled by organization policy",
    "Cấu hình AI đang bị khóa theo chính sách tổ chức.": "AI settings are locked by organization policy.",
    "Đang dùng AI do tổ chức quản lý.": "Using organization-managed AI.",
    "Đã khóa bởi chính sách tổ chức.": "Locked by organization policy.",
    "Chờ phiên người dùng": "Waiting for user session",
    "Người dùng tự quản lý tài khoản AI": "User-managed AI accounts",
    "Cài đặt và gỡ ứng dụng đã bị quản trị viên khóa.": "Installing and removing apps is locked by administrator.",
    "Mạng và USB": "Network & USB",
    "USB chỉ đọc": "USB read-only",
    "USB khóa": "USB blocked",
    "USB mở": "USB allowed",
    "Chuẩn": "Standard",
    "Phòng máy": "Lab",
    "Phòng thi": "Exam",
    "Làm mới phiên": "Session reset",
    "Bật": "On",
    "Không tự đặt lại thư mục": "No automatic folder reset",
    "Thiết bị hiện tại": "Current device",
    "Dịch vụ nền chưa chạy": "Background service stopped",
    "Dịch vụ nền đang chạy": "Background service running",
    "Dùng chung cho toàn bộ ứng dụng NidoOS.": "Shared across all NidoOS apps.",
    "Mở bảng quản trị": "Open Admin Panel",
    "Không thể mở trình duyệt cho địa chỉ máy chủ.": "Could not open server URL in browser.",
    "Nhật ký đồng bộ phòng máy": "Organization Sync Logs",
    "Nhật ký": "Logs",
    "Máy đang chạy ở chế độ cá nhân độc lập.": "Running in standalone personal mode.",
    "Lỗi đồng bộ": "Sync error",
    "Đang quản trị": "Managed",
    "Dán mã mời": "Paste Invite Code",
    "Nhập nhanh cấu hình": "Quick Setup",
    "Địa chỉ máy chủ (HTTPS)": "Server address (HTTPS)",
    "Mã kích hoạt thiết bị": "Device activation code",
    "Nhập địa chỉ máy chủ và mã kích hoạt do bộ phận IT cung cấp.": "Enter the server address and activation code provided by IT.",
    "Phòng máy hoặc nhóm (tùy chọn)": "Lab or group (optional)",
    "Tên máy hiển thị (tùy chọn)": "Device display name (optional)",
    "Chứng chỉ máy chủ nội bộ (tùy chọn)": "Internal server certificate (optional)",
    "Chọn tệp": "Choose file",
    "Chọn tệp chứng chỉ máy chủ nội bộ": "Select Internal Server Certificate",
    "Kiểm tra máy chủ": "Check Server",
    "Kết nối máy chủ": "Connect Server",
    "Xác thực quản trị viên một lần để đăng ký máy vào phòng máy.": "Administrator authentication is required once to connect this PC.",
    "Dán cấu hình kết nối nhanh": "Paste Quick Setup",
    "Đã điền cấu hình — bấm Kiểm tra máy chủ hoặc Kết nối máy chủ.": "Configuration loaded — click Check Server or Connect Server.",
    "Áp dụng": "Apply",
    "Ngắt kết nối": "Disconnect",
    "Đang ngắt...": "Disconnecting...",
    "Ngắt kết nối khỏi tổ chức": "Disconnect from Organization",
    "Rời khỏi tổ chức": "Leave Organization",
    "Gỡ bỏ chính sách trường học và đưa máy về chế độ cá nhân độc lập.": "Remove school policy and return this PC to standalone personal mode.",
    "Máy sẽ ngừng đồng bộ chính sách trường học và trở về chế độ cá nhân. Bạn cần nhập mật khẩu quản trị máy để xác nhận.": "This PC will stop syncing organization policies and revert to personal mode. Administrator authentication is required.",
    "Cần mật khẩu quản trị máy để ngắt kết nối khỏi tổ chức.": "Administrator authentication is required to disconnect from organization.",
    "Giữ nguyên": "Keep",

    # Apps Store, Updates, Deb Installer & Printers
    "Kho ứng dụng": "App Store",
    "Ứng dụng cài thêm": "Optional Apps",
    "Ứng dụng cài thêm được kiểm duyệt và tương thích với thiết bị này.": "Curated optional apps compatible with this device.",
    "Ứng dụng đi kèm NidoOS": "Built-in NidoOS Apps",
    "Các ứng dụng có sẵn trên NidoOS, luôn được cập nhật cùng hệ thống.": "Preinstalled NidoOS apps that stay updated with the system.",
    "Đi kèm NidoOS": "Included with NidoOS",
    "Hệ thống NidoOS": "NidoOS System",
    "Trang chủ": "Website",
    "Tìm ứng dụng...": "Search apps...",
    "Nhập tên ứng dụng để lọc hoặc nhấn Enter để tìm trực tuyến": "Filter apps or press Enter to search online",
    "Thử từ khóa khác hoặc chọn danh mục Tất cả.": "Try a different keyword or select the All category.",
    "Không tìm thấy ứng dụng tương thích": "No compatible apps found",
    "Không tìm thấy ứng dụng trên máy.": "Application not found on this device.",
    "Kiểm tra bản cập nhật mới": "Check for Updates",
    "Cập nhật tất cả": "Update All",
    "Cập nhật tất cả hệ thống và ứng dụng": "Update NidoOS and all apps",
    "Cập nhật": "Update",
    "Có bản cập nhật": "Update available",
    "Đã mới nhất": "Up to date",
    "Mở": "Open",
    "Gỡ": "Uninstall",
    "Khởi động lại NidoHub": "Restart NidoHub",
    "Cập nhật NidoOS": "Update NidoOS",
    "Đang kiểm tra bản cập nhật NidoOS...": "Checking for NidoOS updates...",
    "Chờ khởi động lại": "Restart Required",
    "Chưa rõ": "Unknown",
    "Đang kiểm tra": "Checking",
    "Cài đặt ứng dụng cho tài khoản hiện tại.": "Install app for the current user.",
    "Kiểu máy in": "Printer model",
    "Nguồn ngoài kho chính thức": "Third-Party Source",
    "Đã chặn": "Blocked",
    "Đã chặn để bảo vệ hệ thống": "Blocked to protect system integrity",
    "Máy in & Trình điều khiển": "Printers & Drivers",
    "Tự nhận máy in USB và Wi-Fi hiện đại; chỉ tải thêm trình điều khiển khi dòng máy cần.": "Auto-detects modern USB and Wi-Fi printers; installs extra drivers only when needed.",
    "Nhấn Làm mới sau khi cắm cáp USB hoặc bật Wi-Fi cho máy in.": "Click Refresh after plugging USB or turning on Wi-Fi on the printer.",
    "Đang tìm máy in USB và mạng nội bộ...": "Scanning for USB and local network printers...",
    "Chưa tìm thấy máy in": "No printers found",
    "Cắm cáp USB hoặc mở mục Thêm máy in mạng văn phòng bên dưới.": "Plug in a USB cable or use Add Network Printer below.",
    "Chọn Kết nối ngay hoặc cài trình điều khiển nếu máy yêu cầu.": "Click Connect Now or install the driver if required.",
    "Cài trình điều khiển": "Install Driver",
    "Kết nối ngay": "Connect Now",
    "Thêm máy in": "Add Printer",
    "Thêm máy in mạng văn phòng": "Add Office Network Printer",
    "Nhập địa chỉ IP của máy in hoặc máy photocopy trong mạng nội bộ.": "Enter the IP address or URI of your network printer/copier.",
    "Địa chỉ IP hoặc liên kết máy in (ví dụ: 192.168.1.50)": "Printer IP or URI (e.g. 192.168.1.50)",
    "Trình điều khiển đồ họa & Wi-Fi": "Graphics & Wi-Fi Drivers",
    "Kiểm tra & cài": "Check & Install",
    "Cài driver tối ưu": "Install Recommended Driver",
    "Đang kiểm tra phần cứng...": "Scanning hardware...",

    # Assistant Chat & Automation UI
    "Trò chuyện": "Chat",
    "Tự động hóa": "Automations",
    "Cuộc trò chuyện": "Conversations",
    "Cuộc trò chuyện mới": "New conversation",
    "Mới": "New",
    "Mở Cài đặt AI để đổi mô hình hoặc tài khoản": "Open AI Settings to switch model or account",
    "+ Nhắc việc": "+ Reminder",
    "+ Quy trình": "+ Automation",
    "Đính kèm": "Attach",
    "Đính kèm tài liệu (.docx, .xlsx, .pdf, .md) hoặc ảnh": "Attach documents (.docx, .xlsx, .pdf, .md) or images",
    "Đính kèm tài liệu hoặc ảnh": "Attach Document or Image",
    "Dán nội dung từ bộ nhớ tạm (Clipboard) vào ô nhập": "Paste Clipboard text into input",
    "Clipboard hiện đang trống.": "Clipboard is currently empty.",
    "Đã dán nội dung từ Clipboard.": "Pasted text from Clipboard.",
    "Gợi ý: Nhắc tôi họp lúc 15:00 · Tìm tệp báo cáo · Ghi chú · Đính kèm ảnh để nhận diện chữ": "Try: Remind me at 3 PM · Check RAM · Create an Excel budget · Attach an image for OCR",
    "Enter gửi · Shift+Enter xuống dòng": "Enter to send · Shift+Enter for new line",
    "Dừng": "Stop",
    "Gửi": "Send",
    "Bạn muốn làm gì hôm nay?": "What would you like to do today?",
    "Hỏi AI, tạo Word/Excel, kiểm tra máy, sắp xếp tệp hoặc đặt nhắc việc.": "Ask AI, create Word/Excel, inspect PC, organize files, or set reminders.",
    "Đang suy nghĩ...": "Thinking...",
    "Đang xử lý nội dung và tạo tài liệu...": "Processing content and building document...",
    "Đang hoàn tất thao tác...": "Finishing up...",
    "Tóm tắt nội dung và các điểm chính trong tệp đính kèm.": "Summarize the content and key points in the attached file.",
    "Không thể sao chép vào bảng nhớ tạm.": "Could not copy to clipboard.",
    "Đã sao chép nội dung.": "Copied to clipboard.",
    "Đã sao chép nhật ký đồng bộ.": "Copied sync logs.",
    "Sao chép": "Copy",
    "Xuất thành tệp Word (.docx)": "Export as Word (.docx)",
    "Xuất thành bảng tính Excel (.xlsx)": "Export as Excel (.xlsx)",
    "Xuất thành bài trình chiếu PowerPoint (.pptx)": "Export as PowerPoint (.pptx)",
    "Xuất thành tài liệu PDF (.pdf)": "Export as PDF (.pdf)",
    "Không thể xuất tệp.": "Failed to export file.",
    "Thư mục": "Folder",
    "Xác nhận thao tác": "Confirm Action",
    "Xác nhận": "Confirm",
    "Hủy": "Cancel",
    "Đang thực hiện...": "Running...",
    "Đã xử lý.": "Done.",
    "Hoàn tác": "Undo",
    "Đã hoàn tác.": "Undone.",
    "Đã hủy thao tác này.": "Action cancelled.",
    "Đã hủy nhắc việc.": "Reminder cancelled.",
    "Đã xóa nhắc việc.": "Reminder removed.",
    "Nhắc việc": "Reminder",
    "Nhắc việc đang hẹn": "Scheduled Reminders",
    "Đặt lịch để nhận thông báo đúng giờ.": "Schedule desktop notifications on time.",
    "Chưa có nhắc việc nào đang hẹn": "No upcoming reminders",
    "Gõ 'Nhắc tôi ... lúc 15:30' trong Trò chuyện hoặc bấm '+ Nhắc việc'.": "Type 'Remind me ... at 15:30' in Chat or click '+ Reminder'.",
    "Thêm nhắc việc": "Add Reminder",
    "Thông tin nhắc việc": "Reminder details",
    "Nội dung": "Description",
    "Thời gian": "When",
    "sau 30 phút": "in 30 minutes",
    "Hãy nhập dạng: 'sau 30 phút', 'lúc 15:30', 'ngày mai 9h' hoặc 'YYYY-MM-DD HH:MM'.": "Try formats like 'in 30 minutes', 'at 15:30', 'tomorrow 9:00', or 'YYYY-MM-DD HH:MM'.",
    "Quy trình tự động": "Automations",
    "Bật từng quy trình khi cần dùng. Khi tắt Trợ lý AI trong Cài đặt, mọi lịch chạy tự động đều tạm dừng.": "Enable automations as needed. All scheduled runs pause when AI Assistant is turned off.",
    "Lịch sử chạy gần đây": "Recent Run History",
    "Chưa có lượt chạy nào": "No runs yet",
    "Bấm 'Chạy ngay' để thử quy trình này.": "Click 'Run Now' to test this automation.",
    "Chạy ngay": "Run Now",
    "Đang chạy...": "Running...",
    "Chạy thủ công": "Manual only",
    "Hằng ngày": "Daily",
    "Hằng tuần": "Weekly",
    "Theo dõi thư mục": "Watch folder",
    "Xóa": "Delete",
    "Tạo quy trình tự động": "New Automation",
    "Cấu hình quy trình": "Automation setup",
    "Tên quy trình": "Name",
    "Quy trình mới": "New automation",
    "Yêu cầu xử lý cho AI": "Request for AI",
    "Giờ chạy (HH:MM)": "Run time (HH:MM)",
    "Thư mục theo dõi": "Watch folder",
    "Định dạng xuất": "Output format",
    "Thông báo màn hình": "Desktop notification",
    "Lưu ghi chú (.md)": "Save note (.md)",
    "Xuất Word (.docx)": "Export Word (.docx)",
    "Xuất Excel (.xlsx)": "Export Excel (.xlsx)",
    "Xuất Slide (.pptx)": "Export Slides (.pptx)",
    "Xuất PDF (.pdf)": "Export PDF (.pdf)",
    "Lưu & Bật": "Save & Enable",
    "Lưu": "Save",
    "Đã lưu quy trình tự động.": "Automation saved.",
    "Đã xóa quy trình.": "Automation removed.",
    "Mở tệp": "Open file",

    # Backend helpers / Errors / Generic UI
    "Làm mới": "Refresh",
    "Đóng": "Close",
    "Đóng cửa sổ": "Close Window",
    "Đợi hoàn tất": "Wait to Finish",
    "Đang kiểm tra...": "Checking...",
    "Đang kết nối...": "Connecting...",
    "Đang tải...": "Loading...",
    "Đang gửi...": "Sending...",
    "Đang xử lý...": "Processing...",
    "(Trống)": "(Empty)",
    "Lỗi": "Error",
    "Họ và tên": "Full name",
    "Mật khẩu": "Password",
    "Không tạo được bản xem trước.": "Could not generate preview.",
    "Không đọc được nhật ký chẩn đoán.": "Could not read diagnostic logs.",
    "Không gửi được báo cáo.": "Could not submit feedback.",
    "Không thể kết nối tới máy chủ phản hồi NidoOS.": "Could not connect to NidoOS feedback server.",
    "Không tìm thấy trình hỗ trợ quản trị hệ thống.": "System management helper was not found.",
    "Cần quyền quản trị viên để thực hiện tác vụ này.": "Administrator privileges are required.",
    "Tác vụ quản trị mất quá nhiều thời gian — vui lòng kiểm tra lại kết nối máy chủ.": "Management task timed out — please check server connectivity.",
    "Đã hoàn tất tác vụ quản trị.": "Management task complete.",
    "Đã hủy xác thực quyền quản trị.": "Administrator authentication cancelled.",
    "Không thể hoàn tất tác vụ quản trị.": "Could not complete management task.",
    "Địa chỉ máy chủ tổ chức bắt buộc phải dùng kết nối an toàn HTTPS.": "Organization server URL must use HTTPS.",
    "Vui lòng nhập mã kích hoạt thiết bị hợp lệ.": "Please enter a valid device activation code.",
    "Tệp chứng chỉ quá lớn hoặc không đúng định dạng.": "Certificate file is too large or invalid.",
    "Tệp chứng chỉ nội bộ không đúng định dạng PEM.": "Internal certificate file is not valid PEM format.",
    "Không tìm thấy tệp chứng chỉ đã chọn.": "Selected certificate file not found.",
    "Trợ lý AI đang TẮT trên NidoOS. Mở tab Cài đặt để bật lại và đăng nhập ít nhất 1 tài khoản AI trước khi chạy tác vụ.": "AI Assistant is OFF on NidoOS. Open Settings to enable it and sign in to at least 1 AI account.",
    "Đã dừng tác vụ Trợ lý.": "Stopped Assistant task.",

    # Additional UI keys discovered during AST coverage audit
    "Tài khoản": "Accounts",
    "Quản lý Tài khoản Nido, tài khoản AI kết nối thêm và đồng bộ cài đặt.": "Manage your Nido Account, connected AI providers, and synced settings.",
    "Quản trị": "Manage",
    "Tổ chức / Trường học": "Organization / School",
    "Máy chủ và thiết bị": "Server and device",
    "Kết nối máy chủ tổ chức": "Connect organization server",
    "Kích hoạt kết nối thiết bị": "Activate device enrollment",
    "Tác vụ quản trị thiết bị": "Device management actions",
    "(Chứng chỉ nhúng từ tệp cấu hình)": "(Embedded certificate from config file)",
    "Tệp cấu hình quá lớn (tối đa 128 KB).": "Configuration file is too large (max 128 KB).",
    "Đang kiểm tra xung đột hệ thống...": "Checking for system conflicts...",
    "Cần khởi động lại máy": "Restart required",
    "Cài đặt trình điều khiển phần cứng": "Install hardware drivers",
    "Kết nối máy in mạng": "Connect network printer",
    "Sử dụng trình điều khiển tiêu chuẩn có sẵn trên hệ thống.": "Use standard built-in system drivers.",
    "Hiển thị trong ứng dụng Lịch của NidoOS": "Show in the NidoOS Calendar app",
    "Kết nối tài khoản AI": "Connect AI Account",
    "Đăng nhập Tài khoản Nido (dùng chung NidoOffice & NidoAgent) hoặc ít nhất 1 tài khoản trợ lý bên dưới": "Sign in to Nido Account (shared across NidoOffice & NidoAgent) or at least 1 assistant account below",
    "Đang kiểm tra tài khoản đã đăng nhập...": "Checking signed-in accounts...",
    "Kiểm tra lại": "Re-check",
    "Vui lòng đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý (Google/Gemini, ChatGPT, Claude).": "Please sign in to Nido Account or at least 1 assistant account (Google/Gemini, ChatGPT, Claude).",

    # v0.3.0 UI/UX Redesign strings
    "Trí nhớ cá nhân": "Personal Memory",
    "Chỉ lưu thói quen sử dụng của bạn — không bao giờ lưu mật khẩu hoặc khóa bảo mật.": "Only saves your everyday preferences — never stores passwords or security keys.",
    "Thêm hoặc cập nhật ghi nhớ mới": "Add or update a preference",
    "Chọn thói quen phổ biến hoặc đặt tên ghi nhớ riêng để Trợ lý điền sẵn lần sau.": "Pick a common habit or custom preference so the Assistant prefills it next time.",
    "Mục ghi nhớ": "Preference",
    "Tên khóa ghi nhớ": "Preference name",
    "Giá trị ưu tiên": "Preferred value",
    "Lưu vào bộ nhớ riêng tư": "Save to private memory",
    "Lưu cục bộ trên máy với quyền chỉ mình bạn đọc được.": "Stored locally on this device readable only by your account.",
    "Lưu ghi nhớ": "Save preference",
    "+ Thêm ghi nhớ": "+ Add preference",
    "Chưa có ghi nhớ cá nhân nào": "No personal preferences saved yet",
    "Mở mục Thêm ghi nhớ bên dưới để đặt thư mục lưu tệp hoặc chữ ký thư mặc định.": "Expand Add preference below to set a default save folder or email signature.",
    "Sửa": "Edit",
    "Trợ lý AI & Tài khoản": "AI Assistant & Accounts",
    "Ứng dụng kết nối": "Connected Apps",
    "Ứng dụng kết nối cùng Trợ lý": "Assistant Connected Apps",
    "Trạng thái sẵn sàng của từng công cụ trên NidoOS để Trợ lý thao tác an toàn.": "Live readiness of each NidoOS app tool for safe Assistant actions.",
    "Quyền riêng tư": "Privacy",
    "Hệ thống & Quản trị": "System & Management",
    "Chi tiết": "Details",
    "Cần cài": "Setup needed",
    "Chưa cài": "Not installed",
    "Có cập nhật": "Update available",
    "Nhập thông tin tại đây...": "Enter details here...",
    "Gửi thông tin": "Submit details",
    "Cần bổ sung vài thông tin trước khi thực hiện": "A few details are needed before running",
    "Cập nhật hệ thống": "System Updates",
    "Ứng dụng trên máy": "Installed Apps",
    "Máy in & Máy quét": "Printers & Scanners",
    "Đang kiểm tra trạng thái bản mới nhất": "Checking update status",
    "Đang kiểm tra bản mới trên hệ thống": "Checking for system updates",
    "Có bản cập nhật mới sẵn sàng cài đặt": "Updates ready to install",
    "Đang chạy bản ổn định mới nhất": "Running the latest stable release",
    "Các công cụ tối ưu riêng cho NidoOS": "Curated tools optimized for NidoOS",
    "Tự nhận máy in USB và Wi-Fi": "Auto-detects USB & Wi-Fi printers",
    "Chưa có": "None yet",
    "Cắm USB hoặc thêm máy in mạng": "Connect USB or add a network printer",
    "1. Bật Trợ lý AI": "1. Enable AI",
    "2. Đăng nhập tài khoản": "2. Sign In",
    "3. Sẵn sàng sử dụng": "3. Ready",

    # v0.3.1 Live VM Audit UI/UX Refinements
    "Ứng dụng AI": "AI Apps",
    "Thiết lập": "Set up",
    "Cài thêm": "Install",
    "Chưa kết nối": "Not connected",
    "Chưa kết nối — bấm để đăng nhập qua trình duyệt.": "Not connected — click to sign in via browser.",
    "Đã sẵn sàng — bấm để đăng nhập qua trình duyệt.": "Ready — click to sign in via browser.",
    "Đăng nhập Tài khoản Nido hoặc ít nhất 1 tài khoản trợ lý bên dưới.": "Sign in with a Nido Account or at least 1 assistant account below.",
    "Chọn nhanh một thói quen bên dưới để Trợ lý điền sẵn mỗi lần sử dụng:": "Pick a quick preset below so the Assistant prefills it for you:",
    "Thư mục lưu tệp": "Save folder",
    "Chữ ký thư": "Email signature",
    "Ngôn ngữ trả lời": "Reply language",
    "Tiếng Việt": "Vietnamese",
    "Đang tìm": "Scanning",

    # v0.3.7 Pure NidoOS End-User Copy Overhaul
    "AI ngoại tuyến trên máy": "Offline AI on this PC",
    "Anthropic Claude (Khóa kết nối)": "Anthropic Claude (Connection key)",
    "Bản cập nhật hệ thống quan trọng đã sẵn sàng và sẽ áp dụng sau khi khởi động lại máy.": "An important NidoOS update is ready and will apply after you restart.",
    "Bảo mật & nền tảng NidoOS": "NidoOS Security & Core",
    "Bật AI ngoại tuyến": "Enable Offline AI",
    "Bộ máy AI ngoại tuyến": "Offline AI Engine",
    "Bộ nhớ tạm hiện đang trống.": "Clipboard is currently empty.",
    "Chưa thể kiểm tra cập nhật NidoOS lúc này.": "Could not check for NidoOS updates right now.",
    "Chưa đăng nhập tài khoản AI. Vào mục Cài đặt để đăng nhập Tài khoản Nido, Google, ChatGPT, Claude hoặc bật AI ngoại tuyến.": "No AI account signed in. Open Settings to sign in with Nido Account, Google, ChatGPT, Claude, or enable Offline AI.",
    "Chọn tệp cấu hình": "Choose config file",
    "Chọn tệp cấu hình hoặc dán mã mời kết nối từ bộ phận IT.": "Choose a configuration file or paste an invite code from your IT team.",
    "Chọn tệp cấu hình phòng máy": "Choose organization config file",
    "Cài AI ngoại tuyến": "Install Offline AI",
    "Cài đặt ứng dụng từ tệp": "Install App from File",
    "Các tiện ích sẵn có vẫn hoạt động bình thường. Đăng nhập Tài khoản Nido, Google, ChatGPT hoặc bật AI ngoại tuyến để dùng Trợ lý AI.": "Built-in tools remain ready. Sign in with Nido Account, Google, ChatGPT, or enable Offline AI to use the AI Assistant.",
    "Các tính năng và ứng dụng NidoOS đều đang ở phiên bản mới nhất.": "All NidoOS features and apps are up to date.",
    "Cảnh báo thành phần hệ thống": "System component warning",
    "Cập nhật bảo mật": "Security Update",
    "Cập nhật bảo mật & nền tảng NidoOS": "Update NidoOS Security & Core",
    "Cập nhật bảo mật NidoOS": "Update NidoOS Security",
    "Cập nhật hệ thống NidoOS": "NidoOS System Updates",
    "Cập nhật tính năng mới, bản vá bảo mật và tối ưu hệ thống NidoOS.": "Install new NidoOS features, security patches, and system improvements.",
    "Dán mã cấu hình hoặc liên kết mời kết nối do bộ phận IT cung cấp:": "Paste the configuration code or invite link from your IT team:",
    "Dán nội dung vừa sao chép vào ô nhập": "Paste copied content into the input box",
    "Email": "Email",
    "Giải phóng RAM AI ngoại tuyến": "Free Offline AI RAM",
    "Google Gemini (Khóa kết nối)": "Google Gemini (Connection key)",
    "Khóa kết nối AI cá nhân": "Personal AI Connection Keys",
    "Khóa kết nối AI cá nhân (tùy chọn)": "Personal AI Connection Keys (optional)",
    "Không thể mở Cài đặt hệ thống NidoOS.": "Could not open NidoOS System Settings.",
    "Không tìm thấy Cài đặt hệ thống NidoOS.": "NidoOS System Settings could not be found.",
    "Kiểm tra độ an toàn": "Safety check",
    "Kết nối hộp thư, Google Drive, OneDrive và Lịch của bạn.": "Connect your mailbox, Google Drive, OneDrive, and Calendar.",
    "Lưu an toàn vào kho bảo mật NidoOS và kiểm tra kết nối ngay.": "Save securely in NidoOS Keyring and test connection now.",
    "Lưu cấu hình kết nối AI": "Save AI Connection",
    "Mô hình AI ngoại tuyến mặc định (ví dụ: gemma3:4b)": "Default offline AI model (e.g., gemma3:4b)",
    "Mở rộng khi cần dùng khóa kết nối riêng, AI ngoại tuyến hoặc cài đặt NidoOS.": "Expand for personal AI keys, offline AI, or NidoOS system settings.",
    "Nhập trực tiếp khóa Google Gemini, OpenAI, Anthropic hoặc địa chỉ máy chủ AI riêng.": "Enter Google Gemini, OpenAI, Anthropic keys, or a private AI server address.",
    "NidoOS đang hoàn tất cài đặt ứng dụng. Đóng cửa sổ lúc này chỉ ẩn thanh tiến trình; quá trình cài đặt vẫn tiếp tục an toàn.": "NidoOS is finishing app installation. Closing this window only hides progress; installation will complete safely.",
    "OpenAI (Khóa kết nối)": "OpenAI (Connection key)",
    "Sửa lỗi cài đặt": "Repair Installation",
    "Sửa lỗi cài đặt ứng dụng": "Repair App Installation",
    "Thêm vào Lịch NidoOS": "Add to NidoOS Calendar",
    "Tên mô hình AI ngoại tuyến không được để trống.": "Offline AI model name cannot be empty.",
    "Tính năng NidoOS": "NidoOS Features",
    "Tính năng gửi báo lỗi hiện chưa khả dụng trên máy này.": "Error reporting is not currently available on this device.",
    "Tương thích phần cứng & Thiết bị": "Hardware & Device Compatibility",
    "Tắt AI ngoại tuyến": "Turn off Offline AI",
    "Tự động cập nhật bảo mật chưa bật.": "Automatic security updates are off.",
    "Tự động cập nhật bảo mật đang bật.": "Automatic security updates are on.",
    "Đang chuẩn bị cài đặt AI ngoại tuyến...": "Preparing offline AI setup...",
    "Đang chuẩn bị công cụ cài đặt NidoOS...": "Preparing NidoOS setup utilities...",
    "Đang có tác vụ AI ngoại tuyến khác chạy.": "Another offline AI task is already running.",
    "Đang hoàn tất cài đặt": "Finishing Installation",
    "Đang kiểm tra AI ngoại tuyến...": "Checking offline AI...",
    "Đang kiểm tra mức độ tương thích với NidoOS...": "Checking compatibility with NidoOS...",
    "Đã dán nội dung từ bộ nhớ tạm.": "Pasted from clipboard.",
    "Đã tắt AI ngoại tuyến để giải phóng bộ nhớ RAM.": "Turned off offline AI to free RAM.",
    "Hệ thống và tất cả ứng dụng đi kèm NidoOS đều đang ở phiên bản mới nhất.": "NidoOS and all built-in NidoOS apps are up to date.",
    "Toàn bộ hệ thống NidoOS": "All NidoOS System Updates",
    "Đang kiểm tra bản cập nhật hệ thống và ứng dụng NidoOS...": "Checking NidoOS system and built-in app updates...",
    "Đề xuất cho NidoOS": "Recommended for NidoOS",
    "Ứng dụng mở rộng từ hệ sinh thái Nido tích hợp sâu Trợ lý AI — tùy chọn cài thêm hoặc gỡ bỏ bất cứ lúc nào.": "Optional Nido ecosystem apps deeply integrated with Nido AI — install or remove anytime.",
    "Địa chỉ máy chủ AI trên máy": "Local AI server address",
    "Xóa lịch sử trò chuyện": "Clear chat history",
    "Xóa cuộc trò chuyện này": "Delete this conversation",
    "Xóa toàn bộ lịch sử": "Clear all history",
    "Xóa lịch sử": "Clear history",
    "Đã xóa cuộc trò chuyện.": "Conversation deleted.",
    "Đã xóa toàn bộ lịch sử trò chuyện.": "All chat history cleared.",
    "Lịch sử trò chuyện đang trống.": "Chat history is already empty.",
    "Kiểm tra & khôi phục": "Diagnostics & Recovery",
    "Tình trạng máy": "System Health",
    "Cài đặt ứng dụng": "App Installations",
    "Bản sao lưu": "Backups",
    "Chưa kiểm tra": "Not checked",
    "Bấm Kiểm tra máy để xem chi tiết.": "Select Run Check to inspect details.",
    "Chưa phát hiện cài đặt dở.": "No incomplete app installations detected.",
    "Chưa sao lưu": "Not backed up",
    "Chọn thư mục để sao lưu an toàn.": "Choose a folder to create a safe backup.",
    "Kiểm tra máy": "Run Check",
    "Kiểm tra tình trạng hệ thống, dịch vụ AI và bảo mật thiết bị.": "Check overall system health, AI services, and device security.",
    "Kết quả kiểm tra gần nhất": "Latest check result",
    "Phân tách rõ mục đạt, cảnh báo, lỗi và mục chưa kiểm tra.": "Separates passed items, warnings, errors, and unchecked probes.",
    "Chi tiết từng mục kiểm tra": "Check item details",
    "Hiển thị các lỗi, cảnh báo và mục chưa kiểm tra khi không dùng mạng.": "Shows errors, warnings, and items skipped while offline.",
    "Sửa cài đặt ứng dụng": "Repair App Installations",
    "Xem trước thay đổi và hoàn tất các cài đặt còn dang dở an toàn.": "Preview changes and safely complete pending app installations.",
    "Kế hoạch sửa chữa hiện tại": "Current repair plan",
    "Bấm Xem kế hoạch để kiểm tra các gói bị ảnh hưởng trước khi thực thi.": "Select Preview Plan to check affected apps before applying changes.",
    "Xem kế hoạch": "Preview Plan",
    "Sửa cài đặt": "Repair Apps",
    "Nhật ký kiểm tra và khôi phục": "Diagnostics and recovery history",
    "Các lần sửa chữa và sao lưu gần đây trên thiết bị.": "Recent repair and backup actions on this device.",
    "Tạo bản sao lưu": "Create Backup",
    "Sao lưu chọn lọc tài liệu, cấu hình NidoOS và danh sách ứng dụng.": "Back up selected documents, NidoOS settings, and app inventory.",
    "Thư mục lưu bản sao lưu": "Backup destination folder",
    "Chọn thư mục": "Choose Folder",
    "Dung lượng khả dụng tại thư mục đích": "Available space at destination",
    "Tài liệu cá nhân": "Personal documents",
    "Sao lưu toàn bộ thư mục Tài liệu với dữ liệu gia tăng.": "Back up your Documents folder incrementally.",
    "Màn hình nền": "Desktop files",
    "Sao lưu tệp đang để ngoài màn hình nền.": "Back up files placed on your Desktop.",
    "Cấu hình NidoOS an toàn": "Safe NidoOS settings",
    "Không tự xuất mật khẩu hay khóa cá nhân; giữ nguyên chính sách tổ chức khi khôi phục.": "Excludes passwords/keys by default and preserves organization policies on restore.",
    "Danh sách ứng dụng đã cài": "Installed app list",
    "Ghi nhận danh mục ứng dụng để tiện cài lại trên máy mới.": "Records installed apps for easy setup on a new machine.",
    "Mã hóa toàn bộ bản sao lưu": "Encrypt entire backup",
    "Mã hóa tất cả tài liệu và cấu hình bằng AES-256 + HMAC (khuyến nghị khi lưu ra USB hoặc ổ ngoài).": "Encrypts all documents and settings with AES-256 + HMAC (recommended for USB or external drives).",
    "Kèm dữ liệu nhạy cảm có mã hóa": "Include encrypted sensitive data",
    "Nếu không bật Mã hóa toàn bộ, tài liệu thường chỉ được nén; riêng khóa và tài khoản luôn được mã hóa bằng mật khẩu.": "Without full-backup encryption, regular documents are only compressed; keys and account files are always encrypted with a passphrase.",
    "Mật khẩu mã hóa (tối thiểu 8 ký tự)": "Encryption passphrase (min 8 chars)",
    "Nhập lại mật khẩu mã hóa": "Confirm encryption passphrase",
    "Thực hiện và kiểm tra khôi phục": "Run backup and verify restore",
    "Kiểm tra bản sao lưu trên thư mục tạm để chắc chắn có thể khôi phục.": "Verify backup integrity and run a safe temporary restore test.",
    "Kiểm tra bản sao lưu": "Verify Backup",
    "Thử khôi phục": "Test Restore",
    "Chưa có nhật ký": "No history yet",
    "Các lần sửa chữa và sao lưu sẽ hiển thị tại đây.": "Recent repairs and backups will appear here.",
    "Đạt": "Pass",
    "Chọn thư mục lưu bản sao lưu": "Select backup destination folder",
    "Nhập trực tiếp đường dẫn thư mục vào ô bên trái.": "Enter the folder path directly in the field on the left.",
    "Đang kiểm tra trạng thái hệ thống...": "Checking system health...",
    "Ổn định": "Healthy",
    "Cần chú ý": "Attention needed",
    "Có lỗi": "Errors found",
    "Cảnh báo": "Warning",
    "Đang hoàn tất và sửa cài đặt ứng dụng...": "Completing and repairing app installations...",
    "Thao tác bị chặn để bảo vệ thành phần cốt lõi.": "Operation blocked to protect core system components.",
    "Hệ thống sẽ kiểm tra và đồng bộ lại các cài đặt ứng dụng. Bạn sẽ được yêu cầu nhập mật khẩu quản trị.": "The system will check and resync app installations. Administrator authentication will be requested.",
    "Xác nhận sửa cài đặt ứng dụng": "Confirm app installation repair",
    "Xác nhận sửa": "Confirm Repair",
    "Hãy chọn ít nhất một nhóm nội dung để sao lưu.": "Select at least one category to back up.",
    "Mật khẩu mã hóa phải dài ít nhất 8 ký tự.": "Encryption passphrase must be at least 8 characters.",
    "Hai lần nhập mật khẩu mã hóa không khớp.": "Encryption passphrases do not match.",
    "Đã sao lưu": "Backed up",
    "Không tạo được bản sao lưu.": "Could not create backup.",
    "Lỗi sao lưu": "Backup error",
    "Bản sao lưu chưa đạt kiểm tra.": "Backup verification failed.",
    "Nhập mật khẩu mã hóa để thử khôi phục bản sao lưu.": "Enter the encryption passphrase to test restoring this backup.",
    "Lưu ý: ổ đích không hỗ trợ phân quyền Unix 0600, nên bật Mã hóa toàn bộ.": "Note: destination drive does not enforce Unix 0600 permissions; full-backup encryption is recommended.",
    "Thử khôi phục chưa thành công.": "Test restore failed.",
    "Đã chặn": "Blocked",
    "Cần sửa": "Repair needed",
    "Đã sửa": "Repaired",
    "Các gói ứng dụng hiện tại đang ở trạng thái ổn định.": "Installed applications are in a healthy state.",
    "Giao diện": "Appearance",
    "Giao diện & Thanh menu": "Appearance & Top Bar",
    "Chế độ màu": "Color style",
    "Tối": "Dark",
    "Sáng": "Light",
    "Màu chủ đạo": "Accent palette",
    "Áp dụng cho cả chế độ Tối và Sáng theo bảng màu logo NidoOS": "Applies to both Dark and Light modes using NidoOS logo colors",
    "Ngọc bích": "Jade",
    "Hổ phách": "Amber",
    "Khói bạc": "Slate",
    "Màu chữ giao diện": "Interface text tone",
    "Tùy chỉnh sắc độ chữ tối ưu độ đọc trên thanh menu và ứng dụng": "Tune text tone for comfortable legibility across the shell and apps",
    "Dịu mắt": "Calm",
    "Sắc nét": "Crisp",
    "Ấm áp": "Warm",
    "Theo màu nhấn": "Accent tint",
    "Kiểu thanh menu": "Top bar layout",
    "Thanh menu": "Top bar",
    "Nổi 3 cụm": "Floating pills",
    "Liền mạch": "Solid bar",
    "Nổi": "Floating",
    "Liền": "Solid",
    "Thanh tác vụ dưới": "Bottom active bar",
    "Chỉ hiện ứng dụng đang mở; mở ứng dụng mới từ góc trái hoặc Super+K": "Shows open apps only; launch apps from the top-left menu or Super+K",
    "Viên nang": "Capsule",
    "Dải mảnh": "Focus rail",
    "Dock gọn": "Classic dock",
    "Thành phần thanh menu": "Top bar items",
    "Mờ nền kính": "Frosted blur",
    "Chấm không gian": "Workspace dots",
    "Tìm nhanh (Super+K)": "Quick search (Super+K)",
    "NidoBox trên thanh menu": "NidoBox in top bar",
    "Nút NidoAI trong menu nhanh": "NidoAI quick toggle",
    "Dock gọn nổi": "Compact floating dock",
    "Hệ sinh thái Nido": "Nido ecosystem",
    "Khôi phục": "Recovery",
    "Bật để dùng trợ lý, hoặc tắt để dùng ngoại tuyến.": "Turn on for assistant features, or off for offline use.",
    "Yêu cầu đăng nhập 1 tài khoản khi bật": "Requires signing in to one account when enabled",
    "SenBoard Global Keyboard": "SenBoard Global Keyboard",
    "Kiểu gõ tiếng Việt": "Vietnamese input style",
    "Ứng dụng thư tùy chọn": "Optional desktop email app",
    "Hệ thống cài sẵn Himalaya CLI v2.2.1. Bạn có thể mở kho ứng dụng để cài Hylki Mail sau khi hoàn tất.": "Himalaya CLI v2.2.1 is preinstalled. Open the app catalog after setup if you want the Hylki Mail desktop app.",
    "Mở kho cài Hylki Mail sau khi hoàn tất": "Open catalog to install Hylki Mail after setup",
    "Ứng dụng email giao diện đồ họa gọn nhẹ, tích hợp Trợ lý Nido (tùy chọn).": "Lightweight native email client with Nido Assistant integration (optional).",
}


def tr(text: str) -> str:
    """Translate an exact static Vietnamese UI string to English when active."""
    if not text or not is_en():
        return text
    return VI_TO_EN.get(text, text)
