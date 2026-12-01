# -*- coding: utf-8 -*-
from odoo import models, fields


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sgt_short_name = fields.Char(
        related='company_id.sgt_short_name',
        readonly=False,
        string="Tên thương hiệu SGT"
    )
    sgt_hotline = fields.Char(
        related='company_id.sgt_hotline',
        readonly=False,
        string="Hotline CSKH / Báo giá"
    )
    sgt_tax_id = fields.Char(
        related='company_id.sgt_tax_id',
        readonly=False,
        string="Mã số thuế SGT"
    )
    sgt_bank_name = fields.Char(
        related='company_id.sgt_bank_name',
        readonly=False,
        string="Ngân hàng thụ hưởng SGT"
    )
    sgt_bank_account_number = fields.Char(
        related='company_id.sgt_bank_account_number',
        readonly=False,
        string="Số tài khoản thụ hưởng SGT"
    )
    sgt_bank_account_holder = fields.Char(
        related='company_id.sgt_bank_account_holder',
        readonly=False,
        string="Chủ tài khoản thụ hưởng SGT"
    )
    sgt_default_template_style = fields.Selection(
        related='company_id.sgt_default_template_style',
        readonly=False,
        string="Mẫu Báo giá Mặc định"
    )
    sgt_representative_name = fields.Char(
        related='company_id.sgt_representative_name',
        readonly=False,
        string="Đại diện ký duyệt mặc định"
    )
    sgt_representative_title = fields.Char(
        related='company_id.sgt_representative_title',
        readonly=False,
        string="Chức vụ đại diện mặc định"
    )
