# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class CommissionRule(models.Model):
    _name = 'commission.rule'
    _description = 'Chi tiết quy tắc hoa hồng'
    _order = 'plan_id, sequence, id'

    plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách hoa hồng',
        required=True,
        ondelete='cascade',
        index=True,
    )
    sequence = fields.Integer(string='Thứ tự', default=10)
    name = fields.Char(string='Mô tả quy tắc', compute='_compute_name', store=True)

    rule_type = fields.Selection([
        ('fixed', 'Tỷ lệ / Số tiền cố định'),
        ('product', 'Theo Sản phẩm / Nhóm sản phẩm'),
        ('tier', 'Theo Bậc thang doanh thu (Revenue Tier)'),
    ], string='Loại quy tắc', default='fixed', required=True)

    product_id = fields.Many2one(
        'product.product',
        string='Sản phẩm áp dụng',
    )
    category_id = fields.Many2one(
        'product.category',
        string='Nhóm sản phẩm áp dụng',
    )

    rate_type = fields.Selection([
        ('percentage', 'Tỷ lệ phần trăm (%)'),
        ('fixed_amount', 'Số tiền cố định'),
    ], string='Hình thức tính', default='percentage', required=True)

    rate = fields.Float(string='Tỷ lệ (%)', digits=(5, 2))
    fixed_amount = fields.Monetary(string='Số tiền cố định')
    currency_id = fields.Many2one('res.currency', related='plan_id.currency_id')

    tier_ids = fields.One2many(
        'commission.rule.tier',
        'rule_id',
        string='Các nấc bậc thang',
        copy=True,
    )

    tier_calculation = fields.Selection([
        ('flat', 'Toàn phần (Flat) - Áp dụng % nấc đạt được cho cả giá trị'),
        ('graduated', 'Lũy tiến từng phần (Graduated) - Tính lũy tiến từng nấc'),
    ], string='Cơ chế bậc thang', default='flat')

    @api.depends('rule_type', 'rate_type', 'rate', 'fixed_amount', 'product_id', 'category_id')
    def _compute_name(self):
        for rec in self:
            if rec.rule_type == 'fixed':
                if rec.rate_type == 'percentage':
                    rec.name = _('Cố định %s%%') % rec.rate
                else:
                    rec.name = _('Cố định %s') % (rec.fixed_amount)
            elif rec.rule_type == 'product':
                target = rec.product_id.display_name if rec.product_id else (rec.category_id.name or _('Sản phẩm'))
                if rec.rate_type == 'percentage':
                    rec.name = _('Sản phẩm [%s]: %s%%') % (target, rec.rate)
                else:
                    rec.name = _('Sản phẩm [%s]: %s') % (target, rec.fixed_amount)
            elif rec.rule_type == 'tier':
                rec.name = _('Bậc thang (%s nấc)') % len(rec.tier_ids)
            else:
                rec.name = _('Quy tắc hoa hồng')

    @api.constrains('rate')
    def _check_rate(self):
        for rec in self:
            if rec.rate_type == 'percentage' and (rec.rate < 0 or rec.rate > 100):
                raise ValidationError(_('Tỷ lệ hoa hồng (%) phải nằm trong khoảng từ 0 đến 100.'))

