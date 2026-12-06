# NidoAgent IDE & CLI, NidoAI Gateway, NidoPulse & Kho tri thức RAG cục bộ (`nido-kb`)

- Khả năng sẵn có trên máy (gồm `ide.desktop`, `ide.cli`, `ide.rustrak`): `nidoagent capabilities --json` và `nidoagent kb router --json`.
- Truy vấn 6 trục của bất kỳ app nào: `nidoagent kb query "<intent>" --json`.
- Kiểm tra điều kiện sống/chết trước khi chạy: `nidoagent kb preflight <appId> --json`.
- Kiểm tra slot thiếu & luật an toàn bằng code: `nidoagent kb validate <actionId> '<paramsJson>' --json`.
- Lưu sở thích an toàn (Kho B `0600`, không chứa bí mật): `nidoagent memory set <key> <value> --json`.
- **NidoAgent Desktop IDE (`nidoagent-desktop`, gói tùy chọn trong kho APT NidoOS — `sudo apt install nidoagent-desktop`):** hỗ trợ 100% tiếng Việt, điều phối đa tác nhân AI trên Git Worktrees, NidoPulse / Rustrak local APM (`http://127.0.0.1:18080`, bridge `18081`), tự động nối NidoAI Gateway (`127.0.0.1:18090`) cho 11 CLI agent, tự đọc OS Skills từ `/usr/share/ubuntu-nido/skills`, tôn trọng Managed Policy / Chế độ Thi, và cung cấp CLI riêng `/usr/local/bin/nidoagent-ide` (`nidoagent-desktop --cli`) + deep links `nidoagent://` & `orca://pair`.
