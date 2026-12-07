import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {
    createSymbolicIcon,
    launchDesktopApp,
    launchNidoOffice,
    openNidoHub,
    tr,
    vBoxProps,
} from './compat.js';

export const NidoMenuButton = GObject.registerClass(
class NidoMenuButton extends PanelMenu.Button {
    _init(settings) {
        super._init(0.0, 'NidoOS Menu', false);
        this._settings = settings;
        this.add_style_class_name('nido-menu-btn');
        this.accessible_name = tr('Menu NidoOS', 'NidoOS Menu');
        this.menu.box.add_style_class_name('nido-popover');

        const glyph = createSymbolicIcon('nidoos-symbolic', 'start-here-symbolic', 16, 'nido-brand-glyph');
        this.add_child(glyph);

        this._buildMenu();
    }

    _makeTile(iconName, fallback, label, onClick, accent = false) {
        const btn = new St.Button({
            style_class: accent ? 'nido-tile nido-tile-accent' : 'nido-tile',
            can_focus: true,
            x_expand: true,
            accessible_name: label,
        });
        const box = new St.BoxLayout({
            style_class: 'nido-tile-inner',
            y_align: Clutter.ActorAlign.CENTER,
        });
        const ico = createSymbolicIcon(iconName, fallback, 16, 'nido-tile-icon');
        ico.set_y_align(Clutter.ActorAlign.CENTER);
        const lbl = new St.Label({
            text: label,
            style_class: 'nido-tile-label',
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        box.add_child(ico);
        box.add_child(lbl);
        btn.set_child(box);
        btn.connect('clicked', () => {
            this.menu.close();
            onClick();
        });
        return btn;
    }

    _makeChip(iconName, fallback, label, accessibleLabel, onClick) {
        const btn = new St.Button({
            style_class: 'nido-mini-chip',
            can_focus: true,
            x_expand: true,
            accessible_name: accessibleLabel || label,
        });
        const box = new St.BoxLayout({
            style_class: 'nido-mini-chip-inner',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const ico = createSymbolicIcon(iconName, fallback, 14, 'nido-tile-icon');
        ico.set_y_align(Clutter.ActorAlign.CENTER);
        const lbl = new St.Label({
            text: label,
            style_class: 'nido-mini-chip-label',
            y_align: Clutter.ActorAlign.CENTER,
        });
        box.add_child(ico);
        box.add_child(lbl);
        btn.set_child(box);
        btn.connect('clicked', () => {
            this.menu.close();
            onClick();
        });
        return btn;
    }

    _openAllAppsGrid() {
        try {
            if (typeof Main.overview.showApps === 'function') {
                Main.overview.showApps();
                return;
            }
            Main.overview.show();
        } catch {
            openNidoHub('apps');
        }
    }

    _buildMenu() {
        this.menu.removeAll();

        const item = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
            style_class: 'nido-menu-container-item',
        });

        const root = new St.BoxLayout(vBoxProps({style_class: 'nido-menu-root'}));

        // Top-left Nido Menu owns core everyday app launches so the bottom bar stays
        // strictly unpinned (open/active apps only). NidoBox already lives in the right
        // top bar, and System Settings / Lock / Log out / Power stay solely in GNOME Quick Settings.
        const heroRow = new St.BoxLayout({style_class: 'nido-tile-row'});
        heroRow.add_child(this._makeTile(
            'nidoos-symbolic',
            'preferences-desktop-apps-symbolic',
            'NidoHub',
            () => openNidoHub('assistant'),
            true
        ));
        root.add_child(heroRow);

        const appTiles = [
            ['nidooffice-symbolic', 'x-office-document-symbolic', 'NidoOffice', () => launchNidoOffice(), false],
            ['mail-unread-symbolic', 'mail-send-receive-symbolic', 'Email', () => {
                if (!launchDesktopApp(['co.hyprlab.Hylki.desktop'], ['hylki'], 'mailto'))
                    openNidoHub('apps');
            }, false],
            ['web-browser-symbolic', 'network-workgroup-symbolic', tr('Trình duyệt', 'Browser'), () => launchDesktopApp(['firefox.desktop'], ['firefox'], 'https'), false],
            ['system-file-manager-symbolic', 'folder-symbolic', tr('Tệp', 'Files'), () => launchDesktopApp(['org.gnome.Nautilus.desktop'], ['nautilus']), false],
        ];

        for (let i = 0; i < appTiles.length; i += 2) {
            const row = new St.BoxLayout({style_class: 'nido-tile-row'});
            row.add_child(this._makeTile(...appTiles[i]));
            if (appTiles[i + 1])
                row.add_child(this._makeTile(...appTiles[i + 1]));
            root.add_child(row);
        }

        const chipRow = new St.BoxLayout({style_class: 'nido-chip-row'});
        chipRow.add_child(this._makeChip(
            'system-software-install-symbolic',
            'view-app-grid-symbolic',
            tr('Ứng dụng', 'Apps'),
            tr('Ứng dụng', 'Apps'),
            () => openNidoHub('apps')
        ));
        chipRow.add_child(this._makeChip(
            'preferences-desktop-appearance-symbolic',
            'preferences-desktop-theme-symbolic',
            tr('Giao diện', 'Appearance'),
            tr('Giao diện', 'Appearance'),
            () => openNidoHub('nidohub://appearance')
        ));
        chipRow.add_child(this._makeChip(
            'document-revert-symbolic',
            'edit-undo-symbolic',
            tr('Khôi phục', 'Recovery'),
            tr('Kiểm tra & khôi phục', 'Recovery'),
            () => openNidoHub('nidohub://recovery')
        ));
        root.add_child(chipRow);

        const footer = new St.BoxLayout({style_class: 'nido-menu-footer'});
        const brand = new St.Label({
            text: 'NidoOS',
            style_class: 'nido-menu-brand-tag',
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        footer.add_child(brand);

        const allAppsBtn = new St.Button({
            style_class: 'nido-menu-allapps-btn',
            can_focus: true,
            accessible_name: tr('Tất cả ứng dụng', 'All apps'),
        });
        const allAppsBox = new St.BoxLayout({
            style_class: 'nido-mini-chip-inner',
            y_align: Clutter.ActorAlign.CENTER,
        });
        allAppsBox.add_child(createSymbolicIcon('nidoos-app-grid-symbolic', 'view-app-grid-symbolic', 13, 'nido-menu-allapps-icon'));
        allAppsBox.add_child(new St.Label({
            text: tr('Tất cả ứng dụng', 'All apps'),
            style_class: 'nido-menu-allapps-label',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        allAppsBtn.set_child(allAppsBox);
        allAppsBtn.connect('clicked', () => {
            this.menu.close();
            this._openAllAppsGrid();
        });
        footer.add_child(allAppsBtn);
        root.add_child(footer);

        item.add_child(root);
        this.menu.addMenuItem(item);
    }

    syncSettings() {
        // Reserved for future verified quick-action toggles
    }
});

export const WorkspaceDotsIndicator = GObject.registerClass(
class WorkspaceDotsIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.0, 'Nido Workspaces', true);
        this.add_style_class_name('nido-ws-btn');
        this.accessible_name = tr('Không gian làm việc', 'Workspaces');
        this._box = new St.BoxLayout({
            style_class: 'nido-ws-dots-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(this._box);

        this._signals = [];
        const wm = global.workspace_manager;
        this._signals.push([wm, wm.connect('active-workspace-changed', () => this._rebuild())]);
        this._signals.push([wm, wm.connect('notify::n-workspaces', () => this._rebuild())]);
        this._rebuild();
    }

    _rebuild() {
        this._box.destroy_all_children();
        const wm = global.workspace_manager;
        const count = Math.max(1, wm.get_n_workspaces());
        const active = wm.get_active_workspace_index();

        for (let i = 0; i < count; i++) {
            const dot = new St.Button({
                style_class: i === active ? 'nido-ws-dot nido-ws-dot-active' : 'nido-ws-dot',
                can_focus: true,
                y_align: Clutter.ActorAlign.CENTER,
                accessible_name: `${tr('Không gian làm việc', 'Workspace')} ${i + 1}`,
            });
            dot.connect('clicked', () => {
                const ws = wm.get_workspace_by_index(i);
                if (ws)
                    ws.activate(global.get_current_time());
            });
            this._box.add_child(dot);
        }
    }

    destroy() {
        const wm = global.workspace_manager;
        for (const [obj, sid] of this._signals) {
            try {
                (obj || wm).disconnect(sid);
            } catch {
                // Ignore
            }
        }
        this._signals = [];
        super.destroy();
    }
});
