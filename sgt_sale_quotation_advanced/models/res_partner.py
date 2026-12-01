# -*- coding: utf-8 -*-
from odoo import models, fields


class ResPartner(models.Model):
    _inherit = 'res.partner'

    customer_segment = fields.Selection([
        ('corporate', 'Doanh nghiệp Tiêu chuẩn (Corporate)'),
        ('vip', 'Khách hàng VIP / Tập đoàn (VIP Enterprise)'),
        ('sme', 'Khách hàng SME / Công nghệ (Modern SME)'),
        ('retail', 'Khách hàng Bán lẻ / Cá nhân (Retail)'),
    ], string="Phân khúc Khách hàng", default='corporate',
       help="Hệ thống tự động đề xuất phong cách mẫu báo giá phù hợp theo phân khúc này")

    contact_position = fields.Char(
        string="Chức vụ người liên hệ",
        help="Ví dụ: Giám đốc Mua hàng, Trưởng phòng CNTT"
    )
