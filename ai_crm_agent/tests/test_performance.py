# -*- coding: utf-8 -*-
import time
from unittest.mock import MagicMock, patch

import requests
from odoo.tests.common import TransactionCase, tagged

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.budget_service import BudgetService, ResourceBudget
from ..services.crawler_service import CrawlerService
from ..services.tool_execution_service import ToolExecutionService


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestPerformanceAndScale(TransactionCase):
    def setUp(self):
        super().setUp()
        self.user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Perf AI User",
            "login": "perf_ai_user",
            "email": "perf@company.test",
            "group_ids": [(6, 0, [
                self.env.ref("sales_team.group_sale_salesman").id,
                self.env.ref("ai_crm_agent.group_ai_crm_user").id,
            ])],
        })
        self.template = self.env.ref("ai_crm_agent.template_general_company")

    def test_queue_concurrency_cap_and_backlog_retrigger(self):
        self.env["ir.config_parameter"].sudo().set_param("ai_crm_agent.max_concurrent_jobs", "2")
        Job = self.env["ai.extraction.job"].with_user(self.user)

        created_ids = []
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("perf-co.com", "93.184.216.34")):
            for idx in range(4):
                res = Job.action_start(f"https://perf-co{idx}.com", self.template.id)
                created_ids.append(res["job_id"])

        dispatched_ids = []

        def _fake_exec(job_rec):
            dispatched_ids.append(job_rec.id)
            job_rec.with_context(ai_crm_internal_write=True).write({"state": "reviewing", "progress": 100})

        with patch.object(type(Job), "_run_job_execution", autospec=True, side_effect=_fake_exec):
            with patch.object(type(Job), "_trigger_background_queue") as mock_trigger:
                Job._cron_process_extraction_jobs(batch_limit=10)

        self.assertEqual(len(dispatched_ids), 2)
        self.assertEqual(set(dispatched_ids), set(created_ids[:2]))
        mock_trigger.assert_called_once()
        remaining = Job.browse(created_ids[2:])
        self.assertTrue(all(rec.state == "pending" for rec in remaining))

    def test_large_html_truncation_and_oversized_response_guard(self):
        crawler = CrawlerService(
            max_cleaned_content_chars=2500,
            max_response_size_bytes=4096,
            rate_limit_delay=0,
        )
        big_paragraph = "<p>" + ("Enterprise chemical manufacturing solutions. " * 2500) + "</p>"
        big_html = f"<html><head><title>BigCo</title></head><body><main>{big_paragraph}</main></body></html>"

        t0 = time.monotonic()
        page = crawler.parse_html(
            html_body=big_html,
            page_url="https://bigco.example/",
            allowed_domains={"bigco.example"},
            page_id=1,
            crawl_depth=0,
            http_status=200,
        )
        elapsed = time.monotonic() - t0
        self.assertLessEqual(len(page.cleaned_content), 2500)
        self.assertLess(elapsed, 2.0)

        oversized_resp = MagicMock()
        oversized_resp.status_code = 200
        oversized_resp.headers = {"Content-Type": "text/html"}
        oversized_resp.encoding = "utf-8"
        oversized_resp.apparent_encoding = "utf-8"
        oversized_resp.iter_content = MagicMock(return_value=[b"A" * 3000, b"B" * 3000])
        oversized_resp.close = MagicMock()
        session = MagicMock()
        session.get.return_value = oversized_resp
        strict_crawler = CrawlerService(
            max_response_size_bytes=4096,
            rate_limit_delay=0,
            session=session,
        )
        with patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("bigco.example", "93.184.216.34")):
            with patch("odoo.addons.ai_crm_agent.services.crawler_service.pinned_dns_context"):
                with self.assertRaises(AICRMError) as ctx:
                    strict_crawler._safe_http_get("https://bigco.example/", {"bigco.example"})
        self.assertEqual(ctx.exception.error_code, ErrorCode.CONTENT_TOO_LARGE)

    def test_slow_website_timeout_and_job_deadline_budget(self):
        session = MagicMock()
        session.get.side_effect = requests.Timeout("Read timed out")
        crawler = CrawlerService(connect_timeout=1, read_timeout=1, rate_limit_delay=0, session=session)

        with patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("slow.example", "93.184.216.34")):
            with patch("odoo.addons.ai_crm_agent.services.crawler_service.pinned_dns_context"):
                with self.assertRaises(AICRMError) as ctx:
                    crawler._safe_http_get("https://slow.example/", {"slow.example"})
        self.assertEqual(ctx.exception.error_code, ErrorCode.CRAWL_TIMEOUT)

        expired_budget = BudgetService(
            ResourceBudget(max_job_duration=10, started_monotonic=time.monotonic() - 15.0)
        )
        self.assertTrue(expired_budget.is_deadline_exceeded())
        self.assertFalse(expired_budget.can_run_research())
        self.assertEqual(expired_budget.exhausted_reason(), "execution_timeout")
        with self.assertRaises(AICRMError) as bctx:
            expired_budget.reserve_llm_request()
        self.assertEqual(bctx.exception.error_code, ErrorCode.EXECUTION_TIMEOUT)

    def test_repeated_tool_calls_skip_crawl_budget_and_token_accounting(self):
        budget = BudgetService.from_config({
            "max_crawl_pages": 3,
            "max_tool_calls": 10,
            "max_input_tokens": 50000,
            "max_output_tokens": 8000,
        })
        crawler = CrawlerService(rate_limit_delay=0)
        executor = ToolExecutionService(crawler, budget)
        state_ctx = {
            "website_url": "https://repeat.example/",
            "allowed_domains": ["repeat.example"],
            "visited_urls": ["https://repeat.example/"],
            "discovered_links": [],
            "collected_pages": [],
        }

        for _ in range(3):
            res = executor.execute_tool_call("fetch_page", {"url": "https://repeat.example/"}, state_ctx)
            self.assertTrue(res["ok"])
            self.assertTrue(res["result"]["already_visited"])

        self.assertEqual(budget.budget.crawl_page_count, 0)
        self.assertEqual(budget.budget.tool_call_count, 3)

        budget.record_llm_usage(1200, 350)
        budget.record_llm_usage(800, 150)
        self.assertEqual(budget.budget.input_tokens, 2000)
        self.assertEqual(budget.budget.output_tokens, 500)

    def test_dynamic_spa_detection_and_graceful_fallback(self):
        spa_html = "<html><head><title>SPA</title></head><body><div id='root'></div><script type='module' src='/app.js'></script></body></html>"
        rendered_html = "<html><head><title>SPA Co</title></head><body><main><h1>SPA Co Ltd</h1><p>Email: contact@spaco.com Phone: +84 28 3888 7777</p></main></body></html>"

        crawler = CrawlerService(enable_dynamic_crawling=True, rate_limit_delay=0)
        self.assertTrue(crawler._looks_like_thin_spa_html(spa_html))
        self.assertFalse(crawler._looks_like_thin_spa_html(rendered_html))

        def _fake_get(url, **_kwargs):
            r = MagicMock()
            r.status_code = 404 if url.endswith("/robots.txt") else 200
            r.headers = {"Content-Type": "text/html"}
            r.encoding = "utf-8"
            r.apparent_encoding = "utf-8"
            raw = b"" if url.endswith("/robots.txt") else spa_html.encode("utf-8")
            r.iter_content = MagicMock(return_value=[raw] if raw else [])
            r.close = MagicMock()
            return r

        crawler.session = MagicMock()
        crawler.session.get.side_effect = _fake_get

        with patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("spaco.com", "93.184.216.34")):
            with patch("odoo.addons.ai_crm_agent.services.crawler_service.pinned_dns_context"):
                with patch.object(crawler, "_render_dynamic_html", return_value=rendered_html) as mock_dyn:
                    page = crawler.fetch_page("https://spaco.com/", {"spaco.com"}, page_id=1)
        mock_dyn.assert_called_once()
        self.assertIn("contact@spaco.com", page.cleaned_content)

        # Without playwright installed, _render_dynamic_html falls back cleanly to None
        with patch.dict("sys.modules", {"playwright": None, "playwright.sync_api": None}):
            self.assertIsNone(crawler._render_dynamic_html("https://spaco.com/", {"spaco.com"}))

    def test_default_crm_type_opportunity_and_website_utm_source(self):
        self.env["ir.config_parameter"].sudo().set_param("ai_crm_agent.default_crm_type", "opportunity")
        Job = self.env["ai.extraction.job"].with_user(self.user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("oppco.vn", "93.184.216.34")):
            started = Job.action_start("https://oppco.vn", self.template.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "progress": 100,
            "extracted_data": {
                "company_name": "OppCo Vietnam",
                "website": "https://oppco.vn/",
                "email": "hi@oppco.vn",
            },
        })
        res = job.action_create_lead()
        lead = self.env["crm.lead"].browse(res["lead_id"])
        self.assertEqual(lead.type, "opportunity")
        website_src = self.env["utm.source"].search([("name", "=ilike", "Website")], limit=1)
        if website_src:
            self.assertEqual(lead.source_id.id, website_src.id)
