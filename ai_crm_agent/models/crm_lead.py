# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class CrmLead(models.Model):
    _inherit = "crm.lead"

    ai_extraction_job_id = fields.Many2one(
        comodel_name="ai.extraction.job",
        string="AI Extraction Job",
        readonly=True,
        copy=False,
        ondelete="set null",
        index=True,
    )
    ai_generated = fields.Boolean(
        string="AI Generated",
        default=False,
        readonly=True,
        copy=False,
        index=True,
    )
    ai_source_website = fields.Char(
        string="AI Source Website",
        readonly=True,
        copy=False,
    )

    _ai_extraction_job_uniq = models.Constraint(
        "UNIQUE(ai_extraction_job_id)",
        "Only one CRM Lead can be created per AI Extraction Job.",
    )

    def action_open_ai_extraction_job(self):
        self.ensure_one()
        if not self.ai_extraction_job_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "res_model": "ai.extraction.job",
            "view_mode": "form",
            "res_id": self.ai_extraction_job_id.id,
            "target": "current",
        }
