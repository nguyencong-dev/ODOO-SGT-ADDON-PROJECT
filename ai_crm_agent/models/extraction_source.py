# -*- coding: utf-8 -*-
from odoo import fields, models

VERIFICATION_STATUS_SELECTION = [
    ("verified", "Verified"),
    ("unverified", "Unverified"),
    ("user_edited", "User Edited"),
]


class AiExtractionSource(models.Model):
    _name = "ai.extraction.source"
    _description = "AI Extraction Field Source & Evidence"
    _order = "field_key, id"

    job_id = fields.Many2one(
        comodel_name="ai.extraction.job",
        string="Extraction Job",
        required=True,
        ondelete="cascade",
        index=True,
    )
    page_id = fields.Many2one(
        comodel_name="ai.extraction.page",
        string="Crawled Page",
        ondelete="set null",
        index=True,
    )
    field_key = fields.Char(string="Field Key", required=True, index=True)
    source_url = fields.Char(string="Source URL")
    extracted_value = fields.Json(string="Extracted Value")
    evidence = fields.Text(string="Evidence Quote")
    verification_status = fields.Selection(
        selection=VERIFICATION_STATUS_SELECTION,
        string="Verification Status",
        default="unverified",
        required=True,
    )
    fetched_at = fields.Datetime(string="Fetched At", default=fields.Datetime.now)
