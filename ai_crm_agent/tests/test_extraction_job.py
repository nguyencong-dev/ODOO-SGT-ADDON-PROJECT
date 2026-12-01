# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.crawler_service import CrawlerService
from ..services.extraction_service import ExtractionService
from ..services.llm_service import LLMService


def _fake_resp(status_code=200, body="", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
    resp.encoding = "utf-8"
    resp.apparent_encoding = "utf-8"
    raw = body.encode("utf-8")
    resp.iter_content = MagicMock(return_value=[raw] if raw else [])
    resp.close = MagicMock()
    return resp


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestExtractionJob(TransactionCase):
    def setUp(self):
        super().setUp()
        self.user_a = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "AI Sales User A",
            "login": "ai_sales_a",
            "email": "a@example.org",
            "group_ids": [(6, 0, [self.env.ref("ai_crm_agent.group_ai_crm_user").id])],
        })
        self.user_b = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "AI Sales User B",
            "login": "ai_sales_b",
            "email": "b@example.org",
            "group_ids": [(6, 0, [self.env.ref("ai_crm_agent.group_ai_crm_user").id])],
        })
        self.manager = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "AI Manager",
            "login": "ai_manager_test",
            "email": "mgr@example.org",
            "group_ids": [(6, 0, [self.env.ref("ai_crm_agent.group_ai_crm_manager").id])],
        })
        self.template = self.env["ai.extraction.template"].create({
            "name": "Job Test Template",
            "code": "job_test_tpl",
            "field_ids": [
                (0, 0, {"key": "company_name", "label": "Company Name", "data_type": "string", "required": True, "research_priority": "high"}),
                (0, 0, {"key": "website", "label": "Website", "data_type": "url", "required": True, "research_priority": "high"}),
                (0, 0, {"key": "email", "label": "Email", "data_type": "email", "required": False, "research_priority": "high"}),
            ],
        })

    def test_start_job_snapshot_isolation_and_config_no_secrets(self):
        self.env["ir.config_parameter"].sudo().set_param("ai_crm_agent.api_key", "sk-secret-do-not-leak")
        Job = self.env["ai.extraction.job"].with_user(self.user_a)

        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            started = Job.action_start("https://acme.com", self.template.id)

        job = Job.browse(started["job_id"])
        self.assertEqual(job.state, "pending")
        self.assertEqual(job.normalized_domain, "acme.com")
        self.assertEqual(len(job.template_snapshot["fields"]), 3)
        # Ensure API key NEVER leaks into configuration_snapshot
        self.assertNotIn("api_key", job.configuration_snapshot)
        self.assertNotIn("sk-secret-do-not-leak", str(job.configuration_snapshot))

        # Scenario 08: Modifying live template must not alter existing job's snapshot
        self.template.with_user(self.manager).write({
            "field_ids": [(0, 0, {"key": "extra_field", "label": "Extra", "data_type": "string"})]
        })
        self.assertEqual(len(job.template_snapshot["fields"]), 3)

    def test_ssrf_url_rejected_before_queueing(self):
        Job = self.env["ai.extraction.job"].with_user(self.user_a)
        with self.assertRaises(ValidationError):
            Job.action_start("http://127.0.0.1/admin", self.template.id)

    def test_client_cannot_forge_protected_fields_or_read_others_jobs(self):
        Job = self.env["ai.extraction.job"].with_user(self.user_a)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            started = Job.action_start("https://acme.com", self.template.id)

        job_a = Job.browse(started["job_id"])
        with self.assertRaises(AccessError):
            job_a.write({"state": "completed", "tool_call_count": 999})

        with self.assertRaises(AccessError):
            self.env["ai.extraction.job"].with_user(self.user_b).browse(job_a.id).get_progress()

        # Manager can view company jobs
        mgr_prog = self.env["ai.extraction.job"].with_user(self.manager).browse(job_a.id).get_progress()
        self.assertEqual(mgr_prog["job_id"], job_a.id)

    def test_cron_execution_review_and_monotonic_progress(self):
        home_html = (
            "<html><head><title>Acme Industrial</title></head>"
            "<body><main>Acme Industrial builds pumps. Email: info@acme.com</main></body></html>"
        )
        session = MagicMock()
        session.get.side_effect = lambda url, **kw: (
            _fake_resp(404, "") if url.endswith("/robots.txt") else _fake_resp(200, home_html)
        )
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        llm_service = LLMService(client=MagicMock())
        llm_service.extract_structured = MagicMock(return_value=(
            {
                "data": {"company_name": "Acme Industrial", "website": "https://acme.com/", "email": "info@acme.com"},
                "evidence": [
                    {"field_key": "company_name", "page_id": 1, "source_url": "https://acme.com/", "quote": "Acme Industrial"},
                    {"field_key": "email", "page_id": 1, "source_url": "https://acme.com/", "quote": "info@acme.com"},
                ],
                "conflicts": [],
            },
            150,
            45,
        ))

        Job = self.env["ai.extraction.job"].with_user(self.user_a)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            started = Job.action_start("https://acme.com", self.template.id)
        job = Job.browse(started["job_id"])

        service = ExtractionService(self.env, crawler=crawler, llm_service=llm_service)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")), \
             patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            job._run_job_execution(extraction_service=service)

        self.assertEqual(job.state, "reviewing")
        self.assertEqual(job.progress, 100)
        self.assertEqual(job.extracted_data["company_name"], "Acme Industrial")
        self.assertEqual(len(job.page_ids), 1)
        self.assertEqual(len(job.source_ids), 2)
        self.assertEqual(job.input_tokens, 150)

        # Human Review edits reviewed_data while preserving extracted_data intact
        review_res = job.action_save_review({
            "company_name": "Acme Industrial JSC",
            "website": "https://acme.com/",
            "email": "sales@acme.com",
        })
        self.assertEqual(job.extracted_data["company_name"], "Acme Industrial")
        self.assertEqual(review_res["reviewed_data"]["company_name"], "Acme Industrial JSC")

    def test_retry_on_transient_error_and_no_retry_on_permanent_error(self):
        Job = self.env["ai.extraction.job"].with_user(self.user_a)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            started = Job.action_start("https://acme.com", self.template.id)
        job = Job.browse(started["job_id"])

        # Transient error (timeout) schedules auto-retry and increments retry_count
        crawler_fail = CrawlerService(rate_limit_delay=0)
        crawler_fail.initial_crawl = MagicMock(side_effect=AICRMError(ErrorCode.CRAWL_TIMEOUT, "Timed out"))
        llm_service = LLMService(client=MagicMock())
        svc_fail = ExtractionService(self.env, crawler=crawler_fail, llm_service=llm_service)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            job._run_job_execution(extraction_service=svc_fail)

        self.assertEqual(job.state, "pending")
        self.assertEqual(job.retry_count, 1)
        self.assertTrue(job.retryable)

        # Permanent error moves straight to failed without retry scheduling
        crawler_perm = CrawlerService(rate_limit_delay=0)
        crawler_perm.initial_crawl = MagicMock(side_effect=AICRMError(ErrorCode.WEBSITE_ACCESS_DENIED, "Forbidden"))
        svc_perm = ExtractionService(self.env, crawler=crawler_perm, llm_service=llm_service)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            job._run_job_execution(extraction_service=svc_perm)

        self.assertEqual(job.state, "failed")
        self.assertFalse(job.retryable)

    def test_cooperative_cancellation_stops_execution(self):
        Job = self.env["ai.extraction.job"].with_user(self.user_a)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("acme.com", "93.184.216.34")):
            started = Job.action_start("https://acme.com", self.template.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({"state": "researching"})
        job.action_cancel()
        self.assertTrue(job.cancel_requested)

        crawler = CrawlerService(rate_limit_delay=0)
        crawler.initial_crawl = MagicMock()
        svc = ExtractionService(self.env, crawler=crawler, llm_service=LLMService(client=MagicMock()))
        job._run_job_execution(extraction_service=svc)

        self.assertEqual(job.state, "cancelled")
        crawler.initial_crawl.assert_not_called()

    def test_stale_running_job_recovery_and_settings_env_var_validation(self):
        from datetime import timedelta
        from odoo import fields

        Job = self.env["ai.extraction.job"].with_user(self.user_a)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("stale.com", "93.184.216.34")):
            started = Job.action_start("https://stale.com", self.template.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({"state": "extracting", "progress": 40})
        old_dt = fields.Datetime.now() - timedelta(minutes=15)
        self.env.flush_all()
        self.env.cr.execute("UPDATE ai_extraction_job SET write_date = %s WHERE id = %s", (old_dt, job.id))
        self.env.invalidate_all()

        self.env["ai.extraction.job"]._recover_stale_running_jobs()
        self.assertEqual(job.state, "failed")
        self.assertEqual(job.error_code, ErrorCode.EXECUTION_TIMEOUT.value)
        self.assertTrue(job.retryable)

        # Prevent pasting API keys into env var name field
        admin = self.env.ref("base.user_admin")
        with self.assertRaises(ValidationError):
            self.env["res.config.settings"].with_user(admin).create({
                "ai_crm_api_key_env_var": "AQ.Ab8RN6-secret-like-key",
            }).execute()
