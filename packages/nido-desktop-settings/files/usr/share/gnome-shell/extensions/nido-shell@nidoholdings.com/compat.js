import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

export const SYSTEM_MANAGED_POLICY = '/etc/ubuntu-nido/managed-policy.json';
export const SYSTEM_AI_DISABLED_MARKER = '/etc/ubuntu-nido/ai-disabled';
export const NIDOBOX_OWNER_FILENAME = 'nido-shell-nidobox-owned';
export const HOST_BRIDGE_BIN = '/usr/libexec/ubuntu-nido/nido-host-bridge';
export const NIDOBOX_TRAY_BIN = '/usr/libexec/ubuntu-nido/nidobox-tray';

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

/**
 * Non-blocking subprocess call expecting JSON on stdout.
 * Always passes parsed JSON (even on non-zero exit codes like policy lock rejections).
 */
export function runJsonCommandAsync(argv, callback, cancellable = null) {
    if (!Array.isArray(argv) || argv.length === 0) {
        callback({ok: false, exitCode: 2, data: null, error: 'invalid_argv'});
        return;
    }
    try {
        const proc = new Gio.Subprocess({
            argv: argv.map(s => String(s)),
            flags: Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
        });
        proc.init(cancellable);
        proc.communicate_utf8_async(null, cancellable, (sub, res) => {
            try {
                const [, stdout, stderr] = sub.communicate_utf8_finish(res);
                const exitCode = sub.get_successful() ? 0 : sub.get_exit_status();
                const raw = (stdout || '').trim();
                let data = null;
                if (raw) {
                    try {
                        data = JSON.parse(raw);
                    } catch {
                        data = null;
                    }
                }
                callback({
                    ok: exitCode === 0 && Boolean(data),
                    exitCode,
                    data,
                    error: (stderr || '').trim(),
                });
            } catch (err) {
                callback({ok: false, exitCode: 1, data: null, error: String(err)});
            }
        });
    } catch (err) {
        callback({ok: false, exitCode: 1, data: null, error: String(err)});
    }
}

export function getUserPolicyPath() {
    const cfg = GLib.get_user_config_dir();
    return GLib.build_filenamev([cfg, 'ubuntu-nido', 'ai-policy.json']);
}

function _resolveHostBridgeBin() {
    return hasBinary(HOST_BRIDGE_BIN) ? HOST_BRIDGE_BIN : 'nido-host-bridge';
}

/**
 * Query unified AI policy & gateway state via nido-host-bridge (single source of truth).
 */
export function queryAiStateAsync(callback, cancellable = null) {
    runJsonCommandAsync([_resolveHostBridgeBin(), 'ai-state'], res => {
        if (res.data && typeof res.data === 'object') {
            callback(res.data);
            return;
        }
        callback({
            bridgeError: true,
            enabled: false,
            locked: true,
            reason: 'bridge_unavailable',
            message: res.error || tr('Không thể đọc trạng thái NidoAI.', 'Could not read NidoAI state.'),
        });
    }, cancellable);
}

/**
 * Toggle NidoAI via unified Core / host-bridge action (updates policy, env, gateway & automations).
 */
export function setAiEnabledAsync(enabled, callback, cancellable = null) {
    runJsonCommandAsync([_resolveHostBridgeBin(), 'ai-set', enabled ? 'true' : 'false'], res => {
        if (res.data && typeof res.data === 'object') {
            callback(res.data);
            return;
        }
        callback({
            ok: false,
            bridgeError: true,
            reason: 'bridge_unavailable',
            message: res.error || tr('Không thể thay đổi trạng thái NidoAI.', 'Could not update NidoAI state.'),
        });
    }, cancellable);
}

export function queryNidoBoxStatusAsync(callback, cancellable = null) {
    const bin = hasBinary(NIDOBOX_TRAY_BIN) ? NIDOBOX_TRAY_BIN : 'nidobox-tray';
    runJsonCommandAsync([bin, '--status-json'], res => {
        if (res.data && typeof res.data === 'object') {
            callback(res.data);
            return;
        }
        callback({ok: false, active: false, drop: {running: false}, kvm: {running: false}});
    }, cancellable);
}

export function runNidoBoxTrayAction(actionName, callback = null, cancellable = null) {
    const bin = hasBinary(NIDOBOX_TRAY_BIN) ? NIDOBOX_TRAY_BIN : 'nidobox-tray';
    runJsonCommandAsync([bin, '--action', String(actionName || 'open_nidobox')], res => {
        if (typeof callback === 'function')
            callback(res.data || {ok: false});
    }, cancellable);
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

export function getNidoBoxOwnerPath() {
    const rt = GLib.get_user_runtime_dir();
    if (!rt)
        return null;
    return GLib.build_filenamev([rt, NIDOBOX_OWNER_FILENAME]);
}

export function claimNidoBoxOwnership() {
    const path = getNidoBoxOwnerPath();
    if (!path)
        return false;
    try {
        const pid = String(GLib.get_pid ? GLib.get_pid() : new Gio.Credentials().get_unix_pid());
        const file = Gio.File.new_for_path(path);
        file.replace_contents(_encoder.encode(`${pid}\n`), null, false, Gio.FileCreateFlags.PRIVATE, null);
        return true;
    } catch {
        return false;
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

export function launchNidoOffice() {
    if (hasBinary('/usr/bin/nidooffice-desktop'))
        return spawnDetached(['/usr/bin/nidooffice-desktop']);
    return spawnDetached(['nidooffice-desktop']);
}

export function openNidoHub(uriOrArg) {
    if (uriOrArg && uriOrArg.startsWith('nidohub://'))
        return spawnDetached(['nido-hub', uriOrArg]);
    if (uriOrArg)
        return spawnDetached(['nido-hub', '--page', uriOrArg]);
    return spawnDetached(['nido-hub']);
}
