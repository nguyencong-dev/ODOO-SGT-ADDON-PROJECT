# -*- coding: utf-8 -*-
from typing import Any, Callable, Dict, Optional

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...services.validation_service import ValidationService


def make_normalize_data_node(
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def normalize_data(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("validating", 85, "Normalizing extracted company information")

        template_snapshot = state.get("template_snapshot") or {}
        fields_spec = template_snapshot.get("fields") or []
        raw_data = state.get("raw_extracted_data") or {}
        input_website = state.get("normalized_url") or state.get("website_url", "")

        normalized = ValidationService.normalize_extracted_data(
            raw_data=raw_data,
            fields_spec=fields_spec,
            input_website_url=input_website,
        )
        return {
            "extracted_data": normalized,
        }

    return normalize_data
