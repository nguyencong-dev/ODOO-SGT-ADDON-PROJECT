# -*- coding: utf-8 -*-
from odoo import models, fields, api

class CrmStage(models.Model):
    _inherit = 'crm.stage'

    max_days_allowed = fields.Integer(
        string="Ngưỡng tối đa ở Stage (Ngày)",
        default=0,
        help="Số ngày tối đa Deal được phép ở giai đoạn này trước khi bị cảnh báo quá hạn. Để 0 nếu không giới hạn."
    )

    @api.onchange('rotting_threshold_days')
    def _onchange_rotting_threshold_days(self):
        if self.rotting_threshold_days and not self.max_days_allowed:
            self.max_days_allowed = self.rotting_threshold_days

    @api.onchange('max_days_allowed')
    def _onchange_max_days_allowed(self):
        if self.max_days_allowed and hasattr(self, 'rotting_threshold_days') and not self.rotting_threshold_days:
            self.rotting_threshold_days = self.max_days_allowed

