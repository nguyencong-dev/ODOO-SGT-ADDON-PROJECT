# -*- coding: utf-8 -*-
from typing import Any, Dict, List

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...utils.text_utils import search_excerpts


def execute_search_page_content(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
) -> Dict[str, Any]:
    field_key = args.get("field_key", "")
    keywords = args.get("keywords") or []
    target_page_ids = set(args.get("page_ids") or [])
    collected_pages = state_context.get("collected_pages") or []

    matches: List[Dict[str, Any]] = []
    for page in collected_pages:
        pid = int(page["page_id"])
        if target_page_ids and pid not in target_page_ids:
            continue
        excerpts = search_excerpts(page.get("cleaned_content") or "", keywords)
        if excerpts:
            matches.append({
                "page_id": pid,
                "source_url": page.get("normalized_url") or page.get("page_url"),
                "excerpts": excerpts,
            })

    return {
        "field_key": field_key,
        "matches": matches,
    }


def execute_extract_metadata(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
) -> Dict[str, Any]:
    page_id = int(args["page_id"])
    collected_pages = state_context.get("collected_pages") or []
    page = next((p for p in collected_pages if int(p["page_id"]) == page_id), None)
    if not page:
        raise AICRMError(ErrorCode.INVALID_TOOL_CALL, f"Page id {page_id} not found.")
    return {
        "page_id": page_id,
        "source_url": page.get("normalized_url") or page.get("page_url"),
        "metadata": page.get("metadata") or {},
    }


def execute_extract_structured_data(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
) -> Dict[str, Any]:
    page_id = int(args["page_id"])
    collected_pages = state_context.get("collected_pages") or []
    page = next((p for p in collected_pages if int(p["page_id"]) == page_id), None)
    if not page:
        raise AICRMError(ErrorCode.INVALID_TOOL_CALL, f"Page id {page_id} not found.")
    return {
        "page_id": page_id,
        "source_url": page.get("normalized_url") or page.get("page_url"),
        "structured_data": page.get("structured_data") or [],
    }
