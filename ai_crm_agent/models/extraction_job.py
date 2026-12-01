# -*- coding: utf-8 -*-
import json
import logging
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules import module as odoo_module

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.validation_service import ValidationService
from ..utils.security_utils import validate_and_pin_url
from ..utils.url_utils import extract_domain, normalize_url

_logger = logging.getLogger(__name__)

JOB_STATE_SELECTION = [
    ("pending", "Pending"),
    ("crawling", "Crawling"),
    ("extracting", "Extracting"),
    ("researching", "Researching"),
    ("validating", "Validating"),
    ("reviewing", "Ready for Review"),
    ("completed", "Completed"),
    ("failed", "Failed"),
    ("cancelled", "Cancelled"),
]

RUNNING_STATES = ("crawling", "extracting", "researching", "validating")
CANCELLABLE_STATES = ("pending", "crawling", "extracting", "researching", "validating", "reviewing")

# Fields managed strictly by backend workflow; clients cannot arbitrarily mutate them via write/create
SERVER_PROTECTED_JOB_FIELDS = frozenset({
    "name",
    "normalized_domain",
    "template_snapshot",
    "configuration_snapshot",
    "requested_by",
    "company_id",
    "state",
    "progress",
    "current_step",
    "extracted_data",
    "validation_result",
    "duplicate_result",
    "missing_fields",
    "lead_id",
    "crawl_page_count",
    "tool_call_count",
    "agent_iteration_count",
    "retry_count",
    "next_retry_at",
    "input_tokens",
    "output_tokens",
    "stop_reason",
    "error_code",
    "error_message",
    "retryable",
    "cancel_requested",
    "budget_state",
    "started_at",
    "extraction_finished_at",
    "completed_at",
    "confirmed_by",
    "confirmed_at",
})


class AiExtractionJob(models.Model):
    _name = "ai.extraction.job"
    _description = "AI Website Extraction Job"
    _order = "id desc"

    name = fields.Char(
        string="Job Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("New"),
    )
    website_url = fields.Char(string="Website URL", required=True)
    normalized_domain = fields.Char(string="Normalized Domain", index=True, readonly=True)
    template_id = fields.Many2one(
        comodel_name="ai.extraction.template",
        string="Extraction Template",
        required=True,
        ondelete="restrict",
    )
    template_snapshot = fields.Json(string="Template Snapshot", readonly=True)
    configuration_snapshot = fields.Json(string="Configuration Snapshot", readonly=True)

    requested_by = fields.Many2one(
        comodel_name="res.users",
        string="Requested By",
        default=lambda self: self.env.user,
        required=True,
        readonly=True,
        index=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Company",
        default=lambda self: self.env.company,
        required=True,
        readonly=True,
        index=True,
    )

    state = fields.Selection(
        selection=JOB_STATE_SELECTION,
        string="State",
        default="pending",
        required=True,
        readonly=True,
        index=True,
    )
    progress = fields.Integer(string="Progress (%)", default=0, readonly=True)
    current_step = fields.Char(string="Current Step", default="Waiting in queue", readonly=True)

    extracted_data = fields.Json(string="Extracted Data", readonly=True)
    reviewed_data = fields.Json(string="Reviewed Data")
    validation_result = fields.Json(string="Validation Result", readonly=True)
    duplicate_result = fields.Json(string="Duplicate Check Result", readonly=True)
    missing_fields = fields.Json(string="Missing Fields", readonly=True)

    source_ids = fields.One2many(
        comodel_name="ai.extraction.source",
        inverse_name="job_id",
        string="Evidence & Sources",
    )
    page_ids = fields.One2many(
        comodel_name="ai.extraction.page",
        inverse_name="job_id",
        string="Crawled Pages",
    )
    tool_call_ids = fields.One2many(
        comodel_name="ai.extraction.tool.call",
        inverse_name="job_id",
        string="Tool Execution Logs",
    )

    lead_id = fields.Many2one(
        comodel_name="crm.lead",
        string="Created CRM Lead",
        readonly=True,
        copy=False,
        ondelete="set null",
    )

    crawl_page_count = fields.Integer(string="Crawled Page Count", default=0, readonly=True)
    tool_call_count = fields.Integer(string="Tool Calls", default=0, readonly=True)
    agent_iteration_count = fields.Integer(string="Agent Iterations", default=0, readonly=True)
    retry_count = fields.Integer(string="Retry Count", default=0, readonly=True)
    next_retry_at = fields.Datetime(string="Next Retry At", readonly=True)
    input_tokens = fields.Integer(string="Input Tokens", default=0, readonly=True)
    output_tokens = fields.Integer(string="Output Tokens", default=0, readonly=True)
    stop_reason = fields.Char(string="Stop Reason", readonly=True)
    error_code = fields.Char(string="Error Code", readonly=True)
    error_message = fields.Text(string="Error Message", readonly=True)
    retryable = fields.Boolean(string="Retryable Error", default=False, readonly=True)
    cancel_requested = fields.Boolean(string="Cancel Requested", default=False, readonly=True, index=True)
    budget_state = fields.Json(string="Persisted Budget State", readonly=True)

    started_at = fields.Datetime(string="Started At", readonly=True)
    extraction_finished_at = fields.Datetime(string="Extraction Finished At", readonly=True)
    completed_at = fields.Datetime(string="Completed At", readonly=True)
    processing_duration = fields.Float(
        string="Duration (s)",
        compute="_compute_metrics",
        store=True,
    )
    estimated_cost = fields.Float(
        string="Estimated Cost (USD)",
        digits=(10, 6),
        compute="_compute_metrics",
        store=True,
    )
    confirmed_by = fields.Many2one(
        comodel_name="res.users",
        string="Confirmed By",
        readonly=True,
    )
    confirmed_at = fields.Datetime(string="Confirmed At", readonly=True)

    extracted_data_pretty = fields.Text(
        string="Extracted Data (JSON)",
        compute="_compute_pretty_json",
    )
    reviewed_data_pretty = fields.Text(
        string="Reviewed Data (JSON)",
        compute="_compute_pretty_json",
    )
    validation_result_pretty = fields.Text(
        string="Validation Result (JSON)",
        compute="_compute_pretty_json",
    )
    duplicate_result_pretty = fields.Text(
        string="Duplicate Check (JSON)",
        compute="_compute_pretty_json",
    )

    @api.depends("started_at", "extraction_finished_at", "completed_at", "input_tokens", "output_tokens")
    def _compute_metrics(self):
        for job in self:
            end_dt = job.extraction_finished_at or job.completed_at
            if job.started_at and end_dt and end_dt >= job.started_at:
                job.processing_duration = round((end_dt - job.started_at).total_seconds(), 2)
            else:
                job.processing_duration = 0.0
            # Approximate default blended pricing per 1M tokens (gpt-4o-mini baseline)
            in_cost = (job.input_tokens or 0) * 0.15 / 1_000_000.0
            out_cost = (job.output_tokens or 0) * 0.60 / 1_000_000.0
            job.estimated_cost = round(in_cost + out_cost, 6)

    @api.depends("extracted_data", "reviewed_data", "validation_result", "duplicate_result")
    def _compute_pretty_json(self):
        for job in self:
            job.extracted_data_pretty = (
                json.dumps(job.extracted_data, indent=2, ensure_ascii=False)
                if job.extracted_data
                else ""
            )
            job.reviewed_data_pretty = (
                json.dumps(job.reviewed_data, indent=2, ensure_ascii=False)
                if job.reviewed_data
                else ""
            )
            job.validation_result_pretty = (
                json.dumps(job.validation_result, indent=2, ensure_ascii=False)
                if job.validation_result
                else ""
            )
            job.duplicate_result_pretty = (
                json.dumps(job.duplicate_result, indent=2, ensure_ascii=False)
                if job.duplicate_result
                else ""
            )

    @api.model_create_multi
    def create(self, vals_list):
        internal = bool(self.env.context.get("ai_crm_internal_write"))
        for vals in vals_list:
            if not internal:
                forbidden = SERVER_PROTECTED_JOB_FIELDS.intersection(vals.keys()) - {"normalized_domain", "template_snapshot", "configuration_snapshot"}
                if forbidden and not self.env.su:
                    raise AccessError(
                        _("Client cannot directly set protected job fields: %s") % ", ".join(sorted(forbidden))
                    )
            if not vals.get("name") or vals.get("name") == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("ai.extraction.job") or _("New")
            if vals.get("website_url"):
                try:
                    norm_url = normalize_url(vals["website_url"])
                    vals["website_url"] = norm_url
                    vals["normalized_domain"] = extract_domain(norm_url)
                except AICRMError as exc:
                    raise ValidationError(f"[{exc.error_code}] {exc.user_message}") from exc
            if vals.get("template_id") and not vals.get("template_snapshot"):
                tpl = self.env["ai.extraction.template"].browse(vals["template_id"])
                if tpl.exists():
                    vals["template_snapshot"] = tpl.get_snapshot()
            if not vals.get("configuration_snapshot"):
                vals["configuration_snapshot"] = self.env["res.config.settings"].get_ai_crm_runtime_config()
            if not vals.get("requested_by"):
                vals["requested_by"] = self.env.user.id
            if not vals.get("company_id"):
                vals["company_id"] = self.env.company.id
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get("ai_crm_internal_write") and not self.env.su:
            forbidden = SERVER_PROTECTED_JOB_FIELDS.intersection(vals.keys())
            if forbidden:
                raise AccessError(
                    _("You cannot directly modify server-managed job fields: %s")
                    % ", ".join(sorted(forbidden))
                )
        return super().write(vals)

    def _check_job_access(self, require_write: bool = True):
        self.check_access("write" if require_write else "read")
        is_manager = self.env.user.has_group("ai_crm_agent.group_ai_crm_manager")
        for job in self:
            if job.company_id and job.company_id not in self.env.user.company_ids:
                raise AccessError(_("You do not have access to this company's Extraction Job."))
            if not is_manager and not self.env.su and job.requested_by != self.env.user:
                raise AccessError(_("You can only manage your own Extraction Jobs."))

    @api.model
    def _validate_start_prerequisites(self, website_url: str, template_id: int | None = None):
        if not self.env.user.has_group("ai_crm_agent.group_ai_crm_user") and not self.env.su:
            raise AccessError(_("You are not allowed to start AI Lead Extraction jobs."))

        runtime_cfg = self.env["res.config.settings"].get_ai_crm_runtime_config()
        if not runtime_cfg.get("enabled", True):
            raise UserError(_("AI CRM Agent is currently disabled in AI Settings."))

        try:
            norm_url = normalize_url(website_url)
            validate_and_pin_url(norm_url)
        except AICRMError as exc:
            raise ValidationError(f"[{exc.error_code}] {exc.user_message}") from exc

        if template_id:
            template = self.env["ai.extraction.template"].browse(int(template_id))
        else:
            template = self.env["ai.extraction.template"].search([("active", "=", True)], limit=1)
        if not template or not template.exists() or not template.active:
            raise UserError(_("Please select an active Extraction Template."))

        template.check_access("read")
        return norm_url, template, runtime_cfg

    @api.model
    def action_start(self, website_url: str, template_id: int | None = None) -> dict:
        """Validate URL and config, create Extraction Job with immutable snapshots, and enqueue background execution."""
        norm_url, template, runtime_cfg = self._validate_start_prerequisites(website_url, template_id)
        template_snapshot = template.get_snapshot()

        job = self.with_context(ai_crm_internal_write=True).create({
            "website_url": norm_url,
            "normalized_domain": extract_domain(norm_url),
            "template_id": template.id,
            "template_snapshot": template_snapshot,
            "configuration_snapshot": runtime_cfg,
            "requested_by": self.env.user.id,
            "company_id": self.env.company.id,
            "state": "pending",
            "progress": 0,
            "current_step": _("Queued for background analysis"),
        })
        self._trigger_background_queue()
        return {
            "job_id": job.id,
            "name": job.name,
            "state": job.state,
            "website_url": job.website_url,
        }

    def action_queue_job(self):
        """Object button on form view to re-trigger queue for a pending job."""
        self._check_job_access(require_write=True)
        for job in self:
            if job.state != "pending":
                raise UserError(_("Only pending jobs can be queued."))
        self._trigger_background_queue()
        return True

    @api.model
    def _trigger_background_queue(self, at=None):
        cron = self.env.ref("ai_crm_agent.ir_cron_process_extraction_jobs", raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger(at=at)

    def action_cancel(self):
        """Cooperatively cancel pending/running jobs or cancel reviewing jobs."""
        self._check_job_access(require_write=True)
        for job in self:
            if job.state not in CANCELLABLE_STATES:
                raise UserError(_("Job '%s' cannot be cancelled in state '%s'.") % (job.name, job.state))

            if job.state in ("pending", "reviewing"):
                job.with_context(ai_crm_internal_write=True).write({
                    "cancel_requested": True,
                    "state": "cancelled",
                    "stop_reason": ErrorCode.JOB_CANCELLED.value,
                    "current_step": _("Cancelled by user"),
                    "completed_at": fields.Datetime.now(),
                })
            else:
                # Commit cancel_requested via isolated cursor in production so running worker observes immediately
                if not odoo_module.current_test:
                    with self.env.registry.cursor() as iso_cr:
                        iso_env = api.Environment(iso_cr, self.env.uid, dict(self.env.context))
                        iso_job = iso_env["ai.extraction.job"].browse(job.id)
                        iso_job.with_context(ai_crm_internal_write=True).write({
                            "cancel_requested": True,
                            "current_step": _("Cancellation requested"),
                        })
                        iso_cr.commit()
                else:
                    job.with_context(ai_crm_internal_write=True).write({
                        "cancel_requested": True,
                        "current_step": _("Cancellation requested"),
                    })
        return True

    def action_retry(self):
        """Retry a failed job only for retryable transient errors, keeping resource usage history."""
        self._check_job_access(require_write=True)
        for job in self:
            if job.state != "failed":
                raise UserError(_("Only failed jobs can be retried."))
            if not job.retryable:
                raise UserError(_("This failure is permanent (%s) and cannot be retried.") % (job.error_code or "ERROR"))
            cfg = job.configuration_snapshot or {}
            max_retries = int(cfg.get("max_retry_attempts", 2))
            if job.retry_count >= max_retries:
                raise UserError(_("Maximum retry attempts (%s) reached for this job.") % max_retries)

            job.with_context(ai_crm_internal_write=True).write({
                "state": "pending",
                "retry_count": job.retry_count + 1,
                "next_retry_at": False,
                "progress": 0,
                "current_step": _("Re-queued for retry"),
                "error_code": False,
                "error_message": False,
                "stop_reason": False,
                "cancel_requested": False,
            })
        self._trigger_background_queue()
        return True

    def action_save_review(self, reviewed_data: dict) -> dict:
        """Validate and store human-edited reviewed_data without modifying original extracted_data."""
        self._check_job_access(require_write=True)
        self.ensure_one()
        if self.state != "reviewing":
            raise UserError(_("Data can only be reviewed when job is Ready for Review."))
        if self.lead_id:
            raise UserError(_("A CRM Lead has already been created for this job."))
        if not isinstance(reviewed_data, dict):
            raise ValidationError(_("Reviewed data must be a JSON object."))

        template_snapshot = self.template_snapshot or {}
        fields_spec = template_snapshot.get("fields") or []
        normalized = ValidationService.normalize_extracted_data(
            raw_data=reviewed_data,
            fields_spec=fields_spec,
            input_website_url=self.website_url,
        )
        # Preserve prior verified evidence where value wasn't overridden, otherwise mark user_edited cleanly
        verified_evidence = [
            {
                "field_key": src.field_key,
                "page_id": src.page_id.page_id_seq if src.page_id else 0,
                "source_url": src.source_url or "",
                "quote": src.evidence or "",
                "verification_status": (
                    "verified"
                    if normalized.get(src.field_key) == (self.extracted_data or {}).get(src.field_key)
                    and src.verification_status == "verified"
                    else "user_edited"
                ),
            }
            for src in self.source_ids
        ]
        # Treat user-reviewed values cleanly in validation by promoting user_edited check
        validation = ValidationService.validate_extraction(
            normalized_data=normalized,
            fields_spec=fields_spec,
            verified_evidence=[
                {
                    **ev,
                    "verification_status": "verified" if ev["verification_status"] == "user_edited" else ev["verification_status"],
                }
                for ev in verified_evidence
            ],
            input_website_url=self.website_url,
        )
        # Mark fields edited by user directly with no prior source as valid if value passes format/rules
        orig_data = self.extracted_data or {}
        for field in fields_spec:
            key = field["key"]
            f_res = (validation.get("fields") or {}).get(key)
            if f_res and f_res["status"] == "unverified" and normalized.get(key) != orig_data.get(key):
                f_res["status"] = "user_edited"

        dup_result = self._compute_duplicate_result(normalized)

        self.with_context(ai_crm_internal_write=True).write({
            "reviewed_data": normalized,
            "validation_result": validation,
            "duplicate_result": dup_result,
            "missing_fields": validation.get("missing_fields") or [],
        })
        return {
            "job_id": self.id,
            "reviewed_data": normalized,
            "validation_result": validation,
            "duplicate_result": dup_result,
        }

    def _compute_duplicate_result(self, candidate_data: dict) -> dict:
        """Check accessible company-scoped CRM Leads for potential duplicates."""
        from ..services.crm_service import CRMService

        self.ensure_one()
        try:
            return CRMService(self.env).detect_duplicates(self, candidate_data or {})
        except AccessError:
            return {"has_duplicates": False, "strong_duplicate": False, "matches": []}

    def action_create_lead(self, force_create: bool = False) -> dict:
        """Validate reviewed data, check duplicates & CRM rights, and idempotently create a CRM Lead."""
        from ..services.crm_service import CRMService

        self.ensure_one()
        return CRMService(self.env).create_lead_from_job(self, force_create=force_create)

    def action_open_review_ui(self):
        self._check_job_access(require_write=False)
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "tag": "ai_crm_agent.LeadGenerator",
            "params": {"job_id": self.id},
        }

    def action_open_lead(self):
        self._check_job_access(require_write=False)
        self.ensure_one()
        if not self.lead_id:
            raise UserError(_("No CRM Lead is linked to this Extraction Job yet."))
        return {
            "type": "ir.actions.act_window",
            "res_model": "crm.lead",
            "view_mode": "form",
            "res_id": self.lead_id.id,
            "target": "current",
        }

    def get_progress(self) -> dict:
        """Public RPC for OWL polling."""
        self._check_job_access(require_write=False)
        self.ensure_one()
        return {
            "job_id": self.id,
            "name": self.name,
            "state": self.state,
            "progress": self.progress,
            "current_step": self.current_step or "",
            "crawl_page_count": self.crawl_page_count,
            "tool_call_count": self.tool_call_count,
            "agent_iteration_count": self.agent_iteration_count,
            "missing_fields": self.missing_fields or [],
            "error_code": self.error_code or "",
            "error_message": self.error_message or "",
            "retryable": bool(self.retryable),
            "cancel_requested": bool(self.cancel_requested),
            "lead_id": self.lead_id.id if self.lead_id else False,
            "stop_reason": self.stop_reason or "",
        }

    def get_result(self) -> dict:
        """Public RPC returning full sanitized extraction result and evidence for Human Review UI."""
        self._check_job_access(require_write=False)
        self.ensure_one()
        return {
            "job_id": self.id,
            "name": self.name,
            "state": self.state,
            "progress": self.progress,
            "current_step": self.current_step or "",
            "website_url": self.website_url,
            "normalized_domain": self.normalized_domain or "",
            "template_snapshot": self.template_snapshot or {},
            "extracted_data": self.extracted_data or {},
            "reviewed_data": self.reviewed_data or self.extracted_data or {},
            "validation_result": self.validation_result or {},
            "duplicate_result": self.duplicate_result or {"has_duplicates": False, "matches": []},
            "missing_fields": self.missing_fields or [],
            "sources": [
                {
                    "id": s.id,
                    "field_key": s.field_key,
                    "source_url": s.source_url or "",
                    "extracted_value": s.extracted_value,
                    "evidence": s.evidence or "",
                    "verification_status": s.verification_status,
                }
                for s in self.source_ids
            ],
            "pages": [
                {
                    "id": p.id,
                    "page_id": p.page_id_seq,
                    "page_url": p.page_url,
                    "normalized_url": p.normalized_url,
                    "page_title": p.page_title or "",
                    "page_type": p.page_type,
                    "crawl_status": p.crawl_status,
                    "http_status": p.http_status,
                }
                for p in self.page_ids
            ],
            "tool_calls": [
                {
                    "id": t.id,
                    "tool_name": t.tool_name,
                    "iteration": t.iteration,
                    "status": t.status,
                    "result_summary": t.result_summary or "",
                    "execution_duration": t.execution_duration,
                }
                for t in self.tool_call_ids
            ],
            "usage": {
                "crawl_page_count": self.crawl_page_count,
                "tool_call_count": self.tool_call_count,
                "agent_iteration_count": self.agent_iteration_count,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "processing_duration": self.processing_duration,
                "estimated_cost": self.estimated_cost,
            },
            "lead_id": self.lead_id.id if self.lead_id else False,
            "lead_name": self.lead_id.name if self.lead_id else "",
            "stop_reason": self.stop_reason or "",
            "error_code": self.error_code or "",
            "error_message": self.error_message or "",
            "retryable": bool(self.retryable),
        }

    def _run_job_execution(self, extraction_service=None):
        """Execute a single claimed Extraction Job using ExtractionService in its owner/company context."""
        from ..services.extraction_service import ExtractionService

        self.ensure_one()
        svc = extraction_service or ExtractionService(self.env)
        svc.execute_job(self)

    @api.model
    def _recover_stale_running_jobs(self):
        """Mark stranded running jobs as failed after timeout so interrupted workers never lock slots."""
        runtime_cfg = self.env["res.config.settings"].get_ai_crm_runtime_config()
        max_dur = max(60, int(runtime_cfg.get("max_job_duration", 180)))
        cutoff = fields.Datetime.now() - timedelta(seconds=max_dur + 60)
        stale_jobs = self.sudo().search([
            ("state", "in", list(RUNNING_STATES)),
            ("write_date", "<", cutoff),
        ])
        if stale_jobs:
            for sj in stale_jobs:
                if sj.cancel_requested:
                    sj.with_context(ai_crm_internal_write=True).write({
                        "state": "cancelled",
                        "stop_reason": ErrorCode.JOB_CANCELLED.value,
                        "current_step": "Cancelled by user",
                        "completed_at": fields.Datetime.now(),
                    })
                else:
                    sj.with_context(ai_crm_internal_write=True).write({
                        "state": "failed",
                        "error_code": ErrorCode.EXECUTION_TIMEOUT.value,
                        "error_message": _("Background worker timed out or was interrupted while processing this job."),
                        "stop_reason": ErrorCode.EXECUTION_TIMEOUT.value,
                        "current_step": "Failed: EXECUTION_TIMEOUT",
                        "retryable": True,
                        "completed_at": fields.Datetime.now(),
                    })
            _logger.warning("Recovered %d stale AI Extraction Job(s).", len(stale_jobs))

    @api.model
    def _cron_process_extraction_jobs(self, batch_limit: int = 2):
        """Background cron processor respecting max_concurrent_jobs and user/company context."""
        runtime_cfg = self.env["res.config.settings"].get_ai_crm_runtime_config()
        if not runtime_cfg.get("enabled", True):
            return

        self._recover_stale_running_jobs()

        max_concurrent = max(1, int(runtime_cfg.get("max_concurrent_jobs", 2)))
        now = fields.Datetime.now()
        running_count = self.sudo().search_count([("state", "in", list(RUNNING_STATES))])
        available_slots = max(0, max_concurrent - running_count)
        if available_slots <= 0:
            return

        to_process = min(batch_limit, available_slots)
        candidates = self.sudo().search(
            [
                ("state", "=", "pending"),
                ("cancel_requested", "=", False),
                "|",
                ("next_retry_at", "=", False),
                ("next_retry_at", "<=", now),
            ],
            order="id asc",
            limit=to_process,
        )

        in_test = bool(odoo_module.current_test)
        for candidate in candidates:
            job_id = candidate.id
            req_uid = candidate.requested_by.id
            comp_id = candidate.company_id.id
            if in_test:
                # In test mode run inside active transaction without spawning extra cursors
                self.env.cr.execute(
                    "UPDATE ai_extraction_job SET state = 'crawling', started_at = COALESCE(started_at, %s), "
                    "progress = GREATEST(progress, 5), current_step = %s "
                    "WHERE id = %s AND state = 'pending' RETURNING id",
                    (now, "Initializing extraction workflow", job_id),
                )
                if self.env.cr.fetchone():
                    job_rec = candidate.with_user(req_uid).with_company(comp_id)
                    job_rec.invalidate_recordset()
                    job_rec._run_job_execution()
            else:
                from ..services.extraction_service import ExtractionService

                # Dedicated short claim transaction committed before isolated workflow execution
                claimed = False
                with self.env.registry.cursor() as claim_cr:
                    claim_cr.execute(
                        "UPDATE ai_extraction_job SET state = 'crawling', started_at = COALESCE(started_at, %s), "
                        "progress = GREATEST(progress, 5), current_step = %s, write_date = (now() AT TIME ZONE 'UTC') "
                        "WHERE id = %s AND state = 'pending' RETURNING id",
                        (now, "Initializing extraction workflow", job_id),
                    )
                    claimed = bool(claim_cr.fetchone())
                    claim_cr.commit()

                if claimed:
                    ExtractionService.execute_job_isolated(
                        registry=self.env.registry,
                        job_id=job_id,
                        req_uid=req_uid,
                        comp_id=comp_id,
                    )

        # Re-trigger cron if more runnable pending jobs remain
        remaining = self.sudo().search_count([
            ("state", "=", "pending"),
            ("cancel_requested", "=", False),
            "|",
            ("next_retry_at", "=", False),
            ("next_retry_at", "<=", fields.Datetime.now()),
        ])
        if remaining > 0:
            self._trigger_background_queue()

    @api.model
    def _cron_cleanup_expired_page_content(self):
        """Retention policy cleanup: scrub cleaned_content on finished jobs older than retention_days."""
        runtime_cfg = self.env["res.config.settings"].get_ai_crm_runtime_config()
        retention_days = int(runtime_cfg.get("content_retention_days", 30))
        if retention_days <= 0:
            return
        cutoff = fields.Datetime.now() - timedelta(days=retention_days)
        expired_pages = self.env["ai.extraction.page"].sudo().search([
            ("cleaned_content", "!=", False),
            ("job_id.state", "in", ["reviewing", "completed", "failed", "cancelled"]),
            ("job_id.write_date", "<", cutoff),
        ])
        if expired_pages:
            expired_pages.write({"cleaned_content": False})
            _logger.info("Cleared expired cleaned_content for %d ai.extraction.page records.", len(expired_pages))

    @api.model
    def get_dashboard_metrics(self) -> dict:
        """Compute aggregate KPIs respecting user access & company rules."""
        self.check_access("read")
        all_jobs = self.search([])
        total = len(all_jobs)
        successful = len(all_jobs.filtered(lambda j: j.state in ("reviewing", "completed")))
        failed = len(all_jobs.filtered(lambda j: j.state == "failed"))
        pending_review = len(all_jobs.filtered(lambda j: j.state == "reviewing"))
        created_leads = len(all_jobs.filtered(lambda j: bool(j.lead_id)))

        finished_jobs = all_jobs.filtered(lambda j: j.processing_duration > 0)
        avg_duration = (
            round(sum(finished_jobs.mapped("processing_duration")) / len(finished_jobs), 2)
            if finished_jobs
            else 0.0
        )
        avg_tools = round(sum(all_jobs.mapped("tool_call_count")) / total, 2) if total else 0.0
        avg_pages = round(sum(all_jobs.mapped("crawl_page_count")) / total, 2) if total else 0.0
        total_in = sum(all_jobs.mapped("input_tokens"))
        total_out = sum(all_jobs.mapped("output_tokens"))
        total_cost = round(sum(all_jobs.mapped("estimated_cost")), 4)

        recent = [
            {
                "id": j.id,
                "name": j.name,
                "website_url": j.website_url,
                "state": j.state,
                "crawl_page_count": j.crawl_page_count,
                "tool_call_count": j.tool_call_count,
                "processing_duration": j.processing_duration,
                "lead_id": j.lead_id.id if j.lead_id else False,
                "lead_name": j.lead_id.name if j.lead_id else "",
            }
            for j in all_jobs[:10]
        ]

        return {
            "total_jobs": total,
            "successful_extractions": successful,
            "failed_extractions": failed,
            "pending_review_jobs": pending_review,
            "created_leads": created_leads,
            "avg_processing_time": avg_duration,
            "avg_tool_calls": avg_tools,
            "avg_crawl_pages": avg_pages,
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "total_tokens": total_in + total_out,
            "estimated_ai_cost": total_cost,
            "recent_jobs": recent,
        }
