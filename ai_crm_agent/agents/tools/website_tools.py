# -*- coding: utf-8 -*-
from dataclasses import asdict
from typing import Any, Dict, Optional, Set

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...services.budget_service import BudgetService
from ...services.crawler_service import CrawlerService
from ...utils.url_utils import is_same_domain, normalize_url


def execute_fetch_page(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
    crawler: CrawlerService,
    budget_service: BudgetService,
) -> Dict[str, Any]:
    """Fetch a single discovered/approved internal page within crawl budget and domain scope."""
    link_id = args.get("link_id")
    raw_url = args.get("url")
    discovered_links = state_context.get("discovered_links") or []
    allowed_domains: Set[str] = set(state_context.get("allowed_domains") or [])
    visited_urls: Set[str] = set(state_context.get("visited_urls") or [])
    collected_pages = state_context.get("collected_pages") or []

    target_url: Optional[str] = None
    if link_id:
        for link in discovered_links:
            if link.get("link_id") == link_id:
                target_url = link.get("url")
                break
        if not target_url:
            raise AICRMError(
                ErrorCode.INVALID_TOOL_CALL,
                f"Unknown link_id '{link_id}'. Only discovered links may be fetched.",
            )
    elif raw_url:
        norm = normalize_url(raw_url)
        known_urls = {l.get("url") for l in discovered_links}
        if norm not in known_urls and not is_same_domain(norm, allowed_domains):
            raise AICRMError(
                ErrorCode.BLOCKED_URL,
                "Requested URL is outside allowed website scope.",
            )
        target_url = norm
    else:
        raise AICRMError(ErrorCode.INVALID_TOOL_CALL, "Either link_id or url is required.")

    target_url = normalize_url(target_url)
    if not crawler.allow_external_domains and not is_same_domain(target_url, allowed_domains):
        raise AICRMError(
            ErrorCode.BLOCKED_URL,
            "Target URL is outside allowed domain scope.",
        )

    if target_url in visited_urls:
        existing = next(
            (p for p in collected_pages if p.get("normalized_url") == target_url),
            None,
        )
        return {
            "already_visited": True,
            "page_id": existing.get("page_id") if existing else None,
            "source_url": target_url,
            "crawl_status": "skipped_duplicate",
        }

    budget_service.reserve_crawl(1)
    visited_urls.add(target_url)
    state_context["visited_urls"] = sorted(visited_urls)

    next_page_id = max((int(p["page_id"]) for p in collected_pages), default=0) + 1
    page = crawler.fetch_page(
        target_url,
        allowed_domains=allowed_domains,
        page_id=next_page_id,
        crawl_depth=1,
    )
    page_dict = asdict(page)
    collected_pages.append(page_dict)
    state_context["collected_pages"] = collected_pages

    # Register newly discovered links with global unique link_ids
    existing_urls = {l.get("url") for l in discovered_links}
    next_link_idx = len(discovered_links) + 1
    for link in page_dict.get("discovered_links") or []:
        if link["url"] not in existing_urls:
            existing_urls.add(link["url"])
            new_link = dict(link)
            new_link["link_id"] = f"lnk_{next_link_idx}"
            next_link_idx += 1
            discovered_links.append(new_link)
    state_context["discovered_links"] = discovered_links

    return {
        "page_id": page.page_id,
        "source_url": page.normalized_url,
        "page_title": page.page_title,
        "page_type": page.page_type,
        "cleaned_content": page.cleaned_content[:8000],
        "metadata": page.metadata,
        "crawl_status": page.crawl_status,
    }
