# -*- coding: utf-8 -*-
from typing import Any, Callable, Dict, Optional

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...services.validation_service import ValidationService


def make_validate_data_node(
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
):
    def validate_data(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
        if progress_callback:
            progress_callback("validating", 90, "Validating data types and verifying evidence")

        template_snapshot = state.get("template_snapshot") or {}
        fields_spec = template_snapshot.get("fields") or []
        normalized_data = state.get("extracted_data") or {}
        raw_evidence = state.get("raw_evidence") or []
        raw_conflicts = state.get("raw_conflicts") or []
        collected_pages = state.get("collected_pages") or []
        input_website = state.get("normalized_url") or state.get("website_url", "")

        verified_evidence = ValidationService.verify_evidence(
            evidence_list=raw_evidence,
            fields_spec=fields_spec,
            pages=collected_pages,
        )
        validation_result = ValidationService.validate_extraction(
            normalized_data=normalized_data,
            fields_spec=fields_spec,
            verified_evidence=verified_evidence,
            conflicts=raw_conflicts,
            input_website_url=input_website,
        )

        return {
            "evidence": verified_evidence,
            "validation_result": validation_result,
            "missing_fields": validation_result.get("missing_fields") or [],
            "conflicting_fields": validation_result.get("conflicting_fields") or [],
            "validation_errors": validation_result.get("errors") or [],
        }

    return validate_data
