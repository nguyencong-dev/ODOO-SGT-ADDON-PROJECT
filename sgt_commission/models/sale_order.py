# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    commission_plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách hoa hồng',
        help='Chính sách hoa hồng áp dụng cho đơn bán hàng này.',
    )
    commission_record_ids = fields.One2many(
        'commission.record',
        'order_id',
        string='Bản ghi hoa hồng',
    )
    commission_count = fields.Integer(
        string='Số lượng hoa hồng',
        compute='_compute_commission_info',
    )
    commission_total = fields.Monetary(
        string='Tổng hoa hồng',
        compute='_compute_commission_info',
        currency_field='currency_id',
    )

    @api.depends('commission_record_ids.commission_value', 'commission_record_ids.state')
    def _compute_commission_info(self):
        for order in self:
            records = order.commission_record_ids.filtered(lambda r: r.state != 'cancel')
            order.commission_count = len(records)
            order.commission_total = sum(records.mapped('commission_value'))

    def action_view_commissions(self):
        self.ensure_one()
        return {
            'name': _('Hoa hồng đơn hàng: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'commission.record',
            'view_mode': 'list,form',
            'domain': [('order_id', '=', self.id)],
            'context': {
                'default_order_id': self.id,
                'default_salesperson_id': self.user_id.id if self.user_id else False,
                'default_team_id': self.team_id.id if self.team_id else False,
                'default_amount': self.amount_untaxed,
            },
        }

