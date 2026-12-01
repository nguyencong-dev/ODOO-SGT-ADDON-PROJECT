# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

if TYPE_CHECKING:
    from ....services.budget_service import BudgetService


def make_research_routers(
    budget_service: BudgetService,
    cancel_check: Optional[Callable[[], bool]] = None,
):
    def route_after_agent(state: Dict[str, Any]) -> str:
        if cancel_check and cancel_check():
            return "finalize_research"
        if state.get("research_stop_reason"):
            return "finalize_research"
        messages = state.get("messages") or []
        last_msg = messages[-1] if messages else None
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        if not tool_calls:
            return "finalize_research"
        if not budget_service.can_call_tool():
            return "finalize_research"
        return "execute_approved_tools"

    def route_after_tools(state: Dict[str, Any]) -> str:
        if cancel_check and cancel_check():
            return "finalize_research"
        if state.get("research_stop_reason"):
            return "finalize_research"
        if not budget_service.can_run_iteration() or not budget_service.can_call_llm():
            return "finalize_research"
        return "llm_research_agent"

    return route_after_agent, route_after_tools
