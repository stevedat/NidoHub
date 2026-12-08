import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const SAFE_PROVIDER_FIELDS = new Set([
    'id',
    'installed',
    'signedIn',
    'authMethod',
    'accountLabel',
    'plan',
    'binaryPath',
    'version',
    'source',
    'updatedAt',
]);
export function normalizePlatformId(platformName) {
    const raw = String(platformName ?? process.platform ?? 'linux').trim().toLowerCase();
    if (raw.startsWith('linux'))
        return 'linux';
    if (raw === 'darwin' || raw === 'macos' || raw === 'osx')
        return 'darwin';
    if (raw.startsWith('win'))
        return 'win32';
    return 'linux';
}
export function isLoopbackUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string')
        return false;
    try {
        const u = new URL(rawUrl.trim());
        if (u.protocol !== 'http:' && u.protocol !== 'https:')
            return false;
        const host = u.hostname.toLowerCase();
        return host === '127.0.0.1' || host === 'localhost' || host === '::1' || host === '[::1]';
    }
    catch {
        return false;
    }
}
export function resolvePlatformPaths(options = {}) {
    const env = options.env ?? process.env;
    const explicitPlat = (options.platform ?? env.NIDO_PLATFORM ?? '').trim();
    const isCustomHome = Boolean(options.homeDir);
    const homeDir = String(options.homeDir ?? env.HOME ?? os.homedir()).trim() || os.homedir();
    const pid = normalizePlatformId(explicitPlat || process.platform);
    const pjoin = path.join;
    let configDir;
    let stateDir;
    let managedPolicyPath;
    let aiDisabledMarkerPath;
    if (pid === 'darwin') {
        const appSupport = pjoin(homeDir, 'Library', 'Application Support');
        const nativeCfg = pjoin(appSupport, 'NidoSuite');
        const nativeState = (!isCustomHome && env.NIDOAI_HOME?.trim())
            ? env.NIDOAI_HOME.trim()
            : pjoin(appSupport, 'NidoAI');
        const xdgCfg = String(env.XDG_CONFIG_HOME ?? '').trim();
        const legacyCfg = xdgCfg ? pjoin(xdgCfg, 'ubuntu-nido') : pjoin(homeDir, '.config', 'ubuntu-nido');
        const legacyState = env.NIDOAI_HOME?.trim() || pjoin(homeDir, '.nidoai');
        // Preserve POSIX test/dev parity on macOS when platform wasn't explicitly forced to darwin
        if (!explicitPlat && (xdgCfg || (fs.existsSync(legacyState) && !fs.existsSync(nativeState)))) {
            configDir = legacyCfg;
            stateDir = legacyState;
        }
        else {
            configDir = nativeCfg;
            stateDir = nativeState;
        }
        managedPolicyPath = pjoin('/Library', 'Application Support', 'NidoSuite', 'managed-policy.json');
        aiDisabledMarkerPath = pjoin('/Library', 'Application Support', 'NidoSuite', 'ai-disabled');
    }
    else if (pid === 'win32') {
        const appdata = (!isCustomHome && env.APPDATA?.trim())
            ? env.APPDATA.trim()
            : pjoin(homeDir, 'AppData', 'Roaming');
        const localappdata = (!isCustomHome && env.LOCALAPPDATA?.trim())
            ? env.LOCALAPPDATA.trim()
            : pjoin(homeDir, 'AppData', 'Local');
        const progdata = String(env.PROGRAMDATA ?? 'C:/ProgramData').trim() || 'C:/ProgramData';
        configDir = pjoin(appdata, 'NidoSuite');
        stateDir = (!isCustomHome && env.NIDOAI_HOME?.trim())
            ? env.NIDOAI_HOME.trim()
            : pjoin(localappdata, 'NidoAI');
        managedPolicyPath = pjoin(progdata, 'NidoSuite', 'managed-policy.json');
        aiDisabledMarkerPath = pjoin(progdata, 'NidoSuite', 'ai-disabled');
    }
    else {
        const xdgCfg = isCustomHome ? '' : String(env.XDG_CONFIG_HOME ?? '').trim();
        configDir = xdgCfg ? pjoin(xdgCfg, 'ubuntu-nido') : pjoin(homeDir, '.config', 'ubuntu-nido');
        stateDir = (!isCustomHome && env.NIDOAI_HOME?.trim())
            ? env.NIDOAI_HOME.trim()
            : pjoin(homeDir, '.nidoai');
        managedPolicyPath = '/etc/ubuntu-nido/managed-policy.json';
        aiDisabledMarkerPath = '/etc/ubuntu-nido/ai-disabled';
    }
    return {
        platform: pid,
        homeDir,
        configDir,
        stateDir,
        managedPolicyPath,
        aiDisabledMarkerPath,
    };
}
export function resolveNidoAiStateDir(homeDir, env = process.env, platform = undefined) {
    if (env.NIDOAI_HOME?.trim() && (!homeDir || homeDir === os.homedir())) {
        return env.NIDOAI_HOME.trim();
    }
    return resolvePlatformPaths({ homeDir, env, platform }).stateDir;
}
export function getRuntimeDiscoveryPath(homeDir, env = process.env, platform = undefined) {
    const explicit = (!homeDir && env.NIDO_HOST_AI_RUNTIME_FILE?.trim()) ? env.NIDO_HOST_AI_RUNTIME_FILE.trim() : '';
    if (explicit)
        return explicit;
    return path.join(resolveNidoAiStateDir(homeDir, env, platform), 'runtime.json');
}
export function getAgentsStatusPath(homeDir, env = process.env, platform = undefined) {
    return path.join(resolveNidoAiStateDir(homeDir, env, platform), 'agents-status.json');
}
export function writeRuntimeDiscovery(info, homeDir) {
    const dir = resolveNidoAiStateDir(homeDir);
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    try {
        fs.chmodSync(dir, 0o700);
    }
    catch {
        // ignore chmod failures on restricted filesystems
    }
    const filePath = path.join(dir, 'runtime.json');
    const payload = {
        baseUrl: info.baseUrl,
        clientToken: info.clientToken,
        pid: typeof info.pid === 'number' ? info.pid : process.pid,
        updatedAt: new Date().toISOString(),
        ...(typeof info.socketPath === 'string' && info.socketPath ? { socketPath: info.socketPath } : {}),
        ...(info.socketActivated ? { socketActivated: true } : {}),
        ...(typeof info.state === 'string' && info.state ? { state: info.state } : {}),
        ...(info.capabilities ? { capabilities: info.capabilities } : {}),
    };
    const tmpPath = path.join(dir, `.runtime.${process.pid}.${Date.now()}.tmp`);
    fs.writeFileSync(tmpPath, JSON.stringify(payload, null, 2), {
        encoding: 'utf8',
        mode: 0o600,
    });
    fs.renameSync(tmpPath, filePath);
    try {
        fs.chmodSync(filePath, 0o600);
    }
    catch {
        // ignore
    }
    return filePath;
}
export function readRuntimeDiscovery(homeDir, env = process.env, platform = undefined) {
    const filePath = getRuntimeDiscoveryPath(homeDir, env, platform);
    if (!fs.existsSync(filePath))
        return null;
    try {
        const raw = fs.readFileSync(filePath, 'utf8');
        const parsed = JSON.parse(raw);
        if (typeof parsed.baseUrl === 'string' && typeof parsed.clientToken === 'string') {
            if (!isLoopbackUrl(parsed.baseUrl)) {
                return null;
            }
            return {
                baseUrl: parsed.baseUrl,
                clientToken: parsed.clientToken,
                pid: typeof parsed.pid === 'number' ? parsed.pid : 0,
                updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : '',
                ...(typeof parsed.socketPath === 'string' && parsed.socketPath
                    ? { socketPath: parsed.socketPath }
                    : {}),
                ...(parsed.socketActivated === true ? { socketActivated: true } : {}),
                ...(typeof parsed.state === 'string' && parsed.state ? { state: parsed.state } : {}),
                ...(parsed.capabilities && typeof parsed.capabilities === 'object'
                    ? { capabilities: parsed.capabilities }
                    : {}),
            };
        }
    }
    catch {
        // ignore malformed file
    }
    return null;
}
function sanitizeAgentProviderStatus(id, raw) {
    const clean = {};
    for (const [k, v] of Object.entries(raw)) {
        if (SAFE_PROVIDER_FIELDS.has(k) && v !== undefined) {
            clean[k] = v;
        }
    }
    return {
        id,
        installed: Boolean(clean.installed),
        signedIn: Boolean(clean.signedIn),
        ...(typeof clean.authMethod === 'string' ? { authMethod: clean.authMethod } : {}),
        ...(typeof clean.accountLabel === 'string' ? { accountLabel: clean.accountLabel } : {}),
        ...(typeof clean.plan === 'string' ? { plan: clean.plan } : {}),
        ...(typeof clean.binaryPath === 'string' ? { binaryPath: clean.binaryPath } : {}),
        ...(typeof clean.version === 'string' ? { version: clean.version } : {}),
        ...(clean.source === 'orca' || clean.source === 'nidohub' || clean.source === 'nidoai'
            ? { source: clean.source }
            : {}),
        updatedAt: typeof clean.updatedAt === 'string' && clean.updatedAt.trim()
            ? clean.updatedAt
            : new Date().toISOString(),
    };
}
export function readAgentsStatus(homeDir) {
    const filePath = getAgentsStatusPath(homeDir);
    if (!fs.existsSync(filePath))
        return null;
    try {
        const raw = fs.readFileSync(filePath, 'utf8');
        const parsed = JSON.parse(raw);
        if (!parsed || typeof parsed !== 'object' || typeof parsed.providers !== 'object' || !parsed.providers) {
            return null;
        }
        const providers = {};
        for (const [id, entry] of Object.entries(parsed.providers)) {
            if (entry && typeof entry === 'object') {
                providers[id] = sanitizeAgentProviderStatus(id, entry);
            }
        }
        return {
            schemaVersion: 1,
            updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : '',
            providers,
        };
    }
    catch {
        return null;
    }
}
export function writeAgentsStatus(providersUpdate, options = {}) {
    const dir = resolveNidoAiStateDir(options.homeDir);
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    const filePath = path.join(dir, 'agents-status.json');
    const mergedProviders = options.merge !== false ? { ...(readAgentsStatus(options.homeDir)?.providers ?? {}) } : {};
    for (const [id, entry] of Object.entries(providersUpdate)) {
        if (!id.trim())
            continue;
        mergedProviders[id] = sanitizeAgentProviderStatus(id, entry);
    }
    const doc = {
        schemaVersion: 1,
        updatedAt: new Date().toISOString(),
        providers: mergedProviders,
    };
    const tmpPath = path.join(dir, `.agents-status.${process.pid}.${Date.now()}.tmp`);
    fs.writeFileSync(tmpPath, JSON.stringify(doc, null, 2), {
        encoding: 'utf8',
        mode: 0o600,
    });
    fs.renameSync(tmpPath, filePath);
    try {
        fs.chmodSync(filePath, 0o600);
    }
    catch {
        // ignore
    }
    return filePath;
}
