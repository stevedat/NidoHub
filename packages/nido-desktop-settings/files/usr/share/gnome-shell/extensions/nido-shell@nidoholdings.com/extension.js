import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {NidoBottomStage} from './bottomStage.js';
import {isSoftwareRenderer, isWindowMaximized, releaseNidoBoxOwnership} from './compat.js';
import {NidoBoxIndicator, SenBoardIndicator} from './ecosystemIndicators.js';
import {NidoMenuButton, WorkspaceDotsIndicator} from './nidoMenu.js';
import {NidoQuickBarDialog, QuickBarTrigger} from './quickBar.js';
import {NidoQuickSettingsIndicator} from './quickSettings.js';

const PANEL_CLASSES = ['nido-floating-bar', 'nido-solid-bar', 'nido-maximized', 'nido-blur'];
const MODE_CLASSES = ['nido-dark', 'nido-light'];
const ACCENT_CLASSES = ['nido-accent-jade', 'nido-accent-amber', 'nido-accent-slate'];
const TEXT_TONE_CLASSES = ['nido-text-default', 'nido-text-crisp', 'nido-text-warm', 'nido-text-tinted'];
const VALID_ACCENTS = new Set(['jade', 'amber', 'slate']);
const VALID_TEXT_TONES = new Set(['default', 'crisp', 'warm', 'tinted']);

export default class NidoShellExtension extends Extension {
    enable() {
        this._settings = this.getSettings('org.nidoholdings.shell');
        this._ifaceSettings = null;
        try {
            this._ifaceSettings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        } catch {
            this._ifaceSettings = null;
        }
        this._signals = [];
        this._winSignals = new Map();
        this._hiddenActivities = false;
        this._keybindingAdded = false;
        this._enabled = true;
        this._panelDestroyed = false;
        this._uiGroupDestroyed = false;
        this._panelDestroySid = Main.panel.connect('destroy', () => {
            this._panelDestroyed = true;
            this._panelDestroySid = 0;
        });
        this._uiGroupDestroySid = Main.layoutManager?.uiGroup
            ? Main.layoutManager.uiGroup.connect('destroy', () => {
                this._uiGroupDestroyed = true;
                this._uiGroupDestroySid = 0;
            })
            : 0;

        this._nidoMenu = new NidoMenuButton(this._settings);
        Main.panel.addToStatusArea('nido-menu', this._nidoMenu, 0, 'left');

        this._wsDots = new WorkspaceDotsIndicator();
        Main.panel.addToStatusArea('nido-workspaces', this._wsDots, 1, 'left');

        this._quickBarDialog = new NidoQuickBarDialog();
        this._quickBarTrigger = new QuickBarTrigger(() => this._toggleQuickBar());
        Main.panel.addToStatusArea('nido-quickbar-trigger', this._quickBarTrigger, 1, 'center');

        this._nidoboxIndicator = null;
        this._senboardIndicator = null;

        this._qsIndicator = new NidoQuickSettingsIndicator(this._settings);
        const qs = Main.panel.statusArea.quickSettings;
        if (qs && typeof qs.addExternalIndicator === 'function')
            qs.addExternalIndicator(this._qsIndicator);

        this._bottomStage = new NidoBottomStage(this._settings, () => this._toggleQuickBar());

        this._bindKeybinding();
        this._connectSettings();
        this._connectWindowTracking();
        this._applyAllSettings();
        this._updateMaximizedState();
    }

    _toggleQuickBar() {
        if (!this._quickBarDialog)
            return;
        if (this._quickBarDialog.state === 0 || this._quickBarDialog.visible)
            this._quickBarDialog.close();
        else
            this._quickBarDialog.openFresh();
    }

    _bindKeybinding() {
        try {
            Main.wm.addKeybinding(
                'quickbar-shortcut',
                this._settings,
                Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
                Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW,
                () => this._toggleQuickBar()
            );
            this._keybindingAdded = true;
        } catch (err) {
            logError(err, 'nido-shell: could not register quickbar-shortcut');
        }
    }

    _connectSettings() {
        const sid = this._settings.connect('changed', () => this._applyAllSettings());
        this._signals.push([this._settings, sid]);
        if (this._ifaceSettings) {
            const csid = this._ifaceSettings.connect('changed::color-scheme', () => this._applyAllSettings());
            this._signals.push([this._ifaceSettings, csid]);
        }
    }

    _connectWindowTracking() {
        const wm = global.window_manager;
        const wsm = global.workspace_manager;
        const disp = global.display;

        this._signals.push([wm, wm.connect('size-changed', () => this._updateMaximizedState())]);
        this._signals.push([wm, wm.connect('minimize', () => this._updateMaximizedState())]);
        this._signals.push([wm, wm.connect('unminimize', () => this._updateMaximizedState())]);
        this._signals.push([wm, wm.connect('map', () => this._updateMaximizedState())]);
        this._signals.push([wm, wm.connect('destroy', () => this._updateMaximizedState())]);
        this._signals.push([wsm, wsm.connect('active-workspace-changed', () => this._updateMaximizedState())]);
        this._signals.push([disp, disp.connect('notify::focus-window', () => this._updateMaximizedState())]);
        this._signals.push([Main.overview, Main.overview.connect('showing', () => this._updateMaximizedState())]);
        this._signals.push([Main.overview, Main.overview.connect('hidden', () => this._updateMaximizedState())]);
    }

    _isPanelAlive() {
        return Boolean(this._enabled && !this._panelDestroyed && Main.panel);
    }

    _isUiGroupAlive() {
        return Boolean(!this._uiGroupDestroyed && Main.layoutManager?.uiGroup);
    }

    _setStockActorHidden(areaKey, hide, flagName) {
        if (this._panelDestroyed || !Main.panel?.statusArea)
            return;
        const actor = Main.panel.statusArea[areaKey];
        if (!actor)
            return;
        if (hide) {
            if (actor.visible) {
                actor.hide();
                this[flagName] = true;
            }
        } else if (this[flagName]) {
            actor.show();
            this[flagName] = false;
        }
    }

    _applyAllSettings() {
        if (!this._isPanelAlive() || !this._settings)
            return;
        const barStyle = this._settings.get_string('bar-style');
        const wantBlur = this._settings.get_boolean('enable-blur') && !isSoftwareRenderer();
        const showWs = this._settings.get_boolean('show-workspace-dots');
        const showQb = this._settings.get_boolean('show-quick-bar-button');
        const showBox = this._settings.get_boolean('show-nidobox-pill');
        const showSb = this._settings.get_boolean('show-senboard-chip');
        const compactDock = this._settings.get_boolean('compact-dock');
        let accent = 'jade';
        try {
            const rawAccent = this._settings.get_string('accent-palette');
            if (VALID_ACCENTS.has(rawAccent))
                accent = rawAccent;
        } catch {
            accent = 'jade';
        }
        let textTone = 'default';
        try {
            const rawTone = this._settings.get_string('text-tone');
            if (VALID_TEXT_TONES.has(rawTone))
                textTone = rawTone;
        } catch {
            textTone = 'default';
        }
        let isLight = false;
        if (this._ifaceSettings) {
            try {
                isLight = this._ifaceSettings.get_string('color-scheme') !== 'prefer-dark';
            } catch {
                isLight = false;
            }
        }

        Main.panel.remove_style_class_name('nido-floating-bar');
        Main.panel.remove_style_class_name('nido-solid-bar');
        Main.panel.add_style_class_name(barStyle === 'solid' ? 'nido-solid-bar' : 'nido-floating-bar');

        const styleTargets = [];
        if (this._isUiGroupAlive())
            styleTargets.push(Main.layoutManager.uiGroup);
        styleTargets.push(Main.panel);
        for (const target of styleTargets) {
            for (const cls of [...MODE_CLASSES, ...ACCENT_CLASSES, ...TEXT_TONE_CLASSES])
                target.remove_style_class_name(cls);
            target.add_style_class_name(isLight ? 'nido-light' : 'nido-dark');
            target.add_style_class_name(`nido-accent-${accent}`);
            target.add_style_class_name(`nido-text-${textTone}`);
        }

        if (wantBlur)
            Main.panel.add_style_class_name('nido-blur');
        else
            Main.panel.remove_style_class_name('nido-blur');

        if (this._isUiGroupAlive()) {
            if (compactDock)
                Main.layoutManager.uiGroup.add_style_class_name('nido-compact-dock');
            else
                Main.layoutManager.uiGroup.remove_style_class_name('nido-compact-dock');
        }

        if (this._wsDots)
            this._wsDots.visible = showWs;
        this._setStockActorHidden('activities', showWs, '_hiddenActivities');

        if (this._quickBarTrigger)
            this._quickBarTrigger.visible = showQb;

        if (showBox && !this._nidoboxIndicator) {
            this._nidoboxIndicator = new NidoBoxIndicator();
            Main.panel.addToStatusArea('nido-box-indicator', this._nidoboxIndicator, 0, 'right');
        } else if (!showBox && this._nidoboxIndicator) {
            this._nidoboxIndicator.destroy();
            this._nidoboxIndicator = null;
        }

        if (showSb && !this._senboardIndicator) {
            this._senboardIndicator = new SenBoardIndicator();
            Main.panel.addToStatusArea('nido-senboard-indicator', this._senboardIndicator, 0, 'right');
        } else if (!showSb && this._senboardIndicator) {
            this._senboardIndicator.destroy();
            this._senboardIndicator = null;
        }
        // Keep stock GNOME keyboard indicator visible until SenBoard chip switching
        // is verified end-to-end across both Ubuntu noble (46) and resolute (50).

        this._nidoMenu?.syncSettings();
        this._qsIndicator?.syncSettings();
        this._bottomStage?.syncSettings();
    }

    _updateMaximizedState() {
        if (!this._isPanelAlive())
            return;
        if (Main.overview?.visible) {
            Main.panel.remove_style_class_name('nido-maximized');
            return;
        }
        const ws = global.workspace_manager?.get_active_workspace();
        const windows = ws ? ws.list_windows() : [];
        const hasMax = windows.some(w =>
            w && !w.minimized && w.is_on_primary_monitor() && isWindowMaximized(w)
        );
        if (hasMax)
            Main.panel.add_style_class_name('nido-maximized');
        else
            Main.panel.remove_style_class_name('nido-maximized');
    }

    disable() {
        this._enabled = false;
        if (this._panelDestroySid && !this._panelDestroyed && Main.panel) {
            try {
                Main.panel.disconnect(this._panelDestroySid);
            } catch {
                // Ignore
            }
        }
        this._panelDestroySid = 0;
        if (this._uiGroupDestroySid && this._isUiGroupAlive()) {
            try {
                Main.layoutManager.uiGroup.disconnect(this._uiGroupDestroySid);
            } catch {
                // Ignore
            }
        }
        this._uiGroupDestroySid = 0;

        if (this._keybindingAdded) {
            try {
                Main.wm.removeKeybinding('quickbar-shortcut');
            } catch {
                // Ignore
            }
            this._keybindingAdded = false;
        }

        for (const [obj, sid] of this._signals) {
            try {
                obj.disconnect(sid);
            } catch {
                // Ignore
            }
        }
        this._signals = [];
        this._winSignals.clear();

        if (!this._panelDestroyed && Main.panel) {
            this._setStockActorHidden('activities', false, '_hiddenActivities');
            for (const cls of PANEL_CLASSES)
                Main.panel.remove_style_class_name(cls);
            for (const cls of [...MODE_CLASSES, ...ACCENT_CLASSES, ...TEXT_TONE_CLASSES])
                Main.panel.remove_style_class_name(cls);
        }
        if (this._isUiGroupAlive()) {
            for (const cls of [...MODE_CLASSES, ...ACCENT_CLASSES, ...TEXT_TONE_CLASSES])
                Main.layoutManager.uiGroup.remove_style_class_name(cls);
            Main.layoutManager.uiGroup.remove_style_class_name('nido-compact-dock');
        }

        this._nidoMenu?.destroy();
        this._nidoMenu = null;
        this._wsDots?.destroy();
        this._wsDots = null;
        this._quickBarTrigger?.destroy();
        this._quickBarTrigger = null;
        this._quickBarDialog?.destroy();
        this._quickBarDialog = null;
        this._nidoboxIndicator?.destroy();
        this._nidoboxIndicator = null;
        this._senboardIndicator?.destroy();
        this._senboardIndicator = null;
        this._qsIndicator?.destroy();
        this._qsIndicator = null;
        this._bottomStage?.destroy();
        this._bottomStage = null;

        releaseNidoBoxOwnership();
        this._ifaceSettings = null;
        this._settings = null;
    }
}
