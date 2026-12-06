import Gio from 'gi://Gio';
import GObject from 'gi://GObject';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as QuickSettings from 'resource:///org/gnome/shell/ui/quickSettings.js';

import {mapAiStateToUi} from './aiStateModel.js';
import {
    SYSTEM_AI_DISABLED_MARKER,
    SYSTEM_MANAGED_POLICY,
    getUserPolicyPath,
    isViLocale,
    openNidoHub,
    queryAiStateAsync,
    setAiEnabledAsync,
    tr,
} from './compat.js';

const NidoAiQuickToggle = GObject.registerClass(
class NidoAiQuickToggle extends QuickSettings.QuickMenuToggle {
    _init(onStateChanged) {
        super._init({
            title: 'NidoAI',
            subtitle: tr('Đang kiểm tra...', 'Checking...'),
            iconName: 'nidoai-symbolic',
            toggleMode: false,
            accessible_name: 'NidoAI',
        });
        this._onStateChanged = onStateChanged;
        this._cancellable = new Gio.Cancellable();
        this._busy = false;
        this._destroyed = false;
        this._uiState = mapAiStateToUi(null, isViLocale());
        this.add_style_class_name('nido-ai-quick-toggle');

        this.menu.setHeader('nidoai-symbolic', 'NidoAI');

        const openChat = new PopupMenu.PopupMenuItem(tr('Mở Trợ lý', 'Open Assistant'));
        openChat.connect('activate', () => openNidoHub('nidohub://ai'));
        this.menu.addMenuItem(openChat);

        const openAcct = new PopupMenu.PopupMenuItem(tr('Cài đặt AI', 'AI settings'));
        openAcct.connect('activate', () => openNidoHub('settings'));
        this.menu.addMenuItem(openAcct);

        this.connect('clicked', () => {
            if (this._busy || !this._uiState.reactive)
                return;
            const desired = !this._uiState.checked;
            this._busy = true;
            this.reactive = false;
            this.subtitle = tr('Đang áp dụng...', 'Applying...');

            setAiEnabledAsync(desired, res => {
                if (this._destroyed)
                    return;
                this._busy = false;
                if (res.state && typeof res.state === 'object') {
                    this._applyState(res.state);
                } else {
                    this.refreshState();
                }
                if (res.ok === false) {
                    const errMsg = String(res.message || res.remediation || res.error || tr('Không thể đổi trạng thái AI.', 'Could not toggle NidoAI.'));
                    if (typeof Main.notifyError === 'function')
                        Main.notifyError('NidoAI', errMsg);
                }
            }, this._cancellable);
        });

        this._monitors = [];
        this._watchFile(getUserPolicyPath());
        this._watchFile(SYSTEM_MANAGED_POLICY);
        this._watchFile(SYSTEM_AI_DISABLED_MARKER);
        this.refreshState();
    }

    _watchFile(path) {
        try {
            const f = Gio.File.new_for_path(path);
            const m = f.monitor_file(Gio.FileMonitorFlags.NONE, null);
            const sid = m.connect('changed', () => this.refreshState());
            this._monitors.push([m, sid]);
        } catch {
            // Optional system file/dir may not exist yet
        }
    }

    _applyState(rawState) {
        if (this._destroyed)
            return;
        const ui = mapAiStateToUi(rawState, isViLocale());
        this._uiState = ui;
        this.checked = ui.checked;
        this.reactive = !this._busy && ui.reactive;
        this.subtitle = ui.subtitle;
        this.accessible_name = `NidoAI: ${ui.subtitle}`;
        if (typeof this._onStateChanged === 'function')
            this._onStateChanged(ui);
    }

    refreshState() {
        if (this._destroyed || this._busy)
            return;
        queryAiStateAsync(state => {
            this._applyState(state);
        }, this._cancellable);
    }

    destroy() {
        this._destroyed = true;
        try {
            this._cancellable.cancel();
        } catch {
            // Ignore
        }
        for (const [m, sid] of this._monitors) {
            try {
                m.disconnect(sid);
                m.cancel();
            } catch {
                // Ignore
            }
        }
        this._monitors = [];
        super.destroy();
    }
});

export const NidoQuickSettingsIndicator = GObject.registerClass(
class NidoQuickSettingsIndicator extends QuickSettings.SystemIndicator {
    _init(settings) {
        super._init();
        this._settings = settings;
        this._lastUiState = mapAiStateToUi(null, isViLocale());

        this._aiDot = this._addIndicator();
        this._aiDot.icon_name = 'nidoai-symbolic';
        this._aiDot.icon_size = 11;
        this._aiDot.accessible_name = 'NidoAI';
        this._aiDot.add_style_class_name('nido-ai-panel-dot');

        this._aiToggle = new NidoAiQuickToggle(ui => {
            this._lastUiState = ui;
            this._syncDot(ui);
        });

        this.quickSettingsItems.push(this._aiToggle);
        this.syncSettings();
    }

    _syncDot(ui) {
        const visible = this._settings.get_boolean('show-ai-quick-toggle');
        this._aiDot.visible = visible;
        this._aiDot.remove_style_class_name('nido-ai-dot-on');
        this._aiDot.remove_style_class_name('nido-ai-dot-locked');
        this._aiDot.remove_style_class_name('nido-ai-dot-managed');
        if (ui.dotState === 'on')
            this._aiDot.add_style_class_name('nido-ai-dot-on');
        else if (ui.dotState === 'managed')
            this._aiDot.add_style_class_name('nido-ai-dot-managed');
        else if (ui.dotState === 'locked')
            this._aiDot.add_style_class_name('nido-ai-dot-locked');
        this._aiDot.accessible_name = `NidoAI: ${ui.subtitle}`;
    }

    syncSettings() {
        const showAi = this._settings.get_boolean('show-ai-quick-toggle');
        this._aiToggle.visible = showAi;
        this._aiToggle.refreshState();
        this._syncDot(this._lastUiState);
    }

    destroy() {
        this.quickSettingsItems.forEach(item => {
            try {
                item.destroy();
            } catch {
                // Ignore
            }
        });
        this.quickSettingsItems = [];
        super.destroy();
    }
});
