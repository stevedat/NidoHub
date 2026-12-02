# NidoOS Fleet & Lab Architecture (Pre-Pilot Verified / Pilot-Ready)

Architecture for endpoint management, zero-touch deployment, centralized user provisioning, and Exam Mode controls for NidoOS (`amd64` & `arm64`).

> [!NOTE]
> **Verification Boundary:** All automated checks (`tests/test_fleet_production.py`, `make check`, `make security-audit`) validate behavior in local loopback / container test harnesses. Hardware compatibility, shared lab reset ergonomics, network load under 20–30 concurrent machines, and school router coexistence must be validated during a controlled 20–30 PC lab pilot before school-wide rollout.

---

## 1. Architecture Overview (4 Layers)

| Layer | Component | Purpose |
| :--- | :--- | :--- |
| **Core OS Policy** | `/etc/ubuntu-nido/managed-policy.json` (`0644 root:root`) | Root-enforced policy read by `nido-hub`, `nido-welcome`, `nidoai-gateway`, `nidoagent-cli`, `nidooffice-desktop`, `nido-telemetry`, `nido-doctor`, and `configure-firewall`. |
| **Endpoint Agent** | `nido-fleet-agent` (`0.1.3`, optional `.deb`) | Pull-based HTTPS + Ed25519 daemon (`nido-fleet`), root-only `0600` device token + privileged `local_ai_broker.py` (`0600` per-user runtime tokens), signed policy/dconf/USB/firewall applier, `nido-session-reset` (pre-GDM), `nido-sysprep`. |
| **Control Plane `.deb`** | `nido-fleet-server` (`0.1.1`, optional `.deb`) | Turnkey APT server package bundling `fleet/server/` + `fleet/deploy/`, systemd service, automatic internal CA/LAN TLS setup, Web Console & quick-invite JSON/`nidofleet://` exporter. |
| **Mass Deployment** | `fleet/deploy/` (`nido_deploy_gen.py`, `nido_user_provision.py`) | Touchless USB Subiquity `autoinstall.yaml` (HTTPS required by default), ProxyDHCP + iPXE LAN boot, Clonezilla/FOG sysprep + `apt-cacher-ng`, Mode A/B identity & CSV/LDIF provisioning. |
| **Control Plane** | `fleet/server/` (`server.py`, `ai_proxy.py`, `web/index.html`) | Multi-tenant & On-Premise SQLite WAL server (TLS + `Secure; HttpOnly; SameSite=Strict` cookies), RBAC Teacher/IT Admin Console, Staged Update Rings (`canary -> lab -> all`), and atomic quota-enforced `nidoai-org-proxy`. |

---

## 2. Fail-Closed Security & Cost Guarantees

1. **System Policy Precedence:** Whenever `/etc/ubuntu-nido/managed-policy.json` exists, unprivileged user files (`~/.config/ubuntu-nido/ai-policy.json`, `~/.nidoai/.env.local`) and test override env vars (`NIDO_TEST_MANAGED_POLICY`) are ignored.
2. **No Shared Desktop AI Token (`0600` + Privileged Broker):**
   - Server-issued device tokens are stored strictly as root-owned `0600` inside `0700` `/run/ubuntu-nido/fleet/ai-session.token`.
   - `LocalAiBroker` maintains a root-only (`0600`) Unix control socket (`/run/ubuntu-nido/fleet/broker-ctl.sock`) paired with a fail-safe PAM session hook (`/usr/share/pam-configs/nido-fleet-broker` -> `/usr/libexec/nido-fleet/nido-broker-session-hook`, always exits `0` on failure) and real-time `/run/user` watcher (`inotify` on Linux) so newly logged-in desktop users receive `0600` `${XDG_RUNTIME_DIR}/nido-ai-broker.token` immediately (0s) and lose access immediately upon logout.
   - `nidoai-gateway` refuses any token file readable by group/others (`mode & 0o077 != 0`), is blocked by AppArmor from `/run/ubuntu-nido/fleet/**`, and routes requests through `LocalAiBroker`.
3. **Mandatory HTTPS & Secure Cookies:** `nido-fleet-agent` and `generate_autoinstall()` reject plaintext `http://` server URLs by default (dev override requires explicit `--allow-insecure-http`). `fleet/server/server.py serve` likewise refuses non-loopback plaintext HTTP and partial TLS flags (exit `2`) unless `--tls-cert/--tls-key`, `--behind-tls-proxy` (`NIDO_FLEET_BEHIND_TLS_PROXY=1`), or dev `--allow-insecure-http` is explicitly set. Admin session cookies include `HttpOnly; SameSite=Strict; Secure`.
4. **Atomic Quota Reservation & Exam Lockdown:** `nidoai-org-proxy` enforces `maxPromptChars`, `maxCompletionTokens`, per-minute burst rate limits, and `dailyTokenQuota` / `dailyCostMicroUsdQuota` inside a single SQLite `BEGIN IMMEDIATE` transaction before contacting any upstream LLM. Setting `examMode.active = true` immediately revokes user broker tokens, deletes device tokens, forces `403 exam_mode_active`, locks UFW to `exam`, and blocks USB storage.

---

## 3. Quick Start (1-Command APT Install or Manual TLS Lab Pilot)

### Option A: 1-Command Server Setup on NidoOS / Ubuntu 26.04

```bash
sudo apt update && sudo apt install -y nido-fleet-server
sudo cat /etc/nido-fleet-server/initial-admin.txt
```

This automatically generates `/etc/nido-fleet-server/tls/{ca,server}.{crt,key}` (including LAN IP SANs), initializes `/var/lib/nido-fleet-server/fleet.db`, allows TCP `18443` in UFW if active, and starts `nido-fleet-server.service`. From the Web Console you can download `nido-fleet-<group>.json`, copy `nidofleet://enroll?...`, or download `ca.crt` to import directly into **NidoHub -> Cài đặt -> Quản trị tổ chức và phòng máy**.

### Option B: Run Directly from Repository

```bash
# 1. Generate internal CA + TLS certificate (outside repo) and initialize DB
python3 fleet/server/server.py init-ca --out-dir /etc/nido-fleet-tls --cn fleet.school.local --auto-lan-ip
python3 fleet/server/server.py --data-dir /var/lib/nido-fleet-server init-db \
  --org-name "THPT Nido Pilot" --org-slug "thpt-pilot" --admin-user admin

# 2. Start HTTPS Fleet Server & AI Proxy
python3 fleet/server/server.py --data-dir /var/lib/nido-fleet-server serve \
  --host 0.0.0.0 --port 18443 \
  --tls-cert /etc/nido-fleet-tls/server.crt --tls-key /etc/nido-fleet-tls/server.key

# 3. Generate USB touchless autoinstall.yaml (HTTPS enforced)
python3 fleet/deploy/nido_deploy_gen.py autoinstall \
  --hostname lab01-pc01 --ssh-pubkey "ssh-ed25519 AAAA..." \
  --server https://fleet.school.local:18443 --token nidotok_... --group lab-01 --out autoinstall.yaml
```

See `fleet/server/deploy/docker-compose.yml` for containerized deployment with Caddy TLS + `apt-cacher-ng`.
