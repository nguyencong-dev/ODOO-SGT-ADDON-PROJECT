# -*- coding: utf-8 -*-
import base64
import binascii
from urllib.parse import urlsplit

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, AccessError

class DiscussFolderItem(models.Model):
    _name = "discuss.folder.item"
    _description = "Tài liệu / Nội dung trong Thư mục"
    _order = "create_date desc, id desc"
    MAX_UPLOAD_BYTES = 25 * 1024 * 1024

    name = fields.Char(string="Tên tài liệu / Tiêu đề", required=True, index=True)

    folder_id = fields.Many2one(
        "discuss.channel.folder",
        string="Thư mục",
        required=True,
        ondelete="cascade",
        index=True
    )
    channel_id = fields.Many2one(
        related="folder_id.channel_id",
        string="Kênh thảo luận",
        store=True,
        readonly=True,
        index=True
    )

    item_type = fields.Selection([
        ("file", "File tài liệu / Catalogue"),
        ("image", "Hình ảnh"),
        ("content", "Bài viết / Ghi chú"),
        ("drive_link", "Liên kết Google Drive"),
    ], string="Loại tài liệu", default="file", required=True)
    drive_url = fields.Char(string="Liên kết Google Drive")

    # Dành cho File / Catalogue / Ảnh
    attachment_id = fields.Many2one(
        "ir.attachment",
        string="File đính kèm",
        ondelete="cascade"
    )
    file_data = fields.Binary(
        string="Dữ liệu file",
        compute="_compute_file_data",
        inverse="_inverse_file_data",
        store=False
    )
    file_name = fields.Char(
        string="Tên file gốc",
        compute="_compute_file_data",
        inverse="_inverse_file_data",
        store=False
    )
    file_size = fields.Integer(related="attachment_id.file_size", string="Kích thước (bytes)", readonly=True)
    file_size_human = fields.Char(string="Dung lượng", compute="_compute_file_size_human")
    mimetype = fields.Char(related="attachment_id.mimetype", string="Định dạng file", readonly=True)

    # Dành cho bài viết / ghi chú HTML
    content = fields.Html(
        string="Nội dung bài viết / Ghi chú",
        help="Nội dung văn bản, bảng biểu, quy trình hoặc catalogue text"
    )

    user_id = fields.Many2one(
        "res.users",
        string="Người tải lên / Tạo",
        default=lambda self: self.env.user,
        readonly=True
    )
    company_id = fields.Many2one(
        related="folder_id.company_id",
        string="Công ty",
        store=True,
        readonly=True
    )
    create_date = fields.Datetime(string="Thời gian tạo", readonly=True)
    active = fields.Boolean(default=True, index=True)
    deleted_by_id = fields.Many2one("res.users", string="Người xóa", readonly=True)
    deleted_at = fields.Datetime(string="Thời gian xóa", readonly=True)
    can_delete = fields.Boolean(compute="_compute_can_delete")

    @api.onchange("file_name")
    def _onchange_file_name(self):
        if self.file_name and not self.name:
            self.name = self.file_name

    @api.depends("attachment_id", "attachment_id.datas", "attachment_id.name")
    def _compute_file_data(self):
        for record in self:
            if record.attachment_id:
                record.file_data = record.attachment_id.datas
                record.file_name = record.attachment_id.name
            else:
                record.file_data = False
                record.file_name = False

    def _inverse_file_data(self):
        for record in self:
            if record.file_data:
                try:
                    size = len(base64.b64decode(record.file_data, validate=True))
                except (ValueError, binascii.Error):
                    raise ValidationError(_("Dữ liệu file không hợp lệ."))
                if size > self.MAX_UPLOAD_BYTES:
                    raise ValidationError(_("Mỗi file chỉ được tối đa 25 MB. Hãy dùng liên kết Google Drive cho file lớn hơn."))
                target_name = record.file_name or record.name or "document"
                if not record.attachment_id:
                    attachment = self.env["ir.attachment"].create({
                        "name": target_name,
                        "datas": record.file_data,
                        "res_model": "discuss.folder.item",
                        "res_id": record.id or 0,
                    })
                    record.attachment_id = attachment.id
                else:
                    record.attachment_id.write({
                        "name": target_name,
                        "datas": record.file_data,
                    })

    @api.constrains("attachment_id")
    def _check_attachment_size(self):
        for record in self:
            if record.attachment_id and record.attachment_id.file_size > self.MAX_UPLOAD_BYTES:
                raise ValidationError(_("Mỗi file chỉ được tối đa 25 MB. Hãy dùng liên kết Google Drive cho file lớn hơn."))

    @api.constrains("item_type", "drive_url")
    def _check_drive_url(self):
        for record in self:
            if record.item_type != "drive_link":
                continue
            url = (record.drive_url or "").strip()
            try:
                parsed = urlsplit(url)
                valid = (parsed.scheme == "https" and parsed.hostname in ("drive.google.com", "docs.google.com")
                         and not parsed.username and not parsed.password and bool(parsed.path))
            except ValueError:
                valid = False
            if not valid:
                raise ValidationError(_("Hãy nhập liên kết HTTPS hợp lệ từ drive.google.com hoặc docs.google.com."))

    @api.depends("file_size")
    def _compute_file_size_human(self):
        for record in self:
            size = record.file_size or 0
            if size < 1024:
                record.file_size_human = f"{size} B"
            elif size < 1024 * 1024:
                record.file_size_human = f"{size / 1024:.1f} KB"
            else:
                record.file_size_human = f"{size / (1024 * 1024):.1f} MB"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("drive_url"):
                vals["drive_url"] = vals["drive_url"].strip()
            vals["active"] = True
            vals["deleted_by_id"] = False
            vals["deleted_at"] = False
        records = super().create(vals_list)
        for record in records:
            if record.attachment_id and record.attachment_id.res_id == 0:
                record.attachment_id.sudo().write({
                    "res_model": "discuss.folder.item",
                    "res_id": record.id,
                })
        return records

    def write(self, vals):
        self._check_item_permission()
        if vals.get("drive_url"):
            vals["drive_url"] = vals["drive_url"].strip()
        if {"active", "deleted_by_id", "deleted_at"}.intersection(vals):
            raise AccessError(_("Hãy dùng thao tác Xóa hoặc Khôi phục trong Thùng rác."))
        return super().write(vals)

    def unlink(self):
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Chỉ quản trị viên mới được xóa vĩnh viễn tài liệu."))
        if any(item.active for item in self):
            raise ValidationError(_("Hãy chuyển tài liệu vào Thùng rác trước khi xóa vĩnh viễn."))
        attachments = self.mapped("attachment_id")
        result = super().unlink()
        for attachment in attachments:
            if (attachment.exists() and attachment.res_model == "discuss.folder.item"
                    and not self.env["discuss.folder.item"].with_context(active_test=False).sudo().search_count([
                        ("attachment_id", "=", attachment.id)
                    ])):
                attachment.sudo().unlink()
        return result

    @api.depends("create_uid", "channel_id.create_uid")
    @api.depends_context("uid")
    def _compute_can_delete(self):
        is_admin = self.env.user.has_group("base.group_system")
        for item in self:
            item.can_delete = bool(
                is_admin or item.create_uid == self.env.user
                or item.channel_id.create_uid == self.env.user
            )

    def action_move_to_trash(self):
        self._check_item_permission()
        return super().write({
            "active": False,
            "deleted_by_id": self.env.user.id,
            "deleted_at": fields.Datetime.now(),
        })

    def action_restore(self):
        self._check_item_permission()
        return super().write({"active": True, "deleted_by_id": False, "deleted_at": False})

    def action_delete_permanently(self):
        return self.unlink()

    def _check_item_permission(self):
        """Cho phép người tạo tài liệu, hoặc Admin, hoặc Trưởng kênh được sửa/xóa"""
        if self.env.user.has_group("base.group_system"):
            return
        for item in self:
            is_owner = (item.create_uid == self.env.user)
            is_channel_creator = (item.channel_id and item.channel_id.create_uid == self.env.user)
            if not (is_owner or is_channel_creator):
                raise AccessError(_("Bạn chỉ có thể chỉnh sửa hoặc xóa tài liệu do chính mình tải lên!"))

    def action_download_file(self):
        """Action tải file về máy"""
        self.ensure_one()
        if not self.attachment_id:
            raise ValidationError(_("Tài liệu này không có file đính kèm!"))
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self.attachment_id.id}?download=true",
            "target": "self",
        }

    def action_open_drive_link(self):
        self.ensure_one()
        if self.item_type != "drive_link":
            raise ValidationError(_("Tài liệu này không phải liên kết Google Drive."))
        self._check_drive_url()
        return {"type": "ir.actions.act_url", "url": self.drive_url.strip(), "target": "new"}

