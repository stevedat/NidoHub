# NidoOS Unified AI Policy Contract (`policyContractVersion: 1`)

**Status:** Active (`policyContractVersion: 1`)
**Applies To:**
- **NidoHub** (`packages/nido-hub/files/usr/lib/nido-hub/managed_policy.py` & `app.py`)
- **NidoAI Gateway** (`packages/nidoai-gateway/src/config.js`, `cli.js`, `gateway/server.js`)
- **NidoOS Host Bridge** (`packages/nido-desktop-settings/files/usr/libexec/ubuntu-nido/nido-host-bridge`)
- **Nido Calm Shell** (`packages/nido-desktop-settings/files/usr/share/gnome-shell/extensions/nido-shell@nidoholdings.com/aiStateModel.js`)
- **NidoAgent CLI** (`packages/nidoagent-cli/files/usr/lib/nidoagent-cli/cli.mjs` `policy-state` & `ensureAiReadyForExecution`)
- **Shared Cross-Runtime Fixture Dataset:** [`tests/fixtures/ai_policy_cases.json`](../tests/fixtures/ai_policy_cases.json)

---

## 1. Canonical Decision Output Schema

Every runtime MUST evaluate effective AI policy into the identical structured object:

```json
{
  "enabled": true,
  "mode": "user-managed",
  "reason": "user_enabled",
  "source": "default",
  "locked": false,
  "managed": false,
  "policyError": "",
  "remediation": ""
}
```

### Field Definitions

| Field | Type | Allowed Values / Semantics |
| --- | --- | --- |
| `enabled` | `boolean` | Effective permission to start gateway or process AI inference requests. |
| `mode` | `string` | `"user-managed"` \| `"disabled"` \| `"managed-proxy"`. |
| `reason` | `string` | Exact machine reason token from the taxonomy in Section 2. |
| `source` | `string` | `"system_marker"` \| `"managed_policy"` \| `"process_env"` \| `"user_policy"` \| `"env_file"` \| `"default"`. |
| `locked` | `boolean` | `true` whenever system policy/marker or a fail-closed policy error prevents user overrides in NidoHub. |
| `managed` | `boolean` | `true` when device is governed by org policy, marker, or fail-closed managed policy error. |
| `policyError` | `string` | Empty `""` on clean evaluation, or fail-closed error code (`"unreadable_managed_policy"`, `"malformed_managed_policy"`, `"invalid_managed_policy_schema"`). |
| `remediation` | `string` | Non-empty administrator/user remediation hint whenever `enabled === false`. |

---

## 2. Fail-Closed Precedence & Error Taxonomy

Evaluation runs strictly top-to-bottom. The first matching hard rule wins.

### Layer 0 — Fail-Closed Test Override Rule
- `/etc/ubuntu-nido/ai-disabled` MUST be checked via `lstat`. Only when `lstat` fails with `ENOENT`/`ENOTDIR` may `NIDO_TEST_AI_DISABLED_MARKER` be consulted.
- `/etc/ubuntu-nido/managed-policy.json` MUST be checked via `lstat`. Only when `lstat` fails with `ENOENT`/`ENOTDIR` may `NIDO_TEST_MANAGED_POLICY` be consulted.
- `EACCES`/`EPERM` on `lstat` counts as **present** (never bypassed).

### Precedence Table

| Priority | Condition | `enabled` | `mode` | `reason` | `source` | `locked` | `managed` | `policyError` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **1** | AI disabled marker file exists (`/etc/ubuntu-nido/ai-disabled`) | `false` | `"disabled"` | `"ai_disabled_marker"` | `"system_marker"` | `true` | `true` | `""` |
| **2a** | Managed policy path exists (`lstat` != `ENOENT`), cannot read (`EACCES`/`EISDIR`/symlink/IO error) | `false` | `"disabled"` | `"unreadable_managed_policy"` | `"managed_policy"` | `true` | `true` | `"unreadable_managed_policy"` |
| **2b** | Managed policy file exists, JSON parse fails | `false` | `"disabled"` | `"malformed_managed_policy"` | `"managed_policy"` | `true` | `true` | `"malformed_managed_policy"` |
| **2c** | Managed policy JSON parses, fails schema check | `false` | `"disabled"` | `"invalid_managed_policy_schema"` | `"managed_policy"` | `true` | `true` | `"invalid_managed_policy_schema"` |
| **2d** | Managed policy valid & `examMode.active === true` | `false` | `"disabled"` | `"exam_mode"` | `"managed_policy"` | `true` | `true` | `""` |
| **2e** | Managed policy valid & `managed === true` & `ai.mode === "disabled"` | `false` | `"disabled"` | `"org_policy_disabled"` | `"managed_policy"` | `true` | `true` | `""` |
| **2f** | Managed policy valid & `managed === true` & `ai.mode === "managed-proxy"` | `true` | `"managed-proxy"` | `"managed_proxy"` | `"managed_policy"` | `true` | `true` | `""` |
| **3a** | Process env `NIDOAI_ENABLED` in `{"0","false","off","no"}` | `false` | `"user-managed"` | `"env_disabled"` | `"process_env"` | `false` | `managedFlag` | `""` |
| **3b** | User `ai-policy.json` (`NIDO_AI_POLICY_PATH` \|\| `NIDO_HOST_AI_POLICY_FILE` \|\| `${XDG_CONFIG_HOME:-$HOME/.config}/ubuntu-nido/ai-policy.json`) has `aiEnabled === false` | `false` | `"user-managed"` | `"user_policy_disabled"` | `"user_policy"` | `false` | `managedFlag` | `""` |
| **3c** | User `.env.local` (`$NIDOAI_HOME/.env.local` \|\| `NIDO_HOST_AI_ENV_FILE` \|\| `$HOME/.nidoai/.env.local`) sets `NIDOAI_ENABLED` in `{"0","false","off","no"}` | `false` | `"user-managed"` | `"env_disabled"` | `"env_file"` | `false` | `managedFlag` | `""` |
| **4** | User `ai-policy.json` explicitly sets `aiEnabled === true` (and `.env.local` does not disable) | `true` | `"user-managed"` | `"user_enabled"` | `"user_policy"` | `false` | `managedFlag` | `""` |
| **5** | Default fallback (no policy disables AI) | `true` | `"user-managed"` | `"user_enabled"` | `"default"` | `false` | `managedFlag` | `""` |

### Strict Schema Validation Rules for `managed-policy.json`
When `managed-policy.json` exists on disk, it MUST satisfy ALL of the following or fail closed with `"invalid_managed_policy_schema"`:
1. Root JSON value MUST be an object (not array, null, primitive).
2. If `schemaVersion` is present, it MUST be integer `1` (boolean `true` rejected).
3. If `managed` is present, it MUST be boolean.
4. If `examMode` is present and not `null`, it MUST be an object; if `examMode.active` is present, it MUST be boolean.
5. If `ai` is present and not `null`, it MUST be an object; if `ai.mode` is present and not `null`, it MUST be a string whose trimmed lowercase value is one of `"user-managed"`, `"disabled"`, `"managed-proxy"`.

---

## 3. Live-Gateway Enforcement Semantics

When `nidoai-gateway` is **already running** and policy transitions to disabled (`exam_mode`, `org_policy_disabled`, `ai_disabled_marker`, `user_policy_disabled`, `env_disabled`, or any fail-closed `policyError`):

1. **Dynamic Re-Evaluation (`ensureFreshConfig()` + per-request guard):**
   - `server.js` re-evaluates `evaluateAiPolicyState(...)` dynamically when serving `GET /healthz`, `GET /api/admin/state`, and BEFORE executing AI endpoints (`POST /v1/chat/completions`, `GET /v1/models`, `POST /api/admin/playground/chat`, `POST /api/admin/codex/thread/start`, `POST /api/admin/codex/thread/resume`, `POST /api/admin/codex/turn/run`).
   - Any already in-flight request completes normally; all **new** AI inference/model requests are rejected immediately without requiring a daemon restart.
2. **HTTP 403 Error Response:**
   ```json
   {
     "error": {
       "type": "policy_error",
       "code": "ai_disabled_by_policy",
       "reason": "exam_mode",
       "mode": "disabled",
       "source": "managed_policy",
       "locked": true,
       "remediation": "...",
       "message": "AI is disabled by NidoOS policy (exam_mode)."
     }
   }
   ```
3. **`GET /healthz` Reflection:**
   - Continues returning HTTP `200` (local health endpoint remains inspectable without hanging clients) with `"status": "ok"` when `aiPolicy.enabled === true`, or `"status": "disabled"` and `"aiEnabled": false` plus the full `"aiPolicy"` object when disabled.
   - `nido-host-bridge wake-ai` refuses to start the daemon when `enabled === false`, and if `/healthz` reports `aiEnabled: false` while running, refuses with the gateway's reason.

---

## 4. Administrator & User Remediation Reference

| `reason` | Locked | Remediation |
| --- | --- | --- |
| `ai_disabled_marker` | `true` | `sudo rm -f /etc/ubuntu-nido/ai-disabled` |
| `unreadable_managed_policy` | `true` | `sudo chown root:root /etc/ubuntu-nido/managed-policy.json && sudo chmod 0644 /etc/ubuntu-nido/managed-policy.json && sudo nido-doctor` |
| `malformed_managed_policy` | `true` | Validate/fix JSON syntax in `/etc/ubuntu-nido/managed-policy.json` (or remove on unmanaged PC) and run `sudo nido-doctor` |
| `invalid_managed_policy_schema` | `true` | Fix invalid fields (`schemaVersion: 1`, `ai.mode`, `examMode.active`, `managed`) in `/etc/ubuntu-nido/managed-policy.json` and run `sudo nido-doctor` |
| `exam_mode` | `true` | Organization administrator disables Exam Mode (`examMode.active=false`) via NidoFleet / managed policy |
| `org_policy_disabled` | `true` | Organization administrator changes `ai.mode` from `"disabled"` to `"user-managed"` or `"managed-proxy"` |
| `user_policy_disabled` | `false` | Open **NidoHub -> AI Settings** and toggle AI ON |
| `env_disabled` | `false` | Unset `NIDOAI_ENABLED=0` or set `NIDOAI_ENABLED=1` in `~/.nidoai/.env.local` (or toggle AI ON in NidoHub) |

### Assistant Tool Safety Boundary (`/usr/bin/nido-mail`)
- `/usr/bin/nido-mail` is strictly scoped to **read / search / list / compose-draft** operations (`status`, `accounts`, `folders`, `list`, `search`, `read`, `draft`) via `hylki` MCP unix socket (`0o077`-checked, owner UID verified) or read-only `himalaya` fallback.
- Destructive or high-risk actions (`send`, `delete`, `pgp_decrypt`) are hard-blocked at the CLI boundary (exit code `2`) so automated agent calls can never send mail, purge messages, or unlock PGP keys autonomously.
