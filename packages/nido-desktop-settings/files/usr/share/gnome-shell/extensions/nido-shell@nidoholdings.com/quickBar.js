import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

import {
    createSymbolicIcon,
    launchNidoOffice,
    openNidoHub,
    runNidoBoxTrayAction,
    spawnDetached,
    tr,
    vBoxProps,
} from './compat.js';

export const QuickBarTrigger = GObject.registerClass(
class QuickBarTrigger extends PanelMenu.Button {
    _init(onActivate) {
        super._init(0.5, 'Nido Quick Bar', true);
        this.add_style_class_name('nido-quickbar-trigger');
        this.accessible_name = tr('Tìm nhanh (Super+K)', 'Quick search (Super+K)');
        this.add_child(createSymbolicIcon('nido-search-symbolic', 'edit-find-symbolic', 14, 'nido-search-glyph'));
        this.connect('button-press-event', () => {
            onActivate();
            return Clutter.EVENT_STOP;
        });
    }
});

export const NidoQuickBarDialog = GObject.registerClass(
class NidoQuickBarDialog extends ModalDialog.ModalDialog {
    _init() {
        super._init({
            styleClass: 'nido-quickbar-dialog',
            destroyOnClose: false,
            shellReactive: false,
        });

        this._items = [];
        this._selectedIndex = 0;
        this._outsideClickSig = 0;

        const container = new St.BoxLayout(vBoxProps({style_class: 'nido-quickbar-box'}));
        this._container = container;

        const inputRow = new St.BoxLayout({style_class: 'nido-quickbar-input-row'});
        inputRow.add_child(createSymbolicIcon('nido-search-symbolic', 'edit-find-symbolic', 16, 'nido-quickbar-lead-icon'));

        this._entry = new St.Entry({
            style_class: 'nido-quickbar-entry',
            hint_text: tr('Tìm ứng dụng, tác vụ Nido hoặc hỏi NidoAI...', 'Search apps, Nido actions, or ask NidoAI...'),
            can_focus: true,
            x_expand: true,
            accessible_name: tr('Tìm nhanh NidoOS', 'NidoOS Quick Search'),
        });
        inputRow.add_child(this._entry);

        const hintPill = new St.Label({
            text: 'Esc',
            style_class: 'nido-quickbar-kbd',
            y_align: Clutter.ActorAlign.CENTER,
        });
        inputRow.add_child(hintPill);
        container.add_child(inputRow);

        this._listBox = new St.BoxLayout(vBoxProps({style_class: 'nido-quickbar-list'}));
        container.add_child(this._listBox);

        this.contentLayout.add_child(container);

        const ct = this._entry.clutter_text;
        ct.connect('text-changed', () => this._refreshResults());
        ct.connect('key-press-event', (_actor, event) => this._onKeyPress(event));

        this.connect('button-press-event', (_actor, event) => this._handleBackdropClick(event));
        this.connect('closed', () => this._disconnectOutsideClick());
    }

    _isPointInsideDialog(px, py) {
        const card = this.dialogLayout || this._container;
        if (!card)
            return false;
        try {
            const [lx, ly] = card.get_transformed_position();
            const [lw, lh] = card.get_transformed_size();
            if (lw <= 0 || lh <= 0)
                return true;
            return px >= lx && px <= lx + lw && py >= ly && py <= ly + lh;
        } catch {
            return false;
        }
    }

    _handleBackdropClick(event) {
        if (!event || !this.visible)
            return Clutter.EVENT_PROPAGATE;
        const [px, py] = event.get_coords();
        if (!this._isPointInsideDialog(px, py)) {
            this.close();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _connectOutsideClick() {
        this._disconnectOutsideClick();
        try {
            this._outsideClickSig = global.stage.connect('captured-event', (_stage, event) => {
                if (!this.visible)
                    return Clutter.EVENT_PROPAGATE;
                const etype = event.type();
                if (etype === Clutter.EventType.BUTTON_PRESS)
                    return this._handleBackdropClick(event);
                if (etype === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape) {
                    this.close();
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
        } catch {
            this._outsideClickSig = 0;
        }
    }

    _disconnectOutsideClick() {
        if (this._outsideClickSig) {
            try {
                global.stage.disconnect(this._outsideClickSig);
            } catch {
                // Ignore
            }
            this._outsideClickSig = 0;
        }
    }

    _coreActions() {
        return [
            {title: 'NidoOffice', tag: tr('Văn phòng', 'Office'), icon: 'nidooffice-symbolic', fallback: 'x-office-document-symbolic', keys: 'word excel ppt office van phong nidooffice', run: () => launchNidoOffice()},
            {title: tr('Chụp & OCR', 'Capture & OCR'), tag: 'NidoBox', icon: 'nidobox-symbolic', fallback: 'applets-screenshooter-symbolic', keys: 'capture screenshot chup man hinh ocr nidobox', run: () => runNidoBoxTrayAction('capture')},
            {title: 'NidoBox', tag: tr('Tiện ích', 'Utilities'), icon: 'nidobox-symbolic', fallback: 'applications-utilities-symbolic', keys: 'nidobox lan cast kvm ghi hinh', run: () => runNidoBoxTrayAction('open_nidobox')},
            {title: tr('Cài đặt SenBoard', 'SenBoard settings'), tag: 'SenBoard', icon: 'senboard-symbolic', fallback: 'input-keyboard-symbolic', keys: 'senboard vielotus bo go telex vni settings', run: () => spawnDetached(['nido-vielotus-settings'])},
            {title: tr('Giao diện', 'Appearance'), tag: 'NidoHub', icon: 'preferences-desktop-appearance-symbolic', fallback: 'preferences-system-symbolic', keys: 'theme appearance giao dien thanh menu dock blur', run: () => openNidoHub('nidohub://appearance')},
            {title: tr('Kiểm tra & khôi phục', 'Recovery'), tag: 'NidoHub', icon: 'document-revert-symbolic', fallback: 'edit-undo-symbolic', keys: 'backup restore recovery sao luu khoi phuc', run: () => openNidoHub('nidohub://recovery')},
            {title: tr('Hỏi NidoAI', 'Ask NidoAI'), tag: tr('Trợ lý', 'Assistant'), icon: 'nidoai-symbolic', fallback: 'system-search-symbolic', keys: 'ai chat assistant tro ly hoi', run: () => openNidoHub('nidohub://ai')},
        ];
    }

    _refreshResults() {
        const raw = (this._entry.get_text() || '').trim();
        const q = raw.toLowerCase();
        const actions = this._coreActions();
        const results = [];

        if (!q) {
            results.push(actions[0], actions[1], actions[4], actions[5], actions[6]);
        } else {
            try {
                const appSys = Shell.AppSystem.get_default();
                const ids = Shell.AppSystem.search(raw).flat();
                for (const id of ids) {
                    if (results.length >= 4)
                        break;
                    const app = appSys.lookup_app(id);
                    if (!app)
                        continue;
                    results.push({
                        title: app.get_name(),
                        tag: tr('Ứng dụng', 'App'),
                        app,
                        run: () => app.activate(),
                    });
                }
            } catch {
                // Ignore if search helper differs
            }
            for (const act of actions) {
                const hay = `${act.title} ${act.tag} ${act.keys}`.toLowerCase();
                if (hay.includes(q))
                    results.push(act);
            }
            if (results.length === 0 || !results.some(r => r.icon === 'nidoai-symbolic')) {
                results.push({
                    title: tr(`Hỏi NidoAI: "${raw}"`, `Ask NidoAI: "${raw}"`),
                    tag: 'NidoAI',
                    icon: 'nidoai-symbolic',
                    fallback: 'system-search-symbolic',
                    run: () => openNidoHub('nidohub://ai'),
                });
            }
        }

        this._items = results.slice(0, 7);
        this._selectedIndex = 0;
        this._renderList();
    }

    _renderList() {
        this._listBox.destroy_all_children();
        this._rowButtons = [];

        this._items.forEach((it, idx) => {
            const btn = new St.Button({
                style_class: idx === this._selectedIndex ? 'nido-qb-row nido-qb-row-active' : 'nido-qb-row',
                can_focus: true,
                x_expand: true,
                accessible_name: `${it.title} — ${it.tag}`,
            });
            const row = new St.BoxLayout({style_class: 'nido-qb-row-inner'});
            if (it.app) {
                row.add_child(it.app.create_icon_texture(18));
            } else {
                row.add_child(createSymbolicIcon(it.icon, it.fallback, 16, 'nido-qb-icon'));
            }
            row.add_child(new St.Label({
                text: it.title,
                style_class: 'nido-qb-title',
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            }));
            row.add_child(new St.Label({
                text: it.tag,
                style_class: 'nido-qb-tag',
                y_align: Clutter.ActorAlign.CENTER,
            }));
            btn.set_child(row);
            btn.connect('clicked', () => this._activateIndex(idx));
            this._listBox.add_child(btn);
            this._rowButtons.push(btn);
        });
    }

    _updateSelection(nextIdx) {
        if (!this._items.length)
            return;
        this._selectedIndex = (nextIdx + this._items.length) % this._items.length;
        this._rowButtons.forEach((btn, idx) => {
            if (idx === this._selectedIndex)
                btn.add_style_class_name('nido-qb-row-active');
            else
                btn.remove_style_class_name('nido-qb-row-active');
        });
    }

    _activateIndex(idx) {
        const chosen = this._items[idx];
        this.close();
        if (chosen && typeof chosen.run === 'function')
            chosen.run();
    }

    _onKeyPress(event) {
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_Escape) {
            this.close();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Down) {
            this._updateSelection(this._selectedIndex + 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Up) {
            this._updateSelection(this._selectedIndex - 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) {
            this._activateIndex(this._selectedIndex);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    openFresh() {
        const monWidth = Main.layoutManager.primaryMonitor?.width || 1280;
        const boxWidth = Math.min(540, Math.max(320, Math.round(monWidth * 0.86)));
        this._container.set_style(`width: ${boxWidth}px;`);
        this._entry.set_text('');
        this._refreshResults();
        this.open(global.get_current_time());
        this._connectOutsideClick();
        this._entry.grab_key_focus();
    }

    close(timestamp) {
        this._disconnectOutsideClick();
        super.close(timestamp ?? global.get_current_time());
    }

    destroy() {
        this._disconnectOutsideClick();
        super.destroy();
    }
});
