# -*- coding: utf-8 -*-
from typing import Annotated, Any, Dict, List, TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class ResearchAgentState(TypedDict, total=False):
    messages: Annotated[List[BaseMessage], add_messages]
    website_url: str
    allowed_domains: List[str]
    fields_spec: List[Dict[str, Any]]
    missing_fields: List[Dict[str, Any]]
    discovered_links: List[Dict[str, Any]]
    visited_urls: List[str]
    collected_pages: List[Dict[str, Any]]
    iteration_count: int
    new_pages_added: int
    budget_snapshot: Dict[str, Any]
    research_stop_reason: str
