import { Component, onWillStart, useEffect, useState, xml } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { Dialog } from "@web/core/dialog/dialog";
import { FileModel } from "@web/core/file_viewer/file_model";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

class UnavailablePreviewDialog extends Component {
    static components = { Dialog };
    static props = ["name", "download", "close?"];
    static template = xml`
        <Dialog title="props.name" size="'md'" footer="false">
            <div class="p-3 text-center">
                <i class="fa fa-file-o fa-3x text-muted mb-3"/>
                <p>Định dạng này chưa có bản xem trước trực tiếp. Bạn có thể tải file về để mở trên máy.</p>
                <button class="btn btn-primary" t-on-click="onDownload"><i class="fa fa-download me-2"/>Tải về</button>
            </div>
        </Dialog>
    `;

    onDownload() {
        this.props.download();
        this.props.close?.();
    }
}

class FilePropertiesDialog extends Component {
    static components = { Dialog };
    static props = ["item", "onDelete?", "close?"];
    static template = xml`
        <Dialog title="'Properties: ' + props.item.name" size="'md'" footer="false">
            <dl class="row mb-0">
                <dt class="col-5 text-muted">Tên</dt><dd class="col-7 text-break" t-esc="props.item.name"/>
                <dt class="col-5 text-muted">Người tải lên</dt><dd class="col-7" t-esc="props.item.create_uid?.[1] || '—'"/>
                <dt class="col-5 text-muted">Thời gian tải lên</dt><dd class="col-7" t-esc="uploadedAt"/>
                <dt class="col-5 text-muted">Thư mục</dt><dd class="col-7" t-esc="props.item.folder_id?.[1] || '—'"/>
                <dt class="col-5 text-muted">Loại</dt><dd class="col-7" t-esc="props.item.item_type === 'drive_link' ? 'Liên kết Google Drive' : (props.item.mimetype || (props.item.item_type === 'content' ? 'Bài viết / Ghi chú' : '—'))"/>
                <dt class="col-5 text-muted">Dung lượng</dt><dd class="col-7" t-esc="props.item.attachment_id ? props.item.file_size_human : '—'"/>
                <t t-if="props.item.item_type === 'drive_link'"><dt class="col-5 text-muted">Liên kết</dt><dd class="col-7 text-break"><a t-att-href="props.item.drive_url" target="_blank" rel="noopener noreferrer" t-esc="props.item.drive_url"/></dd></t>
            </dl>
            <div t-if="props.onDelete" class="border-top mt-3 pt-3 text-end">
                <button class="btn btn-outline-danger" t-on-click="deleteItem"><i class="fa fa-trash me-2"/>Xóa</button>
            </div>
        </Dialog>
    `;

    deleteItem() {
        this.props.close?.();
        this.props.onDelete?.();
    }

    get uploadedAt() {
        return this.props.item.create_date
            ? formatDateTime(deserializeDateTime(this.props.item.create_date))
            : "—";
    }
}

export class ChannelFolderExplorer extends Component {
    static template = "gearea_discuss_folder.ChannelFolderExplorer";
    static props = ["thread", "close?"];
    static components = { Dialog };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.fileViewer = useFileViewer();
        this.loadedChannelId = null;
        this.state = useState({ folders: [], items: [], trashedItems: [], selectedId: null, expanded: {}, loading: true, canManage: false, canPurge: false, showTrash: false });
        onWillStart(async () => {
            try {
                [this.state.canManage, this.state.canPurge] = await Promise.all([
                    user.hasGroup("gearea_discuss_folder.group_discuss_folder_manager"),
                    user.hasGroup("base.group_system"),
                ]);
            } catch {
                this.state.canManage = false;
                this.state.canPurge = false;
            }
            await this.load();
        });
        useEffect(() => {
            if (this.loadedChannelId === this.props.thread.id) return;
            this.state.selectedId = null;
            this.state.expanded = {};
            this.load();
        }, () => [this.props.thread.id]);
    }

    async load() {
        const channelId = this.props.thread.id;
        this.loadedChannelId = channelId;
        this.state.loading = true;
        try {
            const itemFields = ["name", "folder_id", "item_type", "drive_url", "file_size_human", "create_uid", "create_date", "attachment_id", "mimetype", "can_delete", "deleted_by_id", "deleted_at"];
            const [folders, items, trashedItems] = await Promise.all([
                this.orm.searchRead("discuss.channel.folder", [["channel_id", "=", channelId]],
                    ["name", "parent_id", "sequence", "item_count"], { order: "sequence, name" }),
                this.orm.searchRead("discuss.folder.item", [["channel_id", "=", channelId]],
                    itemFields, { order: "name" }),
                this.orm.searchRead("discuss.folder.item", [["channel_id", "=", channelId], ["active", "=", false]],
                    itemFields, { order: "deleted_at desc", context: { active_test: false } }),
            ]);
            if (channelId !== this.props.thread.id) return;
            this.state.folders = folders;
            this.state.items = items;
            this.state.trashedItems = trashedItems;
            if (this.state.selectedId && !folders.some((folder) => folder.id === this.state.selectedId)) {
                this.state.selectedId = null;
            }
        } catch (error) {
            this.notification.add(_t("Không thể tải kho tài liệu của kênh."), { type: "danger" });
        } finally {
            if (channelId === this.props.thread.id) this.state.loading = false;
        }
    }

    get folderRows() {
        const rows = [];
        const visited = new Set();
        const append = (parentId, depth) => {
            for (const folder of this.state.folders.filter((f) => (f.parent_id?.[0] || null) === parentId)) {
                if (visited.has(folder.id)) continue;
                visited.add(folder.id);
                const hasChildren = this.state.folders.some((f) => f.parent_id?.[0] === folder.id);
                rows.push({ ...folder, depth, hasChildren });
                if (this.state.expanded[folder.id]) append(folder.id, depth + 1);
            }
        };
        append(null, 0);
        return rows;
    }

    get selectedFolder() {
        return this.state.folders.find((folder) => folder.id === this.state.selectedId);
    }

    get path() {
        const path = [];
        const seen = new Set();
        let folder = this.selectedFolder;
        while (folder && !seen.has(folder.id)) {
            seen.add(folder.id);
            path.unshift(folder);
            folder = this.state.folders.find((candidate) => candidate.id === folder.parent_id?.[0]);
        }
        return path;
    }

    get visibleFolders() {
        if (this.state.showTrash) return [];
        return this.state.folders.filter((folder) => (folder.parent_id?.[0] || null) === this.state.selectedId);
    }

    get visibleItems() {
        if (this.state.showTrash) return this.state.trashedItems;
        return this.state.items.filter((item) => item.folder_id?.[0] === this.state.selectedId);
    }

    selectFolder(id) {
        this.state.showTrash = false;
        this.state.selectedId = id;
        let folder = this.state.folders.find((entry) => entry.id === id);
        while (folder) {
            this.state.expanded[folder.id] = true;
            folder = this.state.folders.find((entry) => entry.id === folder.parent_id?.[0]);
        }
    }

    toggleFolder(id) {
        this.state.expanded[id] = !this.state.expanded[id];
    }

    openFolderForm(id = false) {
        if (!this.state.canManage) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: id ? _t("Sửa thư mục") : _t("Tạo thư mục"),
            res_model: "discuss.channel.folder",
            res_id: id || undefined,
            views: [[false, "form"]],
            target: "new",
            context: {
                default_channel_id: this.props.thread.id,
                default_parent_id: this.state.selectedId || false,
            },
        }, { onClose: () => this.load() });
    }

    openItemForm(id = false) {
        if (!id && !this.state.selectedId) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: id ? _t("Tài liệu") : _t("Thêm tài liệu"),
            res_model: "discuss.folder.item",
            res_id: id || undefined,
            views: [[false, "form"]],
            target: "new",
            context: {
                default_channel_id: this.props.thread.id,
                default_folder_id: this.state.selectedId || false,
            },
        }, { onClose: () => this.load() });
    }

    downloadItem(item) {
        if (item.attachment_id?.[0]) {
            window.location.href = `/web/content/${item.attachment_id[0]}?download=true`;
        }
    }

    previewItem(item) {
        if (item.item_type === "drive_link") {
            window.open(item.drive_url, "_blank", "noopener,noreferrer");
            return;
        }
        if (item.item_type === "content" || !item.attachment_id?.[0]) {
            this.openItemForm(item.id);
            return;
        }
        const files = this.visibleItems
            .filter((entry) => entry.attachment_id?.[0])
            .map((entry) => Object.assign(new FileModel(), {
                id: entry.attachment_id[0],
                name: entry.name,
                mimetype: entry.mimetype,
                type: "binary",
            }));
        const file = files.find((entry) => entry.id === item.attachment_id[0]);
        if (file.isViewable) {
            this.fileViewer.open(file, files);
        } else {
            this.dialog.add(UnavailablePreviewDialog, {
                name: item.name,
                download: () => this.downloadItem(item),
            });
        }
    }

    onItemKeydown(ev, item) {
        if (ev.target === ev.currentTarget && (ev.key === "Enter" || ev.key === " ")) {
            ev.preventDefault();
            this.previewItem(item);
        }
    }

    showProperties(item) {
        this.dialog.add(FilePropertiesDialog, {
            item,
            onDelete: item.can_delete ? () => this.confirmMoveToTrash(item) : undefined,
        });
    }

    toggleTrash() {
        this.state.showTrash = !this.state.showTrash;
    }

    confirmMoveToTrash(item) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Chuyển vào Thùng rác"),
            body: _t('Chuyển "%s" vào Thùng rác? Bạn có thể khôi phục file sau.', item.name),
            confirmLabel: _t("Xóa"),
            confirmClass: "btn-danger",
            confirm: async () => {
                await this.orm.call("discuss.folder.item", "action_move_to_trash", [[item.id]]);
                await this.load();
            },
        });
    }

    async restoreItem(item) {
        await this.orm.call("discuss.folder.item", "action_restore", [[item.id]], { context: { active_test: false } });
        await this.load();
    }

    confirmDeletePermanently(item) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Xóa vĩnh viễn"),
            body: _t('Xóa vĩnh viễn "%s" và file đính kèm? Không thể khôi phục thao tác này.', item.name),
            confirmLabel: _t("Xóa vĩnh viễn"),
            confirmClass: "btn-danger",
            confirm: async () => {
                await this.orm.call("discuss.folder.item", "action_delete_permanently", [[item.id]], { context: { active_test: false } });
                await this.load();
            },
        });
    }
}
