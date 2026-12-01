# -*- coding: utf-8 -*-
import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from ..exceptions.extraction_exceptions import AICRMError
from ..utils.data_utils import (
    normalize_company_name,
    normalize_email,
    normalize_list_values,
    normalize_phone,
    phone_digits,
)
from ..utils.url_utils import extract_domain, normalize_url

EMAIL_VALID_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class ValidationService:
    """Pure Python service for deterministic normalization, value validation, and evidence grounding."""

    @staticmethod
    def normalize_field_value(key: str, value: Any, data_type: str) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            trimmed = value.strip()
            if not trimmed or trimmed.lower() in ("null", "none", "n/a"):
                return None
            value = trimmed

        if data_type == "list":
            return normalize_list_values(value)

        if data_type == "boolean":
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                low = value.lower()
                if low in ("true", "yes", "1"):
                    return True
                if low in ("false", "no", "0"):
                    return False
            return None

        if data_type == "integer":
            if isinstance(value, bool):
                return None
            if isinstance(value, int):
                return value
            if isinstance(value, float):
                return int(value)
            if isinstance(value, str):
                digits = re.sub(r"[,_\s]", "", value)
                if re.match(r"^-?\d+$", digits):
                    return int(digits)
            return value

        if data_type == "float":
            if isinstance(value, bool):
                return None
            if isinstance(value, (int, float)):
                return float(value)
            if isinstance(value, str):
                cleaned = value.replace(",", "").strip()
                try:
                    return float(cleaned)
                except ValueError:
                    return value
            return value

        if data_type == "email":
            return normalize_email(str(value))

        if data_type == "phone":
            return normalize_phone(str(value))

        if data_type == "url":
            try:
                return normalize_url(str(value))
            except AICRMError:
                return str(value).strip()

        if key == "company_name":
            return normalize_company_name(str(value))

        return str(value).strip() if not isinstance(value, str) else value

    @classmethod
    def normalize_extracted_data(
        cls,
        raw_data: Dict[str, Any],
        fields_spec: List[Dict[str, Any]],
        input_website_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        normalized: Dict[str, Any] = {}
        active_fields = [f for f in fields_spec if f.get("active", True)]
        for field in active_fields:
            key = field["key"]
            data_type = field["data_type"]
            val = raw_data.get(key) if isinstance(raw_data, dict) else None
            norm_val = cls.normalize_field_value(key, val, data_type)

            # Input website URL is an authoritative source for `website` when empty or same domain
            if key == "website" and norm_val is None and input_website_url:
                try:
                    norm_val = normalize_url(input_website_url)
                except AICRMError:
                    norm_val = input_website_url
            normalized[key] = norm_val
        return normalized

    @staticmethod
    def _build_page_searchable_corpus(page: Dict[str, Any]) -> str:
        parts = [
            page.get("page_title") or "",
            page.get("cleaned_content") or "",
            json.dumps(page.get("metadata") or {}, ensure_ascii=False),
            json.dumps(page.get("structured_data") or [], ensure_ascii=False),
            json.dumps(page.get("contact_info") or {}, ensure_ascii=False),
            page.get("normalized_url") or page.get("page_url") or "",
        ]
        return "\n".join(parts).lower()

    @classmethod
    def verify_evidence(
        cls,
        evidence_list: List[Dict[str, Any]],
        fields_spec: List[Dict[str, Any]],
        pages: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Verify each LLM-supplied evidence entry against actual collected page content."""
        valid_keys = {f["key"] for f in fields_spec if f.get("active", True)}
        pages_by_id = {int(p["page_id"]): p for p in pages if p.get("page_id") is not None}
        corpus_by_id = {
            pid: cls._build_page_searchable_corpus(p) for pid, p in pages_by_id.items()
        }

        verified: List[Dict[str, Any]] = []
        for item in evidence_list or []:
            if not isinstance(item, dict):
                continue
            field_key = item.get("field_key")
            if field_key not in valid_keys:
                continue

            page_id = item.get("page_id")
            try:
                page_id_int = int(page_id)
            except (TypeError, ValueError):
                continue

            page = pages_by_id.get(page_id_int)
            if not page:
                continue

            page_norm_url = page.get("normalized_url") or page.get("page_url", "")
            raw_source_url = (item.get("source_url") or "").strip()
            try:
                norm_source_url = normalize_url(raw_source_url) if raw_source_url else page_norm_url
            except AICRMError:
                norm_source_url = raw_source_url

            if norm_source_url != page_norm_url and extract_domain(norm_source_url) != extract_domain(page_norm_url):
                continue

            quote = (item.get("quote") or "").strip()
            corpus = corpus_by_id.get(page_id_int, "")
            quote_norm = re.sub(r"\s+", " ", quote).strip().lower()
            corpus_norm = re.sub(r"\s+", " ", corpus)

            is_grounded = bool(quote_norm and quote_norm in corpus_norm)
            verified.append({
                "field_key": field_key,
                "page_id": page_id_int,
                "source_url": page_norm_url,
                "quote": quote,
                "verification_status": "verified" if is_grounded else "unverified",
            })
        return verified

    @staticmethod
    def _validate_value_against_type_and_rules(
        value: Any,
        field: Dict[str, Any],
    ) -> Optional[str]:
        data_type = field["data_type"]
        rule = field.get("validation_rule") or {}

        if data_type == "email":
            if not isinstance(value, str) or not EMAIL_VALID_RE.match(value):
                return "Invalid email format."
        elif data_type == "phone":
            digits = phone_digits(value)
            if not (7 <= len(digits) <= 15):
                return "Invalid phone number length."
        elif data_type == "url":
            parsed = urlparse(str(value))
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                return "Invalid HTTP/HTTPS URL."
        elif data_type == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                return "Value must be an integer."
        elif data_type == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Value must be numeric."
        elif data_type == "boolean":
            if not isinstance(value, bool):
                return "Value must be boolean."
        elif data_type == "list":
            if not isinstance(value, list) or not value:
                return "Value must be a non-empty list."
        else:
            if not isinstance(value, str):
                return "Value must be text."

        if isinstance(rule, dict):
            if isinstance(value, str):
                if "max_length" in rule and len(value) > int(rule["max_length"]):
                    return f"Exceeds maximum length of {rule['max_length']}."
                if "min_length" in rule and len(value) < int(rule["min_length"]):
                    return f"Shorter than minimum length of {rule['min_length']}."
                if "regex" in rule and not re.search(rule["regex"], value):
                    return "Does not match required pattern."
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if "min" in rule and value < rule["min"]:
                    return f"Value must be >= {rule['min']}."
                if "max" in rule and value > rule["max"]:
                    return f"Value must be <= {rule['max']}."
            if "allowed_values" in rule:
                allowed = rule["allowed_values"]
                if isinstance(value, list):
                    if any(item not in allowed for item in value):
                        return "Contains disallowed value."
                elif value not in allowed:
                    return f"Value must be one of: {allowed}."
        return None

    @classmethod
    def validate_extraction(
        cls,
        normalized_data: Dict[str, Any],
        fields_spec: List[Dict[str, Any]],
        verified_evidence: List[Dict[str, Any]],
        conflicts: Optional[List[Dict[str, Any]]] = None,
        input_website_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate normalized data, evidence grounding, conflicts, and identify missing fields."""
        evidence_by_key: Dict[str, List[Dict[str, Any]]] = {}
        for ev in verified_evidence:
            evidence_by_key.setdefault(ev["field_key"], []).append(ev)

        conflict_by_key: Dict[str, Dict[str, Any]] = {
            c["field_key"]: c for c in (conflicts or []) if isinstance(c, dict) and c.get("field_key")
        }

        field_results: Dict[str, Dict[str, Any]] = {}
        missing_fields: List[Dict[str, Any]] = []
        conflicting_fields: List[str] = []
        validation_errors: List[Dict[str, str]] = []
        required_valid = True

        for field in fields_spec:
            if not field.get("active", True):
                continue
            key = field["key"]
            is_required = bool(field.get("required"))
            priority = field.get("research_priority", "normal")
            value = normalized_data.get(key)
            evs = evidence_by_key.get(key, [])
            grounded_evs = [e for e in evs if e.get("verification_status") == "verified"]
            has_conflict = key in conflict_by_key and len(conflict_by_key[key].get("values") or []) > 1

            # Input website URL is grounded by user input
            is_user_input_website = bool(
                key == "website" and input_website_url and value
            )

            error_msg = None
            if value is None or value == [] or value == "":
                status = "missing"
                if is_required:
                    required_valid = False
                    validation_errors.append({"field_key": key, "message": "Required field is missing."})
                if is_required or priority in ("high", "normal"):
                    missing_fields.append({
                        "key": key,
                        "label": field.get("label", key),
                        "research_priority": priority,
                        "required": is_required,
                    })
            else:
                error_msg = cls._validate_value_against_type_and_rules(value, field)
                if error_msg:
                    status = "invalid"
                    if is_required:
                        required_valid = False
                    validation_errors.append({"field_key": key, "message": error_msg})
                elif has_conflict:
                    status = "conflicting"
                    conflicting_fields.append(key)
                elif not grounded_evs and not is_user_input_website:
                    status = "unverified"
                    if is_required or priority == "high":
                        missing_fields.append({
                            "key": key,
                            "label": field.get("label", key),
                            "research_priority": priority,
                            "required": is_required,
                            "reason": "unverified",
                        })
                else:
                    status = "valid"

            field_results[key] = {
                "status": status,
                "error": error_msg,
                "required": is_required,
                "research_priority": priority,
                "evidence": evs,
                "conflict": conflict_by_key.get(key),
            }

        # Sort missing fields: required first, then high > normal > low
        prio_rank = {"high": 0, "normal": 1, "low": 2}
        missing_fields.sort(
            key=lambda item: (0 if item["required"] else 1, prio_rank.get(item["research_priority"], 1))
        )

        return {
            "required_valid": required_valid,
            "fields": field_results,
            "missing_fields": missing_fields,
            "conflicting_fields": conflicting_fields,
            "errors": validation_errors,
        }
