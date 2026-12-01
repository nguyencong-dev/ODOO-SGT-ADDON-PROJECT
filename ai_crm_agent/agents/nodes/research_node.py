# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode

if TYPE_CHECKING:
    from ...services.budget_service import BudgetService
    from ...services.research_service import ResearchService


def make_research_agent_node(
    research_service: ResearchService,
    budget_service: BudgetService,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def research_agent(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("researching", 60, "Starting Research Agent to fill missing fields")

        research_out = research_service.run_research(state)
        new_pages = int(research_out.get("new_pages_added") or 0)
        research_reason = research_out.get("research_stop_reason") or ""
        no_progress = new_pages == 0 and research_reason in (
            "sufficient_information_or_no_action",
            "completed",
        )
        exhausted = budget_service.exhausted_reason()

        return {
            "discovered_links": research_out.get("discovered_links", state.get("discovered_links", [])),
            "visited_urls": research_out.get("visited_urls", state.get("visited_urls", [])),
            "collected_pages": research_out.get("collected_pages", state.get("collected_pages", [])),
            "crawl_page_count": budget_service.budget.crawl_page_count,
            "tool_call_count": budget_service.budget.tool_call_count,
            "agent_iteration_count": budget_service.budget.agent_iteration_count,
            "input_tokens": budget_service.budget.input_tokens,
            "output_tokens": budget_service.budget.output_tokens,
            "resource_budget": budget_service.budget.to_dict(),
            "last_research_stop_reason": research_reason,
            "last_research_new_pages": new_pages,
            "last_research_no_progress": no_progress,
            "stop_reason": exhausted or state.get("stop_reason") or "",
        }

    return research_agent
