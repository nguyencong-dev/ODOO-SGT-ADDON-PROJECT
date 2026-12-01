# -*- coding: utf-8 -*-
from typing import Any, Callable, Dict, List, Optional, Set

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...utils.text_utils import clean_whitespace, compute_content_hash, truncate_text


def make_clean_content_node(
    max_cleaned_content_chars: int = 100000,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def clean_content(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("crawling", 30, "Cleaning and deduplicating website content")

        pages = state.get("collected_pages") or []
        cleaned_pages: List[Dict[str, Any]] = []
        seen_urls: Set[str] = set()
        seen_hashes: Set[str] = set()

        for page in pages:
            norm_url = page.get("normalized_url") or page.get("page_url") or ""
            if norm_url and norm_url in seen_urls:
                continue
            cleaned_text = truncate_text(
                clean_whitespace(page.get("cleaned_content") or ""),
                max_cleaned_content_chars,
            )
            content_hash = page.get("content_hash") or compute_content_hash(cleaned_text)
            if content_hash and content_hash in seen_hashes:
                continue
            if norm_url:
                seen_urls.add(norm_url)
            if content_hash:
                seen_hashes.add(content_hash)

            updated = dict(page)
            updated["cleaned_content"] = cleaned_text
            updated["content_hash"] = content_hash
            cleaned_pages.append(updated)

        return {
            "collected_pages": cleaned_pages,
        }

    return clean_content
