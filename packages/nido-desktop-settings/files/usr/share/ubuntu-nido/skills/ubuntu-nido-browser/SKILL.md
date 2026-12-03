---
name: ubuntu-nido-browser
description: >-
  Manage and verify Nido Browser Companion on NidoOS (Firefox Release native DEB
  default engine + Chromium/Chrome/Edge), check Native Messaging Host health,
  sync Enterprise Policies, inspect AMO Unlisted signing, and trigger NidoOS
  ecosystem deep links (nidohub://, nidooffice://, nidobox://, nidofleet://).
---

# NidoOS Browser Companion (`nido-browser-companion`)

NidoOS keeps the official **Mozilla Firefox Release native DEB** (updated directly
from `packages.mozilla.org`, never the Ubuntu Snap wrapper) as the default
browser engine, deeply bound to the NidoOS ecosystem via `nido-browser-companion`
and the pure-Rust Native Messaging Host (`/usr/libexec/nido-browser-companion/nido-browser-host`).

## Preflight & Diagnostics

Check the Native Messaging Host binary, AMO Unlisted `.xpi` signature, and
Enterprise Policy sync status:

```bash
/usr/libexec/nido-browser-companion/nido-browser-host --health-check
/usr/libexec/nido-browser-companion/nido-browser-policy-sync --status --json
nido-doctor --json
```

Sync NidoOS base browser policies cleanly (automatically preserves Fleet policy
when `/etc/nido-fleet/policy.json` is active):

```bash
sudo /usr/libexec/nido-browser-companion/nido-browser-policy-sync
```

## Capabilities Bridged to NidoOS Ecosystem

1. **NidoAI Sidebar (`127.0.0.1:18090` / `18095`)**: Fail-closed respects
   `/etc/ubuntu-nido/ai-disabled` and Exam Mode lockouts; isolates untrusted DOM
   contexts inside `<instruction_boundary>` tags and strips browser `Origin`.
2. **NidoOffice Offline Viewer (`nidooffice://`)**: Renders `.docx`, `.xlsx`,
   `.pptx`, and `.pdf` inside the extension using an isolated same-origin viewer
   and hands off edited/saved files via `nidooffice://open?path=...`.
3. **NidoBox & NidoDrop (`nidobox://`)**: Shares active tab URLs, selections,
   images, or files into local NidoDrop/NidoCast (`127.0.0.1:54321`) or fallback
   outbox, and opens NidoBox views via `nidobox://drop`, `nidobox://cast`,
   or `nidobox://ocr`.
4. **NidoHub & Fleet Deep Links (`nidohub://`, `nidofleet://`)**:
   - `nidohub://ai` — Open NidoAssistant workspace
   - `nidohub://apps` — Open NidoHub App Center
   - `nidohub://browser` — Inspect Browser Companion status in NidoHub Settings
   - `nidofleet://enroll` — Focus Fleet Lab / Organization enrollment

## Firefox Release Signing Note (Phương án A)

Official Firefox Release requires `.xpi` packages to carry a Mozilla AMO signature
(free automated **Unlisted / Self-distributed** via `web-ext sign --channel=unlisted`).
Once signed and packaged at `/usr/share/nido-browser-companion/browser-companion@nido-holdings.com.xpi`,
both `nido-browser-policy-sync` and Fleet `policy_applier.py` automatically
upgrade Firefox Enterprise Policy to `force_installed`.
