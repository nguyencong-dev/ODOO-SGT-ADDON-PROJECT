# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class CommissionRuleTier(models.Model):
    _name = 'commission.rule.tier'
    _description = 'Nấc bậc thang doanh số hoa hồng'
    _order = 'rule_id, amount_from asc'

    rule_id = fields.Many2one(
        'commission.rule',
        string='Quy tắc hoa hồng',
        required=True,
        ondelete='cascade',
        index=True,
    )
    amount_from = fields.Monetary(string='Doanh số từ', required=True, default=0.0)
    amount_to = fields.Monetary(
        string='Doanh số đến',
        default=0.0,
        help='Nhập 0 để biểu thị không giới hạn trần (vô cực).',
    )
    rate = fields.Float(string='Tỷ lệ (%)', digits=(5, 2))
    fixed_amount = fields.Monetary(string='Thưởng cố định', default=0.0)
    currency_id = fields.Many2one('res.currency', related='rule_id.currency_id')

    @api.constrains('amount_from', 'amount_to', 'rate')
    def _check_tier_values(self):
        for rec in self:
            if rec.amount_from < 0:
                raise ValidationError(_('Giá trị "Doanh số từ" không thể âm.'))
            if rec.amount_to > 0 and rec.amount_to <= rec.amount_from:
                raise ValidationError(_('"Doanh số đến" phải lớn hơn "Doanh số từ".'))
            if rec.rate < 0 or rec.rate > 100:
                raise ValidationError(_('Tỷ lệ hoa hồng (%) phải từ 0%% đến 100%%.'))

