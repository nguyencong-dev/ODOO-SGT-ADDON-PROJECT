# -*- coding: utf-8 -*-
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode


@dataclass
class ResourceBudget:
    max_crawl_pages: int = 10
    max_tool_calls: int = 15
    max_agent_iterations: int = 5
    max_research_runs: int = 2
    max_llm_requests: int = 10
    max_input_tokens: int = 50000
    max_output_tokens: int = 8000
    max_job_duration: int = 180

    crawl_page_count: int = 0
    tool_call_count: int = 0
    agent_iteration_count: int = 0
    research_run_count: int = 0
    llm_request_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    started_monotonic: float = field(default_factory=time.monotonic)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "max_crawl_pages": self.max_crawl_pages,
            "max_tool_calls": self.max_tool_calls,
            "max_agent_iterations": self.max_agent_iterations,
            "max_research_runs": self.max_research_runs,
            "max_llm_requests": self.max_llm_requests,
            "max_input_tokens": self.max_input_tokens,
            "max_output_tokens": self.max_output_tokens,
            "max_job_duration": self.max_job_duration,
            "crawl_page_count": self.crawl_page_count,
            "tool_call_count": self.tool_call_count,
            "agent_iteration_count": self.agent_iteration_count,
            "research_run_count": self.research_run_count,
            "llm_request_count": self.llm_request_count,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "started_monotonic": self.started_monotonic,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ResourceBudget":
        valid_fields = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in (data or {}).items() if k in valid_fields}
        return cls(**filtered)


class BudgetService:
    """Enforces shared resource limits across Main Workflow, Research Subgraph, and retries."""

    def __init__(self, budget: ResourceBudget):
        self.budget = budget

    @classmethod
    def from_config(cls, config: Dict[str, Any]) -> "BudgetService":
        return cls(
            ResourceBudget(
                max_crawl_pages=int(config.get("max_crawl_pages", 10)),
                max_tool_calls=int(config.get("max_tool_calls", 15)),
                max_agent_iterations=int(config.get("max_agent_iterations", 5)),
                max_research_runs=int(config.get("max_research_runs", 2)),
                max_llm_requests=int(config.get("max_llm_requests", 10)),
                max_input_tokens=int(config.get("max_input_tokens", 50000)),
                max_output_tokens=int(config.get("max_output_tokens", 8000)),
                max_job_duration=int(config.get("max_job_duration", 180)),
            )
        )

    def elapsed_seconds(self) -> float:
        return max(0.0, time.monotonic() - self.budget.started_monotonic)

    def is_deadline_exceeded(self) -> bool:
        return self.elapsed_seconds() >= self.budget.max_job_duration

    def can_crawl(self, count: int = 1) -> bool:
        return (
            not self.is_deadline_exceeded()
            and self.budget.crawl_page_count + count <= self.budget.max_crawl_pages
        )

    def can_call_tool(self, count: int = 1) -> bool:
        return (
            not self.is_deadline_exceeded()
            and self.budget.tool_call_count + count <= self.budget.max_tool_calls
        )

    def can_run_iteration(self, count: int = 1) -> bool:
        return (
            not self.is_deadline_exceeded()
            and self.budget.agent_iteration_count + count <= self.budget.max_agent_iterations
        )

    def can_run_research(self) -> bool:
        return (
            not self.is_deadline_exceeded()
            and self.budget.research_run_count < self.budget.max_research_runs
            and self.can_call_tool(1)
            and self.can_run_iteration(1)
            and self.can_call_llm()
        )

    def can_call_llm(self) -> bool:
        return (
            not self.is_deadline_exceeded()
            and self.budget.llm_request_count < self.budget.max_llm_requests
            and self.budget.input_tokens < self.budget.max_input_tokens
            and self.budget.output_tokens < self.budget.max_output_tokens
        )

    def reserve_crawl(self, count: int = 1) -> None:
        if self.is_deadline_exceeded():
            raise AICRMError(ErrorCode.EXECUTION_TIMEOUT, "Job execution time limit reached.")
        if self.budget.crawl_page_count + count > self.budget.max_crawl_pages:
            raise AICRMError(ErrorCode.TOOL_LIMIT_EXCEEDED, "Crawl page budget reached.")
        self.budget.crawl_page_count += count

    def reserve_tool_call(self) -> None:
        if self.is_deadline_exceeded():
            raise AICRMError(ErrorCode.EXECUTION_TIMEOUT, "Job execution time limit reached.")
        if self.budget.tool_call_count >= self.budget.max_tool_calls:
            raise AICRMError(ErrorCode.TOOL_LIMIT_EXCEEDED, "Tool call budget reached.")
        self.budget.tool_call_count += 1

    def reserve_iteration(self) -> None:
        if self.is_deadline_exceeded():
            raise AICRMError(ErrorCode.EXECUTION_TIMEOUT, "Job execution time limit reached.")
        if self.budget.agent_iteration_count >= self.budget.max_agent_iterations:
            raise AICRMError(ErrorCode.ITERATION_LIMIT_EXCEEDED, "Research iteration budget reached.")
        self.budget.agent_iteration_count += 1

    def reserve_research_run(self) -> None:
        if self.is_deadline_exceeded():
            raise AICRMError(ErrorCode.EXECUTION_TIMEOUT, "Job execution time limit reached.")
        if self.budget.research_run_count >= self.budget.max_research_runs:
            raise AICRMError(ErrorCode.ITERATION_LIMIT_EXCEEDED, "Research run limit reached.")
        self.budget.research_run_count += 1

    def reserve_llm_request(self) -> None:
        if self.is_deadline_exceeded():
            raise AICRMError(ErrorCode.EXECUTION_TIMEOUT, "Job execution time limit reached.")
        if self.budget.llm_request_count >= self.budget.max_llm_requests:
            raise AICRMError(ErrorCode.TOKEN_LIMIT_EXCEEDED, "LLM request limit reached.")
        if (
            self.budget.input_tokens >= self.budget.max_input_tokens
            or self.budget.output_tokens >= self.budget.max_output_tokens
        ):
            raise AICRMError(ErrorCode.TOKEN_LIMIT_EXCEEDED, "Token usage budget reached.")
        self.budget.llm_request_count += 1

    def record_llm_usage(self, input_tokens: int, output_tokens: int) -> None:
        self.budget.input_tokens += max(0, int(input_tokens or 0))
        self.budget.output_tokens += max(0, int(output_tokens or 0))

    def exhausted_reason(self) -> Optional[str]:
        if self.is_deadline_exceeded():
            return "execution_timeout"
        if self.budget.input_tokens >= self.budget.max_input_tokens:
            return "input_token_limit"
        if self.budget.output_tokens >= self.budget.max_output_tokens:
            return "output_token_limit"
        if self.budget.llm_request_count >= self.budget.max_llm_requests:
            return "llm_request_limit"
        if self.budget.tool_call_count >= self.budget.max_tool_calls:
            return "tool_call_limit"
        if self.budget.agent_iteration_count >= self.budget.max_agent_iterations:
            return "iteration_limit"
        if self.budget.crawl_page_count >= self.budget.max_crawl_pages:
            return "crawl_page_limit"
        if self.budget.research_run_count >= self.budget.max_research_runs:
            return "research_run_limit"
        return None

    def remaining_summary(self) -> Dict[str, Any]:
        return {
            "remaining_crawl_pages": max(0, self.budget.max_crawl_pages - self.budget.crawl_page_count),
            "remaining_tool_calls": max(0, self.budget.max_tool_calls - self.budget.tool_call_count),
            "remaining_iterations": max(0, self.budget.max_agent_iterations - self.budget.agent_iteration_count),
            "remaining_llm_requests": max(0, self.budget.max_llm_requests - self.budget.llm_request_count),
            "remaining_seconds": max(0, int(self.budget.max_job_duration - self.elapsed_seconds())),
        }
