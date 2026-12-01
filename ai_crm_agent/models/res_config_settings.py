# -*- coding: utf-8 -*-
import os
import re
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError

from ..exceptions.extraction_exceptions import AICRMError
from ..utils.security_utils import validate_and_pin_url
from ..utils.url_utils import normalize_url

ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

PARAM_PREFIX = "ai_crm_agent."

DEFAULTS = {
    "enabled": True,
    "provider": "openai",
    "model": "gpt-4o-mini",
    "base_url": "",
    "api_key_env_var": "OPENAI_API_KEY",
    "temperature": 0.0,
    "max_input_tokens": 50000,
    "max_output_tokens": 8000,
    "llm_timeout": 60,
    "max_tool_calls": 15,
    "max_agent_iterations": 5,
    "max_research_runs": 2,
    "max_llm_requests": 10,
    "max_crawl_pages": 10,
    "initial_crawl_pages": 3,
    "max_crawl_depth": 2,
    "max_job_duration": 180,
    "max_retry_attempts": 2,
    "max_concurrent_jobs": 2,
    "http_connect_timeout": 5,
    "http_read_timeout": 15,
    "max_response_size_mb": 2,
    "max_cleaned_content_chars": 100000,
    "enable_research_agent": True,
    "enable_dynamic_crawling": False,
    "allow_external_domains": False,
    "default_crm_type": "lead",
    "content_retention_days": 30,
}


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    ai_crm_enabled = fields.Boolean(
        string="Enable AI CRM Agent",
        default=DEFAULTS["enabled"],
        config_parameter=f"{PARAM_PREFIX}enabled",
    )
    ai_crm_provider = fields.Selection(
        selection=[("openai", "OpenAI")],
        string="AI Provider",
        default=DEFAULTS["provider"],
        config_parameter=f"{PARAM_PREFIX}provider",
    )
    ai_crm_model = fields.Char(
        string="AI Model",
        default=DEFAULTS["model"],
        config_parameter=f"{PARAM_PREFIX}model",
    )
    ai_crm_base_url = fields.Char(
        string="API Base URL (Optional)",
        default=DEFAULTS["base_url"],
        config_parameter=f"{PARAM_PREFIX}base_url",
        help="Optional OpenAI-compatible API Base URL (https://...). Leave blank for standard OpenAI API.",
    )
    # Write-only field: never populated from ir.config_parameter so secrets never reach frontend
    ai_crm_api_key_input = fields.Char(
        string="Set / Replace API Key",
        compute="_compute_ai_crm_api_key_writeonly",
        inverse="_inverse_ai_crm_api_key_input",
        store=False,
        help="Enter a new API key to store server-side. Leave blank to keep the existing key.",
    )
    ai_crm_api_key_clear = fields.Boolean(
        string="Clear Stored API Key",
        compute="_compute_ai_crm_api_key_writeonly",
        inverse="_inverse_ai_crm_api_key_clear",
        store=False,
    )
    ai_crm_api_key_env_var = fields.Char(
        string="API Key Env Variable",
        default=DEFAULTS["api_key_env_var"],
        config_parameter=f"{PARAM_PREFIX}api_key_env_var",
        help="Optional environment variable name used as secret reference when no DB key is stored.",
    )
    ai_crm_api_key_status = fields.Char(
        string="API Key Status",
        compute="_compute_ai_crm_api_key_status",
    )

    ai_crm_temperature = fields.Float(
        string="Temperature",
        default=DEFAULTS["temperature"],
        config_parameter=f"{PARAM_PREFIX}temperature",
    )
    ai_crm_max_input_tokens = fields.Integer(
        string="Max Input Tokens per Job",
        default=DEFAULTS["max_input_tokens"],
        config_parameter=f"{PARAM_PREFIX}max_input_tokens",
    )
    ai_crm_max_output_tokens = fields.Integer(
        string="Max Output Tokens per Job",
        default=DEFAULTS["max_output_tokens"],
        config_parameter=f"{PARAM_PREFIX}max_output_tokens",
    )
    ai_crm_llm_timeout = fields.Integer(
        string="LLM Request Timeout (s)",
        default=DEFAULTS["llm_timeout"],
        config_parameter=f"{PARAM_PREFIX}llm_timeout",
    )

    ai_crm_max_tool_calls = fields.Integer(
        string="Max Tool Calls",
        default=DEFAULTS["max_tool_calls"],
        config_parameter=f"{PARAM_PREFIX}max_tool_calls",
    )
    ai_crm_max_agent_iterations = fields.Integer(
        string="Max Research Iterations",
        default=DEFAULTS["max_agent_iterations"],
        config_parameter=f"{PARAM_PREFIX}max_agent_iterations",
    )
    ai_crm_max_research_runs = fields.Integer(
        string="Max Research Subgraph Runs",
        default=DEFAULTS["max_research_runs"],
        config_parameter=f"{PARAM_PREFIX}max_research_runs",
    )
    ai_crm_max_llm_requests = fields.Integer(
        string="Max LLM Requests",
        default=DEFAULTS["max_llm_requests"],
        config_parameter=f"{PARAM_PREFIX}max_llm_requests",
    )

    ai_crm_max_crawl_pages = fields.Integer(
        string="Max Crawl Pages",
        default=DEFAULTS["max_crawl_pages"],
        config_parameter=f"{PARAM_PREFIX}max_crawl_pages",
    )
    ai_crm_initial_crawl_pages = fields.Integer(
        string="Initial Crawl Pages",
        default=DEFAULTS["initial_crawl_pages"],
        config_parameter=f"{PARAM_PREFIX}initial_crawl_pages",
    )
    ai_crm_max_crawl_depth = fields.Integer(
        string="Max Crawl Depth",
        default=DEFAULTS["max_crawl_depth"],
        config_parameter=f"{PARAM_PREFIX}max_crawl_depth",
    )

    ai_crm_max_job_duration = fields.Integer(
        string="Max Job Duration (s)",
        default=DEFAULTS["max_job_duration"],
        config_parameter=f"{PARAM_PREFIX}max_job_duration",
    )
    ai_crm_max_retry_attempts = fields.Integer(
        string="Max Retry Attempts",
        default=DEFAULTS["max_retry_attempts"],
        config_parameter=f"{PARAM_PREFIX}max_retry_attempts",
    )
    ai_crm_max_concurrent_jobs = fields.Integer(
        string="Max Concurrent Jobs",
        default=DEFAULTS["max_concurrent_jobs"],
        config_parameter=f"{PARAM_PREFIX}max_concurrent_jobs",
    )

    ai_crm_http_connect_timeout = fields.Integer(
        string="HTTP Connect Timeout (s)",
        default=DEFAULTS["http_connect_timeout"],
        config_parameter=f"{PARAM_PREFIX}http_connect_timeout",
    )
    ai_crm_http_read_timeout = fields.Integer(
        string="HTTP Read Timeout (s)",
        default=DEFAULTS["http_read_timeout"],
        config_parameter=f"{PARAM_PREFIX}http_read_timeout",
    )
    ai_crm_max_response_size_mb = fields.Integer(
        string="Max Response Size (MB)",
        default=DEFAULTS["max_response_size_mb"],
        config_parameter=f"{PARAM_PREFIX}max_response_size_mb",
    )
    ai_crm_max_cleaned_content_chars = fields.Integer(
        string="Max Cleaned Content (chars)",
        default=DEFAULTS["max_cleaned_content_chars"],
        config_parameter=f"{PARAM_PREFIX}max_cleaned_content_chars",
    )

    ai_crm_enable_research_agent = fields.Boolean(
        string="Enable Research Agent",
        default=DEFAULTS["enable_research_agent"],
        config_parameter=f"{PARAM_PREFIX}enable_research_agent",
    )
    ai_crm_enable_dynamic_crawling = fields.Boolean(
        string="Enable Dynamic Website Crawling",
        default=DEFAULTS["enable_dynamic_crawling"],
        config_parameter=f"{PARAM_PREFIX}enable_dynamic_crawling",
    )
    ai_crm_allow_external_domains = fields.Boolean(
        string="Allow External Domains",
        default=DEFAULTS["allow_external_domains"],
        config_parameter=f"{PARAM_PREFIX}allow_external_domains",
    )
    ai_crm_default_crm_type = fields.Selection(
        selection=[
            ("lead", "Lead"),
            ("opportunity", "Opportunity (Pipeline)"),
        ],
        string="Default CRM Record Type",
        default=DEFAULTS["default_crm_type"],
        config_parameter=f"{PARAM_PREFIX}default_crm_type",
    )
    ai_crm_content_retention_days = fields.Integer(
        string="Content Retention (days)",
        default=DEFAULTS["content_retention_days"],
        config_parameter=f"{PARAM_PREFIX}content_retention_days",
    )

    @staticmethod
    def _mask_secret(secret: str) -> str:
        if not secret:
            return ""
        if len(secret) <= 8:
            return "Configured (****)"
        return f"Configured ({secret[:3]}...{secret[-4:]})"

    def _compute_ai_crm_api_key_writeonly(self):
        for rec in self:
            rec.ai_crm_api_key_input = False
            rec.ai_crm_api_key_clear = False

    def _inverse_ai_crm_api_key_input(self):
        for rec in self:
            val = (rec.ai_crm_api_key_input or "").strip()
            if not val:
                continue
            if not (self.env.su or self.env.user.has_group("ai_crm_agent.group_ai_crm_admin")):
                raise AccessError(_("Only AI CRM Administrators can update the API Key."))
            self.env["ir.config_parameter"].sudo().set_param(f"{PARAM_PREFIX}api_key", val)
        self.invalidate_recordset(["ai_crm_api_key_input"])

    def _inverse_ai_crm_api_key_clear(self):
        for rec in self:
            if not rec.ai_crm_api_key_clear:
                continue
            if not (self.env.su or self.env.user.has_group("ai_crm_agent.group_ai_crm_admin")):
                raise AccessError(_("Only AI CRM Administrators can clear the API Key."))
            self.env["ir.config_parameter"].sudo().set_param(f"{PARAM_PREFIX}api_key", "")
        self.invalidate_recordset(["ai_crm_api_key_clear"])

    @api.depends("ai_crm_api_key_env_var", "ai_crm_api_key_input", "ai_crm_api_key_clear")
    def _compute_ai_crm_api_key_status(self):
        is_admin = self.env.user.has_group("ai_crm_agent.group_ai_crm_admin")
        params = self.env["ir.config_parameter"].sudo()
        stored_key = (params.get_param(f"{PARAM_PREFIX}api_key") or "").strip() if is_admin else ""
        env_var = (params.get_param(f"{PARAM_PREFIX}api_key_env_var") or DEFAULTS["api_key_env_var"]).strip()
        env_key = (os.environ.get(env_var) or "").strip() if (is_admin and env_var) else ""
        for rec in self:
            if not is_admin:
                rec.ai_crm_api_key_status = _("Restricted")
            elif stored_key:
                rec.ai_crm_api_key_status = self._mask_secret(stored_key)
            elif env_key:
                rec.ai_crm_api_key_status = _("Using environment variable %s") % env_var
            else:
                rec.ai_crm_api_key_status = _("Not configured")

    def _validate_ai_crm_limits(self):
        self.ensure_one()
        positive_int_fields = [
            ("ai_crm_max_input_tokens", _("Max Input Tokens")),
            ("ai_crm_max_output_tokens", _("Max Output Tokens")),
            ("ai_crm_llm_timeout", _("LLM Request Timeout")),
            ("ai_crm_max_llm_requests", _("Max LLM Requests")),
            ("ai_crm_max_crawl_pages", _("Max Crawl Pages")),
            ("ai_crm_initial_crawl_pages", _("Initial Crawl Pages")),
            ("ai_crm_max_job_duration", _("Max Job Duration")),
            ("ai_crm_max_concurrent_jobs", _("Max Concurrent Jobs")),
            ("ai_crm_http_connect_timeout", _("HTTP Connect Timeout")),
            ("ai_crm_http_read_timeout", _("HTTP Read Timeout")),
            ("ai_crm_max_response_size_mb", _("Max Response Size")),
            ("ai_crm_max_cleaned_content_chars", _("Max Cleaned Content")),
        ]
        for field_name, label in positive_int_fields:
            if self[field_name] < 1:
                raise ValidationError(_("%s must be at least 1.") % label)

        non_negative_fields = [
            ("ai_crm_max_tool_calls", _("Max Tool Calls")),
            ("ai_crm_max_agent_iterations", _("Max Research Iterations")),
            ("ai_crm_max_research_runs", _("Max Research Subgraph Runs")),
            ("ai_crm_max_crawl_depth", _("Max Crawl Depth")),
            ("ai_crm_max_retry_attempts", _("Max Retry Attempts")),
            ("ai_crm_content_retention_days", _("Content Retention")),
        ]
        for field_name, label in non_negative_fields:
            if self[field_name] < 0:
                raise ValidationError(_("%s cannot be negative.") % label)

        if self.ai_crm_initial_crawl_pages > self.ai_crm_max_crawl_pages:
            raise ValidationError(
                _("Initial Crawl Pages cannot exceed Max Crawl Pages.")
            )
        if not (0.0 <= self.ai_crm_temperature <= 2.0):
            raise ValidationError(_("Temperature must be between 0.0 and 2.0."))

        env_var = (self.ai_crm_api_key_env_var or "").strip()
        if env_var and not ENV_VAR_NAME_RE.match(env_var):
            raise ValidationError(
                _("API Key Env Variable must be a valid environment variable name (e.g. OPENAI_API_KEY). Do NOT paste an API key here; use 'Set / Replace API Key' instead.")
            )

        base_url = (self.ai_crm_base_url or "").strip()
        if base_url:
            try:
                norm_base = normalize_url(base_url)
                if not norm_base.startswith("https://"):
                    raise ValidationError(_("API Base URL must use HTTPS."))
                validate_and_pin_url(norm_base)
            except AICRMError as exc:
                raise ValidationError(_("Invalid or blocked API Base URL: %s") % exc.user_message) from exc

    def set_values(self):
        res = super().set_values()
        if self.env.user.has_group("ai_crm_agent.group_ai_crm_admin"):
            self._validate_ai_crm_limits()
            params = self.env["ir.config_parameter"].sudo()
            for key, field_name in (
                ("enabled", "ai_crm_enabled"),
                ("enable_research_agent", "ai_crm_enable_research_agent"),
                ("enable_dynamic_crawling", "ai_crm_enable_dynamic_crawling"),
                ("allow_external_domains", "ai_crm_allow_external_domains"),
            ):
                params.set_param(f"{PARAM_PREFIX}{key}", "True" if self[field_name] else "False")
            if self.ai_crm_api_key_clear:
                params.set_param(f"{PARAM_PREFIX}api_key", "")
            elif self.ai_crm_api_key_input and self.ai_crm_api_key_input.strip():
                params.set_param(f"{PARAM_PREFIX}api_key", self.ai_crm_api_key_input.strip())
        return res

    @api.model
    def get_ai_crm_runtime_config(self) -> dict:
        """Return non-secret AI CRM runtime configuration safe for job snapshots."""
        params = self.env["ir.config_parameter"].sudo()

        def _get_bool(key: str) -> bool:
            val = params.get_param(f"{PARAM_PREFIX}{key}")
            if val in (None, False, ""):
                return bool(DEFAULTS[key])
            return str(val).strip().lower() in ("1", "true", "yes")

        def _get_int(key: str) -> int:
            val = params.get_param(f"{PARAM_PREFIX}{key}")
            try:
                return int(val) if val not in (None, False, "") else int(DEFAULTS[key])
            except (TypeError, ValueError):
                return int(DEFAULTS[key])

        def _get_float(key: str) -> float:
            val = params.get_param(f"{PARAM_PREFIX}{key}")
            try:
                return float(val) if val not in (None, False, "") else float(DEFAULTS[key])
            except (TypeError, ValueError):
                return float(DEFAULTS[key])

        return {
            "enabled": _get_bool("enabled"),
            "provider": params.get_param(f"{PARAM_PREFIX}provider") or DEFAULTS["provider"],
            "model": params.get_param(f"{PARAM_PREFIX}model") or DEFAULTS["model"],
            "base_url": (params.get_param(f"{PARAM_PREFIX}base_url") or DEFAULTS["base_url"]).strip(),
            "temperature": _get_float("temperature"),
            "max_input_tokens": _get_int("max_input_tokens"),
            "max_output_tokens": _get_int("max_output_tokens"),
            "llm_timeout": _get_int("llm_timeout"),
            "max_tool_calls": _get_int("max_tool_calls"),
            "max_agent_iterations": _get_int("max_agent_iterations"),
            "max_research_runs": _get_int("max_research_runs"),
            "max_llm_requests": _get_int("max_llm_requests"),
            "max_crawl_pages": _get_int("max_crawl_pages"),
            "initial_crawl_pages": _get_int("initial_crawl_pages"),
            "max_crawl_depth": _get_int("max_crawl_depth"),
            "max_job_duration": _get_int("max_job_duration"),
            "max_retry_attempts": _get_int("max_retry_attempts"),
            "max_concurrent_jobs": _get_int("max_concurrent_jobs"),
            "http_connect_timeout": _get_int("http_connect_timeout"),
            "http_read_timeout": _get_int("http_read_timeout"),
            "max_response_size_mb": _get_int("max_response_size_mb"),
            "max_cleaned_content_chars": _get_int("max_cleaned_content_chars"),
            "enable_research_agent": _get_bool("enable_research_agent"),
            "enable_dynamic_crawling": _get_bool("enable_dynamic_crawling"),
            "allow_external_domains": _get_bool("allow_external_domains"),
            "default_crm_type": (
                params.get_param(f"{PARAM_PREFIX}default_crm_type") or DEFAULTS["default_crm_type"]
            ),
            "content_retention_days": _get_int("content_retention_days"),
        }

    @api.model
    def _get_ai_crm_api_key(self) -> str:
        """Server-side only helper to resolve API key from DB or env var."""
        if not (self.env.su or self.env.user.has_group("ai_crm_agent.group_ai_crm_user")):
            raise AccessError(_("You are not allowed to execute AI CRM extraction."))
        params = self.env["ir.config_parameter"].sudo()
        stored = (params.get_param(f"{PARAM_PREFIX}api_key") or "").strip()
        if stored:
            return stored
        env_var = (params.get_param(f"{PARAM_PREFIX}api_key_env_var") or DEFAULTS["api_key_env_var"]).strip()
        if env_var:
            return (os.environ.get(env_var) or "").strip()
        return ""
