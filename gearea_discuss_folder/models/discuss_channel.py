# -*- coding: utf-8 -*-
from odoo import models, fields

class DiscussChannel(models.Model):
    _inherit = "discuss.channel"

    folder_ids = fields.One2many(
        "discuss.channel.folder",
        "channel_id",
        string="Thư mục kênh"
    )
    folder_count = fields.Integer(
        string="Số thư mục",
        compute="_compute_channel_folder_stats"
    )
    folder_item_count = fields.Integer(
        string="Số tài liệu",
        compute="_compute_channel_folder_stats"
    )

    def _compute_channel_folder_stats(self):
        for channel in self:
            channel.folder_count = len(channel.folder_ids)
            channel.folder_item_count = sum(len(f.item_ids) for f in channel.folder_ids)

    def action_open_channel_drive(self):
        """Mở kho tài liệu phân cấp của kênh"""
        self.ensure_one()
        return {
            "name": f"Kho tài liệu: {self.name}",
            "type": "ir.actions.act_window",
            "res_model": "discuss.folder.item",
            "view_mode": "kanban,list,form",
            "domain": [("channel_id", "=", self.id)],
            "context": {
                "default_channel_id": self.id,
                "search_default_channel_id": self.id,
            },
        }

    def action_open_channel_folders(self):
        """Mở quản lý cấu trúc cây thư mục của kênh"""
        self.ensure_one()
        return {
            "name": f"Cấu trúc thư mục: {self.name}",
            "type": "ir.actions.act_window",
            "res_model": "discuss.channel.folder",
            "view_mode": "list,form",
            "domain": [("channel_id", "=", self.id)],
            "context": {
                "default_channel_id": self.id,
            },
        }

