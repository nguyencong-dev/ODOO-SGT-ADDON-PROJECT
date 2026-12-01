# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...utils.security_utils import validate_and_pin_url
from ...utils.url_utils import extract_domain, normalize_url

if TYPE_CHECKING:
    from ...services.budget_service import BudgetService


def make_validate_url_node(
    budget_service: BudgetService,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def validate_url(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("crawling", 5, "Validating website URL and network policy")

        raw_url = state.get("website_url", "")
        try:
            normalized_url = normalize_url(raw_url)
            validate_and_pin_url(normalized_url)
            domain = extract_domain(normalized_url)
        except AICRMError as exc:
            return {
                "url_valid": False,
                "stop_reason": exc.error_code,
                "errors": [
                    {
                        "error_code": exc.error_code,
                        "user_message": exc.user_message,
                        "technical_detail": exc.technical_detail,
                        "retryable": exc.retryable,
                    }
                ],
                "resource_budget": budget_service.budget.to_dict(),
            }

        deadline = budget_service.budget.started_monotonic + budget_service.budget.max_job_duration
        return {
            "url_valid": True,
            "normalized_url": normalized_url,
            "normalized_domain": domain,
            "allowed_domains": [domain] if domain else [],
            "deadline": deadline,
            "resource_budget": budget_service.budget.to_dict(),
            "errors": [],
        }

    return validate_url
