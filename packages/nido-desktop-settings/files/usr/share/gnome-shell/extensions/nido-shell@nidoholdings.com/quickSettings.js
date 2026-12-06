import Gio from 'gi://Gio';
import GObject from 'gi://GObject';

import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as QuickSettings from 'resource:///org/gnome/shell/ui/quickSettings.js';

import {
    SYSTEM_AI_DISABLED_MARKER,
    SYSTEM_MANAGED_POLICY,
    evaluateAiPolicyFailClosed,
    getUserPolicyPath,
    launchNidoBoxAction,
    launchNidoOfficeCreate,
    openNidoHub,
    setUserAiEnabled,
    spawnDetached,
    tr,
} from './compat.js';

const NidoAiQuickToggle = GObject.registerClass(
class NidoAiQuickToggle extends QuickSettings.QuickMenuToggle {
    _init(onPolicyChanged) {
        super._init({
            title: 'NidoAI',
            subtitle: tr('Tắt', 'Off'),
            iconName: 'nidoai-symbolic',
            toggleMode: false,
        });
        this._onPolicyChanged = onPolicyChanged;
        this.add_style_class_name('nido-ai-quick-toggle');

        this.menu.setHeader('nidoai-symbolic', 'NidoAI');

        const openChat = new PopupMenu.PopupMenuItem(tr('Mở Trợ lý', 'Open Assistant'));
        openChat.connect('activate', () => openNidoHub('nidohub://ai'));
        this.menu.addMenuItem(openChat);

        const openAcct = new PopupMenu.PopupMenuItem(tr('Cài đặt AI', 'AI settings'));
        openAcct.connect('activate', () => openNidoHub('settings'));
        this.menu.addMenuItem(openAcct);

        this.connect('clicked', () => {
            const cur = evaluateAiPolicyFailClosed();
            if (cur.locked)
                return;
            setUserAiEnabled(!cur.enabled);
            this.syncPolicy();
        });

        this._monitors = [];
        this._watchFile(getUserPolicyPath());
        this._watchFile(SYSTEM_MANAGED_POLICY);
        this._watchFile(SYSTEM_AI_DISABLED_MARKER);
        this.syncPolicy();
    }

    _watchFile(path) {
        try {
            const f = Gio.File.new_for_path(path);
            const m = f.monitor_file(Gio.FileMonitorFlags.NONE, null);
            const sid = m.connect('changed', () => this.syncPolicy());
            this._monitors.push([m, sid]);
        } catch {
            // Optional system file/dir may not exist yet
        }
    }

    syncPolicy() {
        const state = evaluateAiPolicyFailClosed();
        this.checked = state.enabled;
        this.reactive = !state.locked;
        if (state.locked) {
            this.subtitle = state.reason === 'exam_mode'
                ? tr('Chế độ thi', 'Exam mode')
                : tr('Bị khóa', 'Locked');
        } else {
            this.subtitle = state.enabled ? tr('Bật', 'On') : tr('Tắt', 'Off');
        }
        if (typeof this._onPolicyChanged === 'function')
            this._onPolicyChanged(state);
    }

    destroy() {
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

const NidoToolsQuickToggle = GObject.registerClass(
class NidoToolsQuickToggle extends QuickSettings.QuickMenuToggle {
    _init(settings) {
        super._init({
            title: 'Nido',
            subtitle: tr('Tạo nhanh', 'Quick tools'),
            iconName: 'nidoos-symbolic',
            toggleMode: false,
        });
        this._settings = settings;
        this.add_style_class_name('nido-tools-quick-toggle');

        this.connect('clicked', () => this.menu.open());
        this._rebuildMenu();
    }

    _addAction(label, fn) {
        const item = new PopupMenu.PopupMenuItem(label);
        item.connect('activate', fn);
        this.menu.addMenuItem(item);
    }

    _rebuildMenu() {
        this.menu.removeAll();
        this.menu.setHeader('nidoos-symbolic', tr('Tạo nhanh', 'Quick tools'));

        if (this._settings.get_boolean('show-quick-create')) {
            this._addAction(tr('Tài liệu mới', 'New document'), () => launchNidoOfficeCreate('docx'));
            this._addAction(tr('Bảng tính mới', 'New spreadsheet'), () => launchNidoOfficeCreate('xlsx'));
            this._addAction(tr('Trình chiếu mới', 'New presentation'), () => launchNidoOfficeCreate('pptx'));
            this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        }

        this._addAction(tr('Chụp & OCR', 'Capture & OCR'), () => launchNidoBoxAction('--capture'));
        this._addAction(tr('Gửi tệp LAN', 'LAN Share'), () => launchNidoBoxAction('--share'));
        this._addAction(tr('Cài đặt SenBoard', 'SenBoard settings'), () => spawnDetached(['nido-vielotus-settings']));

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._addAction(tr('Giao diện', 'Appearance'), () => openNidoHub('nidohub://appearance'));
        this._addAction(tr('Khôi phục', 'Recovery'), () => openNidoHub('nidohub://recovery'));
    }

    syncSettings() {
        this._rebuildMenu();
    }
});

export const NidoQuickSettingsIndicator = GObject.registerClass(
class NidoQuickSettingsIndicator extends QuickSettings.SystemIndicator {
    _init(settings) {
        super._init();
        this._settings = settings;

        this._aiDot = this._addIndicator();
        this._aiDot.icon_name = 'nidoai-symbolic';
        this._aiDot.icon_size = 11;
        this._aiDot.add_style_class_name('nido-ai-panel-dot');

        this._aiToggle = new NidoAiQuickToggle(state => this._syncDot(state));
        this._toolsToggle = new NidoToolsQuickToggle(settings);

        this.quickSettingsItems.push(this._aiToggle);
        this.quickSettingsItems.push(this._toolsToggle);
        this.syncSettings();
    }

    _syncDot(state) {
        const visible = this._settings.get_boolean('show-ai-quick-toggle');
        this._aiDot.visible = visible;
        this._aiDot.remove_style_class_name('nido-ai-dot-on');
        this._aiDot.remove_style_class_name('nido-ai-dot-locked');
        if (state.locked)
            this._aiDot.add_style_class_name('nido-ai-dot-locked');
        else if (state.enabled)
            this._aiDot.add_style_class_name('nido-ai-dot-on');
    }

    syncSettings() {
        const showAi = this._settings.get_boolean('show-ai-quick-toggle');
        this._aiToggle.visible = showAi;
        this._toolsToggle.syncSettings();
        this._syncDot(evaluateAiPolicyFailClosed());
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
