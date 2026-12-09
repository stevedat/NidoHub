/**
 * Thin, zero-dependency Host Contract v1 SDK for Node.js / ESM Nido apps.
 *
 * Implements strict Host Discovery precedence (APP_INTEGRATION_CONTRACT.md):
 *   1. Explicit NIDO_HOST_* environment variables
 *   2. Declarative host descriptor ${NIDO_HOST_CONTRACT_FILE:-/usr/share/nido-app-contract/host.json}
 *      (disabled when NIDO_HOST_CONTRACT_FILE is none / "" / 0 / false)
 *   3. Generic OS fallback (linux, darwin, win32, ios, android)
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const DEFAULT_HOST_JSON = '/usr/share/nido-app-contract/host.json';
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);

export function normalizePlatform(platformName = '', env = process.env) {
  const raw = String(platformName || env.NIDO_PLATFORM || process.platform || 'linux').trim().toLowerCase();
  if (raw.startsWith('linux')) return 'linux';
  if (raw === 'darwin' || raw === 'macos' || raw === 'osx') return 'darwin';
  if (raw.startsWith('win')) return 'win32';
  if (raw === 'ios' || raw === 'iphoneos' || raw === 'ipados') return 'ios';
  if (raw === 'android') return 'android';
  return 'linux';
}

export function isLoopbackUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== 'string') return false;
  try {
    const u = new URL(rawUrl.trim());
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return false;
    return LOOPBACK_HOSTS.has(u.hostname.toLowerCase());
  } catch {
    return false;
  }
}

export function isAllowedGatewayUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== 'string') return false;
  try {
    const u = new URL(rawUrl.trim());
    if (u.protocol === 'https:') return Boolean(u.host);
    return isLoopbackUrl(rawUrl);
  } catch {
    return false;
  }
}

export function resolveLocaleChain(env = process.env) {
  const out = [];
  for (const key of ['LC_ALL', 'LANGUAGE', 'LC_MESSAGES', 'LANG']) {
    const val = String(env[key] ?? '').trim();
    if (!val) continue;
    const parts = key === 'LANGUAGE' ? val.split(':') : [val];
    for (const part of parts) {
      const cleaned = part.split('.')[0].split('@')[0].trim();
      if (cleaned && cleaned !== 'C' && cleaned !== 'POSIX' && !out.includes(cleaned)) {
        out.push(cleaned);
      }
    }
  }
  return out;
}

function expandHome(rawPath, homeDir) {
  const txt = String(rawPath ?? '').trim();
  if (!txt) return '';
  if (txt === '~') return homeDir;
  if (txt.startsWith('~/') || txt.startsWith('~\\')) {
    return path.join(homeDir, txt.slice(2));
  }
  return txt;
}

function splitCommandArgv(str) {
  const out = [];
  let cur = '';
  let quote = '';
  let escaped = false;
  for (const ch of String(str ?? '').trim()) {
    if (escaped) {
      cur += ch;
      escaped = false;
      continue;
    }
    if (ch === '\\' && quote !== "'") {
      escaped = true;
      continue;
    }
    if (quote) {
      if (ch === quote) quote = '';
      else cur += ch;
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (/\s/.test(ch)) {
      if (cur) {
        out.push(cur);
        cur = '';
      }
      continue;
    }
    cur += ch;
  }
  if (cur) out.push(cur);
  return out;
}

export function resolvePlatformPaths(options = {}) {
  const env = options.env ?? process.env;
  const explicitPlat = String(options.platform ?? env.NIDO_PLATFORM ?? '').trim();
  const isCustomHome = Boolean(options.homeDir);
  const homeDir = String(options.homeDir ?? env.HOME ?? os.homedir()).trim() || os.homedir();
  const pid = normalizePlatform(explicitPlat || process.platform, env);

  let configDir;
  let stateDir;
  let managedPolicyPath;
  let aiDisabledMarkerPath;

  if (pid === 'darwin') {
    const appSupport = path.join(homeDir, 'Library', 'Application Support');
    const nativeCfg = path.join(appSupport, 'NidoSuite');
    const nativeState = path.join(appSupport, 'NidoAI');
    const xdgCfg = String(env.XDG_CONFIG_HOME ?? '').trim();
    const legacyState = path.join(homeDir, '.nidoai');
    if (!explicitPlat && !isCustomHome && (xdgCfg || (fs.existsSync(legacyState) && !fs.existsSync(nativeState)))) {
      configDir = xdgCfg ? path.join(xdgCfg, 'ubuntu-nido') : path.join(homeDir, '.config', 'ubuntu-nido');
      stateDir = legacyState;
    } else {
      configDir = nativeCfg;
      stateDir = nativeState;
    }
    managedPolicyPath = '/Library/Application Support/NidoSuite/managed-policy.json';
    aiDisabledMarkerPath = '/Library/Application Support/NidoSuite/ai-disabled';
  } else if (pid === 'win32') {
    const appdata = (!isCustomHome && String(env.APPDATA ?? '').trim()) || path.join(homeDir, 'AppData', 'Roaming');
    const localappdata = (!isCustomHome && String(env.LOCALAPPDATA ?? '').trim()) || path.join(homeDir, 'AppData', 'Local');
    const progdata = String(env.PROGRAMDATA ?? 'C:/ProgramData').trim() || 'C:/ProgramData';
    configDir = path.join(appdata, 'NidoSuite');
    stateDir = path.join(localappdata, 'NidoAI');
    managedPolicyPath = path.join(progdata, 'NidoSuite', 'managed-policy.json');
    aiDisabledMarkerPath = path.join(progdata, 'NidoSuite', 'ai-disabled');
  } else if (pid === 'ios') {
    const base = path.join(homeDir, 'Library', 'Application Support', 'NidoMobile');
    configDir = base;
    stateDir = path.join(base, 'AI');
    managedPolicyPath = path.join(base, 'managed-policy.json');
    aiDisabledMarkerPath = path.join(base, 'ai-disabled');
  } else if (pid === 'android') {
    const base = path.join(homeDir, 'files', 'nido-mobile');
    configDir = base;
    stateDir = path.join(base, 'ai');
    managedPolicyPath = path.join(base, 'managed-policy.json');
    aiDisabledMarkerPath = path.join(base, 'ai-disabled');
  } else {
    const xdgCfg = isCustomHome ? '' : String(env.XDG_CONFIG_HOME ?? '').trim();
    configDir = xdgCfg ? path.join(xdgCfg, 'ubuntu-nido') : path.join(homeDir, '.config', 'ubuntu-nido');
    stateDir = path.join(homeDir, '.nidoai');
    managedPolicyPath = '/etc/ubuntu-nido/managed-policy.json';
    aiDisabledMarkerPath = '/etc/ubuntu-nido/ai-disabled';
  }

  if (!isCustomHome && env.NIDOAI_HOME?.trim()) {
    stateDir = env.NIDOAI_HOME.trim();
  }

  return { platform: pid, homeDir, configDir, stateDir, managedPolicyPath, aiDisabledMarkerPath };
}

function readHostDescriptor(env, pid) {
  let cand = '';
  if (Object.prototype.hasOwnProperty.call(env, 'NIDO_HOST_CONTRACT_FILE')) {
    const raw = String(env.NIDO_HOST_CONTRACT_FILE ?? '').trim();
    const low = raw.toLowerCase();
    if (!raw || low === 'none' || low === '0' || low === 'false') return null;
    cand = raw;
  } else if (pid === 'linux') {
    cand = DEFAULT_HOST_JSON;
  } else {
    return null;
  }
  try {
    if (!fs.existsSync(cand)) return null;
    const parsed = JSON.parse(fs.readFileSync(cand, 'utf8'));
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

function cmdFromEnvOrDesc(envVal, descVal) {
  if (envVal && String(envVal).trim()) return splitCommandArgv(envVal);
  if (Array.isArray(descVal)) return descVal.map((x) => String(x)).filter((x) => x.trim());
  return [];
}

export function discoverHostContract(options = {}) {
  const env = options.env ?? process.env;
  const paths = resolvePlatformPaths(options);
  const pid = paths.platform;
  const desc = readHostDescriptor(env, pid);
  const hasHostEnv = Object.keys(env).some(
    (k) => k.startsWith('NIDO_HOST_') && k !== 'NIDO_HOST_CONTRACT_FILE' && Boolean(String(env[k] ?? '').trim()),
  );
  const active = Boolean(desc !== null || hasHostEnv);
  const aiDesc = desc?.ai && typeof desc.ai === 'object' ? desc.ai : {};
  const bridgeBin = String(env.NIDO_HOST_BRIDGE_BIN ?? desc?.bridgeBin ?? '').trim();

  let stateCommand = cmdFromEnvOrDesc(null, aiDesc.stateCommand);
  let setCommand = cmdFromEnvOrDesc(null, aiDesc.setCommand);
  if (!stateCommand.length && bridgeBin) stateCommand = [bridgeBin, 'ai-state'];
  if (!setCommand.length && bridgeBin) setCommand = [bridgeBin, 'ai-set'];

  return {
    contractVersion: 1,
    active,
    platform: pid,
    hostName: String(env.NIDO_HOST_NAME ?? desc?.hostName ?? 'AI Assistant').trim(),
    hostUiName: String(env.NIDO_HOST_UI_NAME ?? desc?.hostUiName ?? '').trim(),
    bridgeBin,
    policyFile: expandHome(env.NIDO_HOST_AI_POLICY_FILE ?? aiDesc.policyFile, paths.homeDir) ||
      path.join(paths.configDir, 'ai-policy.json'),
    envFile: expandHome(env.NIDO_HOST_AI_ENV_FILE ?? aiDesc.envFile, paths.homeDir) ||
      path.join(paths.stateDir, '.env.local'),
    runtimeFile: expandHome(env.NIDO_HOST_AI_RUNTIME_FILE ?? aiDesc.runtimeFile, paths.homeDir) ||
      path.join(paths.stateDir, 'runtime.json'),
    stateCommand,
    setCommand,
    wakeCommand: cmdFromEnvOrDesc(env.NIDO_HOST_AI_WAKE_CMD, aiDesc.wakeCommand),
    settingsCommand: cmdFromEnvOrDesc(env.NIDO_HOST_AI_SETTINGS_CMD, aiDesc.settingsCommand),
  };
}

export function resolveGatewayEndpoint(options = {}) {
  const env = options.env ?? process.env;
  const explicitUrl = String(env.OPENAI_BASE_URL ?? env.NIDOAI_BASE_URL ?? '').trim();
  const explicitKey = String(env.OPENAI_API_KEY ?? env.NIDOAI_CLIENT_TOKEN ?? '').trim();

  if (explicitUrl) {
    if (!isAllowedGatewayUrl(explicitUrl)) {
      throw new Error(`Blocked insecure non-loopback HTTP AI endpoint: ${explicitUrl}`);
    }
    if (!isLoopbackUrl(explicitUrl)) {
      return {
        baseUrl: explicitUrl.replace(/\/+$/, ''),
        apiKey: explicitKey,
        source: 'explicit_remote_env',
        loopback: false,
      };
    }
    return {
      baseUrl: explicitUrl.replace(/\/+$/, ''),
      apiKey: explicitKey,
      source: 'explicit_loopback_env',
      loopback: true,
    };
  }

  const host = discoverHostContract(options);
  if (!host.active) {
    return { baseUrl: '', apiKey: '', source: 'none', loopback: false };
  }
  if (fs.existsSync(host.runtimeFile)) {
    try {
      const rt = JSON.parse(fs.readFileSync(host.runtimeFile, 'utf8'));
      const rtUrl = String(rt.baseUrl ?? '').trim();
      const rtTok = String(rt.clientToken ?? '').trim();
      if (isLoopbackUrl(rtUrl)) {
        return {
          baseUrl: rtUrl.replace(/\/+$/, ''),
          apiKey: explicitKey || rtTok,
          source: 'host_runtime_json',
          loopback: true,
        };
      }
    } catch {
      // ignore malformed runtime.json
    }
  }
  return { baseUrl: '', apiKey: explicitKey, source: 'host_offline', loopback: false };
}

function runJsonCommand(argv, env = process.env, timeout = 5000) {
  if (!Array.isArray(argv) || !argv.length) {
    return { ok: false, enabled: false, locked: true, reason: 'bridge_unavailable' };
  }
  const res = spawnSync(argv[0], argv.slice(1), { encoding: 'utf8', env, timeout });
  const raw = String(res.stdout ?? '').trim();
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') return parsed;
    } catch {
      // fall through
    }
  }
  return {
    ok: res.status === 0,
    enabled: false,
    locked: true,
    reason: 'bridge_unavailable',
    error: String(res.stderr ?? '').trim(),
  };
}

export function queryAiState(options = {}) {
  const env = options.env ?? process.env;
  return runJsonCommand(discoverHostContract(options).stateCommand, env);
}

export function setAiEnabled(enabled, options = {}) {
  const env = options.env ?? process.env;
  const cmd = discoverHostContract(options).setCommand;
  if (!cmd.length) return { ok: false, enabled: false, locked: true, reason: 'bridge_unavailable' };
  return runJsonCommand([...cmd, enabled ? 'true' : 'false'], env);
}

export function wakeAi(options = {}) {
  const env = options.env ?? process.env;
  return runJsonCommand(discoverHostContract(options).wakeCommand, env, 10000);
}
