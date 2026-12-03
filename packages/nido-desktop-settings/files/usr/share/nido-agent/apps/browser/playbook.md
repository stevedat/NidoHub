# Browser Companion & Firefox DEB

- Kiểm tra nhanh: `nido-browser-host --health-check` và `/usr/libexec/nido-browser-companion/nido-browser-policy-sync --status --json`.
- Deep link trong hệ sinh thái: `nidohub://ai`, `nidohub://browser`, `nidooffice://`, `nidobox://drop`, `nidobox://cast`.
- Nếu extension chưa xuất hiện trên Firefox, kiểm tra lại đồng bộ policy (`nido-browser-policy-sync`) và trạng thái ký AMO (`amoSigned: true`).
