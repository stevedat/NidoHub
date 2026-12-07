import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    createSymbolicIcon,
    isWindowMaximized,
    tr,
    vBoxProps,
} from './compat.js';
import {
    buildStageSnapshot,
    clipLabel,
    collectSafeCloseTargets,
    computeCycleTargetId,
    computePopoverX,
    computeStageSignature,
    doesWindowOverlapStage,
    isLiveInstallerWindow,
    normalizeBottomBarStyle,
    shouldShowCloseAllButton,
} from './stageModel.js';

const BOTTOM_MARGIN_PX = 12;
const REBUILD_DEBOUNCE_MS = 35;
const DODGE_HIDE_DELAY_MS = 420;
const LIVE_DODGE_THROTTLE_MS = 60;
const SCROLL_DEBOUNCE_US = 140000;
const CLOSE_ALL_SHELF_ID = '__nido_close_all__';
const CLOSE_GRACEFUL_STEP_MS = 30;
const CLOSE_FORCE_STEP_MS = 45;
const _textDecoder = new TextDecoder('utf-8');

function _readProcComm(pid) {
    if (!Number.isInteger(pid) || pid <= 1)
        return '';
    try {
        const [ok, bytes] = GLib.file_get_contents(`/proc/${pid}/comm`);
        if (ok && bytes)
            return _textDecoder.decode(bytes).trim();
    } catch {
        // Process may have exited or /proc entry may be unreadable
    }
    return '';
}

function _safeEase(actor, props) {
    if (!actor)
        return;
    try {
        if (typeof actor.ease === 'function') {
            actor.ease(props);
            return;
        }
    } catch {
        // Fall through to immediate update
    }
    if (props.translation_y !== undefined)
        actor.translation_y = props.translation_y;
    if (props.opacity !== undefined)
        actor.opacity = props.opacity;
}

/**
 * Non-traditional active-app bottom bar for NidoOS (`Nido Stage Capsule` & `Focus Rail`).
 *
 * Design differences from a traditional pinned dock:
 *   1. Zero pinned apps — strictly reflects running/open windows across workspaces.
 *   2. Zero-state serenity — collapses into a subtle 4px Jade breathing handle when idle,
 *      leaving high-resolution desktop wallpapers unobstructed.
 *   3. Morphing Active Context Pill — focused app expands in-place with label & document/tab
 *      hint while background apps compress into sleek orbital chips (no chip shuffling).
 *   4. Cross-workspace Ghost Chips — apps open on other workspaces stay 1 click away after a
 *      1px hairline divider with numbered workspace badges.
 *   5. Inline Floating Window Shelf — clicking a multi-window app (or right-clicking any chip)
 *      fans open its live window titles with workspace badges & safe close controls above the pill.
 *   6. Scroll-wheel cycling & smart window-overlap dodge (full screen height for maximized apps).
 */
export class NidoBottomStage {
    constructor(settings, onOpenQuickBar) {
        this._settings = settings;
        this._onOpenQuickBar = typeof onOpenQuickBar === 'function' ? onOpenQuickBar : () => {};
        this._style = 'stage-capsule';
        this._compact = true;
        this._destroyed = false;

        this._signals = [];
        this._windowTitleSignals = new Map();
        this._suppressedDocks = new Map();
        this._suppressingDock = false;
        this._orderMap = new Map();
        this._windowById = new Map();
        this._snapshot = null;

        this._rebuildTimerId = 0;
        this._dodgeTimerId = 0;
        this._liveDodgeId = 0;
        this._hoverShowId = 0;
        this._closeBatchId = 0;
        this._lastStageSig = '';
        this._dockIdleIds = new Set();
        this._lastScrollUs = 0;
        this._pointerInside = false;
        this._dodged = false;
        this._shelfAppId = null;
        this._shelfCaptureSig = 0;
        this._closeAllBtn = null;

        this._buildActors();
        this._connectSignals();
        this.syncSettings();
    }

    _buildActors() {
        // Bottom-edge thin sensor strip that glides a dodged capsule back into view on hover
        this._sensor = new St.Widget({
            name: 'nidoStageSensor',
            style_class: 'nido-stage-sensor',
            reactive: true,
            track_hover: true,
            visible: false,
        });
        this._sensor.connect('enter-event', () => {
            this._pointerInside = true;
            this._cancelDodgeTimer();
            this._setDodged(false);
            return Clutter.EVENT_PROPAGATE;
        });
        this._sensor.connect('leave-event', () => {
            this._pointerInside = false;
            this._scheduleDodgeEval();
            return Clutter.EVENT_PROPAGATE;
        });

        // Root floating pill container
        this._wrapper = new St.Widget({
            name: 'nidoBottomStage',
            style_class: 'nido-stage-wrapper',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            track_hover: true,
            visible: false,
        });
        this._wrapper.connect('enter-event', () => {
            this._pointerInside = true;
            this._cancelDodgeTimer();
            this._setDodged(false);
            return Clutter.EVENT_PROPAGATE;
        });
        this._wrapper.connect('leave-event', () => {
            this._pointerInside = false;
            this._hideTooltip();
            this._scheduleDodgeEval();
            return Clutter.EVENT_PROPAGATE;
        });
        this._wrapper.connect('scroll-event', (_actor, event) => this._onScroll(event));

        this._capsule = new St.BoxLayout({
            style_class: 'nido-stage-capsule',
            y_align: Clutter.ActorAlign.CENTER,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._wrapper.add_child(this._capsule);

        // Hover peek tooltip pill floating cleanly above background chips
        this._tooltip = new St.BoxLayout(vBoxProps({
            name: 'nidoStageTooltip',
            style_class: 'nido-stage-tooltip',
            reactive: false,
            visible: false,
        }));
        this._tooltipTitle = new St.Label({
            style_class: 'nido-stage-tooltip-title',
            text: '',
        });
        this._tooltipTitle.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
        this._tooltipSub = new St.Label({
            style_class: 'nido-stage-tooltip-sub',
            text: '',
            visible: false,
        });
        this._tooltipSub.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
        this._tooltip.add_child(this._tooltipTitle);
        this._tooltip.add_child(this._tooltipSub);

        // Click-outside transparent backdrop for the inline floating Window Shelf
        this._shelfBackdrop = new St.Widget({
            name: 'nidoStageShelfBackdrop',
            reactive: true,
            visible: false,
        });
        this._shelfBackdrop.connect('button-press-event', () => {
            this._closeShelf();
            return Clutter.EVENT_STOP;
        });

        // Inline floating Window Shelf (multi-window fan / right-click context menu)
        this._shelf = new St.BoxLayout(vBoxProps({
            name: 'nidoStageShelf',
            style_class: 'nido-stage-shelf',
            reactive: true,
            can_focus: true,
            visible: false,
        }));
        this._shelf.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this._closeShelf();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        Main.layoutManager.addChrome(this._sensor, {affectsStruts: false, trackFullscreen: true});
        Main.layoutManager.addChrome(this._shelfBackdrop, {affectsStruts: false, trackFullscreen: true});
        Main.layoutManager.addChrome(this._wrapper, {affectsStruts: false, trackFullscreen: true});
        Main.layoutManager.addChrome(this._tooltip, {affectsStruts: false, trackFullscreen: true});
        Main.layoutManager.addChrome(this._shelf, {affectsStruts: false, trackFullscreen: true});
    }

    _connectSignals() {
        const wm = global.window_manager;
        const wsm = global.workspace_manager;
        const disp = global.display;
        const tracker = Shell.WindowTracker.get_default();
        const lm = Main.layoutManager;

        const queue = () => this._scheduleRebuild();

        this._signals.push([wm, wm.connect('map', queue)]);
        this._signals.push([wm, wm.connect('destroy', queue)]);
        this._signals.push([wm, wm.connect('minimize', queue)]);
        this._signals.push([wm, wm.connect('unminimize', queue)]);
        this._signals.push([wm, wm.connect('size-changed', () => this._scheduleLiveDodgeCheck())]);
        this._signals.push([wsm, wsm.connect('active-workspace-changed', () => {
            this._closeShelf();
            queue();
        })]);
        this._signals.push([wsm, wsm.connect('notify::n-workspaces', queue)]);
        this._signals.push([disp, disp.connect('notify::focus-window', queue)]);
        this._signals.push([disp, disp.connect('window-demands-attention', queue)]);
        this._signals.push([disp, disp.connect('window-marked-urgent', queue)]);
        this._signals.push([disp, disp.connect('window-left-monitor', queue)]);
        this._signals.push([disp, disp.connect('window-entered-monitor', queue)]);
        this._signals.push([disp, disp.connect('grab-op-end', () => this._updateDodgeState())]);
        if (tracker)
            this._signals.push([tracker, tracker.connect('tracked-windows-changed', queue)]);
        this._signals.push([lm, lm.connect('monitors-changed', () => {
            this._closeShelf();
            this._lastStageSig = '';
            this._syncDockSuppression();
            this._scheduleDockSuppression(0);
            this._scheduleDockSuppression(180);
            queue();
        })]);
        try {
            this._signals.push([lm, lm.connect('startup-complete', () => {
                this._scheduleDockSuppression(0);
                this._scheduleDockSuppression(250);
            })]);
        } catch {
            // Safe ignore if host shell lacks signal
        }
        try {
            if (Main.sessionMode) {
                this._signals.push([Main.sessionMode, Main.sessionMode.connect('updated', () => {
                    this._scheduleDockSuppression(0);
                    this._scheduleDockSuppression(180);
                })]);
            }
        } catch {
            // Safe ignore
        }
        try {
            if (Main.extensionManager) {
                this._signals.push([Main.extensionManager, Main.extensionManager.connect('extension-state-changed', (_mgr, ext) => {
                    if (ext?.uuid === 'ubuntu-dock@ubuntu.com' || ext?.uuid === 'dash-to-dock@micxgx.gmail.com') {
                        this._scheduleDockSuppression(0);
                        this._scheduleDockSuppression(250);
                    }
                })]);
            }
        } catch {
            // Safe ignore
        }
        this._signals.push([Main.overview, Main.overview.connect('showing', () => {
            this._closeShelf();
            this._hideTooltip();
            this._updateVisibility();
        })]);
        this._signals.push([Main.overview, Main.overview.connect('hidden', () => {
            this._syncDockSuppression();
            this._updateVisibility();
            this._scheduleRebuild();
        })]);

        // Watch uiGroup for late-loading or rebuilt ubuntu-dock (#dashtodockContainer).
        // Defer hiding to an idle tick so St finishes attaching the actor to the stage
        // before theme-node queries run (prevents St-CRITICAL warnings in journal).
        let childAddedSig = 'child-added';
        try {
            const gtype = lm.uiGroup?.constructor?.$gtype ?? Clutter.Actor?.$gtype;
            if (gtype && GObject.signal_lookup('actor-added', gtype))
                childAddedSig = 'actor-added';
        } catch {
            childAddedSig = 'child-added';
        }
        try {
            const sid = lm.uiGroup.connect(childAddedSig, (_parent, child) => {
                if (!this._isCustomStageEnabled() || !child || child.name !== 'dashtodockContainer')
                    return;
                this._scheduleDockSuppression(0);
            });
            this._signals.push([lm.uiGroup, sid]);
        } catch {
            // Safe ignore if host signal name differs
        }
        if (lm._startingUp) {
            this._scheduleDockSuppression(400);
            this._scheduleDockSuppression(1500);
        }
    }

    _scheduleDockSuppression(delayMs = 0) {
        if (this._destroyed || !this._isCustomStageEnabled())
            return;
        const id = delayMs > 0
            ? GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
                this._dockIdleIds.delete(id);
                if (!this._destroyed && this._isCustomStageEnabled())
                    this._syncDockSuppression();
                return GLib.SOURCE_REMOVE;
            })
            : GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                this._dockIdleIds.delete(id);
                if (!this._destroyed && this._isCustomStageEnabled())
                    this._syncDockSuppression();
                return GLib.SOURCE_REMOVE;
            });
        this._dockIdleIds.add(id);
    }

    _isCustomStageEnabled() {
        return this._style === 'stage-capsule' || this._style === 'focus-rail';
    }

    syncSettings() {
        if (this._destroyed || !this._settings)
            return;
        let rawStyle = 'stage-capsule';
        try {
            rawStyle = this._settings.get_string('bottom-bar-style');
        } catch {
            rawStyle = 'stage-capsule';
        }
        this._style = normalizeBottomBarStyle(rawStyle);
        try {
            this._compact = this._settings.get_boolean('compact-dock');
        } catch {
            this._compact = true;
        }

        this._syncDockSuppression();
        this._closeShelf();
        this._hideTooltip();
        this._lastStageSig = '';

        if (!this._isCustomStageEnabled()) {
            this._wrapper.visible = false;
            this._sensor.visible = false;
            return;
        }

        this._updateVisibility();
        this._rebuildNow();
    }

    _suppressDockActor(actor) {
        if (!actor || this._suppressedDocks.has(actor))
            return;
        const visId = actor.connect('notify::visible', () => {
            if (this._suppressingDock || !this._isCustomStageEnabled() || this._destroyed)
                return;
            if (actor.visible) {
                this._suppressingDock = true;
                try {
                    actor.hide();
                } finally {
                    this._suppressingDock = false;
                }
            }
        });
        const destroyId = actor.connect('destroy', () => {
            this._suppressedDocks.delete(actor);
        });
        this._suppressedDocks.set(actor, {visId, destroyId});
        this._suppressingDock = true;
        try {
            actor.hide();
        } finally {
            this._suppressingDock = false;
        }
    }

    _restoreSuppressedDocks() {
        for (const [actor, ids] of this._suppressedDocks.entries()) {
            try {
                actor.disconnect(ids.visId);
            } catch {
                // Ignore
            }
            try {
                actor.disconnect(ids.destroyId);
            } catch {
                // Ignore
            }
            try {
                actor.show();
            } catch {
                // Ignore destroyed actor
            }
        }
        this._suppressedDocks.clear();
        Main.layoutManager.uiGroup.remove_style_class_name('nido-stage-active');
        try {
            Main.layoutManager._queueUpdateRegions?.();
        } catch {
            // Optional internal helper
        }
    }

    _syncDockSuppression() {
        const uiGroup = Main.layoutManager.uiGroup;
        if (!this._isCustomStageEnabled()) {
            this._restoreSuppressedDocks();
            return;
        }
        const hadClass = uiGroup.has_style_class_name?.('nido-stage-active');
        if (!hadClass)
            uiGroup.add_style_class_name('nido-stage-active');
        let changed = !hadClass;
        try {
            for (const child of uiGroup.get_children()) {
                if (child && child.name === 'dashtodockContainer' && child.get_stage?.()) {
                    const isNew = !this._suppressedDocks.has(child);
                    this._suppressDockActor(child);
                    if (isNew)
                        changed = true;
                }
            }
            if (changed)
                Main.layoutManager._queueUpdateRegions?.();
        } catch {
            // Safe ignore
        }
    }

    _updateVisibility() {
        if (this._destroyed)
            return;
        const show = this._isCustomStageEnabled() && !Main.overview.visible;
        this._wrapper.visible = show;
        this._sensor.visible = show;
    }

    _scheduleRebuild() {
        if (this._destroyed || !this._isCustomStageEnabled())
            return;
        if (this._rebuildTimerId)
            return;
        this._rebuildTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, REBUILD_DEBOUNCE_MS, () => {
            this._rebuildTimerId = 0;
            this._rebuildNow();
            return GLib.SOURCE_REMOVE;
        });
    }

    _syncWindowTitleSignals(liveWindows) {
        const liveSet = new Set(liveWindows);
        for (const [win, sigIds] of this._windowTitleSignals.entries()) {
            if (!liveSet.has(win)) {
                for (const sid of sigIds) {
                    try {
                        win.disconnect(sid);
                    } catch {
                        // Ignore
                    }
                }
                this._windowTitleSignals.delete(win);
            }
        }
        for (const win of liveWindows) {
            if (this._windowTitleSignals.has(win))
                continue;
            const ids = [];
            try {
                ids.push(win.connect('notify::title', () => this._scheduleRebuild()));
                ids.push(win.connect('workspace-changed', () => this._scheduleRebuild()));
                ids.push(win.connect('position-changed', () => this._scheduleLiveDodgeCheck()));
                ids.push(win.connect('size-changed', () => this._scheduleLiveDodgeCheck()));
            } catch {
                // Safe ignore on signal variations
            }
            this._windowTitleSignals.set(win, ids);
        }
    }

    _collectNormalizedWindows() {
        const tracker = Shell.WindowTracker.get_default();
        const actors = global.get_window_actors ? global.get_window_actors() : [];
        const liveNormal = [];
        const normalized = [];
        this._windowById.clear();

        for (const actor of actors) {
            const win = actor?.get_meta_window?.();
            if (!win)
                continue;
            const wtype = win.get_window_type();
            if (wtype !== Meta.WindowType.NORMAL)
                continue;
            if (typeof win.is_skip_taskbar === 'function' && win.is_skip_taskbar())
                continue;
            liveNormal.push(win);
            const id = String(typeof win.get_id === 'function' ? win.get_id() : normalized.length);
            const app = tracker ? tracker.get_window_app(win) : null;
            const appId = app?.get_id?.() || win.get_wm_class?.() || `win:${id}`;
            const appName = app?.get_name?.() || win.get_wm_class?.() || win.get_title?.() || 'App';
            const ws = win.get_workspace?.();
            const wsIndex = ws ? ws.index() : 0;
            const isSticky = typeof win.is_on_all_workspaces === 'function' ? win.is_on_all_workspaces() : false;
            const urgent = Boolean(win.urgent || win.demands_attention);
            const userTime = typeof win.get_user_time === 'function' ? win.get_user_time() : 0;
            const pid = typeof win.get_pid === 'function' ? win.get_pid() : 0;
            const wmClass = typeof win.get_wm_class === 'function' ? (win.get_wm_class() || '') : '';
            const canClose = typeof win.can_close === 'function' ? Boolean(win.can_close()) : true;

            this._windowById.set(id, {win, app});
            normalized.push({
                id,
                raw: win,
                appId,
                appName,
                wmClass,
                pid,
                canClose,
                title: win.get_title?.() || appName,
                workspaceIndex: wsIndex,
                isSticky,
                minimized: Boolean(win.minimized),
                urgent,
                userTime,
                isNormal: true,
                skipTaskbar: false,
            });
        }

        this._syncWindowTitleSignals(liveNormal);
        return normalized;
    }

    _rebuildNow() {
        if (this._destroyed || !this._isCustomStageEnabled())
            return;
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon)
            return;

        const wsm = global.workspace_manager;
        const activeWs = wsm ? wsm.get_active_workspace_index() : 0;
        const focusWin = global.display?.focus_window ?? null;
        const focusId = focusWin && typeof focusWin.get_id === 'function' ? String(focusWin.get_id()) : null;

        const normalized = this._collectNormalizedWindows();
        const snap = buildStageSnapshot(normalized, activeWs, focusId, this._orderMap);
        this._snapshot = snap;

        const isRail = this._style === 'focus-rail';
        const maxCapsuleW = Math.max(260, mon.width - 36);
        const showContextHint = !isRail && mon.width >= 1100 && snap.currentApps.length <= 5;
        const stageSig = computeStageSignature(snap, {
            style: this._style,
            compact: this._compact,
            showContextHint,
            maxCapsuleW,
        });

        if (stageSig === this._lastStageSig && this._capsule.get_n_children() > 0) {
            this._updateVisibility();
            this._updateDodgeState();
            if (this._shelfAppId === CLOSE_ALL_SHELF_ID) {
                if (!shouldShowCloseAllButton(snap))
                    this._closeShelf();
            } else if (this._shelfAppId) {
                const stillOpen = [...snap.currentApps, ...snap.otherWorkspaceApps]
                    .find(e => e.appId === this._shelfAppId);
                if (!stillOpen)
                    this._closeShelf();
            }
            return;
        }
        this._lastStageSig = stageSig;

        this._hideTooltip();
        this._closeAllBtn = null;
        this._capsule.destroy_all_children();
        this._capsule.remove_style_class_name('nido-stage-capsule-empty');
        this._capsule.remove_style_class_name('nido-stage-capsule-rail');
        this._capsule.remove_style_class_name('nido-stage-capsule-compact');

        if (isRail)
            this._capsule.add_style_class_name('nido-stage-capsule-rail');
        if (this._compact)
            this._capsule.add_style_class_name('nido-stage-capsule-compact');

        this._capsule.set_style(`max-width: ${maxCapsuleW}px;`);

        if (snap.mode === 'empty') {
            this._capsule.add_style_class_name('nido-stage-capsule-empty');
            this._capsule.add_child(this._buildIdleHandle(false));
        } else if (snap.mode === 'ghost-only') {
            this._capsule.add_child(this._buildIdleHandle(true));
            this._capsule.add_child(new St.Widget({style_class: 'nido-stage-divider', y_align: Clutter.ActorAlign.CENTER}));
            for (const entry of snap.otherWorkspaceApps)
                this._capsule.add_child(this._buildGhostChip(entry, isRail));
        } else {
            const iconSize = isRail ? 16 : (this._compact ? 22 : 26);

            for (const entry of snap.currentApps)
                this._capsule.add_child(this._buildAppChip(entry, iconSize, isRail, showContextHint));

            if (snap.otherWorkspaceApps.length > 0) {
                this._capsule.add_child(new St.Widget({
                    style_class: 'nido-stage-divider',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
                for (const entry of snap.otherWorkspaceApps)
                    this._capsule.add_child(this._buildGhostChip(entry, isRail));
            }
        }

        if (shouldShowCloseAllButton(snap)) {
            this._capsule.add_child(new St.Widget({
                style_class: 'nido-stage-divider',
                y_align: Clutter.ActorAlign.CENTER,
            }));
            this._closeAllBtn = this._buildCloseAllButton(snap, isRail);
            this._capsule.add_child(this._closeAllBtn);
        }

        // Reposition after layout allocation
        this._positionStage();
        this._updateVisibility();
        this._updateDodgeState();
        this._scheduleLiveDodgeCheck();

        // Keep open Window Shelf / Close All popover fresh when windows change
        if (this._shelfAppId === CLOSE_ALL_SHELF_ID) {
            if (!shouldShowCloseAllButton(snap))
                this._closeShelf();
        } else if (this._shelfAppId) {
            const stillOpen = [...snap.currentApps, ...snap.otherWorkspaceApps]
                .find(e => e.appId === this._shelfAppId);
            if (!stillOpen)
                this._closeShelf();
        }
    }

    _buildIdleHandle(compactInline) {
        const labelText = tr('Tìm nhanh · Super+K', 'Quick search · Super+K');
        const btn = new St.Button({
            style_class: compactInline ? 'nido-stage-idle-inline' : 'nido-stage-idle-btn',
            can_focus: true,
            track_hover: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.THREE,
            accessible_name: tr(
                'Không có ứng dụng đang mở — nhấn để tìm nhanh hoặc chuột phải để xem tất cả ứng dụng',
                'No open apps — click for Quick Search or right-click for all apps'
            ),
        });

        if (compactInline) {
            const box = new St.BoxLayout({
                style_class: 'nido-stage-idle-inline-box',
                y_align: Clutter.ActorAlign.CENTER,
            });
            box.add_child(createSymbolicIcon('nido-search-symbolic', 'edit-find-symbolic', 13, 'nido-stage-idle-icon'));
            box.add_child(new St.Label({
                text: tr('Trống', 'Clear'),
                style_class: 'nido-stage-idle-inline-label',
                y_align: Clutter.ActorAlign.CENTER,
            }));
            btn.set_child(box);
        } else {
            const stack = new St.BoxLayout({
                style_class: 'nido-stage-idle-stack',
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            const bar = new St.Widget({
                style_class: 'nido-stage-breath-bar',
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            const whisper = new St.Label({
                text: labelText,
                style_class: 'nido-stage-idle-whisper',
                y_align: Clutter.ActorAlign.CENTER,
                visible: false,
            });
            stack.add_child(bar);
            stack.add_child(whisper);
            btn.set_child(stack);

            btn.connect('notify::hover', () => {
                const h = btn.hover;
                bar.visible = !h;
                whisper.visible = h;
                if (h)
                    btn.add_style_class_name('nido-stage-idle-expanded');
                else
                    btn.remove_style_class_name('nido-stage-idle-expanded');
                this._positionStage();
            });
        }

        btn.connect('clicked', (_b, clickedButton) => {
            if (clickedButton === 3) {
                try {
                    if (typeof Main.overview.showApps === 'function')
                        Main.overview.showApps();
                    else
                        Main.overview.show();
                } catch {
                    this._onOpenQuickBar();
                }
                return;
            }
            this._onOpenQuickBar();
        });
        return btn;
    }

    _createAppIcon(entry, size) {
        const ref = this._windowById.get(entry.primaryWindow.id);
        const app = ref?.app ?? null;
        if (app && typeof app.create_icon_texture === 'function') {
            try {
                const tex = app.create_icon_texture(size);
                if (tex) {
                    tex.set_y_align(Clutter.ActorAlign.CENTER);
                    return tex;
                }
            } catch {
                // Fall back to generic symbolic icon
            }
        }
        return createSymbolicIcon('application-x-executable-symbolic', 'preferences-desktop-apps-symbolic', size, 'nido-stage-fallback-icon');
    }

    _buildAppChip(entry, iconSize, isRail, showContextHint) {
        const classes = ['nido-stage-chip'];
        if (isRail)
            classes.push('nido-stage-chip-rail');
        if (entry.isFocused)
            classes.push('nido-stage-chip-active');
        if (entry.allMinimized)
            classes.push('nido-stage-chip-minimized');
        if (entry.hasUrgent)
            classes.push('nido-stage-chip-urgent');

        const countTag = entry.windowCount > 1 ? ` (${entry.windowCount})` : '';
        const stateTag = entry.isFocused
            ? tr('đang hoạt động', 'active')
            : (entry.allMinimized ? tr('đang thu nhỏ', 'minimized') : tr('đang mở', 'running'));

        const btn = new St.Button({
            style_class: classes.join(' '),
            can_focus: true,
            track_hover: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.THREE,
            y_align: Clutter.ActorAlign.CENTER,
            accessible_name: `${entry.appName}${countTag} — ${stateTag}`,
        });

        const outer = new St.BoxLayout(vBoxProps({
            style_class: 'nido-stage-chip-outer',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        }));

        const row = new St.BoxLayout({
            style_class: 'nido-stage-chip-row',
            y_align: Clutter.ActorAlign.CENTER,
        });

        const iconActor = this._createAppIcon(entry, iconSize);
        if (entry.allMinimized)
            iconActor.add_style_class_name('nido-stage-icon-dim');
        row.add_child(iconActor);

        if (entry.isFocused) {
            const labelBox = new St.BoxLayout({
                style_class: 'nido-stage-active-labels',
                y_align: Clutter.ActorAlign.CENTER,
            });
            const nameLbl = new St.Label({
                text: clipLabel(entry.displayName || entry.appName, isRail ? 16 : 18),
                style_class: isRail ? 'nido-stage-chip-label nido-stage-chip-label-rail' : 'nido-stage-chip-label',
                y_align: Clutter.ActorAlign.CENTER,
            });
            nameLbl.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
            labelBox.add_child(nameLbl);

            if (showContextHint && entry.contextHint) {
                const subLbl = new St.Label({
                    text: `· ${entry.contextHint}`,
                    style_class: 'nido-stage-chip-sub',
                    y_align: Clutter.ActorAlign.CENTER,
                });
                subLbl.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
                labelBox.add_child(subLbl);
            }
            row.add_child(labelBox);
        }

        if (entry.windowCount > 1) {
            row.add_child(new St.Label({
                text: String(entry.windowCount),
                style_class: entry.isFocused ? 'nido-stage-count nido-stage-count-active' : 'nido-stage-count',
                y_align: Clutter.ActorAlign.CENTER,
            }));
        }

        outer.add_child(row);

        // Micro semantic state indicator underneath the chip
        const dotClass = entry.hasUrgent
            ? 'nido-stage-dot nido-stage-dot-urgent'
            : (entry.isFocused
                ? 'nido-stage-dot nido-stage-dot-active'
                : (entry.allMinimized ? 'nido-stage-dot nido-stage-dot-min' : 'nido-stage-dot'));
        outer.add_child(new St.Widget({
            style_class: dotClass,
            x_align: Clutter.ActorAlign.CENTER,
        }));

        btn.set_child(outer);

        btn.connect('notify::hover', () => {
            if (btn.hover && !this._shelf.visible)
                this._showTooltipForChip(btn, entry.appName, entry.contextHint || (entry.windowCount > 1 ? tr(`${entry.windowCount} cửa sổ`, `${entry.windowCount} windows`) : ''));
            else if (!btn.hover)
                this._hideTooltip();
        });

        btn.connect('clicked', (_b, clickedButton) => {
            this._hideTooltip();
            if (clickedButton === 3 || entry.windowCount > 1) {
                this._toggleShelfForEntry(btn, entry);
                return;
            }
            this._closeShelf();
            this._activateOrToggleSingleWindow(entry.primaryWindow);
        });

        return btn;
    }

    _buildGhostChip(entry, isRail) {
        const wsNum = entry.workspaceIndex + 1;
        const btn = new St.Button({
            style_class: isRail ? 'nido-stage-ghost nido-stage-ghost-rail' : 'nido-stage-ghost',
            can_focus: true,
            track_hover: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.THREE,
            y_align: Clutter.ActorAlign.CENTER,
            accessible_name: `${entry.appName} — ${tr('Không gian làm việc', 'Workspace')} ${wsNum}`,
        });
        const row = new St.BoxLayout({
            style_class: 'nido-stage-ghost-row',
            y_align: Clutter.ActorAlign.CENTER,
        });
        const iconActor = this._createAppIcon(entry, isRail ? 14 : 18);
        iconActor.add_style_class_name('nido-stage-icon-dim');
        row.add_child(iconActor);
        row.add_child(new St.Label({
            text: String(wsNum),
            style_class: entry.hasUrgent ? 'nido-stage-ws-tag nido-stage-ws-tag-urgent' : 'nido-stage-ws-tag',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        btn.set_child(row);

        btn.connect('notify::hover', () => {
            if (btn.hover && !this._shelf.visible) {
                this._showTooltipForChip(
                    btn,
                    entry.appName,
                    `${tr('Không gian', 'Space')} ${wsNum}${entry.contextHint ? ` · ${entry.contextHint}` : ''}`
                );
            } else if (!btn.hover) {
                this._hideTooltip();
            }
        });

        btn.connect('clicked', (_b, clickedButton) => {
            this._hideTooltip();
            if (clickedButton === 3 || entry.windowCount > 1) {
                this._toggleShelfForEntry(btn, entry);
                return;
            }
            this._closeShelf();
            this._focusWindow(entry.primaryWindow);
        });
        return btn;
    }

    _buildCloseAllButton(snap, isRail) {
        const classes = ['nido-stage-closeall-btn'];
        if (isRail)
            classes.push('nido-stage-closeall-btn-rail');
        if (this._shelf?.visible && this._shelfAppId === CLOSE_ALL_SHELF_ID)
            classes.push('nido-stage-closeall-btn-open');

        const btn = new St.Button({
            style_class: classes.join(' '),
            can_focus: true,
            track_hover: true,
            y_align: Clutter.ActorAlign.CENTER,
            accessible_name: tr(
                `Đóng tất cả ứng dụng (${snap.totalWindows} cửa sổ)`,
                `Close all apps (${snap.totalWindows} windows)`
            ),
        });
        btn.set_child(createSymbolicIcon(
            'window-close-symbolic',
            'edit-clear-all-symbolic',
            isRail ? 12 : 14,
            'nido-stage-closeall-icon'
        ));

        btn.connect('notify::hover', () => {
            if (btn.hover && !this._shelf.visible) {
                this._showTooltipForChip(
                    btn,
                    tr('Đóng tất cả ứng dụng', 'Close all apps'),
                    tr(`${snap.totalWindows} cửa sổ đang mở`, `${snap.totalWindows} open windows`)
                );
            } else if (!btn.hover) {
                this._hideTooltip();
            }
        });

        btn.connect('clicked', () => {
            this._hideTooltip();
            this._toggleCloseAllShelf(btn);
        });
        return btn;
    }

    _toggleCloseAllShelf(anchorBtn) {
        if (this._shelf.visible && this._shelfAppId === CLOSE_ALL_SHELF_ID) {
            this._closeShelf();
            return;
        }
        this._openCloseAllShelf(anchorBtn);
    }

    _positionShelfAboveAnchor(anchorBtn, shelfW) {
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon || !this._shelf || !this._wrapper)
            return;
        const [, natH] = this._shelf.get_preferred_height(shelfW);
        let anchorCenterX = this._wrapper.x + this._wrapper.width / 2;
        try {
            if (anchorBtn && anchorBtn.get_stage?.()) {
                const [ax] = anchorBtn.get_transformed_position();
                anchorCenterX = ax + anchorBtn.width / 2;
            }
        } catch {
            // Fall back to capsule center
        }
        const sx = computePopoverX(anchorCenterX, shelfW, mon.x, mon.width, 12);
        const sy = Math.max(mon.y + 44, Math.round(this._wrapper.y - natH - 10));
        this._shelf.set_position(sx, sy);
    }

    _openCloseAllShelf(anchorBtn) {
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon)
            return;

        const activeWs = global.workspace_manager?.get_active_workspace_index?.() ?? 0;
        const shellPid = typeof GLib.get_pid === 'function' ? GLib.get_pid() : 0;
        const enriched = this._collectNormalizedWindows().map(w => ({
            ...w,
            processName: _readProcComm(w.pid),
        }));
        if (enriched.length < 2) {
            this._closeShelf();
            return;
        }

        const gracefulAll = collectSafeCloseTargets(enriched, {
            scope: 'all',
            activeWorkspace: activeWs,
            force: false,
            shellPid,
        });
        const gracefulCurrent = collectSafeCloseTargets(enriched, {
            scope: 'current',
            activeWorkspace: activeWs,
            force: false,
            shellPid,
        });
        const forceAll = collectSafeCloseTargets(enriched, {
            scope: 'all',
            activeWorkspace: activeWs,
            force: true,
            shellPid,
        });

        this._shelfAppId = CLOSE_ALL_SHELF_ID;
        this._closeAllBtn?.add_style_class_name('nido-stage-closeall-btn-open');
        this._shelf.destroy_all_children();

        const shelfW = Math.min(340, Math.max(256, mon.width - 32));
        this._shelf.set_style(`width: ${shelfW}px;`);

        const header = new St.BoxLayout(vBoxProps({style_class: 'nido-shelf-header nido-shelf-header-col'}));
        const headerRow = new St.BoxLayout({style_class: 'nido-shelf-row-inner', y_align: Clutter.ActorAlign.CENTER});
        headerRow.add_child(createSymbolicIcon('window-close-symbolic', 'edit-clear-all-symbolic', 14, 'nido-stage-closeall-icon'));
        headerRow.add_child(new St.Label({
            text: tr('Đóng ứng dụng đang mở', 'Close open applications'),
            style_class: 'nido-shelf-title',
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        header.add_child(headerRow);
        header.add_child(new St.Label({
            text: tr(
                `${enriched.length} cửa sổ · không ảnh hưởng hệ thống`,
                `${enriched.length} windows · won't close system services`
            ),
            style_class: 'nido-shelf-sub',
        }));
        this._shelf.add_child(header);

        const body = new St.BoxLayout(vBoxProps({style_class: 'nido-shelf-list'}));

        if (gracefulCurrent.targets.length > 0 && gracefulCurrent.targets.length < gracefulAll.targets.length) {
            const wsBtn = new St.Button({
                style_class: 'nido-shelf-action-btn',
                can_focus: true,
                x_expand: true,
                accessible_name: tr(
                    `Chỉ đóng không gian hiện tại (${gracefulCurrent.targets.length} cửa sổ)`,
                    `Close current workspace only (${gracefulCurrent.targets.length} windows)`
                ),
            });
            const wsBox = new St.BoxLayout(vBoxProps({style_class: 'nido-shelf-action-inner'}));
            wsBox.add_child(new St.Label({
                text: tr(
                    `Chỉ không gian hiện tại (${gracefulCurrent.targets.length})`,
                    `Current workspace only (${gracefulCurrent.targets.length})`
                ),
                style_class: 'nido-shelf-action-title',
                x_align: Clutter.ActorAlign.START,
            }));
            wsBtn.set_child(wsBox);
            wsBtn.connect('clicked', () => {
                this._closeShelf();
                this._runStaggeredClose(gracefulCurrent.targets, false);
            });
            body.add_child(wsBtn);
        }

        const safeBtn = new St.Button({
            style_class: 'nido-shelf-action-btn nido-shelf-action-primary',
            can_focus: gracefulAll.targets.length > 0,
            reactive: gracefulAll.targets.length > 0,
            x_expand: true,
            accessible_name: tr(
                `Đóng nhẹ nhàng tất cả (${gracefulAll.targets.length} cửa sổ)`,
                `Gracefully close all (${gracefulAll.targets.length} windows)`
            ),
        });
        const safeBox = new St.BoxLayout(vBoxProps({style_class: 'nido-shelf-action-inner'}));
        safeBox.add_child(new St.Label({
            text: tr(
                `Đóng nhẹ nhàng tất cả (${gracefulAll.targets.length})`,
                `Gracefully close all (${gracefulAll.targets.length})`
            ),
            style_class: 'nido-shelf-action-title',
            x_align: Clutter.ActorAlign.START,
        }));
        safeBox.add_child(new St.Label({
            text: tr('Hỏi lưu nếu có dữ liệu chưa lưu', 'Prompts to save unsaved work'),
            style_class: 'nido-shelf-action-hint',
            x_align: Clutter.ActorAlign.START,
        }));
        safeBtn.set_child(safeBox);
        safeBtn.connect('clicked', () => {
            this._closeShelf();
            this._runStaggeredClose(gracefulAll.targets, false);
        });
        body.add_child(safeBtn);

        body.add_child(new St.Widget({style_class: 'nido-shelf-sep'}));

        const canForce = forceAll.targets.length > 0;
        let forceArmed = false;
        const forceBtn = new St.Button({
            style_class: canForce ? 'nido-shelf-danger-btn' : 'nido-shelf-danger-btn nido-shelf-danger-disabled',
            can_focus: canForce,
            reactive: canForce,
            x_expand: true,
            accessible_name: tr(
                `Buộc đóng tất cả (${forceAll.targets.length} tiến trình)`,
                `Force close all (${forceAll.targets.length} processes)`
            ),
        });
        const forceBox = new St.BoxLayout(vBoxProps({style_class: 'nido-shelf-action-inner'}));
        const forceTitle = new St.Label({
            text: canForce
                ? tr(
                    `Buộc đóng tất cả (${forceAll.targets.length})`,
                    `Force close all (${forceAll.targets.length})`
                )
                : tr('Không có ứng dụng đủ điều kiện buộc đóng', 'No eligible apps to force close'),
            style_class: 'nido-shelf-danger-title',
            x_align: Clutter.ActorAlign.START,
        });
        const forceHint = new St.Label({
            text: tr('Cần bấm 2 lần để tránh mất dữ liệu', 'Requires 2 clicks to prevent data loss'),
            style_class: 'nido-shelf-action-hint',
            x_align: Clutter.ActorAlign.START,
        });
        forceBox.add_child(forceTitle);
        forceBox.add_child(forceHint);
        forceBtn.set_child(forceBox);
        if (canForce) {
            forceBtn.connect('clicked', () => {
                if (!forceArmed) {
                    forceArmed = true;
                    forceBtn.add_style_class_name('nido-shelf-danger-confirm');
                    forceTitle.set_text(tr(
                        `Xác nhận buộc đóng? (${forceAll.targets.length} tiến trình)`,
                        `Confirm force close? (${forceAll.targets.length} processes)`
                    ));
                    forceHint.set_text(tr(
                        'Mất dữ liệu chưa lưu · bấm ra ngoài hoặc Esc để hủy',
                        'Unsaved work will be lost · click outside or Esc to cancel'
                    ));
                    forceBtn.accessible_name = forceTitle.text;
                    this._positionShelfAboveAnchor(anchorBtn, shelfW);
                    return;
                }
                this._closeShelf();
                this._runStaggeredClose(forceAll.targets, true);
            });
        }
        body.add_child(forceBtn);

        if (forceAll.skipped.length > 0) {
            body.add_child(new St.Label({
                text: tr(
                    `Đã giữ lại ${forceAll.skipped.length} cửa sổ hệ thống`,
                    `Kept ${forceAll.skipped.length} system windows open`
                ),
                style_class: 'nido-shelf-note',
                x_align: Clutter.ActorAlign.START,
            }));
        }

        this._shelf.add_child(body);

        this._shelfBackdrop.set_position(mon.x, mon.y);
        this._shelfBackdrop.set_size(mon.width, mon.height);
        this._shelfBackdrop.visible = true;

        this._shelf.visible = true;
        this._positionShelfAboveAnchor(anchorBtn, shelfW);
        this._setDodged(false);
        this._connectShelfOutsideClick();
        this._shelf.grab_key_focus();
    }

    _cancelCloseBatch() {
        if (this._closeBatchId) {
            GLib.source_remove(this._closeBatchId);
            this._closeBatchId = 0;
        }
    }

    _runStaggeredClose(targets, force) {
        this._cancelCloseBatch();
        const queue = Array.isArray(targets) ? targets.slice() : [];
        if (this._destroyed || queue.length === 0)
            return;

        const stepMs = force ? CLOSE_FORCE_STEP_MS : CLOSE_GRACEFUL_STEP_MS;
        this._closeBatchId = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, stepMs, () => {
            if (this._destroyed || queue.length === 0) {
                this._closeBatchId = 0;
                return GLib.SOURCE_REMOVE;
            }
            const item = queue.shift();
            const win = item?.raw ?? this._windowById.get(item?.id)?.win ?? null;
            if (win) {
                try {
                    const alive = typeof win.get_compositor_private === 'function'
                        ? Boolean(win.get_compositor_private())
                        : true;
                    if (alive) {
                        if (force && typeof win.kill === 'function')
                            win.kill();
                        else if (!force && typeof win.delete === 'function')
                            win.delete(global.get_current_time());
                    }
                } catch {
                    // Ignore race if window closed concurrently
                }
            }
            if (queue.length === 0) {
                this._closeBatchId = 0;
                return GLib.SOURCE_REMOVE;
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    _activateOrToggleSingleWindow(winItem) {
        const ref = this._windowById.get(winItem.id);
        const win = ref?.win;
        if (!win)
            return;
        const now = global.get_current_time();
        if (winItem.isFocused && !win.minimized && typeof win.can_minimize === 'function' && win.can_minimize()) {
            win.minimize();
            return;
        }
        this._focusWindow(winItem, now);
    }

    _focusWindow(winItem, timestamp = null) {
        const ref = this._windowById.get(winItem.id);
        const win = ref?.win;
        if (!win)
            return;
        const now = timestamp ?? global.get_current_time();
        try {
            const ws = win.get_workspace?.();
            const activeWs = global.workspace_manager?.get_active_workspace?.();
            if (ws && activeWs && ws !== activeWs && !win.is_on_all_workspaces?.()) {
                if (typeof ws.activate_with_focus === 'function') {
                    ws.activate_with_focus(win, now);
                    return;
                }
                ws.activate(now);
            }
            if (win.minimized && typeof win.unminimize === 'function')
                win.unminimize();
            win.activate(now);
        } catch {
            // Ignore race if window closed concurrently
        }
    }

    _toggleShelfForEntry(anchorBtn, entry) {
        if (this._shelf.visible && this._shelfAppId === entry.appId) {
            this._closeShelf();
            return;
        }
        this._openShelfForEntry(anchorBtn, entry);
    }

    _openShelfForEntry(anchorBtn, entry) {
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon)
            return;

        this._shelfAppId = entry.appId;
        this._shelf.destroy_all_children();

        const shelfW = Math.min(340, Math.max(230, mon.width - 32));
        this._shelf.set_style(`width: ${shelfW}px;`);

        // Header: icon + app name + optional "New window" button
        const header = new St.BoxLayout({
            style_class: 'nido-shelf-header',
            y_align: Clutter.ActorAlign.CENTER,
        });
        header.add_child(this._createAppIcon(entry, 16));
        const hTitle = new St.Label({
            text: clipLabel(entry.appName, 24),
            style_class: 'nido-shelf-title',
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        hTitle.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
        header.add_child(hTitle);

        const appRef = this._windowById.get(entry.primaryWindow.id)?.app ?? null;
        if (appRef && typeof appRef.can_open_new_window === 'function' && appRef.can_open_new_window()) {
            const newBtn = new St.Button({
                style_class: 'nido-shelf-new-btn',
                can_focus: true,
                accessible_name: `${tr('Mở cửa sổ mới', 'New window')}: ${entry.appName}`,
            });
            newBtn.set_child(createSymbolicIcon('list-add-symbolic', 'window-new-symbolic', 13, 'nido-shelf-new-icon'));
            newBtn.connect('clicked', () => {
                this._closeShelf();
                try {
                    appRef.open_new_window(-1);
                } catch {
                    // Ignore
                }
            });
            header.add_child(newBtn);
        }
        this._shelf.add_child(header);

        const activeWs = global.workspace_manager?.get_active_workspace_index?.() ?? 0;
        const listBox = new St.BoxLayout(vBoxProps({style_class: 'nido-shelf-list'}));
        for (const wItem of entry.windows) {
            const rowWrap = new St.BoxLayout({
                style_class: wItem.isFocused ? 'nido-shelf-row nido-shelf-row-active' : 'nido-shelf-row',
                y_align: Clutter.ActorAlign.CENTER,
            });

            const focusBtn = new St.Button({
                style_class: 'nido-shelf-row-btn',
                can_focus: true,
                x_expand: true,
                accessible_name: `${wItem.title} — ${entry.appName}`,
            });
            const fBox = new St.BoxLayout({
                style_class: 'nido-shelf-row-inner',
                y_align: Clutter.ActorAlign.CENTER,
            });
            const sDotClass = wItem.urgent
                ? 'nido-shelf-dot nido-shelf-dot-urgent'
                : (wItem.isFocused
                    ? 'nido-shelf-dot nido-shelf-dot-active'
                    : (wItem.minimized ? 'nido-shelf-dot nido-shelf-dot-min' : 'nido-shelf-dot'));
            fBox.add_child(new St.Widget({style_class: sDotClass, y_align: Clutter.ActorAlign.CENTER}));

            const titleLbl = new St.Label({
                text: clipLabel(wItem.title, 36),
                style_class: wItem.minimized ? 'nido-shelf-win-title nido-shelf-win-min' : 'nido-shelf-win-title',
                x_expand: true,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
            });
            titleLbl.clutter_text.set_ellipsize(Pango.EllipsizeMode.END);
            fBox.add_child(titleLbl);

            if (!wItem.isSticky && wItem.workspaceIndex !== activeWs) {
                fBox.add_child(new St.Label({
                    text: `${tr('KG', 'WS')} ${wItem.workspaceIndex + 1}`,
                    style_class: 'nido-shelf-ws-badge',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
            }
            focusBtn.set_child(fBox);
            focusBtn.connect('clicked', () => {
                this._closeShelf();
                this._focusWindow(wItem);
            });
            rowWrap.add_child(focusBtn);

            const closeBtn = new St.Button({
                style_class: 'nido-shelf-close-btn',
                can_focus: true,
                y_align: Clutter.ActorAlign.CENTER,
                accessible_name: `${tr('Đóng cửa sổ', 'Close window')}: ${wItem.title}`,
            });
            closeBtn.set_child(createSymbolicIcon('window-close-symbolic', 'edit-delete-symbolic', 12, 'nido-shelf-close-icon'));
            closeBtn.connect('clicked', () => {
                const targetWin = this._windowById.get(wItem.id)?.win;
                try {
                    targetWin?.delete?.(global.get_current_time());
                } catch {
                    // Ignore
                }
                this._closeShelf();
            });
            rowWrap.add_child(closeBtn);
            listBox.add_child(rowWrap);
        }
        this._shelf.add_child(listBox);

        this._shelfBackdrop.set_position(mon.x, mon.y);
        this._shelfBackdrop.set_size(mon.width, mon.height);
        this._shelfBackdrop.visible = true;

        this._shelf.visible = true;
        const [, natH] = this._shelf.get_preferred_height(shelfW);
        const [ax] = anchorBtn.get_transformed_position();
        const anchorCenterX = ax + anchorBtn.width / 2;
        const sx = computePopoverX(anchorCenterX, shelfW, mon.x, mon.width, 12);
        const sy = Math.max(mon.y + 44, Math.round(this._wrapper.y - natH - 10));
        this._shelf.set_position(sx, sy);
        this._setDodged(false);
        this._connectShelfOutsideClick();
        this._shelf.grab_key_focus();
    }

    _connectShelfOutsideClick() {
        this._disconnectShelfOutsideClick();
        try {
            this._shelfCaptureSig = global.stage.connect('captured-event', (_stage, event) => {
                if (!this._shelf?.visible)
                    return Clutter.EVENT_PROPAGATE;
                const etype = event.type();
                if (etype === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape) {
                    this._closeShelf();
                    return Clutter.EVENT_STOP;
                }
                if (etype === Clutter.EventType.BUTTON_PRESS) {
                    const [px, py] = event.get_coords();
                    const [sx, sy] = this._shelf.get_transformed_position();
                    const [sw, sh] = this._shelf.get_transformed_size();
                    const inShelf = sw > 0 && sh > 0 && px >= sx && px <= sx + sw && py >= sy && py <= sy + sh;
                    if (!inShelf) {
                        this._closeShelf();
                        return Clutter.EVENT_STOP;
                    }
                }
                return Clutter.EVENT_PROPAGATE;
            });
        } catch {
            this._shelfCaptureSig = 0;
        }
    }

    _disconnectShelfOutsideClick() {
        if (this._shelfCaptureSig) {
            try {
                global.stage.disconnect(this._shelfCaptureSig);
            } catch {
                // Ignore
            }
            this._shelfCaptureSig = 0;
        }
    }

    _closeShelf() {
        this._disconnectShelfOutsideClick();
        this._shelfAppId = null;
        this._closeAllBtn?.remove_style_class_name('nido-stage-closeall-btn-open');
        if (this._shelf)
            this._shelf.visible = false;
        if (this._shelfBackdrop)
            this._shelfBackdrop.visible = false;
        this._scheduleDodgeEval();
    }

    _showTooltipForChip(anchorBtn, title, subtitle) {
        if (this._destroyed || !this._tooltip || !anchorBtn)
            return;
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon)
            return;
        this._tooltipTitle.set_text(clipLabel(title, 28));
        if (subtitle) {
            this._tooltipSub.set_text(clipLabel(subtitle, 34));
            this._tooltipSub.visible = true;
        } else {
            this._tooltipSub.visible = false;
        }
        this._tooltip.visible = true;
        const [, natW] = this._tooltip.get_preferred_width(-1);
        const [, natH] = this._tooltip.get_preferred_height(natW);
        const maxW = Math.min(280, mon.width - 32);
        const effW = Math.min(maxW, Math.max(64, Math.ceil(natW)));
        const [ax] = anchorBtn.get_transformed_position();
        const tx = computePopoverX(ax + anchorBtn.width / 2, effW, mon.x, mon.width, 12);
        const ty = Math.max(mon.y + 44, Math.round(this._wrapper.y - natH - 8));
        this._tooltip.set_position(tx, ty);
    }

    _hideTooltip() {
        if (this._tooltip)
            this._tooltip.visible = false;
    }

    _onScroll(event) {
        const nowUs = GLib.get_monotonic_time();
        if (nowUs - this._lastScrollUs < SCROLL_DEBOUNCE_US)
            return Clutter.EVENT_STOP;

        const dir = event.get_scroll_direction();
        let delta = 0;
        if (dir === Clutter.ScrollDirection.UP || dir === Clutter.ScrollDirection.LEFT) {
            delta = -1;
        } else if (dir === Clutter.ScrollDirection.DOWN || dir === Clutter.ScrollDirection.RIGHT) {
            delta = 1;
        } else if (dir === Clutter.ScrollDirection.SMOOTH) {
            const [dx, dy] = event.get_scroll_delta();
            const mag = Math.abs(dy) >= Math.abs(dx) ? dy : dx;
            if (Math.abs(mag) < 0.25)
                return Clutter.EVENT_PROPAGATE;
            delta = mag > 0 ? 1 : -1;
        } else {
            return Clutter.EVENT_PROPAGATE;
        }
        this._lastScrollUs = nowUs;

        const snap = this._snapshot;
        if (!snap || snap.cycleWindowIds.length === 0) {
            // On an empty desktop, scrolling the breathing handle glides between workspaces
            const wsm = global.workspace_manager;
            const cur = wsm?.get_active_workspace?.();
            const motion = delta > 0 ? Meta.MotionDirection.RIGHT : Meta.MotionDirection.LEFT;
            const neighbor = cur?.get_neighbor?.(motion);
            if (neighbor && neighbor !== cur)
                neighbor.activate(global.get_current_time());
            return Clutter.EVENT_STOP;
        }

        const focusWin = global.display?.focus_window ?? null;
        const focusId = focusWin && typeof focusWin.get_id === 'function' ? String(focusWin.get_id()) : null;
        const targetId = computeCycleTargetId(snap.cycleWindowIds, focusId, delta);
        if (targetId && this._windowById.has(targetId)) {
            this._focusWindow({id: targetId});
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_STOP;
    }

    _positionStage() {
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon || !this._wrapper || !this._capsule)
            return;

        const maxW = Math.max(260, mon.width - 36);
        const [, natW] = this._capsule.get_preferred_width(-1);
        const w = Math.min(maxW, Math.max(48, Math.ceil(natW)));
        const [, natH] = this._capsule.get_preferred_height(w);
        const h = Math.max(22, Math.ceil(natH));

        const x = Math.round(mon.x + (mon.width - w) / 2);
        const y = Math.round(mon.y + mon.height - h - BOTTOM_MARGIN_PX);
        this._wrapper.set_size(w, h);
        this._wrapper.set_position(x, y);
        if (this._dodged)
            this._wrapper.translation_y = Math.max(28, h) + BOTTOM_MARGIN_PX - 5;

        const sensorW = Math.min(mon.width, Math.max(220, w + 56));
        const sensorH = 7;
        this._sensor.set_size(sensorW, sensorH);
        this._sensor.set_position(Math.round(mon.x + (mon.width - sensorW) / 2), mon.y + mon.height - sensorH);
    }

    _shouldDodge() {
        if (!this._isCustomStageEnabled() || Main.overview.visible)
            return false;
        if (this._pointerInside || this._shelf?.visible)
            return false;
        if (!this._snapshot || this._snapshot.mode === 'empty')
            return false;

        const mon = Main.layoutManager.primaryMonitor;
        const ws = global.workspace_manager?.get_active_workspace?.();
        if (!mon || !ws)
            return false;

        const stageRect = {
            x: this._wrapper.x,
            y: this._wrapper.y,
            width: Math.max(120, this._wrapper.width),
            height: Math.max(32, this._wrapper.height + BOTTOM_MARGIN_PX),
        };

        const tracker = Shell.WindowTracker.get_default();
        for (const win of ws.list_windows()) {
            if (!win || win.minimized)
                continue;
            const wtype = win.get_window_type();
            if (
                wtype !== Meta.WindowType.NORMAL &&
                wtype !== Meta.WindowType.DIALOG &&
                wtype !== Meta.WindowType.MODAL_DIALOG
            )
                continue;
            if (typeof win.is_on_primary_monitor === 'function' && !win.is_on_primary_monitor())
                continue;
            if (isWindowMaximized(win))
                return true;
            const app = tracker ? tracker.get_window_app(win) : null;
            const installerWin = isLiveInstallerWindow({
                appId: app?.get_id?.() || '',
                wmClass: typeof win.get_wm_class === 'function' ? win.get_wm_class() : '',
                wmClassInstance: typeof win.get_wm_class_instance === 'function' ? win.get_wm_class_instance() : '',
                gtkApplicationId: typeof win.get_gtk_application_id === 'function' ? win.get_gtk_application_id() : '',
                title: typeof win.get_title === 'function' ? win.get_title() : '',
            });
            if (installerWin && mon.height <= 900)
                return true;
            try {
                const fr = win.get_frame_rect();
                if (doesWindowOverlapStage(fr, stageRect, installerWin ? 24 : 10))
                    return true;
            } catch {
                // Ignore frame rect race
            }
        }
        return false;
    }

    _cancelDodgeTimer() {
        if (this._dodgeTimerId) {
            GLib.source_remove(this._dodgeTimerId);
            this._dodgeTimerId = 0;
        }
    }

    _scheduleDodgeEval() {
        this._cancelDodgeTimer();
        if (this._destroyed || !this._isCustomStageEnabled())
            return;
        this._dodgeTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, DODGE_HIDE_DELAY_MS, () => {
            this._dodgeTimerId = 0;
            this._updateDodgeState();
            return GLib.SOURCE_REMOVE;
        });
    }

    _scheduleLiveDodgeCheck() {
        if (this._destroyed || !this._isCustomStageEnabled() || this._liveDodgeId)
            return;
        this._liveDodgeId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, LIVE_DODGE_THROTTLE_MS, () => {
            this._liveDodgeId = 0;
            this._updateDodgeState();
            return GLib.SOURCE_REMOVE;
        });
    }

    _updateDodgeState() {
        if (this._liveDodgeId) {
            GLib.source_remove(this._liveDodgeId);
            this._liveDodgeId = 0;
        }
        if (this._destroyed || !this._isCustomStageEnabled())
            return;
        this._setDodged(this._shouldDodge());
    }

    _setDodged(dodge) {
        if (this._dodged === dodge || !this._wrapper)
            return;
        this._dodged = dodge;
        const h = Math.max(28, this._wrapper.height);
        const shiftY = dodge ? h + BOTTOM_MARGIN_PX - 5 : 0;
        if (dodge)
            this._wrapper.add_style_class_name('nido-stage-dodged');
        else
            this._wrapper.remove_style_class_name('nido-stage-dodged');
        _safeEase(this._wrapper, {
            translation_y: shiftY,
            opacity: dodge ? 150 : 255,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    destroy() {
        this._destroyed = true;
        this._disconnectShelfOutsideClick();
        if (this._rebuildTimerId) {
            GLib.source_remove(this._rebuildTimerId);
            this._rebuildTimerId = 0;
        }
        this._cancelDodgeTimer();
        if (this._liveDodgeId) {
            GLib.source_remove(this._liveDodgeId);
            this._liveDodgeId = 0;
        }
        this._cancelCloseBatch();
        this._lastStageSig = '';
        if (this._hoverShowId) {
            GLib.source_remove(this._hoverShowId);
            this._hoverShowId = 0;
        }
        for (const iid of this._dockIdleIds) {
            try {
                GLib.source_remove(iid);
            } catch {
                // Ignore
            }
        }
        this._dockIdleIds.clear();

        for (const [obj, sid] of this._signals) {
            try {
                obj.disconnect(sid);
            } catch {
                // Ignore
            }
        }
        this._signals = [];

        for (const [win, sigIds] of this._windowTitleSignals.entries()) {
            for (const sid of sigIds) {
                try {
                    win.disconnect(sid);
                } catch {
                    // Ignore
                }
            }
        }
        this._windowTitleSignals.clear();
        this._windowById.clear();
        this._orderMap.clear();

        this._restoreSuppressedDocks();

        for (const actor of [this._shelf, this._tooltip, this._wrapper, this._shelfBackdrop, this._sensor]) {
            if (!actor)
                continue;
            try {
                Main.layoutManager.removeChrome(actor);
            } catch {
                // Ignore
            }
            try {
                actor.destroy();
            } catch {
                // Ignore
            }
        }
        this._shelf = null;
        this._tooltip = null;
        this._wrapper = null;
        this._capsule = null;
        this._shelfBackdrop = null;
        this._sensor = null;
        this._closeAllBtn = null;
        this._settings = null;
    }
}
