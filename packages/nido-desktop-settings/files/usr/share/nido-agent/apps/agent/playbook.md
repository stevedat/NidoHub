# NidoAgent, NidoAI & Kho tri thức RAG cục bộ (`nido-kb`)

- Khả năng sẵn có trên máy: `nidoagent capabilities --json` và `nidoagent kb router --json`.
- Truy vấn 6 trục của bất kỳ app nào: `nidoagent kb query "<intent>" --json`.
- Kiểm tra điều kiện sống/chết trước khi chạy: `nidoagent kb preflight <appId> --json`.
- Kiểm tra slot thiếu & luật an toàn bằng code: `nidoagent kb validate <actionId> '<paramsJson>' --json`.
- Lưu sở thích an toàn (Kho B `0600`, không chứa bí mật): `nidoagent memory set <key> <value> --json`.
