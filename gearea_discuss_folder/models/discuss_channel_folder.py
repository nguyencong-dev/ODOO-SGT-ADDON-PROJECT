# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, ValidationError

class DiscussChannelFolder(models.Model):
    _name = "discuss.channel.folder"
    _description = "Thư mục kênh thảo luận"
    _parent_name = "parent_id"
    _parent_store = True
    _rec_name = "complete_name"
    _order = "sequence, complete_name"

    name = fields.Char(string="Tên thư mục", required=True, index=True)
    complete_name = fields.Char(
        string="Đường dẫn thư mục",
        compute="_compute_complete_name",
        recursive=True,
        store=True,
        index=True
    )

    channel_id = fields.Many2one(
        "discuss.channel",
        string="Kênh thảo luận",
        required=True,
        ondelete="cascade",
        index=True
    )

    parent_id = fields.Many2one(
        "discuss.channel.folder",
        string="Thư mục cha",
        ondelete="cascade",
        index=True,
        domain="[('channel_id', '=', channel_id)]"
    )
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many(
        "discuss.channel.folder",
        "parent_id",
        string="Thư mục con"
    )

    sequence = fields.Integer(string="Thứ tự", default=10)
    color = fields.Integer(string="Màu sắc", default=0)
    description = fields.Text(string="Mô tả thư mục")

    folder_type = fields.Selection([
        ("general", "Chung"),
        ("catalogue", "Catalogue sản phẩm"),
        ("media", "Hình ảnh / Media"),
        ("document", "Tài liệu / Hướng dẫn"),
    ], string="Phân loại", default="general")

    item_ids = fields.One2many(
        "discuss.folder.item",
        "folder_id",
        string="Tài liệu & Nội dung"
    )
    item_count = fields.Integer(
        string="Số lượng tài liệu",
        compute="_compute_item_count",
        store=True
    )
    child_count = fields.Integer(
        string="Số thư mục con",
        compute="_compute_child_count",
        store=True
    )

    user_id = fields.Many2one(
        "res.users",
        string="Người tạo",
        default=lambda self: self.env.user,
        readonly=True
    )
    company_id = fields.Many2one(
        "res.company",
        string="Công ty",
        default=lambda self: self.env.company
    )

    @api.depends("name", "parent_id.complete_name")
    def _compute_complete_name(self):
        for folder in self:
            if folder.parent_id:
                folder.complete_name = f"{folder.parent_id.complete_name} / {folder.name}"
            else:
                folder.complete_name = folder.name

    @api.depends("item_ids", "item_ids.active")
    def _compute_item_count(self):
        for folder in self:
            folder.item_count = len(folder.item_ids)

    @api.depends("child_ids")
    def _compute_child_count(self):
        for folder in self:
            folder.child_count = len(folder.child_ids)

    def action_create_subfolder(self):
        """Tạo nhanh thư mục con trong thư mục này"""
        self.ensure_one()
        return {
            "name": f"Tạo thư mục con trong: {self.name}",
            "type": "ir.actions.act_window",
            "res_model": "discuss.channel.folder",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_parent_id": self.id,
                "default_channel_id": self.channel_id.id,
                "default_folder_type": self.folder_type,
            },
        }

    def action_upload_item(self):
        """Tải nhanh tài liệu / file / ảnh vào thư mục này"""
        self.ensure_one()
        return {
            "name": f"Tải tài liệu vào: {self.name}",
            "type": "ir.actions.act_window",
            "res_model": "discuss.folder.item",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_folder_id": self.id,
                "default_channel_id": self.channel_id.id,
            },
        }

    def _check_folder_management_permission(self):
        """Chỉ cho phép Quản trị viên hệ thống hoặc Trưởng/Người tạo kênh quản lý thư mục"""
        if self.env.is_admin():
            return
        for folder in self:
            channel = folder.channel_id
            if channel and channel.create_uid != self.env.user:
                raise AccessError(_("Chỉ Quản trị viên hệ thống hoặc Người tạo kênh mới có quyền tạo, sửa hoặc xóa thư mục trong kênh này!"))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._check_folder_management_permission()
        return records

    def write(self, vals):
        self._check_folder_management_permission()
        return super().write(vals)

    def unlink(self):
        self._check_folder_management_permission()
        if self.env["discuss.folder.item"].with_context(active_test=False).search_count([
            ("folder_id", "child_of", self.ids)
        ]):
            raise ValidationError(_("Không thể xóa thư mục còn tài liệu. Hãy xử lý tài liệu trong Thùng rác trước."))
        return super().unlink()

    def action_view_items(self):
        """Mở danh sách tài liệu trong thư mục này"""
        self.ensure_one()
        return {
            "name": f"Tài liệu: {self.name}",
            "type": "ir.actions.act_window",
            "res_model": "discuss.folder.item",
            "view_mode": "kanban,list,form",
            "domain": [("folder_id", "=", self.id)],
            "context": {
                "default_folder_id": self.id,
                "default_channel_id": self.channel_id.id,
            },
        }
