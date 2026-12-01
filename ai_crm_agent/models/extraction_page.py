# -*- coding: utf-8 -*-
from odoo import fields, models

PAGE_TYPE_SELECTION = [
    ("homepage", "Homepage"),
    ("about", "About Us"),
    ("contact", "Contact"),
    ("company_profile", "Company Profile"),
    ("products", "Products"),
    ("services", "Services"),
    ("team", "Our Team"),
    ("blog", "Blog"),
    ("news", "News"),
    ("other", "Other"),
]

CRAWL_STATUS_SELECTION = [
    ("fetched", "Fetched"),
    ("duplicate", "Duplicate Content"),
    ("failed", "Failed"),
    ("skipped", "Skipped"),
]


class AiExtractionPage(models.Model):
    _name = "ai.extraction.page"
    _description = "AI Extraction Crawled Page"
    _order = "page_id_seq, id"

    job_id = fields.Many2one(
        comodel_name="ai.extraction.job",
        string="Extraction Job",
        required=True,
        ondelete="cascade",
        index=True,
    )
    page_id_seq = fields.Integer(string="Page #", default=1)
    page_url = fields.Char(string="Page URL", required=True)
    normalized_url = fields.Char(string="Normalized URL", required=True, index=True)
    page_title = fields.Char(string="Page Title")
    page_type = fields.Selection(
        selection=PAGE_TYPE_SELECTION,
        string="Page Type",
        default="other",
    )
    cleaned_content = fields.Text(string="Cleaned Content")
    metadata = fields.Json(string="Metadata")
    structured_data = fields.Json(string="Structured Data (JSON-LD)")
    content_hash = fields.Char(string="Content Hash", index=True)
    crawl_depth = fields.Integer(string="Crawl Depth", default=0)
    http_status = fields.Integer(string="HTTP Status")
    crawl_status = fields.Selection(
        selection=CRAWL_STATUS_SELECTION,
        string="Crawl Status",
        default="fetched",
    )
    fetched_at = fields.Datetime(string="Fetched At", default=fields.Datetime.now)
    error_message = fields.Text(string="Error Message")

    _job_norm_url_uniq = models.Constraint(
        "UNIQUE(job_id, normalized_url)",
        "A normalized URL can appear only once within the same Extraction Job.",
    )
