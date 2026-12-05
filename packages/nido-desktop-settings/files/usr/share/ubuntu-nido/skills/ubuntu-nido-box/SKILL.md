---
name: ubuntu-nido-box
description: >-
  Use NidoOS system utilities via NidoBox headless CLI (--json) and Studio GUI:
  screen capture, screen recording & quick video editor (trim, cut, crop, blur,
  speed, MP4 export), offline/AI OCR with PII detection & EN-VI translation,
  batch image conversion/resize, Vietnamese/CJK-safe archive
  inspect/extract/create, NidoDrop LAN QR sharing with Live View & Touch-back,
  NidoKVM cross-device LAN sharing, and read-only external/NTFS drive inspection.
---

# Ubuntu-Nido Utilities (`nidobox`)

Use this skill when the user on Ubuntu-Nido needs offline or Agent OCR, batch
image conversion/resizing, safe archive inspection/extraction/creation
preserving Vietnamese/CJK filenames, LAN QR file sharing, screenshot capture,
or read-only inspection of external/NTFS drives.

All headless subcommands run directly via `/usr/bin/nidobox` without opening a
GUI window and support `--json` for structured output (returning
`{"ok": false, "error": "..."}` on stderr with non-zero exit on failure).

## Preflight

Verify NidoBox engine, distro, OCR, AI policy/connectivity, and NidoOffice availability first:

```bash
nidobox capabilities --json
nidobox version --json
nidobox --self-test
```

`nidobox capabilities --json` reports:
- `engineAvailable` & `ecosystem`
- `ocr` (`mode`: `system` | `agent` | `unavailable`, installed Tesseract languages, Vision fallback)
- `ai` (`policyEnabled`, `gatewayReachable`, `primaryKind`, `textAvailable`, `textModel`, `visionAvailable`, `visionModel`)
- `nidoofficeAvailable` (`true` when `nidooffice` CLI is installed)

Notice that NidoOS AI integration respects NidoHub's AI ON/OFF policy (`~/.config/ubuntu-nido/ai-policy.json` and `~/.nidoai/.env.local`), wakes `nidoai-gateway.service` on-demand when needed (zero idle RAM), and separates **Text AI** (supported by all backends including Tài khoản Nido, Gemini, OpenAI, Anthropic, and Ollama) from **Vision AI** (Gemini, OpenAI, Anthropic, or vision-capable Ollama models like `gemma3`/`qwen2.5vl`).

## Headless Agent-Native Workflows (`--json`)

### 1. Offline / AI OCR (with Table Preservation), Translation & NidoOffice Export

Extract text from screenshots, scanned invoices, receipts, or photos:

```bash
# Structured JSON (auto prefers offline Tesseract vie+eng; agent uses NidoAI Vision)
nidobox ocr /path/to/image.png --mode auto --json

# AI Vision OCR preserving complex layouts and tables as Markdown pipe tables
nidobox ocr /path/to/invoice.png --mode agent --preserve-tables --json

# Plain text for shell pipelines (e.g. pipe into nidooffice create)
nidobox ocr /path/to/image.png --mode system

# Translate EN <-> VI via NidoAI Gateway (works with Nido Account, Gemini, OpenAI, Ollama)
nidobox translate --text "Total revenue increased by 24%" --to vi --json
nidobox ocr /path/to/doc.png --mode auto | nidobox translate --to auto

# End-to-end 1-step image -> editable Word (.docx) or Excel (.xlsx) via NidoOffice
nidobox ocr-to-office /path/to/report.png --type docx --out /tmp/report.docx --json
nidobox ocr-to-office /path/to/table.png --type xlsx --mode agent --out /tmp/table.xlsx --json
```

### 2. Batch Image Conversion & Resizing

Convert and optionally resize one or more images (`webp`, `jpg`, `png`, `bmp`)
using the Rust engine (`--max-dim 0` preserves original dimensions):

```bash
nidobox image convert --format webp --quality 85 --max-dim 0 --json /path/a.png /path/b.jpg
nidobox image convert --format jpg --quality 82 --max-dim 1600 --json /path/photo.png
```

### 3. Safe Archive Inspect, Extract, and Create (Vietnamese / CJK Safe)

Inspect, extract, or create archives (`.zip`, `.7z`, `.tar.*`, `.rar`) without
mojibake or zip-slip traversal:

```bash
# Inspect archive entries safely without extracting
nidobox archive inspect /path/to/archive.zip --json

# Extract one or more archives (optional --dest directory)
nidobox archive extract --dest /path/to/output --json /path/to/archive.zip

# Create a .zip or .7z archive from files or directories
nidobox archive create --out /path/to/bundle.zip --format zip --json /path/dir_or_file
```

### 4. NidoDrop LAN Station, Live View & NidoKVM

Check whether a local NidoDrop QR station (TCP `54321`) is running or stop it headlessly:

```bash
nidobox drop status --json
nidobox drop stop --json
```

In the desktop GUI (`nidobox`), the NidoDrop tab also provides:
- **Live View, NidoCast WebRTC & Touch-back (`54321/tcp` + `54323/udp` DTLS-SRTP, RFC1918 LAN-only via UFW):** stage an image or cast/extend the display via PipeWire ScreenCast (`VIRTUAL` or `MONITOR`) to LAN mobile/tablet browsers with optional remote touch/trackpad & Vietnamese Unicode keyboard input (powered by `/dev/uinput` with automatic `systemd-logind` `uaccess` ACL + `wl-clipboard`/`xclip`).
- **NidoKVM (TCP `54322`, RFC1918 LAN-only via UFW):** share mouse, keyboard, and 2-way clipboard across macOS, Windows, and Linux machines on the same LAN. Client mode works immediately via `/dev/uinput`; Host mode requires adding the user to the `input` group (`sudo usermod -aG input "$USER"` + re-login) to read `/dev/input/event*`.

### 5. External & NTFS Drives (Read-Only)

List removable/NTFS partitions without modifying mount or filesystem state:

```bash
nidobox drives --json
```

### 6. Capture Studio: Screen Recording & Quick Video Editor (GUI)

In the desktop GUI (`nidobox` → **Studio** → **Video** mode, or `nidobox://studio`), NidoBox provides native screen recording and quick video editing across Wayland (PipeWire + GStreamer `x264enc`/`openh264enc`/`vp8enc` + PulseAudio/PipeWire system & mic audio) and X11 (`ffmpeg`):
- **Capture targets:** Full screen, single window, or selected region with optional 3s countdown, duration limit (1–10m), and pause/resume.
- **Quick Video Editor (`ffmpeg` / `ffprobe`):** Trim In/Out, middle-segment cut, aspect ratio crop, multi-region blur/redact, playback speed (`0.5x–2x`), mute audio, frame-grab directly into Image Studio, and MP4 export.

## Desktop GUI Shortcuts

When a graphical Wayland/X11 session (`WAYLAND_DISPLAY` or `DISPLAY`) is active:

```bash
# Open Capture & OCR and take a screenshot (same as Super+Shift+S)
nidobox --capture

# Open NidoDrop LAN QR sharing directly with selected files
nidobox --share /path/to/file1.pdf /path/to/file2.png

# Open NidoBox deep links via xdg-open
xdg-open nidobox://capture   # or nidobox://ocr, nidobox://studio, nidobox://drop, nidobox://cast, nidobox://kvm
```

## Guardrails

- Run `nidobox capabilities --json` before invoking `nidobox ocr` so you know
  whether offline `system` OCR or `agent` OCR is available.
- Always inspect untrusted archives with `nidobox archive inspect <file> --json`
  before extracting into shared directories.
- GUI actions (`--capture`, `--share`) require an active Wayland/X11 session.
- `nidobox drives --json` is strictly read-only; never invoke NTFS repair or
  destructive disk operations without explicit user confirmation.
