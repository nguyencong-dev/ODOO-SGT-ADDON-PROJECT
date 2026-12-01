# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    kpi_ids = fields.One2many(
        'sales.kpi',
        'team_id',
        string='Danh sách KPI',
    )
    current_month_kpi_target = fields.Monetary(
        string='Mục tiêu Doanh số Tháng này',
        compute='_compute_current_month_kpis',
        currency_field='currency_id',
    )
    current_month_kpi_actual = fields.Monetary(
        string='Thực tế Doanh số Tháng này',
        compute='_compute_current_month_kpis',
        currency_field='currency_id',
    )
    current_month_kpi_rate = fields.Float(
        string='% Đạt KPI Đội ngũ',
        compute='_compute_current_month_kpis',
        digits=(16, 2),
    )
    kpi_count = fields.Integer(
        string='Tổng số bản ghi KPI',
        compute='_compute_current_month_kpis',
    )

    def _compute_current_month_kpis(self):
        today = fields.Date.today()
        month = str(today.month)
        year = today.year
        for team in self:
            kpis = team.kpi_ids.filtered(lambda k: k.period_month == month and k.period_year == year)
            team.kpi_count = len(team.kpi_ids)
            team.current_month_kpi_target = sum(kpis.mapped('target_revenue'))
            team.current_month_kpi_actual = sum(kpis.mapped('actual_revenue'))
            if team.current_month_kpi_target > 0:
                team.current_month_kpi_rate = (team.current_month_kpi_actual / team.current_month_kpi_target) * 100.0
            else:
                team.current_month_kpi_rate = 100.0 if team.current_month_kpi_actual > 0 else 0.0

    def action_view_team_kpis(self):
        self.ensure_one()
        return {
            'name': _('KPI Đội ngũ: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'sales.kpi',
            'view_mode': 'kanban,list,form,pivot,graph',
            'domain': [('team_id', '=', self.id)],
            'context': {'default_team_id': self.id},
        }

