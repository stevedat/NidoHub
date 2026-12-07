/**
 * Pure zero-GI state model for Nido Stage Capsule / Focus Rail bottom bar.
 * Kept free of GNOME runtime imports so automated tests can execute it directly.
 */

export const VALID_BOTTOM_BAR_STYLES = Object.freeze([
    'stage-capsule',
    'focus-rail',
    'classic-dock',
]);

export function normalizeBottomBarStyle(raw) {
    const val = String(raw || '').trim().toLowerCase();
    return VALID_BOTTOM_BAR_STYLES.includes(val) ? val : 'stage-capsule';
}

export function clipLabel(text, maxChars = 22) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    if (!clean)
        return '';
    const limit = Math.max(4, Number(maxChars) || 22);
    const chars = Array.from(clean);
    if (chars.length <= limit)
        return clean;
    return `${chars.slice(0, limit - 1).join('').trimEnd()}\u2026`;
}

/**
 * Trim descriptive taglines from .desktop app names (e.g. "NidoHub — Trung tâm điều khiển" -> "NidoHub")
 * so active Stage Capsule pills stay crisp and never truncate mid-tagline.
 */
export function shortAppName(appName, maxChars = 18) {
    let name = String(appName || '').replace(/\s+/g, ' ').trim();
    if (!name)
        return '';
    for (const sep of [' — ', ' – ', ' | ']) {
        const idx = name.indexOf(sep);
        if (idx >= 2) {
            name = name.slice(0, idx).trim();
            break;
        }
    }
    return clipLabel(name, maxChars);
}

/**
 * Extract a concise document/tab hint from a window title without repeating the app name.
 * Example: ("NidoOffice", "Bao-cao-Q4.docx — NidoOffice") -> "Bao-cao-Q4.docx".
 * Example: ("NidoHub — Trung tâm điều khiển", "NidoHub") -> "".
 */
export function extractContextSubtitle(appName, windowTitle, maxChars = 22) {
    const rawApp = String(appName || '').replace(/\s+/g, ' ').trim();
    const baseApp = shortAppName(rawApp, 64);
    let title = String(windowTitle || '').replace(/\s+/g, ' ').trim();
    if (!title)
        return '';
    const candidates = [rawApp, baseApp].filter(Boolean);
    for (const app of candidates) {
        const lowerApp = app.toLowerCase();
        const lowerTitle = title.toLowerCase();
        if (lowerTitle === lowerApp || lowerApp.startsWith(`${lowerTitle} `) || lowerApp === lowerTitle)
            return '';
        for (const sep of [' — ', ' – ', ' - ', ' · ', ' | ']) {
            const idx = title.lastIndexOf(sep);
            if (idx > 0) {
                const tail = title.slice(idx + sep.length).trim().toLowerCase();
                if (tail === lowerApp || tail.includes(lowerApp) || lowerApp.includes(tail)) {
                    title = title.slice(0, idx).trim();
                    break;
                }
            }
        }
    }
    const finalLow = title.toLowerCase();
    if (!title || candidates.some(c => c.toLowerCase() === finalLow))
        return '';
    return clipLabel(title, maxChars);
}

/**
 * Group normalized open windows into stable, focus-aware Stage Capsule entries.
 *
 * Keeps chip order stable via `orderMap` (mutated in-place when provided) so focusing
 * an app expands it in place instead of shuffling chips under the user's cursor.
 */
export function buildStageSnapshot(windows, activeWorkspaceIndex, focusedWindowId, orderMap = null) {
    const list = Array.isArray(windows) ? windows : [];
    const activeWs = Number.isInteger(activeWorkspaceIndex) ? activeWorkspaceIndex : 0;
    const focusKey = focusedWindowId === null || focusedWindowId === undefined ? null : String(focusedWindowId);

    const eligible = list.filter(w => w && w.isNormal !== false && !w.skipTaskbar);
    const currentMap = new Map();
    const otherMap = new Map();

    const activeAppIds = new Set();
    let nextOrder = 0;
    if (orderMap instanceof Map) {
        for (const v of orderMap.values()) {
            if (v >= nextOrder)
                nextOrder = v + 1;
        }
    }

    const getOrder = appId => {
        if (!(orderMap instanceof Map))
            return 0;
        if (!orderMap.has(appId)) {
            orderMap.set(appId, nextOrder);
            nextOrder += 1;
        }
        return orderMap.get(appId);
    };

    for (const win of eligible) {
        const appId = String(win.appId || `win:${win.id}`);
        const appName = String(win.appName || appId).trim() || 'App';
        const winId = String(win.id);
        const onCurrent = Boolean(win.isSticky) || win.workspaceIndex === activeWs;
        const target = onCurrent ? currentMap : otherMap;
        activeAppIds.add(appId);

        let bucket = target.get(appId);
        if (!bucket) {
            bucket = {
                appId,
                appName,
                order: getOrder(appId),
                windows: [],
                isFocused: false,
                hasUrgent: false,
                allMinimized: true,
                workspaceIndex: onCurrent ? activeWs : (Number.isInteger(win.workspaceIndex) ? win.workspaceIndex : 0),
            };
            target.set(appId, bucket);
        }

        const isFocusedWin = focusKey !== null && winId === focusKey;
        bucket.windows.push({
            id: winId,
            raw: win.raw ?? null,
            appId,
            appName,
            title: String(win.title || appName).trim() || appName,
            workspaceIndex: Number.isInteger(win.workspaceIndex) ? win.workspaceIndex : activeWs,
            isSticky: Boolean(win.isSticky),
            minimized: Boolean(win.minimized),
            urgent: Boolean(win.urgent),
            userTime: Number(win.userTime) || 0,
            isFocused: isFocusedWin,
        });
        if (isFocusedWin)
            bucket.isFocused = true;
        if (win.urgent)
            bucket.hasUrgent = true;
        if (!win.minimized)
            bucket.allMinimized = false;
        if (!onCurrent && Number.isInteger(win.workspaceIndex) && win.workspaceIndex < bucket.workspaceIndex)
            bucket.workspaceIndex = win.workspaceIndex;
    }

    // Prune closed apps from persistent orderMap so re-opened apps append cleanly at the right
    if (orderMap instanceof Map) {
        for (const existingId of Array.from(orderMap.keys())) {
            if (!activeAppIds.has(existingId))
                orderMap.delete(existingId);
        }
    }

    const finalizeBucket = bucket => {
        bucket.windows.sort((a, b) => {
            if (a.isFocused !== b.isFocused)
                return a.isFocused ? -1 : 1;
            if (a.minimized !== b.minimized)
                return a.minimized ? 1 : -1;
            return b.userTime - a.userTime;
        });
        const primary = bucket.windows[0];
        return {
            appId: bucket.appId,
            appName: bucket.appName,
            displayName: shortAppName(bucket.appName, 24) || bucket.appName,
            order: bucket.order,
            windows: bucket.windows,
            windowCount: bucket.windows.length,
            isFocused: bucket.isFocused,
            hasUrgent: bucket.hasUrgent,
            allMinimized: bucket.allMinimized,
            workspaceIndex: bucket.workspaceIndex,
            primaryWindow: primary,
            contextHint: extractContextSubtitle(bucket.appName, primary?.title || '', 20),
        };
    };

    const currentApps = Array.from(currentMap.values())
        .map(finalizeBucket)
        .sort((a, b) => (a.order - b.order) || a.appName.localeCompare(b.appName));

    // Only list apps in the Ghost section if they have ZERO windows on the active workspace
    const otherWorkspaceApps = Array.from(otherMap.values())
        .filter(b => !currentMap.has(b.appId))
        .map(finalizeBucket)
        .sort((a, b) => (a.workspaceIndex - b.workspaceIndex) || (a.order - b.order) || a.appName.localeCompare(b.appName));

    const cycleWindowIds = [];
    for (const entry of currentApps) {
        for (const w of entry.windows)
            cycleWindowIds.push(w.id);
    }

    let mode = 'empty';
    if (currentApps.length > 0)
        mode = 'active';
    else if (otherWorkspaceApps.length > 0)
        mode = 'ghost-only';

    return {
        mode,
        activeWorkspaceIndex: activeWs,
        totalWindows: eligible.length,
        currentApps,
        otherWorkspaceApps,
        cycleWindowIds,
    };
}

/**
 * Compute next/previous window ID when scrolling across the bottom stage capsule.
 */
export function computeCycleTargetId(cycleWindowIds, currentFocusedId, direction) {
    const ids = Array.isArray(cycleWindowIds) ? cycleWindowIds : [];
    if (ids.length === 0)
        return null;
    if (ids.length === 1)
        return ids[0];
    const step = direction < 0 ? -1 : 1;
    const focusKey = currentFocusedId === null || currentFocusedId === undefined ? null : String(currentFocusedId);
    const idx = focusKey === null ? -1 : ids.indexOf(focusKey);
    if (idx < 0)
        return step > 0 ? ids[0] : ids[ids.length - 1];
    return ids[(idx + step + ids.length) % ids.length];
}

/**
 * Detect whether a window belongs to the NidoOS Live ISO installer wizard
 * (`ubuntu-desktop-bootstrap`) so Stage Capsule yields extra clearance and stays
 * out of the way of centered wizard navigation dots and action buttons.
 */
export function isLiveInstallerWindow(meta) {
    if (!meta || typeof meta !== 'object')
        return false;
    const fields = [meta.appId, meta.wmClass, meta.wmClassInstance, meta.gtkApplicationId];
    for (const raw of fields) {
        const low = String(raw || '').trim().toLowerCase();
        if (!low)
            continue;
        if (low.includes('ubuntu-desktop-bootstrap') || low.includes('ubuntu_bootstrap'))
            return true;
    }
    const title = String(meta.title || '').trim().toLowerCase();
    return (
        title === 'cài đặt nidoos' ||
        title === 'dùng thử hoặc cài đặt nidoos' ||
        title === 'install nidoos' ||
        title === 'try or install nidoos'
    );
}

/**
 * Pure AABB overlap test for adaptive window dodging.
 */
export function doesWindowOverlapStage(winRect, stageRect, pad = 6) {
    if (!winRect || !stageRect)
        return false;
    if (winRect.width <= 0 || winRect.height <= 0 || stageRect.width <= 0 || stageRect.height <= 0)
        return false;
    const p = Math.max(0, Number(pad) || 0);
    return !(
        winRect.x + winRect.width <= stageRect.x - p ||
        winRect.x >= stageRect.x + stageRect.width + p ||
        winRect.y + winRect.height <= stageRect.y - p ||
        winRect.y >= stageRect.y + stageRect.height + p
    );
}

/**
 * Clamp floating popover / hover tooltip horizontally within a monitor bounds in pixels.
 */
export function computePopoverX(anchorCenterX, popoverWidth, monitorX, monitorWidth, margin = 12) {
    const minX = monitorX + margin;
    const maxX = Math.max(minX, monitorX + monitorWidth - popoverWidth - margin);
    const ideal = Math.round(anchorCenterX - popoverWidth / 2);
    return Math.min(maxX, Math.max(minX, ideal));
}

export const PROTECTED_SYSTEM_PROCESSES = Object.freeze([
    'gnome-shell',
    'mutter',
    'mutter-x11-frames',
    'xwayland',
    'systemd',
    'dbus-daemon',
    'dbus-broker',
    'ibus-daemon',
    'ibus-x11',
    'ibus-extension-gtk3',
    'ibus-portal',
    'nido-ibus-vielotus',
    'pipewire',
    'pipewire-pulse',
    'wireplumber',
    'gdm',
    'gdm3',
    'gdm-wayland-session',
    'gdm-x-session',
    'polkitd',
    'polkit-gnome-authentication-agent-1',
    'xdg-desktop-portal',
    'xdg-desktop-portal-gnome',
    'xdg-desktop-portal-gtk',
    'nidoai-gateway',
    'nidobox-tray',
    'at-spi-bus-launcher',
    'at-spi2-registryd',
    'gvfsd',
    'gnome-session-binary',
    'gnome-session-ctl',
    'evolution-data-server',
    'goa-daemon',
]);

const _PROTECTED_SET = new Set(PROTECTED_SYSTEM_PROCESSES);

export const PROTECTED_SYSTEM_PREFIXES = Object.freeze([
    'gsd-',
    'org.gnome.shell',
    'org.freedesktop.impl.portal',
]);

/**
 * Return true when a process name, WM class, or .desktop ID matches a protected
 * compositor/session/system daemon that must never be force-killed from the dock.
 */
export function isProtectedProcessName(raw) {
    const text = String(raw || '').trim();
    if (!text)
        return false;
    const base = text.split('/').pop().replace(/\.desktop$/i, '').trim().toLowerCase();
    if (!base)
        return false;
    if (_PROTECTED_SET.has(base))
        return true;
    return PROTECTED_SYSTEM_PREFIXES.some(prefix => base.startsWith(prefix));
}

/**
 * Show the trailing "Close all" button on the bottom dock only when at least 2
 * normal windows are open (keeps idle and single-window desktops clutter-free).
 */
export function shouldShowCloseAllButton(snapshot) {
    if (!snapshot || typeof snapshot !== 'object')
        return false;
    if (Number.isFinite(snapshot.totalWindows))
        return snapshot.totalWindows >= 2;
    const ids = new Set();
    for (const bucket of [...(snapshot.currentApps || []), ...(snapshot.otherWorkspaceApps || [])]) {
        for (const w of bucket?.windows || []) {
            if (w && w.id !== undefined && w.id !== null)
                ids.add(String(w.id));
        }
    }
    return ids.size >= 2;
}

/**
 * Filter normalized windows into safe targets for staggered graceful delete()
 * or guarded force kill(), rejecting shell/init/system daemons and deduplicating
 * multi-window PIDs during force-close so Mutter never receives redundant kills.
 */
export function collectSafeCloseTargets(windows, options = {}) {
    const list = Array.isArray(windows) ? windows : [];
    const scope = options.scope === 'current' ? 'current' : 'all';
    const activeWs = Number.isInteger(options.activeWorkspace) ? options.activeWorkspace : 0;
    const force = Boolean(options.force);
    const shellPid = Number.isInteger(options.shellPid) ? options.shellPid : 0;

    const targets = [];
    const skipped = [];
    const seenIds = new Set();
    const seenPids = new Set();

    for (const win of list) {
        if (!win || win.isNormal === false || win.skipTaskbar)
            continue;
        const id = win.id === undefined || win.id === null ? '' : String(win.id);
        if (!id || seenIds.has(id))
            continue;
        const onCurrent = Boolean(win.isSticky) || win.workspaceIndex === activeWs;
        if (scope === 'current' && !onCurrent)
            continue;
        seenIds.add(id);

        const protectedMatch =
            isProtectedProcessName(win.processName) ||
            isProtectedProcessName(win.wmClass) ||
            isProtectedProcessName(win.appId);

        if (!force) {
            if (win.canClose === false) {
                skipped.push({id, reason: 'cannot_close'});
                continue;
            }
            targets.push({
                id,
                pid: Number.isInteger(win.pid) ? win.pid : 0,
                appId: String(win.appId || ''),
                title: String(win.title || ''),
                raw: win.raw ?? null,
            });
            continue;
        }

        const pid = Number(win.pid);
        if (!Number.isInteger(pid) || pid <= 1) {
            skipped.push({id, reason: 'invalid_pid'});
            continue;
        }
        if (shellPid > 0 && pid === shellPid) {
            skipped.push({id, reason: 'shell_pid'});
            continue;
        }
        if (protectedMatch) {
            skipped.push({id, reason: 'protected_system'});
            continue;
        }
        if (seenPids.has(pid))
            continue;
        seenPids.add(pid);
        targets.push({
            id,
            pid,
            appId: String(win.appId || ''),
            title: String(win.title || ''),
            raw: win.raw ?? null,
        });
    }

    return {targets, skipped};
}

/**
 * Compute a compact visual fingerprint for a rendered Stage Capsule / Focus Rail
 * so consecutive GNOME signals that produce no visible change skip tearing down
 * and recreating Clutter actors / app icon textures.
 */
export function computeStageSignature(snapshot, opts = {}) {
    if (!snapshot || typeof snapshot !== 'object')
        return '';
    const style = String(opts.style || 'stage-capsule');
    const compact = opts.compact ? '1' : '0';
    const hint = opts.showContextHint ? '1' : '0';
    const closeAll = shouldShowCloseAllButton(snapshot) ? `1:${snapshot.totalWindows || 0}` : '0';
    const cur = (snapshot.currentApps || []).map(e =>
        `${e.appId}|${e.displayName || e.appName}|${e.windowCount}|${e.isFocused ? 1 : 0}|${e.allMinimized ? 1 : 0}|${e.hasUrgent ? 1 : 0}|${e.isFocused && opts.showContextHint ? (e.contextHint || '') : ''}`
    ).join(';');
    const oth = (snapshot.otherWorkspaceApps || []).map(e =>
        `${e.appId}|${e.workspaceIndex}|${e.windowCount}|${e.hasUrgent ? 1 : 0}`
    ).join(';');
    return `${style}|${compact}|${hint}|${opts.maxCapsuleW || 0}|${snapshot.mode}|${closeAll}#${cur}#${oth}`;
}
