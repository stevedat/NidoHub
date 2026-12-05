---
name: ubuntu-nido-cut
description: >-
  Control NidoCut non-linear video editing projects cleanly via the nidocut CLI,
  nidocut-mcp server, and nidocut:// deep links, connected to NidoAI Gateway.
---

# NidoCut Integration (`nidocut` & `nidocut-mcp`)

Use `nidocut` (or `nidocut-mcp` over stdio MCP) when the user asks to inspect, edit, caption, add voiceover, review, or export a `.nidocut` / `project.nidocut.json` video editing project alongside the NidoOS / NidoHub workflow.

## 1. Preflight & Open State

Check availability first (NidoCut is an optional recommended app on NidoOS Linux — install via **NidoHub → Apps → Recommended for NidoOS** or `sudo apt install nidocut`):

```bash
nidoagent capabilities --json
nidocut app version
nidocut context get
nidocut timeline get
```

To launch or focus a specific project in the NidoCut desktop app via `nidocut://` deep link:

```bash
# macOS
open "nidocut://open?path=/absolute/path/to/project.nidocut.json"

# Linux (when a nidocut:// handler is registered)
xdg-open "nidocut://open?path=/absolute/path/to/project.nidocut.json"
```

## 2. Core Inspection & Safe Editing Rules

- **Always read before mutating:** Inspect `nidocut context get`, `nidocut timeline get`, `nidocut media inventory`, and `nidocut media transcript` before calling any mutating timeline operation.
- **Inspect actual visuals:** Render stills or timeline sheets via `nidocut media frames`, `nidocut media strip`, or `nidocut ui frame` instead of guessing framing, text overlap, or cuts.
- **Keep edits undoable & atomic:** Prefer structured `timeline apply` / library placement commands that execute cleanly as single undo steps.
- **Verification before finish:** Run `nidocut review run` and `nidocut review measure` after major timeline edits to check gaps, audio levels, and caption collisions.

## 3. Common Domain Workflows

```bash
# Inspect project media inventory and transcripts
nidocut media list
nidocut media transcribe --media <id>

# Generate captions or synthesize voiceover
nidocut captions generate
nidocut voice speak --text "..." --place

# Run automated timeline quality review
nidocut review run
```

## 4. Shared AI Backend (NidoHub)

NidoCut's `AI Editor` (`nidocut.director`) connects directly to the local **NidoHub AI Gateway** (`~/.nidoai/runtime.json`, `http://127.0.0.1:18090/v1`) with OpenAI-compatible tool calling and SSO authentication—no duplicated API key configuration is required.
