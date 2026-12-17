---
name: ubuntu-nido-agent
description: >-
  Inspect NidoOS AI readiness, local capabilities, and OS skills, run structured
  NidoAgent tasks with file attachments and Office report export via nidoagent
  and nidoai CLIs, or launch and control NidoAgent Desktop IDE (nidoagent-desktop
  / nidoagent-ide, Git worktrees, NidoPulse/Rustrak local APM).
---

# Ubuntu-Nido Agent & Capabilities (`nidoagent` / `nidoai`)

Use this skill to discover what native tools and AI backends are ready on the
local Ubuntu-Nido system, sync OS skills across installed agent CLIs, or
delegate document-aware queries through `nidoagent`.

## Preflight & Capability Discovery

Check local tools, installed agent CLIs (`agy`, `codex`, `claude`), and OS skills
(zero network calls, works even when AI gateway is stopped):

```bash
nidoagent capabilities --json
```

Check full AI gateway, Nido Account SSO & signed-in agent readiness:

```bash
nidoagent status
nidoagent account status --json
nidoagent account sync --json
nidoai doctor
```

## Managing Ubuntu-Nido OS Skills

List bundled OS skills:

```bash
nidoagent skills list --json
```

Sync OS skill symlinks into user agent directories (`~/.agents/skills`,
`~/.gemini/config/skills`, `~/.claude/skills`, `~/.codex/skills`) AND register
built-in local NidoOS MCP servers (`nido-kb`, `nidooffice`, `nidocut`, and
`hylki` once an email account is configured in `~/.config/hylki/accounts.toml`)
across Antigravity (`~/.gemini/config/mcp_config.json`), Claude Code
(`~/.claude.json`), Codex (`~/.codex/config.toml`), and Gemini CLI
(`~/.gemini/settings.json`) without overwriting user overrides or re-enabling
disabled servers:

```bash
nidoagent skills sync --json
nidoagent mcp list --json
nidoagent mcp sync --json
```

## PA4 App Control RAG & Dual-Store (`nidoagent kb` / `nido-kb`)

Query the local SQLite FTS5 App Control Knowledge Base (Kho A: What, Where, Actions,
Steps, Required Ask Slots, I/O Contracts & Live Preconditions) and manage
non-secret `0600` user preferences (Kho B):

```bash
nidoagent kb sync --json
nidoagent kb router --json
nidoagent kb query "co mail moi khong" --json
nidoagent kb preflight email --json
nidoagent kb validate email.draft_reply '{}' --json
nidoagent memory list --json
```

Register `nidoagent kb mcp` (or `/usr/bin/nido-kb mcp`) as a stdio MCP server
to expose `kb_router`, `kb_search`, `kb_get_app`, `kb_preflight`,
`kb_validate_action`, and `kb_memory_list` dynamically to any agent.

## Running Structured Tasks (`nidoagent ask`)

Ask a question or analyze attached Office/text files and get structured JSON:

```bash
nidoagent ask --json --file /path/to/contract.docx "Tom tat dieu khoan chinh"
```

Generate a Word or Excel report directly from the response:

```bash
nidoagent ask --json --file /path/to/input.docx --out /path/to/summary.xlsx "Lap bang tong hop"
```

Returns JSON:

```json
{
  "ok": true,
  "version": "0.2.1",
  "backend": "gateway",
  "model": "...",
  "reply": "...",
  "attachedFiles": ["/path/to/input.docx"],
  "outPath": "/path/to/summary.xlsx"
}
```

## Conversation History & Resume

List, search (Vietnamese diacritic-insensitive), inspect, or clear local conversation history stored with `0600` permissions in `~/.nidoai/history.jsonl`, or resume a previous interactive chat session:

```bash
nidoagent history list --json
nidoagent history search --json "<keyword>"
nidoagent history show last --json
nidoagent history clear --json
nidoagent chat --resume last
```

Privacy & retention controls: pass `--no-history` per command, set `NIDOAGENT_HISTORY=0`, or set `"historyEnabled": false` in `~/.config/ubuntu-nido/ai-policy.json`.

## NidoAgent Desktop IDE (`nidoagent-desktop` & `nidoagent-ide`)

When the optional `nidoagent-desktop` package is installed from the NidoOS APT repository (`sudo apt install nidoagent-desktop`), NidoOS provides the full multi-agent AI Coding IDE at `/opt/NidoAgent`:

- **Launch & Update:** `nidoagent-desktop` (enforces NidoOS Managed Policy & blocks launch cleanly during Exam Mode), `nidoagent-desktop --check-update`, `sudo nidoagent-desktop --update`.
- **Isolated IDE CLI:** `/usr/local/bin/nidoagent-ide` (alias `nidoagent-desktop --cli`) runs the IDE's own CLI (`projects`, `terminals`, `browser`, `computer`, `emulator`, `automations`, `session-search`, `skills`) without shadowing `/usr/bin/nidoagent`.
- **NidoOS Native Wiring:** Automatically discovers NidoAI Gateway (`127.0.0.1:18090`, injecting loopback OpenAI-compatible env into 11 CLI agents), discovers OS Skills directly from `/usr/share/ubuntu-nido/skills`, supports `nidoagent://` and `orca://pair` deep links, and runs local **NidoPulse / Rustrak APM** (`http://127.0.0.1:18080`, bridge `18081`, requiring `sqlite3`).

## Guardrails

- Respect user AI policy: if `aiEnabled` is `false` in `nidoagent status`, do not bypass it; direct the user to `nido-hub --onboarding`.
- Never print or log raw API keys or `NIDOAI_CLIENT_TOKEN` from `~/.nidoai/.env.local`.
