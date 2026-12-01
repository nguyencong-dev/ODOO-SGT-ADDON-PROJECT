# -*- coding: utf-8 -*-
from typing import Any, Dict

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...utils.text_utils import (
    extract_emails_from_text,
    extract_phones_from_text,
    extract_social_links,
)


def execute_extract_contact_info(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
) -> Dict[str, Any]:
    page_id = int(args["page_id"])
    collected_pages = state_context.get("collected_pages") or []
    page = next((p for p in collected_pages if int(p["page_id"]) == page_id), None)
    if not page:
        raise AICRMError(ErrorCode.INVALID_TOOL_CALL, f"Page id {page_id} not found.")

    cached = page.get("contact_info")
    if cached:
        return {
            "page_id": page_id,
            "source_url": page.get("normalized_url") or page.get("page_url"),
            **cached,
        }

    content = page.get("cleaned_content") or ""
    return {
        "page_id": page_id,
        "source_url": page.get("normalized_url") or page.get("page_url"),
        "emails": extract_emails_from_text(content),
        "phones": extract_phones_from_text(content),
        "social_links": extract_social_links(content),
    }
