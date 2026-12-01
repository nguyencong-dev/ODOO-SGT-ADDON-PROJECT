# -*- coding: utf-8 -*-
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError as PydanticValidationError

from ..agents.tools.contact_tools import execute_extract_contact_info
from ..agents.tools.content_tools import (
    execute_extract_metadata,
    execute_extract_structured_data,
    execute_search_page_content,
)
from ..agents.tools.discovery_tools import (
    execute_discover_links,
    execute_search_sitemap,
)
from ..agents.tools.website_tools import execute_fetch_page
from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from .budget_service import BudgetService
from .crawler_service import CrawlerService

_logger = logging.getLogger(__name__)


class DiscoverLinksInput(BaseModel):
    page_id: Optional[int] = Field(default=None, description="Optional collected page_id to filter links from.")
    keywords: Optional[List[str]] = Field(default=None, description="Keywords to rank/filter discovered internal links.")


class FetchPageInput(BaseModel):
    link_id: Optional[str] = Field(default=None, description="Approved link identifier from discover_links or search_sitemap.")
    url: Optional[str] = Field(default=None, description="Internal URL within the allowed website domain.")


class SearchSitemapInput(BaseModel):
    keywords: Optional[List[str]] = Field(default=None, description="Optional keywords to match URL paths in sitemap.")
    page_category: Optional[str] = Field(default=None, description="Optional page category such as contact, about, products, services.")


class SearchPageContentInput(BaseModel):
    field_key: str = Field(description="Target extraction field key being searched.")
    keywords: List[str] = Field(description="Keywords to search in collected page text.")
    page_ids: Optional[List[int]] = Field(default=None, description="Optional list of collected page_ids to search.")


class PageIdInput(BaseModel):
    page_id: int = Field(description="Collected page_id.")


ALLOWED_TOOL_SCHEMAS: Dict[str, type[BaseModel]] = {
    "discover_links": DiscoverLinksInput,
    "fetch_page": FetchPageInput,
    "search_sitemap": SearchSitemapInput,
    "search_page_content": SearchPageContentInput,
    "extract_metadata": PageIdInput,
    "extract_structured_data": PageIdInput,
    "extract_contact_info": PageIdInput,
}


def build_langchain_research_tools() -> List[StructuredTool]:
    """Return LangChain tool definitions for LLM tool binding (execution is handled separately by ToolExecutionService)."""
    descriptions = {
        "discover_links": (DiscoverLinksInput, "List unvisited internal links discovered on the website, optionally filtered by keywords."),
        "fetch_page": (FetchPageInput, "Fetch and clean content of an approved internal page using its link_id or allowed URL."),
        "search_sitemap": (SearchSitemapInput, "Search the website's sitemap.xml for relevant unvisited pages matching keywords or category."),
        "search_page_content": (SearchPageContentInput, "Search already collected pages for text excerpts matching keywords for a missing field."),
        "extract_metadata": (PageIdInput, "Return title, meta description, Open Graph, and canonical URL from a collected page."),
        "extract_structured_data": (PageIdInput, "Return JSON-LD structured data blocks from a collected page."),
        "extract_contact_info": (PageIdInput, "Run deterministic extraction of emails, phone numbers, and social links on a collected page."),
    }
    tools: List[StructuredTool] = []
    for name, (schema_cls, desc) in descriptions.items():
        tools.append(
            StructuredTool.from_function(
                func=lambda **_kwargs: None,
                name=name,
                description=desc,
                args_schema=schema_cls,
            )
        )
    return tools


class ToolExecutionService:
    """Controlled executor enforcing tool allowlist, argument validation, budget, scope, and logging."""

    def __init__(
        self,
        crawler: CrawlerService,
        budget_service: BudgetService,
        cancel_check: Optional[Callable[[], bool]] = None,
    ):
        self.crawler = crawler
        self.budget_service = budget_service
        self.cancel_check = cancel_check
        self.execution_logs: List[Dict[str, Any]] = []

    def execute_tool_call(
        self,
        tool_name: str,
        raw_args: Any,
        state_context: Dict[str, Any],
        iteration: int = 1,
    ) -> Dict[str, Any]:
        started_at = datetime.now(timezone.utc).isoformat()
        t0 = time.monotonic()

        if self.cancel_check and self.cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")

        if tool_name not in ALLOWED_TOOL_SCHEMAS:
            self._record_log(
                tool_name=tool_name,
                arguments=raw_args if isinstance(raw_args, dict) else {},
                result_summary="Rejected: tool not in allowlist.",
                iteration=iteration,
                duration=time.monotonic() - t0,
                status="rejected",
                error_message=f"Tool '{tool_name}' is not allowed.",
                started_at=started_at,
            )
            return {
                "ok": False,
                "error_code": ErrorCode.INVALID_TOOL_CALL.value,
                "error": f"Tool '{tool_name}' is not permitted.",
            }

        schema_cls = ALLOWED_TOOL_SCHEMAS[tool_name]
        try:
            validated_args = schema_cls.model_validate(raw_args or {}).model_dump()
        except PydanticValidationError as exc:
            self._record_log(
                tool_name=tool_name,
                arguments=raw_args if isinstance(raw_args, dict) else {},
                result_summary="Rejected: invalid arguments.",
                iteration=iteration,
                duration=time.monotonic() - t0,
                status="rejected",
                error_message=str(exc),
                started_at=started_at,
            )
            return {
                "ok": False,
                "error_code": ErrorCode.INVALID_TOOL_CALL.value,
                "error": f"Invalid arguments for '{tool_name}': {exc}",
            }

        try:
            self.budget_service.reserve_tool_call()
            if tool_name == "discover_links":
                result = execute_discover_links(validated_args, state_context)
            elif tool_name == "fetch_page":
                result = execute_fetch_page(validated_args, state_context, self.crawler, self.budget_service)
            elif tool_name == "search_sitemap":
                result = execute_search_sitemap(validated_args, state_context, self.crawler)
            elif tool_name == "search_page_content":
                result = execute_search_page_content(validated_args, state_context)
            elif tool_name == "extract_metadata":
                result = execute_extract_metadata(validated_args, state_context)
            elif tool_name == "extract_structured_data":
                result = execute_extract_structured_data(validated_args, state_context)
            elif tool_name == "extract_contact_info":
                result = execute_extract_contact_info(validated_args, state_context)
            else:
                raise AICRMError(ErrorCode.INVALID_TOOL_CALL, f"Unsupported tool {tool_name}")

            summary = self._summarize_result(tool_name, result)
            self._record_log(
                tool_name=tool_name,
                arguments=validated_args,
                result_summary=summary,
                iteration=iteration,
                duration=time.monotonic() - t0,
                status="success",
                error_message="",
                started_at=started_at,
            )
            return {"ok": True, "result": result}
        except AICRMError as exc:
            if exc.error_code in (ErrorCode.JOB_CANCELLED.value, ErrorCode.EXECUTION_TIMEOUT.value):
                raise
            self._record_log(
                tool_name=tool_name,
                arguments=validated_args,
                result_summary=f"Error: {exc.error_code}",
                iteration=iteration,
                duration=time.monotonic() - t0,
                status="failed",
                error_message=exc.user_message,
                started_at=started_at,
            )
            return {
                "ok": False,
                "error_code": exc.error_code,
                "error": exc.user_message,
            }
        except Exception as exc:
            _logger.exception("Unexpected error in tool %s", tool_name)
            self._record_log(
                tool_name=tool_name,
                arguments=validated_args,
                result_summary="Unexpected tool error",
                iteration=iteration,
                duration=time.monotonic() - t0,
                status="failed",
                error_message=str(exc),
                started_at=started_at,
            )
            return {
                "ok": False,
                "error_code": ErrorCode.TOOL_EXECUTION_FAILED.value,
                "error": "Tool execution failed.",
            }

    @staticmethod
    def _summarize_result(tool_name: str, result: Dict[str, Any]) -> str:
        if tool_name == "fetch_page":
            return f"Fetched {result.get('source_url', '')} (status={result.get('crawl_status')})"
        if tool_name == "discover_links":
            return f"Found {len(result.get('links') or [])} candidate links"
        if tool_name == "search_sitemap":
            return f"Matched {len(result.get('matches') or [])} sitemap URLs"
        if tool_name == "search_page_content":
            return f"Matched {len(result.get('matches') or [])} page excerpts"
        return json.dumps(result, ensure_ascii=False)[:300]

    def _record_log(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        result_summary: str,
        iteration: int,
        duration: float,
        status: str,
        error_message: str,
        started_at: str,
    ) -> None:
        self.execution_logs.append({
            "tool_name": tool_name,
            "arguments": arguments,
            "result_summary": result_summary[:500],
            "iteration": iteration,
            "execution_duration": round(duration, 4),
            "status": status,
            "error_message": error_message[:1000] if error_message else "",
            "started_at": started_at,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
