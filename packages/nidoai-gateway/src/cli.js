#!/usr/bin/env node
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { ensureClientTokenBootstrapped, loadConfig, loadManagedPolicy, maskSecret } from './config.js';
import { runDoctor } from './doctor/doctor.js';
import { startGatewayServer } from './gateway/server.js';
import { getRuntimeDiscoveryPath, readRuntimeDiscovery, resolveNidoAiStateDir, } from './runtime-discovery.js';

const GATEWAY_VERSION = '0.2.11';
let gatewayCrashReported = false;
function reportGatewayCrash(err) {
    if (gatewayCrashReported)
        return;
    const code = err && typeof err === 'object' ? String(err.code ?? '') : '';
    if (code === 'EPIPE')
        return;
    const tbin = (process.env.NIDO_TELEMETRY_BIN ?? '').trim() || '/usr/bin/nido-telemetry';
    if (!fs.existsSync(tbin))
        return;
    gatewayCrashReported = true;
    try {
        const errName = err instanceof Error ? err.name || 'Error' : 'Error';
        const errMsg = err instanceof Error ? err.message || errName : String(err || errName);
        const stack = err instanceof Error && err.stack ? err.stack : `${errName}: ${errMsg}`;
        spawnSync(tbin, [
            'report-crash',
            '--app',
            'nidoai-gateway',
            '--app-version',
            GATEWAY_VERSION,
            '--error-type',
            errName.slice(0, 120),
            '--message',
            errMsg.slice(0, 1000),
            '--stack-stdin',
        ], {
            input: stack.slice(0, 16_000),
            stdio: ['pipe', 'ignore', 'ignore'],
            timeout: 2500,
            windowsHide: true,
        });
    }
    catch {
        // never let crash telemetry mask or fail exit handling
    }
}
process.on('uncaughtException', (err) => {
    reportGatewayCrash(err);
    console.error(err instanceof Error ? (err.stack || err.message) : String(err));
    process.exit(1);
});
process.on('unhandledRejection', (reason) => {
    reportGatewayCrash(reason);
    console.error(reason instanceof Error ? (reason.stack || reason.message) : String(reason));
    process.exit(1);
});
function resolveConfigCwd() {
    return process.env.NIDOAI_HOME?.trim() ? resolveNidoAiStateDir() : process.cwd();
}
function isOffFlag(val) {
    const norm = String(val ?? '').trim().toLowerCase();
    return norm === '0' || norm === 'false' || norm === 'off' || norm === 'no';
}
function isAiDisabledByPolicy(stateDir) {
    if (fs.existsSync('/etc/ubuntu-nido/ai-disabled')) {
        return true;
    }
    const managedPolicy = loadManagedPolicy(process.env);
    if (managedPolicy.managed) {
        if (managedPolicy.examModeActive) {
            return true;
        }
        if (managedPolicy.aiMode === 'disabled') {
            return true;
        }
        if (managedPolicy.aiMode === 'managed-proxy') {
            return false;
        }
    }
    if (isOffFlag(process.env.NIDOAI_ENABLED))
        return true;
    const xdgConfig = (process.env.XDG_CONFIG_HOME ?? '').trim() || path.join(os.homedir(), '.config');
    const policyPath = path.join(xdgConfig, 'ubuntu-nido', 'ai-policy.json');
    if (fs.existsSync(policyPath)) {
        try {
            const parsed = JSON.parse(fs.readFileSync(policyPath, 'utf8'));
            if (parsed && typeof parsed.aiEnabled === 'boolean' && parsed.aiEnabled === false) {
                return true;
            }
        }
        catch {
            // ignore malformed ai-policy.json
        }
    }
    const envPath = path.join(stateDir, '.env.local');
    if (fs.existsSync(envPath)) {
        try {
            for (const raw of fs.readFileSync(envPath, 'utf8').split(/\r?\n/)) {
                const line = raw.trim();
                if (!line || line.startsWith('#'))
                    continue;
                const eq = line.indexOf('=');
                if (eq > 0 && line.slice(0, eq).trim() === 'NIDOAI_ENABLED') {
                    if (isOffFlag(line.slice(eq + 1).trim().replace(/^["']|["']$/g, ''))) {
                        return true;
                    }
                }
            }
        }
        catch {
            // ignore unreadable .env.local
        }
    }
    return false;
}
function consumeSystemdListenFds() {
    const rawFds = Number.parseInt(process.env.LISTEN_FDS ?? '', 10);
    const rawPid = Number.parseInt(process.env.LISTEN_PID ?? '', 10);
    delete process.env.LISTEN_FDS;
    delete process.env.LISTEN_PID;
    delete process.env.LISTEN_FDNAMES;
    if (!Number.isFinite(rawFds) || rawFds <= 0 || rawPid !== process.pid) {
        return [];
    }
    const count = Math.min(rawFds, 8);
    const fds = [];
    for (let i = 0; i < count; i++) {
        fds.push(3 + i);
    }
    return fds;
}
function resolveIdleTimeoutMs(socketActivated) {
    const raw = (process.env.NIDOAI_IDLE_TIMEOUT_MS ?? '').trim();
    if (raw !== '') {
        const parsed = Number.parseInt(raw, 10);
        return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
    }
    return socketActivated ? 600_000 : 0;
}
function removeStaleRuntimeDiscovery() {
    const runtimePath = getRuntimeDiscoveryPath();
    if (fs.existsSync(runtimePath)) {
        try {
            fs.unlinkSync(runtimePath);
        }
        catch {
            // ignore unlink failures
        }
    }
}
async function main() {
    const cmd = process.argv[2] ?? 'doctor';
    if (cmd === 'doctor') {
        const config = loadConfig({
            cwd: resolveConfigCwd(),
            useSecretStore: process.env.NIDOAI_SECRET_STORE !== 'file',
        });
        const results = await runDoctor(config);
        console.log('=== NidoAI Doctor (Two-Track Verification) ===');
        for (const r of results) {
            const latencyStr = r.latencyMs !== undefined ? ` (${r.latencyMs} ms)` : '';
            console.log(`[${r.status.padEnd(12)}] ${r.name.padEnd(24)}${latencyStr} -> ${r.detail}`);
        }
        return;
    }
    if (cmd === 'serve') {
        const stateDir = resolveConfigCwd();
        const listenFds = consumeSystemdListenFds();
        const socketActivated = listenFds.length > 0;
        if (isAiDisabledByPolicy(stateDir)) {
            removeStaleRuntimeDiscovery();
            console.log(JSON.stringify({
                event: 'gateway_disabled',
                reason: 'AI is disabled by NidoOS policy',
            }));
            return;
        }
        const { config, bootstrapped } = ensureClientTokenBootstrapped(stateDir, {
            useSecretStore: process.env.NIDOAI_SECRET_STORE !== 'file',
        });
        const explicitEnvToken = (process.env.NIDOAI_CLIENT_TOKEN ?? '').trim();
        // Socket-activated runs preserve the per-user 0600 configured token so apps waking the gateway
        // from 0-MB idle sleep (NidoOffice, NidoAgent, NidoHub) never fail with 401 on the first request.
        const ephemeralClientToken = !socketActivated && !explicitEnvToken && process.env.NIDOAI_EPHEMERAL_TOKEN !== '0';
        if (ephemeralClientToken) {
            config.clientToken = `nidoai_${crypto.randomBytes(24).toString('hex')}`;
            config.clientTokenConfigured = true;
        }
        const idleTimeoutMs = resolveIdleTimeoutMs(socketActivated);
        let handle = null;
        let shuttingDown = false;
        const shutdown = (reason = 'signal') => {
            if (shuttingDown)
                return;
            shuttingDown = true;
            const isIdleSleep = reason === 'idle_sleep';
            if (isIdleSleep) {
                console.log(JSON.stringify({
                    event: 'gateway_idle_sleep',
                    idleTimeoutMs,
                    socketActivated,
                }));
            }
            if (!handle) {
                process.exit(0);
                return;
            }
            const forceExitTimer = setTimeout(() => process.exit(0), 4000);
            forceExitTimer.unref?.();
            handle.close({ idleSleep: isIdleSleep }).finally(() => {
                clearTimeout(forceExitTimer);
                process.exit(0);
            });
        };
        handle = await startGatewayServer(config, {
            writeRuntimeDiscovery: true,
            stateDir,
            configDir: config.configDir,
            ephemeralClientToken,
            listenFds,
            idleTimeoutMs,
            onIdleSleep: () => shutdown('idle_sleep'),
        });
        process.once('SIGINT', () => shutdown('signal'));
        process.once('SIGTERM', () => shutdown('signal'));
        console.log(JSON.stringify({
            event: 'gateway_started',
            listen: `http://${handle.host}:${handle.port}`,
            controlPanel: `http://${handle.host}:${handle.port}/`,
            tokenBootstrappedOnFirstRun: bootstrapped,
            socketActivated,
            idleTimeoutMs,
            primaryBackend: config.primaryBackend,
            defaultModel: config.backends[config.primaryBackend].defaultModel,
        }));
        return;
    }
    if (cmd === 'exec') {
        let args = process.argv.slice(3);
        if (args[0] === '--')
            args = args.slice(1);
        if (args.length === 0) {
            console.error('Usage: nidoai exec -- <command> [args...]');
            process.exit(1);
        }
        const { config } = ensureClientTokenBootstrapped();
        const disc = readRuntimeDiscovery();
        const baseUrl = disc?.baseUrl ?? `http://${config.host}:${config.port}`;
        const token = disc?.clientToken || config.clientToken;
        const defaultModel = config.backends[config.primaryBackend].defaultModel;
        const child = spawn(args[0], args.slice(1), {
            stdio: 'inherit',
            env: {
                ...process.env,
                // Standard OpenAI-compatible SDK variables (Python openai, Node openai, LangChain, LiteLLM, etc.)
                OPENAI_BASE_URL: `${baseUrl}/v1`,
                OPENAI_API_BASE: `${baseUrl}/v1`,
                OPENAI_API_KEY: token,
                OPENAI_MODEL: defaultModel,
                // Native NidoAI variables
                NIDOAI_ENABLED: '1',
                NIDOAI_BASE_URL: baseUrl,
                NIDOAI_CLIENT_TOKEN: token,
                NIDOAI_MODEL: 'auto',
            },
        });
        child.on('error', (err) => {
            console.error(`nidoai exec: ${err.message}`);
            process.exit(127);
        });
        child.on('exit', (code) => process.exit(code ?? 0));
        return;
    }
    if (cmd === 'status') {
        const runtimePath = getRuntimeDiscoveryPath();
        const disc = readRuntimeDiscovery();
        if (!disc) {
            console.log(`🔒 NidoAI Pro: NOT ACTIVATED (${runtimePath} not found)`);
            process.exit(1);
        }
        let alive = false;
        if (disc.pid > 0) {
            try {
                process.kill(disc.pid, 0);
                alive = true;
            }
            catch {
                alive = false;
            }
        }
        const sleeping = Boolean(!alive && disc.socketActivated && disc.state === 'sleeping');
        console.log(JSON.stringify({
            activated: (alive || sleeping) && disc.clientToken.length >= 16,
            state: alive ? 'running' : (sleeping ? 'sleeping' : 'stopped'),
            socketActivated: Boolean(disc.socketActivated),
            runtimePath,
            baseUrl: disc.baseUrl,
            maskedToken: maskSecret(disc.clientToken),
            pid: disc.pid,
            processAlive: alive,
            updatedAt: disc.updatedAt,
        }, null, 2));
        return;
    }
    if (cmd === 'deactivate') {
        const runtimePath = getRuntimeDiscoveryPath();
        const disc = readRuntimeDiscovery();
        if (disc && disc.pid > 0) {
            try {
                process.kill(disc.pid, 'SIGTERM');
            }
            catch {
                // ignore if already stopped
            }
        }
        if (fs.existsSync(runtimePath)) {
            fs.unlinkSync(runtimePath);
        }
        console.log(`✓ Deactivated NidoAI Pro (removed ${runtimePath}).`);
        return;
    }
    console.error(`Unknown command: ${cmd}. Usage: nidoai <doctor|serve|status|deactivate|exec>`);
    process.exit(1);
}
main().catch((err) => {
    reportGatewayCrash(err);
    console.error(err instanceof Error ? err.message : String(err));
    process.exit(1);
});
