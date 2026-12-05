# NidoOffice CLI & Desktop (`nidooffice --json`)

- Hỗ trợ đầy đủ 6 ứng dụng tích hợp: **Docs (`.docx`)**, **Sheets (`.xlsx`, Rust `xlsx-sidecar`)**, **Slides (`.pptx`)**, **PDF (`.pdf`, ký số USB Token PKCS#11)**, **Markdown (`.md`)**, và **HTML (`.html`)**, kèm Live Print Preview & CUPS/Print to PDF.
- Luôn kiểm tra `nidooffice capabilities --json` và tra cứu schema qua `nidooffice guide <docs|sheets|slides> --json`.
- Tạo file trực tiếp bằng `nidooffice create --type <docx|xlsx|pptx|pdf> --out <file> --from - --json`.
- Chuyển đổi định dạng giữa `pdf|docx|xlsx|pptx|md|html|csv`: `nidooffice convert <src> --to <fmt> --json`.
- Đọc/tóm tắt tệp dùng `nidooffice info <file> --json` + `nidooffice read <file> --json`; đọc vùng đang chọn trong GUI bằng `nidooffice selection <file> --json`.
- Mở trực tiếp tới đúng vị trí trong GUI: `nidooffice open <file> [--slide n [--el id] | --block n | --range Sheet!A1:D5 | --page n]` hoặc `nidooffice://open?path=<path>`.
- MCP stdio server tích hợp: `nidooffice mcp`.
- Với PPTX: chạy thêm `nidooffice slides audit <file> --json` và `nidooffice render <file> --out <dir> --json` để tránh tràn chữ.
