# NidoOS App Integration Contract (v1)

**Status:** Active (`contractVersion: 1`)
**Scope:** Integration boundary between upstream generic Linux desktop applications (`NidoBox`, `NidoOffice`, `SenBoard`, `NidoCut`, `NidoAgent`, `Hylki`, `Firefox/Browser Companion`) and the `NidoOS` / `NidoHub` operating system layer.

---

## 1. 2-Tier Architecture Principle

NidoOS strictly separates **application business logic** from **OS host plumbing** so every app maintains **one unified generic Linux build** across Ubuntu, Debian, Fedora, Arch, Flatpak, and NidoOS:

| Layer | Owner | Responsibilities | Forbidden Responsibilities |
| --- | --- | --- | --- |
| **Tier 1 — Upstream Generic Linux App** | Each app repository (`nidobox`, `nidooffice`, `nidocut`, `nidoagent`, `vielotus`, `hylki`) | Core app features, standard POSIX locale (`LC_ALL → LANGUAGE → LC_MESSAGES → LANG`), standard XDG paths, open control protocols (`cli-json`, `mcp-stdio`, `mcp-unix`, `uri-scheme`), OpenAI-compatible AI client (`OPENAI_BASE_URL` / `OPENAI_API_KEY` or Host Contract v1 discovery), universal Linux release artifacts (`SHA256SUMS.txt`). | Hardcoding `/usr/libexec/ubuntu-nido/*`, `~/.config/ubuntu-nido/*`, `~/.cache/ubuntu-nido/*`, `/usr/bin/nido-hub`, `/usr/bin/nido-telemetry`, calling `systemctl --user start nidoai-gateway.service`, or branching UI behavior on `/etc/nido-release`. |
| **Tier 2 — NidoOS Host & App Adapter** | `NidoHub` (`nido-desktop-settings`, `nido-hub`, `nido-ime-bridge`, `nidooffice-desktop`, `nidoagent-desktop`) | Publishes `/usr/share/nido-app-contract/host.json`, exports `NIDO_HOST_*` session environment variables, provides `/usr/libexec/ubuntu-nido/nido-host-bridge` for privileged/OS actions (waking `nidoai-gateway`, opening NidoHub Settings/Updates, forwarding crash reports), maintains per-app KB manifests (`manifest.json`), `playbook.md`, OS skills, AppArmor, Polkit, trays, URI handlers, and upstream runtime fetchers. | Embedding duplicate app core logic inside `nido-desktop-settings` or forking per-distro application binaries solely for NidoOS integration. |

---

## 2. Host Discovery Contract (`contractVersion: 1`)

Applications discover host integration capabilities in strict priority order:

1. **Explicit `NIDO_HOST_*` session environment variables** (highest priority; overrides descriptor values).
2. **Declarative root-owned descriptor JSON** at `${NIDO_HOST_CONTRACT_FILE:-/usr/share/nido-app-contract/host.json}`.
   - Generic Linux distros do **not** install this file.
   - Setting `NIDO_HOST_CONTRACT_FILE=none` (or `""`, `"0"`, `"false"`) explicitly disables host descriptor discovery (used by generic Linux tests and standalone mode).
3. **Standard generic Linux fallback** when neither `NIDO_HOST_*` nor the descriptor is present:
   - AI connects only via explicit `OPENAI_BASE_URL` + `OPENAI_API_KEY` (or explicit `NIDOAI_BASE_URL` / `NIDOAI_HOME`) or local Ollama (`127.0.0.1:11434`), with **zero** implicit NidoOS `~/.nidoai` probing or `systemctl` calls.
   - UI labels fall back to neutral names (`"AI Assistant"`, `"local AI or OpenAI-compatible API"`), and host-only chrome (NidoHub buttons, OS update banners, crash telemetry hooks, lightweight tray delegation) stays cleanly hidden.

### 2.1 Host Descriptor Schema (`/usr/share/nido-app-contract/host.json`)

Validated against [`docs/schemas/host-contract-v1.schema.json`](./schemas/host-contract-v1.schema.json) alongside [`ai-policy-decision-v1.schema.json`](./schemas/ai-policy-decision-v1.schema.json) and [`app-manifest-v1.schema.json`](./schemas/app-manifest-v1.schema.json). Zero-dependency reference SDKs are available in [`sdk/python/nido_host.py`](../sdk/python/nido_host.py) and [`sdk/js/nido_host.mjs`](../sdk/js/nido_host.mjs) (see [`sdk/README.md`](../sdk/README.md)).

```json
{
  "contractVersion": 1,
  "platform": "linux",
  "edition": "nidoos-distro",
  "hostName": "NidoOS",
  "hostUiName": "NidoHub",
  "bridgeBin": "/usr/libexec/ubuntu-nido/nido-host-bridge",
  "transports": ["http-loopback", "uds", "cli-json", "mcp-unix", "uri-scheme"],
  "ai": {
    "policyFile": "~/.config/ubuntu-nido/ai-policy.json",
    "envFile": "~/.nidoai/.env.local",
    "runtimeFile": "~/.nidoai/runtime.json",
    "managedPolicyFile": "/etc/ubuntu-nido/managed-policy.json",
    "defaultPort": 18090,
    "stateCommand": ["/usr/libexec/ubuntu-nido/nido-host-bridge", "ai-state"],
    "wakeCommand": ["/usr/libexec/ubuntu-nido/nido-host-bridge", "wake-ai"],
    "settingsCommand": ["/usr/libexec/ubuntu-nido/nido-host-bridge", "open-ai-settings"]
  },
  "updates": {
    "statusFile": "~/.cache/ubuntu-nido/update-status.json",
    "openCommand": ["/usr/libexec/ubuntu-nido/nido-host-bridge", "open-updates", "{app}"]
  },
  "telemetry": {
    "crashHookCommand": ["/usr/libexec/ubuntu-nido/nido-host-bridge", "report-crash"]
  },
  "apps": {
    "nidobox": {
      "trayBin": "/usr/libexec/ubuntu-nido/nidobox-tray",
      "trayDbusName": "com.nidoholdings.NidoBoxTray",
      "uriHandler": "/usr/libexec/ubuntu-nido/nido-box-uri-open"
    },
    "email": {
      "mcpBridgeBin": "/usr/libexec/ubuntu-nido/hylki-mcp-service",
      "cliBin": "/usr/bin/nido-mail",
      "socket": "$XDG_RUNTIME_DIR/hylki/mcp.sock"
    }
  }
}
```

### 2.2 Session Environment Variables (`NIDO_HOST_*`)

Emitted idempotently by:
- systemd user environment generator: `/usr/lib/systemd/user-environment-generators/65-nido-app-contract`
- POSIX shell profile fallback: `/etc/profile.d/65-nido-app-contract.sh`

| Variable | Default Value on NidoOS | Purpose |
| --- | --- | --- |
| `NIDO_HOST_CONTRACT_VERSION` | `1` | Contract major version (`1` activates Host Contract v1 integration). |
| `NIDO_HOST_CONTRACT_FILE` | `/usr/share/nido-app-contract/host.json` | Path to declarative host descriptor JSON (`none` / empty disables discovery). |
| `NIDO_HOST_NAME` | `NidoOS` | Host OS display brand for UI titles and display labels. |
| `NIDO_HOST_UI_NAME` | `NidoHub` | Host control center display name referenced in AI & update prompts. |
| `NIDO_HOST_BRIDGE_BIN` | `/usr/libexec/ubuntu-nido/nido-host-bridge` | Executable path of the unified NidoOS host bridge helper. |
| `NIDO_HOST_AI_POLICY_FILE` | `$HOME/.config/ubuntu-nido/ai-policy.json` | Host OS AI ON/OFF policy JSON file. |
| `NIDO_HOST_AI_ENV_FILE` | `$HOME/.nidoai/.env.local` | Host gateway environment file (`NIDOAI_ENABLED`). |
| `NIDO_HOST_AI_RUNTIME_FILE` | `$HOME/.nidoai/runtime.json` | Host gateway runtime state JSON (`baseUrl`, `clientToken`). |
| `NIDO_HOST_AI_WAKE_CMD` | `/usr/libexec/ubuntu-nido/nido-host-bridge wake-ai` | Command (parsed with `shlex.split`, never `shell=True`) to wake local AI gateway on demand. |
| `NIDO_HOST_AI_SETTINGS_CMD` | `/usr/libexec/ubuntu-nido/nido-host-bridge open-ai-settings` | Command to open host AI settings UI. |
| `NIDO_HOST_UPDATES_STATUS_FILE` | `$HOME/.cache/ubuntu-nido/update-status.json` | Shared OS & app update status JSON cache (`0600`). |
| `NIDO_HOST_UPDATES_CMD` | `/usr/libexec/ubuntu-nido/nido-host-bridge open-updates {app}` | Command to open host updates UI (`{app}` placeholder replaced by app slug). |
| `NIDO_HOST_CRASH_HOOK_CMD` | `/usr/libexec/ubuntu-nido/nido-host-bridge report-crash` | Command invoked for opt-in structured crash reporting. |
| `NIDO_HOST_NIDOBOX_TRAY_BIN` | `/usr/libexec/ubuntu-nido/nidobox-tray` | Lightweight zero-GTK StatusNotifierItem tray daemon for `--background` handoff. |
| `NIDO_HOST_NIDOBOX_TRAY_DBUS` | `com.nidoholdings.NidoBoxTray` | Session D-Bus well-known name used to detect an active NidoBox tray. |

### 2.3 Security Rules

1. **No shell interpolation:** Command strings in `NIDO_HOST_*_CMD` or `host.json` MUST be parsed into an argv array via `shlex.split` (or JSON string lists) and executed directly without `shell=True`.
2. **Loopback-only host gateway discovery & `clientToken` scoping:** URLs read from `NIDO_HOST_AI_RUNTIME_FILE` or `runtime.json` MUST resolve to strict loopback (`127.0.0.1`, `localhost`, `::1`, or `[::1]`). `readRuntimeDiscovery`, `nidoagent-cli`, and the thin Host SDKs MUST ignore non-loopback `runtime.json` entries and MUST NEVER attach a local `runtime.json` / `.env.local` `clientToken` to a remote `NIDOAI_BASE_URL` endpoint.
3. **Explicit `OPENAI_BASE_URL` / `NIDOAI_BASE_URL` transport guard:** User-supplied `OPENAI_BASE_URL` or remote `NIDOAI_BASE_URL` MAY target either strict loopback (`http://` / `https://`) or a remote `https://` endpoint (never plain-text `http://` over untrusted networks).
4. **Input sanitization in bridge helpers:** Optional `{app}` arguments passed to `nido-host-bridge open-updates` are strictly validated against `^[a-z0-9][a-z0-9-]{0,31}$`.
5. **Unified AI Policy Precedence:** AI ON/OFF evaluation, fail-closed managed policy handling, and live gateway policy enforcement are specified in [`docs/AI_POLICY_CONTRACT.md`](./AI_POLICY_CONTRACT.md) and enforced identically by `nido-host-bridge`, `nido-hub`, `nidoai-gateway`, `aiStateModel.js`, and `nidoagent-cli`.

---

## 3. Tier 1 Upstream App Obligations

To participate in Host Contract v1 without OS-specific forks, upstream Linux apps agree to four standard contracts:

1. **OpenAI-compatible AI Endpoint:** Accept `OPENAI_BASE_URL` / `OPENAI_API_KEY` directly, and when running under Host Contract v1, delegate gateway wake/settings to `NIDO_HOST_AI_WAKE_CMD` / `NIDO_HOST_AI_SETTINGS_CMD`.
2. **Open Automation Channel:** Expose stable machine interfaces (`mcp-stdio`, `mcp-unix`, `cli-json`, or registered `uri-scheme`) documented in the app's NidoOS adapter manifest.
3. **POSIX Locale Precedence:** Follow GNU gettext order `LC_ALL → LANGUAGE → LC_MESSAGES → LANG` (splitting `LANGUAGE` on `:`), avoiding hardcoded system locale overrides.
4. **Universal Linux Release Packaging:** Publish multi-arch (`amd64`/`x86_64`, `arm64`/`aarch64`) Linux binaries/archives signed with `SHA256SUMS.txt` from the app's own release repository.

---

## 4. App Adapter Declaration Schema (`adapter` in `manifest.json`)

Every NidoOS app adapter registered under `/usr/share/nido-agent/apps/<appId>/manifest.json` MUST include a top-level `"adapter"` object:

```json
"adapter": {
  "contractVersion": 1,
  "distribution": "upstream-release",
  "channels": ["cli-json", "uri-scheme"],
  "hostCapabilities": ["ai-gateway", "updates", "locale-sync"],
  "osBridges": [
    "/usr/libexec/ubuntu-nido/nido-host-bridge"
  ],
  "upstreamRepo": "stevedat/example-releases"
}
```

### Field Reference

- `contractVersion` *(integer, required)*: Must be `1`.
- `distribution` *(string enum, required)*:
  - `"upstream-release"` — Runtime fetched & SHA-256 verified from upstream Linux releases; NidoOS ships only thin OS adapter wrapper (`nidooffice-desktop`, `nidoagent-desktop`).
  - `"vendor-deb-transitional"` — Generic Linux `.deb` currently staged under `packages/vendor/` while upstream release automation converges (`nidobox`, `nidocut`, `hylki`, `nido-browser-companion`).
  - `"os-native"` — Core OS-level control plane owned directly by `NidoHub` (`system` / `nido-hub` / `nido-doctor`).
- `channels` *(non-empty array of strings, required)*: Allowed values: `"cli-json"`, `"mcp-stdio"`, `"mcp-unix"`, `"uri-scheme"`, `"dbus-sni"`, `"ibus-bridge"`.
- `hostCapabilities` *(array of strings, required)*: Allowed values: `"ai-gateway"`, `"updates"`, `"crash-hook"`, `"tray-handoff"`, `"locale-sync"`, `"uri-handler"`, `"browser-policy"`, `"ime-sync"`.
- `osBridges` *(array of absolute paths, required)*: Filesystem paths installed by NidoOS adapter packages; every path owned by NidoOS packages MUST exist in `packages/*/files/`.
- `upstreamRepo` *(string, optional)*: Upstream `owner/repo` publishing generic Linux binaries/checksums.

Validated automatically in CI (`make check`) via `scripts/validate_app_adapters.py`.

---

## 5. Ecosystem Compliance Matrix (Current State & Roadmap)

| App ID | Name | Tier 1 Separation | Distribution Mode | Primary OS Bridges |
| --- | --- | --- | --- | --- |
| `nidobox` | NidoBox Utilities & Studio | **Compliant (v1)** — refactored from direct host paths to `NIDO_HOST_*` / `host.json` + `OPENAI_BASE_URL` | `vendor-deb-transitional` | `nido-host-bridge`, `nidobox-tray`, `nido-box-uri-open` |
| `office` | NidoOffice Desktop & CLI | **Compliant (v1)** — clean upstream Linux runtime + external adapter | `upstream-release` | `install-runtime.sh`, `nidooffice-desktop`, `pkcs11-helper` |
| `agent` | NidoAgent IDE & CLI | **Compliant (v1)** — clean upstream Linux runtime + external adapter | `upstream-release` | `install-runtime.sh`, `nidoagent-desktop` |
| `nidocut` | NidoCut Video Editor | **Compliant (v1)** — zero OS coupling in Linux core (`nidocut-mcp` + CLI) | `vendor-deb-transitional` | *(none required beyond desktop entry)* |
| `email` | Hylki MCP & Himalaya | **Compliant (v1)** — external socket bridge & read/draft CLI (`nido-mail`) | `vendor-deb-transitional` | `hylki-mcp-service`, `nido-mail` |
| `browser` | Firefox & Browser Companion | **Compliant (v1)** — external policy sync | `vendor-deb-transitional` | `nido-browser-policy-sync` |
| `system` | NidoOS System, SenBoard & Hub | **OS Native** — host contract provider | `os-native` | `nido-host-bridge`, `ensure-vietnamese-ime` |

### Next Phases (Post-Step 1)

- **Phase 2:** Publish upstream generic Linux release artifacts + `SHA256SUMS.txt` from `NidoBox` (`stevedat/nidobox-releases`), `NidoCut` (`stevedat/nidocut-releases`), and `Hylki`, transitioning them from `vendor-deb-transitional` to `upstream-release`.
- **Phase 3:** Unify vendor adapter wrappers under shared packaging templates in `NidoHub` so onboarding new Linux apps requires only a manifest + optional bridge without modifying `nido-hub` core.
- **Cross-Platform Nido Suite Boundary:** Shared backend/policy/account decoupling for Linux, macOS, and Windows is documented in [`docs/NIDO_SUITE_ARCHITECTURE.md`](./NIDO_SUITE_ARCHITECTURE.md).
