# -*- coding: utf-8 -*-
from enum import Enum
from typing import Optional


class ErrorCode(str, Enum):
    INVALID_URL = "INVALID_URL"
    BLOCKED_URL = "BLOCKED_URL"
    WEBSITE_UNAVAILABLE = "WEBSITE_UNAVAILABLE"
    WEBSITE_ACCESS_DENIED = "WEBSITE_ACCESS_DENIED"
    CRAWL_TIMEOUT = "CRAWL_TIMEOUT"
    CONTENT_TOO_LARGE = "CONTENT_TOO_LARGE"
    EMPTY_WEBSITE_CONTENT = "EMPTY_WEBSITE_CONTENT"
    INVALID_TOOL_CALL = "INVALID_TOOL_CALL"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"
    TOOL_LIMIT_EXCEEDED = "TOOL_LIMIT_EXCEEDED"
    ITERATION_LIMIT_EXCEEDED = "ITERATION_LIMIT_EXCEEDED"
    TOKEN_LIMIT_EXCEEDED = "TOKEN_LIMIT_EXCEEDED"
    EXECUTION_TIMEOUT = "EXECUTION_TIMEOUT"
    AI_CONFIGURATION_ERROR = "AI_CONFIGURATION_ERROR"
    LLM_API_ERROR = "LLM_API_ERROR"
    LLM_RATE_LIMIT = "LLM_RATE_LIMIT"
    INVALID_STRUCTURED_OUTPUT = "INVALID_STRUCTURED_OUTPUT"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    DUPLICATE_LEAD = "DUPLICATE_LEAD"
    CRM_MAPPING_ERROR = "CRM_MAPPING_ERROR"
    CRM_CREATION_FAILED = "CRM_CREATION_FAILED"
    ACCESS_DENIED = "ACCESS_DENIED"
    JOB_CANCELLED = "JOB_CANCELLED"


RETRYABLE_ERROR_CODES = frozenset({
    ErrorCode.WEBSITE_UNAVAILABLE,
    ErrorCode.CRAWL_TIMEOUT,
    ErrorCode.LLM_API_ERROR,
    ErrorCode.LLM_RATE_LIMIT,
})


class AICRMError(Exception):
    """Structured domain exception for AI CRM Agent workflows."""

    def __init__(
        self,
        error_code: ErrorCode | str,
        user_message: str,
        technical_detail: Optional[str] = None,
        retryable: Optional[bool] = None,
    ):
        self.error_code = (
            error_code.value if isinstance(error_code, ErrorCode) else str(error_code)
        )
        self.user_message = user_message
        self.technical_detail = technical_detail or user_message
        if retryable is None:
            try:
                self.retryable = ErrorCode(self.error_code) in RETRYABLE_ERROR_CODES
            except ValueError:
                self.retryable = False
        else:
            self.retryable = bool(retryable)
        super().__init__(f"[{self.error_code}] {self.technical_detail}")
