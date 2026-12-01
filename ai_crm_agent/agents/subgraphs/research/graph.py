# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, List, Optional

from langgraph.graph import END, START, StateGraph

from .nodes import make_research_nodes
from .routing import make_research_routers
from .state import ResearchAgentState

if TYPE_CHECKING:
    from ....services.budget_service import BudgetService
    from ....services.llm_service import LLMService
    from ....services.tool_execution_service import ToolExecutionService


def build_research_subgraph(
    llm_service: LLMService,
    tool_executor: ToolExecutionService,
    budget_service: BudgetService,
    tools: List[Any],
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    nodes = make_research_nodes(
        llm_service=llm_service,
        tool_executor=tool_executor,
        budget_service=budget_service,
        tools=tools,
        cancel_check=cancel_check,
        progress_callback=progress_callback,
    )
    route_after_agent, route_after_tools = make_research_routers(
        budget_service=budget_service,
        cancel_check=cancel_check,
    )

    graph = StateGraph(ResearchAgentState)
    graph.add_node("analyze_missing_info", nodes["analyze_missing_info"])
    graph.add_node("llm_research_agent", nodes["llm_research_agent"])
    graph.add_node("execute_approved_tools", nodes["execute_approved_tools"])
    graph.add_node("finalize_research", nodes["finalize_research"])

    graph.add_edge(START, "analyze_missing_info")
    graph.add_edge("analyze_missing_info", "llm_research_agent")
    graph.add_conditional_edges(
        "llm_research_agent",
        route_after_agent,
        {
            "execute_approved_tools": "execute_approved_tools",
            "finalize_research": "finalize_research",
        },
    )
    graph.add_conditional_edges(
        "execute_approved_tools",
        route_after_tools,
        {
            "llm_research_agent": "llm_research_agent",
            "finalize_research": "finalize_research",
        },
    )
    graph.add_edge("finalize_research", END)
    return graph.compile()
