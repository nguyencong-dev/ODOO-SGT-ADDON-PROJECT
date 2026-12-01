# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from langgraph.graph import END, START, StateGraph

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from .nodes.cleaning_node import make_clean_content_node
from .nodes.extraction_node import make_extract_data_node
from .nodes.finalize_node import make_finalize_result_node
from .nodes.initial_crawl_node import make_initial_crawl_node
from .nodes.normalization_node import make_normalize_data_node
from .nodes.research_node import make_research_agent_node
from .nodes.url_validation_node import make_validate_url_node
from .nodes.validation_node import make_validate_data_node
from .state import MainAgentState

if TYPE_CHECKING:
    from ..services.budget_service import BudgetService
    from ..services.crawler_service import CrawlerService
    from ..services.llm_service import LLMService
    from ..services.research_service import ResearchService
    from ..services.tool_execution_service import ToolExecutionService


def build_main_extraction_graph(
    crawler: CrawlerService,
    llm_service: LLMService,
    budget_service: BudgetService,
    tool_executor: Optional[ToolExecutionService] = None,
    research_service: Optional[ResearchService] = None,
    max_cleaned_content_chars: int = 100000,
    max_context_chars: int = 45000,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    """Build and compile the Main Hybrid Agentic Workflow LangGraph."""
    from ..services.research_service import ResearchService
    from ..services.tool_execution_service import ToolExecutionService

    executor = tool_executor or ToolExecutionService(
        crawler=crawler,
        budget_service=budget_service,
        cancel_check=cancel_check,
    )
    research_svc = research_service or ResearchService(
        llm_service=llm_service,
        tool_executor=executor,
        budget_service=budget_service,
        cancel_check=cancel_check,
        progress_callback=progress_callback,
    )

    def route_after_url_check(state: Dict[str, Any]) -> str:
        return "initial_crawl" if state.get("url_valid") else "finalize_result"

    def route_after_validation(state: Dict[str, Any]) -> str:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if not state.get("enable_research_agent", True):
            return "finalize_result"
        missing_fields = state.get("missing_fields") or []
        if not missing_fields:
            return "finalize_result"
        if state.get("last_research_no_progress"):
            return "finalize_result"
        if not budget_service.can_run_research():
            return "finalize_result"
        return "research_agent"

    graph = StateGraph(MainAgentState)
    graph.add_node(
        "validate_url",
        make_validate_url_node(budget_service, cancel_check=cancel_check, progress_callback=progress_callback),
    )
    graph.add_node(
        "initial_crawl",
        make_initial_crawl_node(crawler, budget_service, cancel_check=cancel_check, progress_callback=progress_callback),
    )
    graph.add_node(
        "clean_content",
        make_clean_content_node(
            max_cleaned_content_chars=max_cleaned_content_chars,
            cancel_check=cancel_check,
            progress_callback=progress_callback,
        ),
    )
    graph.add_node(
        "extract_data",
        make_extract_data_node(
            llm_service=llm_service,
            budget_service=budget_service,
            cancel_check=cancel_check,
            progress_callback=progress_callback,
            max_context_chars=max_context_chars,
        ),
    )
    graph.add_node(
        "normalize_data",
        make_normalize_data_node(cancel_check=cancel_check, progress_callback=progress_callback),
    )
    graph.add_node(
        "validate_data",
        make_validate_data_node(cancel_check=cancel_check, progress_callback=progress_callback),
    )
    graph.add_node(
        "research_agent",
        make_research_agent_node(
            research_service=research_svc,
            budget_service=budget_service,
            cancel_check=cancel_check,
            progress_callback=progress_callback,
        ),
    )
    graph.add_node(
        "finalize_result",
        make_finalize_result_node(budget_service=budget_service, progress_callback=progress_callback),
    )

    graph.add_edge(START, "validate_url")
    graph.add_conditional_edges(
        "validate_url",
        route_after_url_check,
        {
            "initial_crawl": "initial_crawl",
            "finalize_result": "finalize_result",
        },
    )
    graph.add_edge("initial_crawl", "clean_content")
    graph.add_edge("clean_content", "extract_data")
    graph.add_edge("extract_data", "normalize_data")
    graph.add_edge("normalize_data", "validate_data")
    graph.add_conditional_edges(
        "validate_data",
        route_after_validation,
        {
            "research_agent": "research_agent",
            "finalize_result": "finalize_result",
        },
    )
    graph.add_edge("research_agent", "extract_data")
    graph.add_edge("finalize_result", END)

    return graph.compile()
