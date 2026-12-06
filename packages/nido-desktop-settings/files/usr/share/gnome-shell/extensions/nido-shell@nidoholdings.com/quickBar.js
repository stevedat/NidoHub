import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

import {
    createSymbolicIcon,
    launchNidoBoxAction,
    launchNidoOfficeCreate,
    openNidoHub,
    spawnDetached,
    tr,
    vBoxProps,
} from './compat.js';

function _switchInputSource(targetId) {
    try {
        const s = new Gio.Settings({schema_id: 'org.gnome.desktop.input-sources'});
        const sources = s.get_value('sources').deep_unpack();
        const idx = sources.findIndex(([, id]) => id === targetId);
        if (idx >= 0)
            s.set_uint('current', idx);
    } catch {
        // Ignore if schema unavailable
    }
}

export const QuickBarTrigger = GObject.registerClass(
class QuickBarTrigger extends PanelMenu.Button {
    _init(onActivate) {
        super._init(0.5, 'Nido Quick Bar', true);
        this.add_style_class_name('nido-quickbar-trigger');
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
            shellReactive: true,
        });

        this._items = [];
        this._selectedIndex = 0;

        const container = new St.BoxLayout(vBoxProps({style_class: 'nido-quickbar-box'}));

        const inputRow = new St.BoxLayout({style_class: 'nido-quickbar-input-row'});
        inputRow.add_child(createSymbolicIcon('nido-search-symbolic', 'edit-find-symbolic', 16, 'nido-quickbar-lead-icon'));

        this._entry = new St.Entry({
            style_class: 'nido-quickbar-entry',
            hint_text: tr('Tìm ứng dụng, tạo tệp hoặc hỏi NidoAI...', 'Search apps, create docs, or ask NidoAI...'),
            can_focus: true,
            x_expand: true,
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
    }

    _coreActions() {
        return [
            {title: tr('Tài liệu mới', 'New document'), tag: 'NidoOffice', icon: 'nidooffice-symbolic', fallback: 'x-office-document-symbolic', keys: 'word docx doc tai lieu van ban office', run: () => launchNidoOfficeCreate('docx')},
            {title: tr('Bảng tính mới', 'New spreadsheet'), tag: 'NidoOffice', icon: 'nidooffice-symbolic', fallback: 'x-office-spreadsheet-symbolic', keys: 'excel xlsx sheet bang tinh office', run: () => launchNidoOfficeCreate('xlsx')},
            {title: tr('Trình chiếu mới', 'New presentation'), tag: 'NidoOffice', icon: 'nidooffice-symbolic', fallback: 'x-office-presentation-symbolic', keys: 'ppt pptx slide trinh chieu office', run: () => launchNidoOfficeCreate('pptx')},
            {title: tr('Chụp & OCR', 'Capture & OCR'), tag: 'NidoBox', icon: 'nidobox-symbolic', fallback: 'applets-screenshooter-symbolic', keys: 'capture screenshot chup man hinh ocr nidobox', run: () => launchNidoBoxAction('--capture')},
            {title: tr('Gửi tệp LAN', 'LAN Share'), tag: 'NidoBox', icon: 'nidobox-symbolic', fallback: 'folder-publicshare-symbolic', keys: 'lan drop share gui tep nidobox', run: () => launchNidoBoxAction('--share')},
            {title: tr('Màn hình phụ', 'Extended Display'), tag: 'NidoBox', icon: 'nidobox-symbolic', fallback: 'video-display-symbolic', keys: 'cast display man hinh phu nidobox', run: () => launchNidoBoxAction('--cast')},
            {title: tr('SenBoard Telex', 'SenBoard Telex'), tag: 'SenBoard', icon: 'senboard-symbolic', fallback: 'input-keyboard-symbolic', keys: 'telex go tieng viet senboard ime', run: () => _switchInputSource('nido-vielotus')},
            {title: tr('SenBoard VNI', 'SenBoard VNI'), tag: 'SenBoard', icon: 'senboard-symbolic', fallback: 'input-keyboard-symbolic', keys: 'vni go tieng viet senboard ime', run: () => _switchInputSource('nido-vielotus-vni')},
            {title: tr('Cài đặt bộ gõ', 'Keyboard settings'), tag: 'SenBoard', icon: 'senboard-symbolic', fallback: 'input-keyboard-symbolic', keys: 'senboard vielotus bo go settings', run: () => spawnDetached(['nido-vielotus-settings'])},
            {title: tr('Giao diện & Thanh menu', 'Appearance & Bar'), tag: 'NidoHub', icon: 'preferences-desktop-appearance-symbolic', fallback: 'preferences-system-symbolic', keys: 'theme appearance giao dien thanh menu dock blur', run: () => openNidoHub('nidohub://appearance')},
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
            results.push(actions[0], actions[1], actions[3], actions[4], actions[9], actions[11]);
        } else {
            for (const act of actions) {
                const hay = `${act.title} ${act.tag} ${act.keys}`.toLowerCase();
                if (hay.includes(q))
                    results.push(act);
            }
            try {
                const appSys = Shell.AppSystem.get_default();
                const ids = Shell.AppSystem.search(raw).flat();
                for (const id of ids) {
                    if (results.length >= 7)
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
                can_focus: false,
                x_expand: true,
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
        this._entry.set_text('');
        this._refreshResults();
        this.open(global.get_current_time());
        this._entry.grab_key_focus();
    }
});
