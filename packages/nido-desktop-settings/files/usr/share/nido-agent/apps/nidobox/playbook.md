# NidoBox Utilities & Studio (`nidobox --json`)

- `nidobox capabilities --json`: kiểm tra Tesseract, OCR AI, `ffmpeg` và NidoOffice.
- `nidobox ocr <ảnh> --preserve-tables --json` & `nidobox ocr-to-office <ảnh> --type docx|xlsx --json`: bóc bảng/chữ tiếng Việt sang Office; `nidobox translate --to auto|vi|en --json`: dịch nhanh Anh–Việt.
- `nidobox image convert <files> --format webp|jpg|png --json`: nén & đổi đuôi ảnh.
- `nidobox archive <inspect|extract|create> <files> --json`: xử lý ZIP/7Z chuẩn tiếng Việt UTF-8.
- GUI Studio (Ảnh & Video): chụp màn hình (`nidobox --capture` / `nidobox://capture`), quay màn hình (PipeWire/GStreamer Wayland hoặc `ffmpeg` X11 kèm âm thanh máy/micro) & trình sửa video nhanh (trim, cắt đoạn giữa, crop, che mờ, đổi tốc độ, xuất MP4 qua `ffmpeg`).
- `nidobox --share <files...>`: chia sẻ LAN QR nhanh; `nidobox drop status|stop --json`: kiểm tra/dừng NidoDrop.
- `nidobox://drop` · `nidobox://cast` · `nidobox://kvm` · `nidobox://capture` · `nidobox://studio`: mở nhanh công cụ qua deep link.
