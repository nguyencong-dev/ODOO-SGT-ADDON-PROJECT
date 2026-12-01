# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class ResUsers(models.Model):
    _inherit = 'res.users'

    kpi_ids = fields.One2many(
        'sales.kpi',
        'user_id',
        string='Chỉ tiêu KPI',
    )
    kpi_count = fields.Integer(
        string='Số bản ghi KPI',
        compute='_compute_kpi_count',
    )

    def _compute_kpi_count(self):
        for user in self:
            user.kpi_count = len(user.kpi_ids)

    def action_view_user_kpis(self):
        self.ensure_one()
        return {
            'name': _('Chỉ tiêu KPI: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'sales.kpi',
            'view_mode': 'kanban,list,form,pivot,graph',
            'domain': [('user_id', '=', self.id)],
            'context': {'default_user_id': self.id},
        }

