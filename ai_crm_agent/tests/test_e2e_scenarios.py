# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage
from odoo.tests.common import TransactionCase, tagged

from ..services.crawler_service import CrawlerService
from ..services.extraction_service import ExtractionService
from ..services.llm_service import LLMService


def _resp(status_code=200, body=""):
    r = MagicMock()
    r.status_code = status_code
    r.headers = {"Content-Type": "text/html; charset=utf-8"}
    r.encoding = "utf-8"
    r.apparent_encoding = "utf-8"
    raw = body.encode("utf-8")
    r.iter_content = MagicMock(return_value=[raw] if raw else [])
    r.close = MagicMock()
    return r


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestE2EScenarios(TransactionCase):
    def setUp(self):
        super().setUp()
        self.sales_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "E2E Salesperson",
            "login": "e2e_sales_user",
            "email": "e2e@company.test",
            "group_ids": [(6, 0, [
                self.env.ref("sales_team.group_sale_salesman").id,
                self.env.ref("ai_crm_agent.group_ai_crm_user").id,
            ])],
        })
        self.tpl = self.env["ai.extraction.template"].create({
            "name": "E2E Compact Template",
            "code": "e2e_compact_tpl",
            "field_ids": [
                (0, 0, {
                    "key": "company_name",
                    "label": "Company Name",
                    "data_type": "string",
                    "required": True,
                    "research_priority": "high",
                    "target_field_id": self.env["ir.model.fields"].search([("model", "=", "crm.lead"), ("name", "=", "partner_name")], limit=1).id,
                }),
                (0, 0, {
                    "key": "website",
                    "label": "Website",
                    "data_type": "url",
                    "required": True,
                    "research_priority": "high",
                    "target_field_id": self.env["ir.model.fields"].search([("model", "=", "crm.lead"), ("name", "=", "website")], limit=1).id,
                }),
                (0, 0, {
                    "key": "email",
                    "label": "Email",
                    "data_type": "email",
                    "required": False,
                    "research_priority": "high",
                    "target_field_id": self.env["ir.model.fields"].search([("model", "=", "crm.lead"), ("name", "=", "email_from")], limit=1).id,
                }),
            ],
        })

    def test_scenario_02_missing_info_research_then_review_and_lead(self):
        home_html = "<html><head><title>Omega Systems</title></head><body><main>Omega Systems builds robotics.</main><nav><a href='/contact'>Contact</a></nav></body></html>"
        contact_html = "<html><head><title>Contact Omega</title></head><body><main>Contact: hello@omegasys.com</main></body></html>"

        session = MagicMock()
        session.get.side_effect = lambda url, **kw: (
            _resp(404, "") if url.endswith("/robots.txt")
            else (_resp(200, contact_html) if url.endswith("/contact") else _resp(200, home_html))
        )
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        llm_service = LLMService(client=MagicMock())
        llm_service.extract_structured = MagicMock(side_effect=[
            (
                {
                    "data": {"company_name": "Omega Systems", "website": "https://omegasys.com/", "email": None},
                    "evidence": [{"field_key": "company_name", "page_id": 1, "source_url": "https://omegasys.com/", "quote": "Omega Systems"}],
                    "conflicts": [],
                },
                140,
                40,
            ),
            (
                {
                    "data": {"company_name": None, "website": None, "email": "hello@omegasys.com"},
                    "evidence": [{"field_key": "email", "page_id": 2, "source_url": "https://omegasys.com/contact", "quote": "hello@omegasys.com"}],
                    "conflicts": [],
                },
                110,
                30,
            ),
        ])
        llm_service.invoke_with_tools = MagicMock(side_effect=[
            (AIMessage(content="", tool_calls=[{"id": "d1", "name": "discover_links", "args": {"keywords": ["contact"]}}]), 60, 15),
            (AIMessage(content="", tool_calls=[{"id": "f1", "name": "fetch_page", "args": {"link_id": "lnk_1"}}]), 70, 20),
            (AIMessage(content="Contact email found on contact page.", tool_calls=[]), 50, 10),
        ])

        self.env["ir.config_parameter"].sudo().set_param("ai_crm_agent.initial_crawl_pages", "1")
        Job = self.env["ai.extraction.job"].with_user(self.sales_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("omegasys.com", "93.184.216.34")):
            started = Job.action_start("https://omegasys.com", self.tpl.id)

        job = Job.browse(started["job_id"])
        svc = ExtractionService(self.env, crawler=crawler, llm_service=llm_service)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("omegasys.com", "93.184.216.34")), \
             patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("omegasys.com", "93.184.216.34")):
            job._run_job_execution(extraction_service=svc)

        self.assertEqual(job.state, "reviewing")
        self.assertEqual(job.crawl_page_count, 2)
        self.assertEqual(job.tool_call_count, 2)
        self.assertEqual(job.extracted_data["email"], "hello@omegasys.com")

        lead_res = job.action_create_lead()
        self.assertTrue(lead_res["created"])
        lead = self.env["crm.lead"].browse(lead_res["lead_id"])
        self.assertEqual(lead.email_from, "hello@omegasys.com")
        self.assertEqual(job.state, "completed")

        metrics = Job.get_dashboard_metrics()
        self.assertGreaterEqual(metrics["total_jobs"], 1)
        self.assertGreaterEqual(metrics["created_leads"], 1)

    def test_scenario_03_budget_exhausted_returns_partial_data_for_human_completion(self):
        home_html = "<html><head><title>Minimal Co</title></head><body><main>Minimal Co website under construction.</main></body></html>"
        session = MagicMock()
        session.get.side_effect = lambda url, **kw: _resp(404, "") if url.endswith("/robots.txt") else _resp(200, home_html)
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        llm_service = LLMService(client=MagicMock())
        llm_service.extract_structured = MagicMock(return_value=(
            {
                "data": {"company_name": None, "website": "https://minimal.co/", "email": None},
                "evidence": [],
                "conflicts": [],
            },
            100,
            25,
        ))
        # Set tiny tool/research budget so research stops gracefully with partial result
        self.env["ir.config_parameter"].sudo().set_param("ai_crm_agent.max_tool_calls", "0")
        Job = self.env["ai.extraction.job"].with_user(self.sales_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("minimal.co", "93.184.216.34")):
            started = Job.action_start("https://minimal.co", self.tpl.id)
        job = Job.browse(started["job_id"])

        svc = ExtractionService(self.env, crawler=crawler, llm_service=llm_service)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("minimal.co", "93.184.216.34")), \
             patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("minimal.co", "93.184.216.34")):
            job._run_job_execution(extraction_service=svc)

        # Budget exhaustion returns partial result to reviewing state (not job failure!)
        self.assertEqual(job.state, "reviewing")
        # User manually fills missing required company_name in Human Review then creates Lead
        job.action_save_review({"company_name": "Minimal Co Ltd", "website": "https://minimal.co/", "email": None})
        created = job.action_create_lead()
        self.assertTrue(created["created"])

    def test_scenario_10_cancellation_mid_research_stops_cleanly(self):
        home_html = "<html><head><title>Cancel Co</title></head><body><main>Cancel Co</main><nav><a href='/about'>About</a></nav></body></html>"
        session = MagicMock()
        session.get.side_effect = lambda url, **kw: _resp(404, "") if url.endswith("/robots.txt") else _resp(200, home_html)
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        llm_service = LLMService(client=MagicMock())

        Job = self.env["ai.extraction.job"].with_user(self.sales_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("cancelco.com", "93.184.216.34")):
            started = Job.action_start("https://cancelco.com", self.tpl.id)
        job = Job.browse(started["job_id"])

        def extract_then_cancel(*args, **kwargs):
            # Simulate user requesting cancel right while extraction finished and before research
            job.with_context(ai_crm_internal_write=True).write({"cancel_requested": True})
            return (
                {"data": {"company_name": "Cancel Co", "website": "https://cancelco.com/", "email": None}, "evidence": [], "conflicts": []},
                80,
                20,
            )

        llm_service.extract_structured = MagicMock(side_effect=extract_then_cancel)
        llm_service.invoke_with_tools = MagicMock()
        svc = ExtractionService(self.env, crawler=crawler, llm_service=llm_service)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("cancelco.com", "93.184.216.34")), \
             patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("cancelco.com", "93.184.216.34")):
            job._run_job_execution(extraction_service=svc)

        self.assertEqual(job.state, "cancelled")
        self.assertFalse(job.lead_id)
        llm_service.invoke_with_tools.assert_not_called()

    def test_assets_bundle_includes_ai_crm_agent_components_without_errors(self):
        assets = self.env["ir.qweb"]._get_asset_content("web.assets_backend")[0]
        joined = " ".join(str(item.get("url") or "") for item in assets if isinstance(item, dict))
        self.assertIn("ai_crm_agent/static/src/components/lead_generator/lead_generator.js", joined)
        self.assertIn("ai_crm_agent/static/src/components/dashboard/ai_crm_dashboard.js", joined)
        self.assertIn("ai_crm_agent/static/src/scss/ai_crm_agent.scss", joined)
