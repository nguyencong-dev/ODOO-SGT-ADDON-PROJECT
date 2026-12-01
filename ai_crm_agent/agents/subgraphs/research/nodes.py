# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from ....exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...prompts.research_prompt import (
    RESEARCH_SYSTEM_PROMPT,
    build_research_context_message,
)

if TYPE_CHECKING:
    from ....services.budget_service import BudgetService
    from ....services.llm_service import LLMService
    from ....services.tool_execution_service import ToolExecutionService


def make_research_nodes(
    llm_service: LLMService,
    tool_executor: ToolExecutionService,
    budget_service: BudgetService,
    tools: List[Any],
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def analyze_missing_info(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("researching", 60, "Analyzing missing fields for additional research")

        context_msg = build_research_context_message(
            website_url=state.get("website_url", ""),
            allowed_domains=state.get("allowed_domains") or [],
            fields_spec=state.get("fields_spec") or [],
            missing_fields=state.get("missing_fields") or [],
            collected_pages=state.get("collected_pages") or [],
            discovered_links=state.get("discovered_links") or [],
            budget_summary=budget_service.remaining_summary(),
        )
        return {
            "messages": [
                SystemMessage(content=RESEARCH_SYSTEM_PROMPT),
                HumanMessage(content=context_msg),
            ],
            "new_pages_added": 0,
            "research_stop_reason": "",
        }

    def llm_research_agent(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")

        if not budget_service.can_run_iteration():
            return {
                "research_stop_reason": budget_service.exhausted_reason() or "iteration_limit",
            }
        if not budget_service.can_call_llm():
            return {
                "research_stop_reason": budget_service.exhausted_reason() or "llm_budget_exhausted",
            }

        budget_service.reserve_iteration()
        budget_service.reserve_llm_request()
        if progress_callback:
            progress_callback(
                "researching",
                min(82, 60 + budget_service.budget.agent_iteration_count * 4),
                f"Research Agent iteration {budget_service.budget.agent_iteration_count}",
            )

        ai_msg, in_tok, out_tok = llm_service.invoke_with_tools(
            state.get("messages") or [],
            tools,
        )
        budget_service.record_llm_usage(in_tok, out_tok)

        stop_reason = ""
        if not getattr(ai_msg, "tool_calls", None):
            stop_reason = "sufficient_information_or_no_action"

        return {
            "messages": [ai_msg],
            "iteration_count": int(state.get("iteration_count") or 0) + 1,
            "budget_snapshot": budget_service.budget.to_dict(),
            "research_stop_reason": stop_reason,
        }

    def execute_approved_tools(state: Dict[str, Any]) -> Dict[str, Any]:
        messages = state.get("messages") or []
        last_msg = messages[-1] if messages else None
        tool_calls = getattr(last_msg, "tool_calls", None) or []

        state_ctx = {
            "website_url": state.get("website_url", ""),
            "allowed_domains": list(state.get("allowed_domains") or []),
            "discovered_links": list(state.get("discovered_links") or []),
            "visited_urls": list(state.get("visited_urls") or []),
            "collected_pages": list(state.get("collected_pages") or []),
        }
        before_pages = len(state_ctx["collected_pages"])
        tool_messages: List[ToolMessage] = []
        stop_reason = ""

        for tc in tool_calls:
            if cancel_check and cancel_check():
                raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
            if not budget_service.can_call_tool():
                stop_reason = budget_service.exhausted_reason() or "tool_call_limit"
                tool_messages.append(
                    ToolMessage(
                        content=json.dumps({"ok": False, "error": "Tool call budget exhausted."}),
                        tool_call_id=tc.get("id") or "budget_stop",
                    )
                )
                continue

            tool_name = tc.get("name", "")
            tool_args = tc.get("args") or {}
            if progress_callback:
                progress_callback(
                    "researching",
                    min(84, 62 + budget_service.budget.tool_call_count * 2),
                    f"Executing research tool: {tool_name}",
                )

            result = tool_executor.execute_tool_call(
                tool_name=tool_name,
                raw_args=tool_args,
                state_context=state_ctx,
                iteration=budget_service.budget.agent_iteration_count,
            )
            tool_messages.append(
                ToolMessage(
                    content=json.dumps(result, ensure_ascii=False),
                    tool_call_id=tc.get("id") or tool_name,
                )
            )

        after_pages = len(state_ctx["collected_pages"])
        added = int(state.get("new_pages_added") or 0) + max(0, after_pages - before_pages)

        return {
            "messages": tool_messages,
            "discovered_links": state_ctx["discovered_links"],
            "visited_urls": state_ctx["visited_urls"],
            "collected_pages": state_ctx["collected_pages"],
            "new_pages_added": added,
            "budget_snapshot": budget_service.budget.to_dict(),
            "research_stop_reason": stop_reason,
        }

    def finalize_research(state: Dict[str, Any]) -> Dict[str, Any]:
        reason = state.get("research_stop_reason") or budget_service.exhausted_reason() or "completed"
        return {
            "budget_snapshot": budget_service.budget.to_dict(),
            "research_stop_reason": reason,
        }

    return {
        "analyze_missing_info": analyze_missing_info,
        "llm_research_agent": llm_research_agent,
        "execute_approved_tools": execute_approved_tools,
        "finalize_research": finalize_research,
    }
