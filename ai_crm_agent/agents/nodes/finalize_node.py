# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

if TYPE_CHECKING:
    from ...services.budget_service import BudgetService


def make_finalize_result_node(
    budget_service: BudgetService,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def finalize_result(state: Dict[str, Any]) -> Dict[str, Any]:
        if state.get("url_valid") is False:
            return {
                "resource_budget": budget_service.budget.to_dict(),
                "stop_reason": state.get("stop_reason") or "INVALID_URL",
            }

        if progress_callback:
            progress_callback("validating", 95, "Finalizing extracted company profile")

        stop_reason = (
            state.get("stop_reason")
            or budget_service.exhausted_reason()
            or state.get("last_research_stop_reason")
            or "completed"
        )
        return {
            "crawl_page_count": budget_service.budget.crawl_page_count,
            "tool_call_count": budget_service.budget.tool_call_count,
            "agent_iteration_count": budget_service.budget.agent_iteration_count,
            "input_tokens": budget_service.budget.input_tokens,
            "output_tokens": budget_service.budget.output_tokens,
            "resource_budget": budget_service.budget.to_dict(),
            "stop_reason": stop_reason,
        }

    return finalize_result
