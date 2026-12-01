# -*- coding: utf-8 -*-
from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode

if TYPE_CHECKING:
    from ...services.budget_service import BudgetService
    from ...services.crawler_service import CrawlerService


def make_initial_crawl_node(
    crawler: CrawlerService,
    budget_service: BudgetService,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def initial_crawl(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("crawling", 15, "Crawling target website pages")

        target_url = state.get("normalized_url") or state.get("website_url", "")
        remaining_crawl = max(
            0, budget_service.budget.max_crawl_pages - budget_service.budget.crawl_page_count
        )
        if remaining_crawl <= 0 or not budget_service.can_crawl(1):
            raise AICRMError(ErrorCode.TOOL_LIMIT_EXCEEDED, "Crawl page budget reached.")

        requested_initial = int(state.get("initial_crawl_pages") or 3)
        effective_initial = max(1, min(requested_initial, remaining_crawl))
        max_depth = int(state.get("max_crawl_depth") or 2)

        crawl_result = crawler.initial_crawl(
            start_url=target_url,
            initial_crawl_pages=effective_initial,
            max_crawl_depth=max_depth,
            cancel_check=cancel_check,
        )
        pages = [asdict(p) for p in crawl_result.get("pages") or []]
        if pages:
            budget_service.reserve_crawl(min(len(pages), remaining_crawl))

        if progress_callback:
            progress_callback("crawling", 25, f"Collected {len(pages)} initial page(s)")

        return {
            "normalized_url": crawl_result.get("normalized_start_url", target_url),
            "normalized_domain": crawl_result.get("normalized_domain", state.get("normalized_domain", "")),
            "allowed_domains": crawl_result.get("allowed_domains", state.get("allowed_domains", [])),
            "collected_pages": pages,
            "visited_urls": crawl_result.get("visited_urls", []),
            "discovered_links": crawl_result.get("discovered_links", []),
            "crawl_page_count": budget_service.budget.crawl_page_count,
            "resource_budget": budget_service.budget.to_dict(),
        }

    return initial_crawl
