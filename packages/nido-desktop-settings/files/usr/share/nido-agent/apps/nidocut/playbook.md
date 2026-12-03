# NidoCut Video Editing (`nidocut` & `nidocut-mcp`)

- Preflight trước khi thao tác: `nidoagent capabilities --json` -> `capabilities.video`.
- Nếu `video.nidocut == false` và `video.mcp == false`: báo rõ trạng thái chưa cài đặt trên Linux thay vì chạy lệnh lỗi.
- Khi đã cài: luôn đọc `nidocut context get`, `nidocut timeline get` trước khi sửa, và `nidocut review run` sau khi chỉnh timeline.
