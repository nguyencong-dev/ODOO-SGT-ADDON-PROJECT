# -*- coding: utf-8 -*-
from typing import Any, Dict, List, Set

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...services.crawler_service import CrawlerService


def execute_discover_links(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
) -> Dict[str, Any]:
    page_id = args.get("page_id")
    keywords = [k.strip().lower() for k in (args.get("keywords") or []) if k and k.strip()]
    collected_pages = state_context.get("collected_pages") or []
    visited_urls: Set[str] = set(state_context.get("visited_urls") or [])
    global_links = state_context.get("discovered_links") or []

    if page_id is not None:
        page = next((p for p in collected_pages if int(p["page_id"]) == int(page_id)), None)
        if not page:
            raise AICRMError(ErrorCode.INVALID_TOOL_CALL, f"Page id {page_id} not found.")
        page_urls = {l["url"] for l in (page.get("discovered_links") or [])}
        candidates = [l for l in global_links if l.get("url") in page_urls]
    else:
        candidates = list(global_links)

    unvisited = [l for l in candidates if l.get("url") not in visited_urls]
    if keywords:
        matched = [
            l for l in unvisited
            if any(
                kw in (l.get("url", "").lower() + " " + l.get("anchor_text", "").lower() + " " + l.get("page_type", "").lower())
                for kw in keywords
            )
        ]
        if matched:
            unvisited = matched

    return {
        "links": [
            {
                "link_id": l.get("link_id"),
                "url": l.get("url"),
                "anchor_text": l.get("anchor_text", ""),
                "page_type": l.get("page_type", "other"),
                "priority": l.get("priority", 0),
            }
            for l in unvisited[:20]
        ]
    }


def execute_search_sitemap(
    args: Dict[str, Any],
    state_context: Dict[str, Any],
    crawler: CrawlerService,
) -> Dict[str, Any]:
    keywords = args.get("keywords") or []
    page_category = (args.get("page_category") or "").strip().lower()
    website_url = state_context.get("website_url", "")
    allowed_domains: Set[str] = set(state_context.get("allowed_domains") or [])
    visited_urls: Set[str] = set(state_context.get("visited_urls") or [])
    discovered_links: List[Dict[str, Any]] = state_context.get("discovered_links") or []

    results = crawler.search_sitemap(
        start_url=website_url,
        allowed_domains=allowed_domains,
        keywords=keywords,
    )
    if page_category:
        filtered = [r for r in results if r.get("page_type") == page_category]
        if filtered:
            results = filtered

    existing_urls = {l.get("url") for l in discovered_links}
    next_idx = len(discovered_links) + 1
    out: List[Dict[str, Any]] = []
    for item in results:
        url = item["url"]
        if url in visited_urls:
            continue
        link_entry = next((l for l in discovered_links if l.get("url") == url), None)
        if not link_entry:
            link_entry = {
                "link_id": f"lnk_{next_idx}",
                "url": url,
                "anchor_text": "",
                "page_type": item.get("page_type", "other"),
                "priority": item.get("priority", 40),
            }
            next_idx += 1
            if url not in existing_urls:
                existing_urls.add(url)
                discovered_links.append(link_entry)
        out.append(link_entry)

    state_context["discovered_links"] = discovered_links
    return {"matches": out[:20]}
