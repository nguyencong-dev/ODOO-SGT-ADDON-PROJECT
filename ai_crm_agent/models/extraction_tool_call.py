# -*- coding: utf-8 -*-
from odoo import fields, models

TOOL_CALL_STATUS_SELECTION = [
    ("success", "Success"),
    ("failed", "Failed"),
    ("rejected", "Rejected"),
]


class AiExtractionToolCall(models.Model):
    _name = "ai.extraction.tool.call"
    _description = "AI Extraction Agent Tool Call"
    _order = "iteration, id"

    job_id = fields.Many2one(
        comodel_name="ai.extraction.job",
        string="Extraction Job",
        required=True,
        ondelete="cascade",
        index=True,
    )
    tool_name = fields.Char(string="Tool Name", required=True)
    arguments = fields.Json(string="Arguments")
    result_summary = fields.Text(string="Result Summary")
    iteration = fields.Integer(string="Iteration", default=1)
    execution_duration = fields.Float(string="Duration (s)", digits=(10, 4), default=0.0)
    status = fields.Selection(
        selection=TOOL_CALL_STATUS_SELECTION,
        string="Status",
        default="success",
        required=True,
    )
    error_message = fields.Text(string="Error Message")
    started_at = fields.Datetime(string="Started At")
    completed_at = fields.Datetime(string="Completed At")
