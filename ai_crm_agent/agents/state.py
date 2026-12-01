# -*- coding: utf-8 -*-
from typing import Any, Dict, List, TypedDict


class MainAgentState(TypedDict, total=False):
    job_id: int
    website_url: str
    normalized_url: str
    normalized_domain: str
    allowed_domains: List[str]
    template_snapshot: Dict[str, Any]
    extraction_schema: Dict[str, Any]
    enable_research_agent: bool
    initial_crawl_pages: int
    max_crawl_depth: int

    discovered_links: List[Dict[str, Any]]
    visited_urls: List[str]
    collected_pages: List[Dict[str, Any]]

    raw_extracted_data: Dict[str, Any]
    raw_evidence: List[Dict[str, Any]]
    raw_conflicts: List[Dict[str, Any]]

    extracted_data: Dict[str, Any]
    evidence: List[Dict[str, Any]]
    validation_result: Dict[str, Any]
    missing_fields: List[Dict[str, Any]]
    conflicting_fields: List[str]
    validation_errors: List[Dict[str, Any]]

    crawl_page_count: int
    tool_call_count: int
    agent_iteration_count: int
    extraction_attempt_count: int
    input_tokens: int
    output_tokens: int
    deadline: float
    resource_budget: Dict[str, Any]

    url_valid: bool
    last_research_stop_reason: str
    last_research_new_pages: int
    last_research_no_progress: bool
    stop_reason: str
    errors: List[Dict[str, Any]]
