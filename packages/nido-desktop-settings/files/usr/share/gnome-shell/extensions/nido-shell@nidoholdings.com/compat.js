import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

export const SYSTEM_MANAGED_POLICY = '/etc/ubuntu-nido/managed-policy.json';
export const SYSTEM_AI_DISABLED_MARKER = '/etc/ubuntu-nido/ai-disabled';
export const NIDOBOX_OWNER_FILENAME = 'nido-shell-nidobox-owned';

const _decoder = new TextDecoder('utf-8');
const _encoder = new TextEncoder();

export function isViLocale() {
    const lang = (
        GLib.getenv('NIDO_HUB_LANG') ||
        GLib.getenv('LC_ALL') ||
        GLib.getenv('LC_MESSAGES') ||
        GLib.getenv('LANG') ||
        'vi_VN.UTF-8'
    ).toLowerCase();
    return lang.startsWith('vi') || lang === '';
}

export function tr(vi, en) {
    return isViLocale() ? vi : en;
}

/**
 * GNOME Shell 48–50 safe St.BoxLayout vertical helper.
 */
export function vBoxProps(extra = {}) {
    if (Clutter.Orientation && Clutter.Orientation.VERTICAL !== undefined)
        return {orientation: Clutter.Orientation.VERTICAL, ...extra};
    return {vertical: true, ...extra};
}

/**
 * GNOME Shell 49–50 safe window maximization check (`get_maximized` removed in 49).
 */
export function isWindowMaximized(win) {
    if (!win)
        return false;
    try {
        if (typeof win.is_maximized === 'function')
            return Boolean(win.is_maximized());
        if (typeof win.get_maximized === 'function')
            return win.get_maximized() === Meta.MaximizeFlags.BOTH;
    } catch {
        return false;
    }
    return false;
}

/**
 * Best-effort check to keep backdrop blur off on llvmpipe / softpipe software GPUs.
 */
export function isSoftwareRenderer() {
    const forceSw = (GLib.getenv('LIBGL_ALWAYS_SOFTWARE') || '').trim();
    if (forceSw === '1' || forceSw.toLowerCase() === 'true')
        return true;
    const gsk = (GLib.getenv('GSK_RENDERER') || '').trim().toLowerCase();
    if (gsk === 'cairo')
        return true;
    try {
        const backend = global.backend;
        const renderer = backend?.get_renderer?.()?.get_description?.() ?? '';
        if (/llvmpipe|softpipe|swrast|software/i.test(String(renderer)))
            return true;
    } catch {
        // Ignore on versions without renderer description API
    }
    return false;
}

export function createSymbolicIcon(name, fallbackName, size = 16, styleClass = '') {
    const theme = St.IconTheme ? new St.IconTheme() : null;
    let resolved = name;
    if (theme && fallbackName && !theme.has_icon(name))
        resolved = fallbackName;
    const icon = new St.Icon({
        icon_name: resolved,
        icon_size: size,
    });
    if (styleClass)
        icon.add_style_class_name(styleClass);
    return icon;
}

/**
 * Non-blocking detached spawn; never blocks the GNOME Shell main loop.
 */
export function spawnDetached(argv) {
    if (!Array.isArray(argv) || argv.length === 0)
        return false;
    try {
        const launcher = new Gio.SubprocessLauncher({
            flags: Gio.SubprocessFlags.NONE,
        });
        launcher.spawnv(argv.map(s => String(s)));
        return true;
    } catch (err) {
        logError(err, `nido-shell: failed to spawn ${argv[0]}`);
        return false;
    }
}

export function launchUri(uri) {
    try {
        Gio.AppInfo.launch_default_for_uri(uri, null);
        return true;
    } catch {
        return spawnDetached(['nido-hub', uri]);
    }
}

export function hasBinary(pathOrName) {
    if (pathOrName.startsWith('/'))
        return GLib.file_test(pathOrName, GLib.FileTest.IS_EXECUTABLE);
    return Boolean(GLib.find_program_in_path(pathOrName));
}

export function getUserPolicyPath() {
    const cfg = GLib.get_user_config_dir();
    return GLib.build_filenamev([cfg, 'ubuntu-nido', 'ai-policy.json']);
}

export function readJsonFile(filePath) {
    const file = Gio.File.new_for_path(filePath);
    if (!file.query_exists(null))
        return {exists: false, ok: true, data: null};
    try {
        const [ok, contents] = file.load_contents(null);
        if (!ok)
            return {exists: true, ok: false, data: null};
        const parsed = JSON.parse(_decoder.decode(contents));
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
            return {exists: true, ok: false, data: null};
        return {exists: true, ok: true, data: parsed};
    } catch {
        return {exists: true, ok: false, data: null};
    }
}

/**
 * Fail-closed NidoOS AI Policy evaluator (mirrors Contract v1).
 */
export function evaluateAiPolicyFailClosed() {
    if (GLib.file_test(SYSTEM_AI_DISABLED_MARKER, GLib.FileTest.EXISTS))
        return {enabled: false, locked: true, reason: 'ai_disabled_marker'};

    const sysFile = readJsonFile(SYSTEM_MANAGED_POLICY);
    if (sysFile.exists) {
        if (!sysFile.ok)
            return {enabled: false, locked: true, reason: 'invalid_managed_policy'};
        const mpol = sysFile.data;
        if (mpol.managed) {
            if (mpol.examMode?.active)
                return {enabled: false, locked: true, reason: 'exam_mode'};
            const mode = String(mpol.ai?.mode || 'user-managed').toLowerCase();
            if (mode === 'disabled')
                return {enabled: false, locked: true, reason: 'managed_disabled'};
            if (mpol.hubLocks?.lockAiSettings) {
                const userPol = readJsonFile(getUserPolicyPath());
                const en = userPol.ok && userPol.data ? Boolean(userPol.data.aiEnabled) : mode === 'managed-proxy';
                return {enabled: en, locked: true, reason: 'managed_locked'};
            }
        }
    }

    const userPol = readJsonFile(getUserPolicyPath());
    if (userPol.exists && !userPol.ok)
        return {enabled: false, locked: false, reason: 'malformed_user_policy'};
    const enabled = Boolean(userPol.data?.aiEnabled);
    return {enabled, locked: false, reason: enabled ? 'enabled' : 'user_disabled'};
}

/**
 * Atomic update of user ai-policy.json (respects fail-closed managed lock).
 */
export function setUserAiEnabled(enabled) {
    const current = evaluateAiPolicyFailClosed();
    if (current.locked)
        return false;
    const targetPath = getUserPolicyPath();
    const dirPath = GLib.path_get_dirname(targetPath);
    try {
        GLib.mkdir_with_parents(dirPath, 0o700);
        const existing = readJsonFile(targetPath);
        const payload = existing.ok && existing.data ? {...existing.data} : {schemaVersion: 1};
        payload.schemaVersion = payload.schemaVersion || 1;
        payload.aiEnabled = Boolean(enabled);
        payload.updatedAt = new Date().toISOString();
        const bytes = _encoder.encode(`${JSON.stringify(payload, null, 2)}\n`);
        const file = Gio.File.new_for_path(targetPath);
        file.replace_contents(bytes, null, false, Gio.FileCreateFlags.PRIVATE, null);
        return true;
    } catch (err) {
        logError(err, 'nido-shell: failed writing ai-policy.json');
        return false;
    }
}

export function getNidoBoxOwnerPath() {
    const rt = GLib.get_user_runtime_dir();
    if (!rt)
        return null;
    return GLib.build_filenamev([rt, NIDOBOX_OWNER_FILENAME]);
}

export function claimNidoBoxOwnership() {
    const path = getNidoBoxOwnerPath();
    if (!path)
        return;
    try {
        const pid = String(GLib.get_pid ? GLib.get_pid() : new Gio.Credentials().get_unix_pid());
        const file = Gio.File.new_for_path(path);
        file.replace_contents(_encoder.encode(`${pid}\n`), null, false, Gio.FileCreateFlags.PRIVATE, null);
    } catch {
        // Best-effort deduplication hint
    }
}

export function releaseNidoBoxOwnership() {
    const path = getNidoBoxOwnerPath();
    if (!path)
        return;
    try {
        const file = Gio.File.new_for_path(path);
        if (file.query_exists(null))
            file.delete(null);
    } catch {
        // Ignore cleanup race
    }
}

export function launchNidoOfficeCreate(kind) {
    const map = {
        docx: ['nidooffice-desktop', '--new', 'document'],
        xlsx: ['nidooffice-desktop', '--new', 'spreadsheet'],
        pptx: ['nidooffice-desktop', '--new', 'presentation'],
    };
    if (hasBinary('/usr/bin/nidooffice-desktop'))
        return spawnDetached(map[kind] || ['/usr/bin/nidooffice-desktop']);
    return spawnDetached(['nidooffice-desktop']);
}

export function launchNidoBoxAction(flag) {
    const bin = hasBinary('/usr/bin/nidobox') ? '/usr/bin/nidobox' : 'nidobox';
    return spawnDetached(flag ? [bin, flag] : [bin]);
}

export function openNidoHub(uriOrArg) {
    if (uriOrArg && uriOrArg.startsWith('nidohub://'))
        return spawnDetached(['nido-hub', uriOrArg]);
    if (uriOrArg)
        return spawnDetached(['nido-hub', '--page', uriOrArg]);
    return spawnDetached(['nido-hub']);
}
