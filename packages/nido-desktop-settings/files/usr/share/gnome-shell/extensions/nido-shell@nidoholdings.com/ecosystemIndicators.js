import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as Keyboard from 'resource:///org/gnome/shell/ui/status/keyboard.js';

import {
    claimNidoBoxOwnership,
    createSymbolicIcon,
    openNidoHub,
    queryNidoBoxStatusAsync,
    releaseNidoBoxOwnership,
    runNidoBoxTrayAction,
    spawnDetached,
    tr,
    vBoxProps,
} from './compat.js';

function _chipLabelForInputSource(src) {
    if (!src)
        return 'EN';
    const lid = String(src.id || '').toLowerCase();
    if (lid.includes('vielotus-vni'))
        return 'VI·V';
    if (lid.includes('vielotus'))
        return 'VI·T';
    if (src.shortName)
        return String(src.shortName).toUpperCase().slice(0, 4);
    if (src.type === 'xkb' && lid)
        return lid.split('+')[0].slice(0, 2).toUpperCase();
    return 'EN';
}

function _friendlyInputSourceName(src) {
    if (!src)
        return tr('Bộ gõ', 'Input');
    const lid = String(src.id || '').toLowerCase();
    if (lid.includes('vielotus-vni'))
        return 'SenBoard VNI';
    if (lid.includes('vielotus'))
        return 'SenBoard Telex';
    return String(src.displayName || src.id || src.type || 'Input');
}

export const SenBoardIndicator = GObject.registerClass(
class SenBoardIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.5, 'SenBoard Indicator', false);
        this.add_style_class_name('nido-senboard-btn');
        this.menu.box.add_style_class_name('nido-popover');

        this._label = new St.Label({
            text: 'VI·T',
            style_class: 'nido-senboard-chip',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(this._label);

        this._mgr = null;
        this._sigIds = [];
        try {
            this._mgr = typeof Keyboard.getInputSourceManager === 'function'
                ? Keyboard.getInputSourceManager()
                : null;
        } catch {
            this._mgr = null;
        }

        if (this._mgr) {
            this._sigIds.push(this._mgr.connect('current-source-changed', () => this._sync()));
            this._sigIds.push(this._mgr.connect('sources-changed', () => this._sync()));
            this._sync();
        } else {
            this.visible = false;
        }
    }

    _sync() {
        if (!this._mgr) {
            this.visible = false;
            return;
        }
        const cur = this._mgr.currentSource || null;
        const chip = _chipLabelForInputSource(cur);
        this._label.set_text(chip);
        this.accessible_name = `SenBoard (${chip}): ${_friendlyInputSourceName(cur)}`;

        this.menu.removeAll();
        const rawMap = this._mgr.inputSources || {};
        const indices = Object.keys(rawMap)
            .map(k => Number(k))
            .filter(n => !Number.isNaN(n))
            .sort((a, b) => a - b);

        indices.forEach(idx => {
            const src = rawMap[idx];
            if (!src)
                return;
            const mi = new PopupMenu.PopupMenuItem(_friendlyInputSourceName(src));
            mi.setOrnament(src === cur ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
            mi.connect('activate', () => {
                try {
                    if (typeof src.activate === 'function')
                        src.activate(true);
                } catch (err) {
                    logError(err, 'nido-shell: failed activating input source');
                }
            });
            this.menu.addMenuItem(mi);
        });

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const cfgItem = new PopupMenu.PopupMenuItem(tr('Cài đặt SenBoard', 'SenBoard settings'));
        cfgItem.connect('activate', () => spawnDetached(['nido-vielotus-settings']));
        this.menu.addMenuItem(cfgItem);
    }

    destroy() {
        if (this._mgr) {
            for (const sid of this._sigIds) {
                try {
                    this._mgr.disconnect(sid);
                } catch {
                    // Ignore
                }
            }
            this._sigIds = [];
            this._mgr = null;
        }
        super.destroy();
    }
});

export const NidoBoxIndicator = GObject.registerClass(
class NidoBoxIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.5, 'NidoBox Indicator', false);
        this.add_style_class_name('nido-nidobox-btn');
        this.accessible_name = 'NidoBox';
        this.menu.box.add_style_class_name('nido-popover');

        const box = new St.BoxLayout({
            style_class: 'nido-nidobox-pill-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._icon = createSymbolicIcon('nidobox-symbolic', 'applets-screenshooter-symbolic', 15, 'nido-nidobox-glyph');
        this._liveDot = new St.Widget({
            style_class: 'nido-live-dot',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        box.add_child(this._icon);
        box.add_child(this._liveDot);
        this.add_child(box);

        this._cancellable = new Gio.Cancellable();
        this._destroyed = false;
        this._status = {ok: false, active: false, drop: {running: false}, kvm: {running: false}};

        this._buildMenu();
        claimNidoBoxOwnership();
        this._refreshStatus();

        this._openSig = this.menu.connect('open-state-changed', (_m, isOpen) => {
            if (isOpen)
                this._refreshStatus();
        });
        this._pollId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 5, () => {
            if (this._destroyed)
                return GLib.SOURCE_REMOVE;
            this._refreshStatus();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _refreshStatus() {
        if (this._destroyed)
            return;
        queryNidoBoxStatusAsync(st => {
            if (this._destroyed)
                return;
            this._status = st || {ok: false, active: false};
            const active = Boolean(this._status.active);
            this._liveDot.visible = active;
            if (active)
                this.add_style_class_name('nido-nidobox-active');
            else
                this.remove_style_class_name('nido-nidobox-active');
            this.accessible_name = active
                ? tr('NidoBox (đang hoạt động)', 'NidoBox (active)')
                : 'NidoBox';
            this._buildMenu();
        }, this._cancellable);
    }

    _makeActionTile(iconName, fallback, label, onClick) {
        const btn = new St.Button({
            style_class: 'nido-tile',
            can_focus: true,
            x_expand: true,
            accessible_name: label,
        });
        const inner = new St.BoxLayout({
            style_class: 'nido-tile-inner',
            y_align: Clutter.ActorAlign.CENTER,
        });
        const ico = createSymbolicIcon(iconName, fallback, 16, 'nido-tile-icon');
        ico.set_y_align(Clutter.ActorAlign.CENTER);
        inner.add_child(ico);
        inner.add_child(new St.Label({
            text: label,
            style_class: 'nido-tile-label',
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        btn.set_child(inner);
        btn.connect('clicked', () => {
            this.menu.close();
            onClick();
        });
        return btn;
    }

    _addDynamicActionRow(label, iconName, actionName) {
        const item = new PopupMenu.PopupImageMenuItem(label, iconName);
        item.connect('activate', () => {
            runNidoBoxTrayAction(actionName, () => this._refreshStatus(), this._cancellable);
        });
        this.menu.addMenuItem(item);
    }

    _buildMenu() {
        this.menu.removeAll();
        const container = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
            style_class: 'nido-menu-container-item',
        });
        const root = new St.BoxLayout(vBoxProps({style_class: 'nido-menu-root nido-box-menu-root'}));

        const r1 = new St.BoxLayout({style_class: 'nido-tile-row'});
        r1.add_child(this._makeActionTile(
            'applets-screenshooter-symbolic',
            'camera-photo-symbolic',
            tr('Chụp & OCR', 'Capture & OCR'),
            () => runNidoBoxTrayAction('capture', null, this._cancellable)
        ));
        r1.add_child(this._makeActionTile(
            'nidobox-symbolic',
            'applications-utilities-symbolic',
            tr('Mở NidoBox', 'Open NidoBox'),
            () => runNidoBoxTrayAction('open_nidobox', null, this._cancellable)
        ));
        root.add_child(r1);

        const foot = new St.BoxLayout({style_class: 'nido-chip-row'});
        const hubBtn = new St.Button({
            label: tr('Mở NidoHub', 'Open NidoHub'),
            style_class: 'nido-mini-chip',
            can_focus: true,
            x_expand: true,
            accessible_name: tr('Mở NidoHub', 'Open NidoHub'),
        });
        hubBtn.connect('clicked', () => {
            this.menu.close();
            openNidoHub('settings');
        });
        foot.add_child(hubBtn);
        root.add_child(foot);

        container.add_child(root);
        this.menu.addMenuItem(container);

        const drop = this._status.drop || {};
        const kvm = this._status.kvm || {};
        if (drop.running || kvm.running)
            this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        if (drop.running) {
            if (drop.castUrl)
                this._addDynamicActionRow(tr('Chép liên kết màn hình', 'Copy Display Link'), 'edit-copy-symbolic', 'copy_cast_url');
            if (drop.liveMode === 'cast' || drop.liveMode === 'image')
                this._addDynamicActionRow(tr('Dừng chiếu màn hình', 'Stop Screen Cast'), 'video-display-symbolic', 'stop_live');
            if (drop.baseUrl)
                this._addDynamicActionRow(tr('Chép liên kết LAN', 'Copy LAN Link'), 'edit-copy-symbolic', 'copy_drop_url');
            this._addDynamicActionRow(tr('Dừng chia sẻ LAN', 'Stop LAN Sharing'), 'process-stop-symbolic', 'stop_drop');
        }
        if (kvm.running)
            this._addDynamicActionRow(tr('Dừng NidoKVM', 'Stop NidoKVM'), 'input-mouse-symbolic', 'stop_kvm');
    }

    destroy() {
        this._destroyed = true;
        if (this._pollId) {
            try {
                GLib.source_remove(this._pollId);
            } catch {
                // Ignore
            }
            this._pollId = 0;
        }
        if (this._openSig && this.menu) {
            try {
                this.menu.disconnect(this._openSig);
            } catch {
                // Ignore
            }
            this._openSig = 0;
        }
        try {
            this._cancellable.cancel();
        } catch {
            // Ignore
        }
        releaseNidoBoxOwnership();
        super.destroy();
    }
});
