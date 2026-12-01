# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

from odoo.tests.common import TransactionCase, tagged

from ..exceptions.extraction_exceptions import ErrorCode
from ..services.budget_service import BudgetService
from ..services.crawler_service import CrawlerService
from ..services.tool_execution_service import ToolExecutionService


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestToolExecution(TransactionCase):
    def setUp(self):
        super().setUp()
        self.budget = BudgetService.from_config({"max_crawl_pages": 5, "max_tool_calls": 5})
        self.crawler = CrawlerService(rate_limit_delay=0)
        self.executor = ToolExecutionService(self.crawler, self.budget)
        self.state_ctx = {
            "website_url": "https://example.com/",
            "allowed_domains": ["example.com"],
            "visited_urls": ["https://example.com/"],
            "discovered_links": [
                {
                    "link_id": "lnk_1",
                    "url": "https://example.com/contact",
                    "anchor_text": "Contact",
                    "page_type": "contact",
                    "priority": 100,
                }
            ],
            "collected_pages": [
                {
                    "page_id": 1,
                    "normalized_url": "https://example.com/",
                    "page_title": "Home",
                    "cleaned_content": "Example Corp email: info@example.com phone: +84 28 3999 8888",
                    "metadata": {"title": "Home"},
                    "structured_data": [{"@type": "Organization", "name": "Example Corp"}],
                    "discovered_links": [
                        {"link_id": "lnk_1", "url": "https://example.com/contact"}
                    ],
                }
            ],
        }

    def test_reject_disallowed_tool_and_invalid_args(self):
        res = self.executor.execute_tool_call("execute_sql", {"query": "SELECT 1"}, self.state_ctx)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], ErrorCode.INVALID_TOOL_CALL.value)

        res2 = self.executor.execute_tool_call("extract_metadata", {"page_id": "not_an_int"}, self.state_ctx)
        self.assertFalse(res2["ok"])
        self.assertEqual(res2["error_code"], ErrorCode.INVALID_TOOL_CALL.value)

    def test_discover_links_and_extract_contact_info(self):
        res = self.executor.execute_tool_call("discover_links", {"keywords": ["contact"]}, self.state_ctx)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["result"]["links"]), 1)
        self.assertEqual(res["result"]["links"][0]["link_id"], "lnk_1")

        res2 = self.executor.execute_tool_call("extract_contact_info", {"page_id": 1}, self.state_ctx)
        self.assertTrue(res2["ok"])
        self.assertIn("+84 28 3999 8888", res2["result"]["phones"])

    def test_fetch_page_blocks_external_scope_and_skips_visited(self):
        res_ext = self.executor.execute_tool_call(
            "fetch_page", {"url": "https://evil.com/secret"}, self.state_ctx
        )
        self.assertFalse(res_ext["ok"])
        self.assertEqual(res_ext["error_code"], ErrorCode.BLOCKED_URL.value)

        res_dup = self.executor.execute_tool_call(
            "fetch_page", {"url": "https://example.com/"}, self.state_ctx
        )
        self.assertTrue(res_dup["ok"])
        self.assertTrue(res_dup["result"]["already_visited"])
