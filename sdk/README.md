# NidoOS / Nido Suite Internal Host SDKs (`v1`)

Thin, zero-dependency host integration helpers implementing [`docs/APP_INTEGRATION_CONTRACT.md`](../docs/APP_INTEGRATION_CONTRACT.md) and [`docs/AI_POLICY_CONTRACT.md`](../docs/AI_POLICY_CONTRACT.md) without embedding NidoOS paths or duplicate policy logic in upstream applications.

## Included Helpers
- **Python 3 (stdlib only):** [`sdk/python/nido_host.py`](./python/nido_host.py)
- **Node.js ESM (`>= 18`, stdlib only):** [`sdk/js/nido_host.mjs`](./js/nido_host.mjs)

## Core Guarantees
1. **Strict Host Discovery:** `NIDO_HOST_*` env -> `${NIDO_HOST_CONTRACT_FILE:-/usr/share/nido-app-contract/host.json}` -> generic OS fallback (`linux`, `darwin`, `win32`, `ios`, `android`). Setting `NIDO_HOST_CONTRACT_FILE=none` cleanly disables host descriptor probing.
2. **Loopback & Transport Safety:** Never attaches local `~/.nidoai/runtime.json` `clientToken` to remote `OPENAI_BASE_URL` / `NIDOAI_BASE_URL` endpoints, and rejects plaintext `http://` remote URLs (`https://` required off-device).
3. **No Shell Execution:** Always parses commands cleanly into `argv` arrays (`shell=False` / `shell: false`).
4. **POSIX Locale Parity:** Resolves locales in `LC_ALL -> LANGUAGE -> LC_MESSAGES -> LANG` order.

## Machine-Readable Schemas for Other Languages
Native clients written in **Rust** (`NidoBox`, `Hylki`, `SenBoard`), **Swift** (macOS / iOS), or **Kotlin / Dart** (Android) should generate types directly from [`docs/schemas/`](../docs/schemas/):
- [`ai-policy-decision-v1.schema.json`](../docs/schemas/ai-policy-decision-v1.schema.json)
- [`host-contract-v1.schema.json`](../docs/schemas/host-contract-v1.schema.json)
- [`app-manifest-v1.schema.json`](../docs/schemas/app-manifest-v1.schema.json)
