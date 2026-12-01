# -*- coding: utf-8 -*-
from typing import Any, Callable, Dict, Optional

from ..agents.subgraphs.research.graph import build_research_subgraph
from .budget_service import BudgetService
from .llm_service import LLMService
from .tool_execution_service import ToolExecutionService, build_langchain_research_tools


class ResearchService:
    """Coordinates execution of the bounded LangGraph Research Agent subgraph."""

    def __init__(
        self,
        llm_service: LLMService,
        tool_executor: ToolExecutionService,
        budget_service: BudgetService,
        cancel_check: Optional[Callable[[], bool]] = None,
        progress_callback: Optional[Callable[[str, int, str], None]] = None,
    ):
        self.llm_service = llm_service
        self.tool_executor = tool_executor
        self.budget_service = budget_service
        self.cancel_check = cancel_check
        self.progress_callback = progress_callback

    def run_research(self, main_state: Dict[str, Any]) -> Dict[str, Any]:
        self.budget_service.reserve_research_run()
        tools = build_langchain_research_tools()
        subgraph = build_research_subgraph(
            llm_service=self.llm_service,
            tool_executor=self.tool_executor,
            budget_service=self.budget_service,
            tools=tools,
            cancel_check=self.cancel_check,
            progress_callback=self.progress_callback,
        )
        recursion_limit = max(12, self.budget_service.budget.max_agent_iterations * 4 + 6)
        template_snapshot = main_state.get("template_snapshot") or {}
        initial_state = {
            "messages": [],
            "website_url": main_state.get("normalized_url") or main_state.get("website_url", ""),
            "allowed_domains": list(main_state.get("allowed_domains") or []),
            "fields_spec": template_snapshot.get("fields") or [],
            "missing_fields": list(main_state.get("missing_fields") or []),
            "discovered_links": list(main_state.get("discovered_links") or []),
            "visited_urls": list(main_state.get("visited_urls") or []),
            "collected_pages": list(main_state.get("collected_pages") or []),
            "iteration_count": 0,
            "new_pages_added": 0,
            "budget_snapshot": self.budget_service.budget.to_dict(),
            "research_stop_reason": "",
        }
        return subgraph.invoke(initial_state, config={"recursion_limit": recursion_limit})
