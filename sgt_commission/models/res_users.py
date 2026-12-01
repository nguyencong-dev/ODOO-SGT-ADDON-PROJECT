# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class ResUsers(models.Model):
    _inherit = 'res.users'

    commission_plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách hoa hồng cá nhân',
        help='Chính sách hoa hồng được ưu tiên áp dụng cho nhân viên này.',
    )
    commission_record_ids = fields.One2many(
        'commission.record',
        'salesperson_id',
        string='Bản ghi hoa hồng',
    )
    commission_total = fields.Monetary(
        string='Tổng hoa hồng đã nhận',
        compute='_compute_commission_total',
        currency_field='company_currency_id',
    )
    company_currency_id = fields.Many2one(
        'res.currency',
        string='Tiền tệ công ty',
        related='company_id.currency_id',
        readonly=True,
    )

    def _compute_commission_total(self):
        for user in self:
            paid_records = user.commission_record_ids.filtered(lambda r: r.state == 'paid')
            user.commission_total = sum(paid_records.mapped('commission_value'))

    def action_view_commissions(self):
        self.ensure_one()
        return {
            'name': _('Hoa hồng nhân viên: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'commission.record',
            'view_mode': 'list,form,pivot,graph',
            'domain': [('salesperson_id', '=', self.id)],
            'context': {'default_salesperson_id': self.id},
        }


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    commission_plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách hoa hồng đội ngũ',
        help='Chính sách hoa hồng áp dụng mặc định cho các thành viên trong đội ngũ.',
    )
