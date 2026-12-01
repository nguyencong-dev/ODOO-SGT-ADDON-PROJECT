# -*- coding: utf-8 -*-
from odoo import models, fields


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    quotation_description = fields.Text(
        string="Mô tả kỹ thuật cho Báo giá",
        help="Đoạn văn bản mô tả kỹ thuật hoặc quy cách sản phẩm xuất hiện trong bảng báo giá"
    )
    brand_origin = fields.Char(
        string="Thương hiệu / Xuất xứ",
        default="SaigonTrade Tech",
        help="Xuất xứ hoặc thương hiệu in trên báo giá"
    )
