import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {
    claimNidoBoxOwnership,
    createSymbolicIcon,
    launchNidoBoxAction,
    openNidoHub,
    readJsonFile,
    releaseNidoBoxOwnership,
    spawnDetached,
    tr,
    vBoxProps,
} from './compat.js';

function _chipLabelForSource(type, id) {
    const lid = String(id || '').toLowerCase();
    if (lid.includes('vielotus-vni'))
        return 'VI·V';
    if (lid.includes('vielotus'))
        return 'VI·T';
    if (type === 'xkb' && lid)
        return lid.split('+')[0].slice(0, 2).toUpperCase();
    return 'EN';
}

function _friendlySourceName(type, id) {
    const lid = String(id || '').toLowerCase();
    if (lid.includes('vielotus-vni'))
        return 'SenBoard VNI';
    if (lid.includes('vielotus'))
        return 'SenBoard Telex';
    if (lid === 'us')
        return tr('Tiếng Anh (US)', 'English (US)');
    return id || type;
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

        this._inputSettings = null;
        this._sigIds = [];
        try {
            this._inputSettings = new Gio.Settings({schema_id: 'org.gnome.desktop.input-sources'});
            this._sigIds.push(this._inputSettings.connect('changed::current', () => this._sync()));
            this._sigIds.push(this._inputSettings.connect('changed::sources', () => this._sync()));
            this._sigIds.push(this._inputSettings.connect('changed::mru-sources', () => this._sync()));
        } catch {
            this._inputSettings = null;
        }
        this._sync();
    }

    _getSources() {
        if (!this._inputSettings)
            return [];
        try {
            return this._inputSettings.get_value('sources').deep_unpack();
        } catch {
            return [];
        }
    }

    _sync() {
        const sources = this._getSources();
        let activeIdx = 0;
        if (this._inputSettings) {
            try {
                activeIdx = this._inputSettings.get_uint('current');
            } catch {
                activeIdx = 0;
            }
        }
        if (activeIdx >= sources.length)
            activeIdx = 0;

        if (sources.length > 0) {
            const [type, id] = sources[activeIdx];
            this._label.set_text(_chipLabelForSource(type, id));
        } else {
            this._label.set_text('VI·T');
        }

        this.menu.removeAll();
        sources.forEach(([type, id], idx) => {
            const mi = new PopupMenu.PopupMenuItem(_friendlySourceName(type, id));
            mi.setOrnament(idx === activeIdx ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
            mi.connect('activate', () => {
                if (this._inputSettings) {
                    try {
                        this._inputSettings.set_uint('current', idx);
                    } catch {
                        // Ignore readonly key
                    }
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
        if (this._inputSettings) {
            for (const sid of this._sigIds) {
                try {
                    this._inputSettings.disconnect(sid);
                } catch {
                    // Ignore
                }
            }
            this._sigIds = [];
            this._inputSettings = null;
        }
        super.destroy();
    }
});

export const NidoBoxIndicator = GObject.registerClass(
class NidoBoxIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.5, 'NidoBox Indicator', false);
        this.add_style_class_name('nido-nidobox-btn');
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

        this._monitor = null;
        this._monitorSig = 0;
        this._statusFile = GLib.build_filenamev([
            GLib.get_user_runtime_dir() || '/tmp',
            'nidobox',
            'session.json',
        ]);

        claimNidoBoxOwnership();
        this._watchSession();
        this._buildMenu();
        this._syncLiveState();
    }

    _watchSession() {
        try {
            const f = Gio.File.new_for_path(this._statusFile);
            this._monitor = f.monitor_file(Gio.FileMonitorFlags.NONE, null);
            this._monitorSig = this._monitor.connect('changed', () => this._syncLiveState());
        } catch {
            this._monitor = null;
        }
    }

    _syncLiveState() {
        const res = readJsonFile(this._statusFile);
        const active = Boolean(
            res.ok && res.data && (res.data.casting || res.data.sharing || res.data.recording || res.data.active)
        );
        this._liveDot.visible = active;
        if (active)
            this.add_style_class_name('nido-nidobox-active');
        else
            this.remove_style_class_name('nido-nidobox-active');
    }

    _makeActionTile(iconName, fallback, label, onClick) {
        const btn = new St.Button({
            style_class: 'nido-tile',
            can_focus: true,
            x_expand: true,
        });
        const inner = new St.BoxLayout(vBoxProps({style_class: 'nido-tile-inner'}));
        const ico = createSymbolicIcon(iconName, fallback, 17, 'nido-tile-icon');
        ico.set_x_align(Clutter.ActorAlign.START);
        inner.add_child(ico);
        inner.add_child(new St.Label({
            text: label,
            style_class: 'nido-tile-label',
            x_align: Clutter.ActorAlign.START,
        }));
        btn.set_child(inner);
        btn.connect('clicked', () => {
            this.menu.close();
            onClick();
        });
        return btn;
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
        r1.add_child(this._makeActionTile('applets-screenshooter-symbolic', 'camera-photo-symbolic', tr('Chụp OCR', 'Capture OCR'), () => launchNidoBoxAction('--capture')));
        r1.add_child(this._makeActionTile('media-record-symbolic', 'camera-video-symbolic', tr('Quay hình', 'Record'), () => launchNidoBoxAction('--record')));
        root.add_child(r1);

        const r2 = new St.BoxLayout({style_class: 'nido-tile-row'});
        r2.add_child(this._makeActionTile('folder-publicshare-symbolic', 'network-workgroup-symbolic', tr('Gửi LAN', 'LAN Share'), () => launchNidoBoxAction('--share')));
        r2.add_child(this._makeActionTile('video-display-symbolic', 'preferences-desktop-display-symbolic', tr('Màn hình phụ', 'Display'), () => launchNidoBoxAction('--cast')));
        root.add_child(r2);

        const foot = new St.BoxLayout({style_class: 'nido-chip-row'});
        const openBtn = new St.Button({label: 'NidoBox', style_class: 'nido-mini-chip', can_focus: true, x_expand: true});
        openBtn.connect('clicked', () => {
            this.menu.close();
            launchNidoBoxAction('');
        });
        const hubBtn = new St.Button({label: 'NidoHub', style_class: 'nido-mini-chip', can_focus: true, x_expand: true});
        hubBtn.connect('clicked', () => {
            this.menu.close();
            openNidoHub('assistant');
        });
        foot.add_child(openBtn);
        foot.add_child(hubBtn);
        root.add_child(foot);

        container.add_child(root);
        this.menu.addMenuItem(container);
    }

    destroy() {
        releaseNidoBoxOwnership();
        if (this._monitor) {
            try {
                if (this._monitorSig)
                    this._monitor.disconnect(this._monitorSig);
                this._monitor.cancel();
            } catch {
                // Ignore
            }
            this._monitor = null;
            this._monitorSig = 0;
        }
        super.destroy();
    }
});
