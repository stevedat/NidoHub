# NidoOffice CLI (`nidooffice --json`)

- Luôn kiểm tra `nidooffice capabilities --json` và tra cứu schema qua `nidooffice guide <docs|sheets|slides> --json`.
- Tạo file trực tiếp bằng `nidooffice create --type <docx|xlsx|pptx|pdf> --out <file> --from - --json`.
- Đọc/tóm tắt tệp dùng `nidooffice info <file> --json` + `nidooffice read <file> --json`.
- Với PPTX: chạy thêm `nidooffice slides audit <file> --json` để tránh tràn chữ.
