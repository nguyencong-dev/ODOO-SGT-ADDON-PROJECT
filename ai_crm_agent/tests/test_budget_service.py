# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase, tagged

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.budget_service import BudgetService


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestBudgetService(TransactionCase):
    def test_budget_limits_and_shared_tracking(self):
        budget = BudgetService.from_config({
            "max_crawl_pages": 2,
            "max_tool_calls": 2,
            "max_agent_iterations": 2,
            "max_research_runs": 1,
            "max_llm_requests": 3,
            "max_input_tokens": 100,
            "max_output_tokens": 50,
            "max_job_duration": 60,
        })
        budget.reserve_crawl(2)
        self.assertFalse(budget.can_crawl(1))
        with self.assertRaises(AICRMError) as ctx:
            budget.reserve_crawl(1)
        self.assertEqual(ctx.exception.error_code, ErrorCode.TOOL_LIMIT_EXCEEDED.value)

        budget.reserve_tool_call()
        budget.reserve_tool_call()
        with self.assertRaises(AICRMError):
            budget.reserve_tool_call()

        budget.record_llm_usage(120, 10)
        self.assertFalse(budget.can_call_llm())
        self.assertEqual(budget.exhausted_reason(), "input_token_limit")
