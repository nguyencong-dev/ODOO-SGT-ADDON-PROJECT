# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage
from odoo.tests.common import TransactionCase, tagged

from ..agents.graph import build_main_extraction_graph
from ..exceptions.extraction_exceptions import ErrorCode
from ..services.budget_service import BudgetService
from ..services.crawler_service import CrawlerService
from ..services.llm_service import LLMService
from ..services.schema_service import SchemaService


def _fake_http_response(status_code=200, body="", headers=None):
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
class TestAgentWorkflow(TransactionCase):
    def setUp(self):
        super().setUp()
        self.fields_spec = [
            {"key": "company_name", "label": "Company Name", "data_type": "string", "required": True, "research_priority": "high", "active": True},
            {"key": "website", "label": "Website", "data_type": "url", "required": True, "research_priority": "high", "active": True},
            {"key": "email", "label": "Email", "data_type": "email", "required": False, "research_priority": "high", "active": True},
        ]
        self.template_snapshot = {
            "template_id": 1,
            "name": "Test Template",
            "code": "test_tpl",
            "fields": self.fields_spec,
        }
        self.schema = SchemaService.generate_json_schema(self.fields_spec)

    def _initial_state(self, url="https://example.com", **overrides):
        state = {
            "job_id": 101,
            "website_url": url,
            "template_snapshot": self.template_snapshot,
            "extraction_schema": self.schema,
            "enable_research_agent": True,
            "initial_crawl_pages": 1,
            "max_crawl_depth": 2,
        }
        state.update(overrides)
        return state

    def test_simple_website_skips_research_subgraph(self):
        home_html = (
            "<html><head><title>Simple Corp</title></head>"
            "<body><main>Simple Corp welcomes you. Contact: hello@simplecorp.com</main></body></html>"
        )
        session = MagicMock()
        session.get.side_effect = lambda url, **kw: (
            _fake_http_response(404, "") if url.endswith("/robots.txt") else _fake_http_response(200, home_html)
        )
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        budget = BudgetService.from_config({"max_crawl_pages": 5, "max_research_runs": 2})

        llm_service = LLMService(client=MagicMock())
        llm_service.extract_structured = MagicMock(return_value=(
            {
                "data": {"company_name": "Simple Corp", "website": "https://simplecorp.com/", "email": "hello@simplecorp.com"},
                "evidence": [
                    {"field_key": "company_name", "page_id": 1, "source_url": "https://simplecorp.com/", "quote": "Simple Corp"},
                    {"field_key": "email", "page_id": 1, "source_url": "https://simplecorp.com/", "quote": "hello@simplecorp.com"},
                ],
                "conflicts": [],
            },
            200,
            60,
        ))
        llm_service.invoke_with_tools = MagicMock()

        graph = build_main_extraction_graph(crawler=crawler, llm_service=llm_service, budget_service=budget)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("simplecorp.com", "93.184.216.34")), \
             patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("simplecorp.com", "93.184.216.34")):
            out = graph.invoke(self._initial_state(url="https://simplecorp.com"))

        self.assertTrue(out["url_valid"])
        self.assertEqual(out["extracted_data"]["company_name"], "Simple Corp")
        self.assertEqual(out["extracted_data"]["email"], "hello@simplecorp.com")
        self.assertEqual(budget.budget.research_run_count, 0)
        llm_service.invoke_with_tools.assert_not_called()

    def test_missing_email_triggers_research_and_reextraction_with_shared_budget(self):
        home_html = (
            "<html><head><title>NeedInfo Co</title></head>"
            "<body><main>NeedInfo Co builds automation.</main>"
            "<nav><a href='/contact'>Contact Us</a></nav></body></html>"
        )
        contact_html = (
            "<html><head><title>Contact NeedInfo</title></head>"
            "<body><main>Reach support@needinfo.com for quotes.</main></body></html>"
        )

        def fake_get(url, **kw):
            if url.endswith("/robots.txt"):
                return _fake_http_response(404, "")
            if url.endswith("/contact"):
                return _fake_http_response(200, contact_html)
            return _fake_http_response(200, home_html)

        session = MagicMock()
        session.get.side_effect = fake_get
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        budget = BudgetService.from_config({
            "max_crawl_pages": 5,
            "max_tool_calls": 5,
            "max_agent_iterations": 3,
            "max_research_runs": 2,
            "max_llm_requests": 8,
        })

        llm_service = LLMService(client=MagicMock())
        # Pass 1 extracts company_name but no email; Pass 2 extracts email from newly fetched /contact page
        llm_service.extract_structured = MagicMock(side_effect=[
            (
                {
                    "data": {"company_name": "NeedInfo Co", "website": "https://needinfo.com/", "email": None},
                    "evidence": [
                        {"field_key": "company_name", "page_id": 1, "source_url": "https://needinfo.com/", "quote": "NeedInfo Co"},
                    ],
                    "conflicts": [],
                },
                180,
                50,
            ),
            (
                {
                    "data": {"company_name": None, "website": None, "email": "support@needinfo.com"},
                    "evidence": [
                        {"field_key": "email", "page_id": 2, "source_url": "https://needinfo.com/contact", "quote": "support@needinfo.com"},
                    ],
                    "conflicts": [],
                },
                120,
                40,
            ),
        ])
        llm_service.invoke_with_tools = MagicMock(side_effect=[
            (AIMessage(content="", tool_calls=[{"id": "t1", "name": "fetch_page", "args": {"link_id": "lnk_1"}}]), 90, 20),
            (AIMessage(content="Fetched contact page.", tool_calls=[]), 70, 15),
        ])

        graph = build_main_extraction_graph(crawler=crawler, llm_service=llm_service, budget_service=budget)
        with patch("odoo.addons.ai_crm_agent.agents.nodes.url_validation_node.validate_and_pin_url", return_value=("needinfo.com", "93.184.216.34")), \
             patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("needinfo.com", "93.184.216.34")):
            out = graph.invoke(self._initial_state(url="https://needinfo.com", initial_crawl_pages=1))

        self.assertEqual(out["extracted_data"]["company_name"], "NeedInfo Co")
        self.assertEqual(out["extracted_data"]["email"], "support@needinfo.com")
        self.assertEqual(out["extraction_attempt_count"], 2)
        self.assertEqual(budget.budget.research_run_count, 1)
        self.assertEqual(budget.budget.crawl_page_count, 2)
        self.assertEqual(budget.budget.input_tokens, 460)
        self.assertEqual(budget.budget.output_tokens, 125)
        self.assertEqual(out["missing_fields"], [])

    def test_blocked_ssrf_url_routes_to_failed_without_crawling(self):
        crawler = CrawlerService(rate_limit_delay=0)
        crawler.initial_crawl = MagicMock()
        budget = BudgetService.from_config({})
        llm_service = LLMService(client=MagicMock())

        graph = build_main_extraction_graph(crawler=crawler, llm_service=llm_service, budget_service=budget)
        out = graph.invoke(self._initial_state(url="http://127.0.0.1/admin"))

        self.assertFalse(out["url_valid"])
        self.assertEqual(out["stop_reason"], ErrorCode.BLOCKED_URL.value)
        crawler.initial_crawl.assert_not_called()
