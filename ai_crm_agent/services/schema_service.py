# -*- coding: utf-8 -*-
import re
from typing import Any, Dict, List, Optional

FIELD_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")

SUPPORTED_DATA_TYPES = frozenset({
    "string",
    "text",
    "integer",
    "float",
    "boolean",
    "email",
    "phone",
    "url",
    "list",
})

ALLOWED_VALIDATION_RULE_KEYS = frozenset({
    "max_length",
    "min_length",
    "min",
    "max",
    "allowed_values",
    "regex",
})

# Strictly allowlisted writable crm.lead fields and their compatible extraction data types
CRM_WRITABLE_FIELD_ALLOWLIST: Dict[str, frozenset[str]] = {
    "partner_name": frozenset({"string"}),
    "contact_name": frozenset({"string"}),
    "function": frozenset({"string"}),
    "email_from": frozenset({"email", "string"}),
    "phone": frozenset({"phone", "string"}),
    "website": frozenset({"url", "string"}),
    "description": frozenset({"text", "string", "list", "url"}),
    "street": frozenset({"string", "text"}),
    "street2": frozenset({"string", "text"}),
    "city": frozenset({"string"}),
    "zip": frozenset({"string"}),
    "referred": frozenset({"string"}),
    "country_id": frozenset({"string"}),
    "state_id": frozenset({"string"}),
    "tag_ids": frozenset({"list", "string"}),
    # Optional custom / SGT CRM Lead fields (active when present on crm.lead)
    "mobile": frozenset({"phone", "string"}),
    "x_salutation": frozenset({"string"}),
    "x_firstname": frozenset({"string"}),
    "x_lastname": frozenset({"string"}),
    "x_type_contact": frozenset({"string"}),
    "x_fb_industry": frozenset({"string"}),
    "x_product_category": frozenset({"string", "list"}),
    "x_product_details": frozenset({"text", "string", "list"}),
    "x_url_fb_profile": frozenset({"url", "string"}),
    "x_url_zalo_group": frozenset({"url", "string"}),
    "x_url_whatsapp_group": frozenset({"url", "string"}),
    "x_social_page_url": frozenset({"url", "string"}),
    "x_social_profile_url": frozenset({"url", "string"}),
    "x_social_profile_name": frozenset({"string"}),
}


class SchemaService:
    """Pure Python service for template validation and dynamic JSON Schema generation."""

    @staticmethod
    def validate_field_key(key: str) -> None:
        if not key or not isinstance(key, str) or not FIELD_KEY_PATTERN.match(key):
            raise ValueError(
                f"Invalid field key '{key}'. Must match ^[a-z][a-z0-9_]{{1,63}}$."
            )

    @staticmethod
    def validate_data_type(data_type: str) -> None:
        if data_type not in SUPPORTED_DATA_TYPES:
            raise ValueError(f"Unsupported data type '{data_type}'.")

    @staticmethod
    def validate_validation_rule(rule: Any, data_type: str) -> None:
        if rule in (None, False, {}):
            return
        if not isinstance(rule, dict):
            raise ValueError("validation_rule must be a JSON object.")

        unknown_keys = set(rule.keys()) - ALLOWED_VALIDATION_RULE_KEYS
        if unknown_keys:
            raise ValueError(
                f"Unsupported validation rule keys: {', '.join(sorted(unknown_keys))}."
            )

        if "max_length" in rule and (
            not isinstance(rule["max_length"], int) or rule["max_length"] < 1
        ):
            raise ValueError("validation_rule.max_length must be a positive integer.")

        if "min_length" in rule and (
            not isinstance(rule["min_length"], int) or rule["min_length"] < 0
        ):
            raise ValueError("validation_rule.min_length must be a non-negative integer.")

        for bound_key in ("min", "max"):
            if bound_key in rule and not isinstance(rule[bound_key], (int, float)):
                raise ValueError(f"validation_rule.{bound_key} must be numeric.")

        if "min" in rule and "max" in rule and rule["min"] > rule["max"]:
            raise ValueError("validation_rule.min cannot exceed validation_rule.max.")

        if "allowed_values" in rule:
            if not isinstance(rule["allowed_values"], list) or not rule["allowed_values"]:
                raise ValueError("validation_rule.allowed_values must be a non-empty list.")

        if "regex" in rule:
            if not isinstance(rule["regex"], str) or not rule["regex"]:
                raise ValueError("validation_rule.regex must be a non-empty string.")
            try:
                re.compile(rule["regex"])
            except re.error as exc:
                raise ValueError(f"Invalid regex in validation_rule: {exc}") from exc

    @staticmethod
    def validate_crm_mapping(target_field_name: Optional[str], data_type: str) -> None:
        if not target_field_name:
            return
        if target_field_name not in CRM_WRITABLE_FIELD_ALLOWLIST:
            raise ValueError(
                f"CRM field '{target_field_name}' is not in the writable allowlist."
            )
        compatible_types = CRM_WRITABLE_FIELD_ALLOWLIST[target_field_name]
        if data_type not in compatible_types:
            raise ValueError(
                f"Data type '{data_type}' is incompatible with CRM field '{target_field_name}'."
            )

    @classmethod
    def validate_template_fields(cls, fields_spec: List[Dict[str, Any]]) -> None:
        seen_keys: set[str] = set()
        for field in fields_spec:
            key = field.get("key")
            data_type = field.get("data_type")
            cls.validate_field_key(key)
            if key in seen_keys:
                raise ValueError(f"Duplicate field key '{key}' in template.")
            seen_keys.add(key)
            cls.validate_data_type(data_type)
            cls.validate_validation_rule(field.get("validation_rule"), data_type)
            cls.validate_crm_mapping(field.get("target_field_name"), data_type)

    @staticmethod
    def _field_json_schema(field: Dict[str, Any]) -> Dict[str, Any]:
        data_type = field["data_type"]
        desc_parts: List[str] = []
        if field.get("label"):
            desc_parts.append(field["label"])
        if field.get("description"):
            desc_parts.append(field["description"])
        if field.get("extraction_instruction"):
            desc_parts.append(f"Instruction: {field['extraction_instruction']}")
        description = " - ".join(desc_parts)

        if data_type == "integer":
            prop: Dict[str, Any] = {"type": ["integer", "null"]}
        elif data_type == "float":
            prop = {"type": ["number", "null"]}
        elif data_type == "boolean":
            prop = {"type": ["boolean", "null"]}
        elif data_type == "list":
            prop = {
                "type": ["array", "null"],
                "items": {"type": "string"},
            }
        else:
            prop = {"type": ["string", "null"]}

        if description:
            prop["description"] = description
        return prop

    @classmethod
    def generate_data_schema(cls, fields_spec: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Generate strict JSON Schema for the extracted `data` object."""
        active_fields = [f for f in fields_spec if f.get("active", True)]
        cls.validate_template_fields(active_fields)

        properties: Dict[str, Any] = {}
        required_keys: List[str] = []
        for field in active_fields:
            key = field["key"]
            properties[key] = cls._field_json_schema(field)
            required_keys.append(key)

        return {
            "type": "object",
            "properties": properties,
            "required": required_keys,
            "additionalProperties": False,
        }

    @classmethod
    def generate_json_schema(cls, fields_spec: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Generate full strict Structured Output JSON Schema (data + evidence + conflicts)."""
        data_schema = cls.generate_data_schema(fields_spec)
        return {
            "type": "object",
            "properties": {
                "data": data_schema,
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "field_key": {"type": "string"},
                            "page_id": {"type": "integer"},
                            "source_url": {"type": "string"},
                            "quote": {"type": "string"},
                        },
                        "required": ["field_key", "page_id", "source_url", "quote"],
                        "additionalProperties": False,
                    },
                },
                "conflicts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "field_key": {"type": "string"},
                            "values": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "source_urls": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": ["field_key", "values", "source_urls"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["data", "evidence", "conflicts"],
            "additionalProperties": False,
        }

    @classmethod
    def build_field_instructions(cls, fields_spec: List[Dict[str, Any]]) -> str:
        """Render clean per-field extraction instructions for the LLM prompt."""
        lines: List[str] = []
        for field in sorted(
            (f for f in fields_spec if f.get("active", True)),
            key=lambda item: (item.get("sequence", 10), item.get("key", "")),
        ):
            req_tag = "required_for_crm" if field.get("required") else "optional"
            parts = [
                f"- {field['key']} ({field['data_type']}, {req_tag}, priority={field.get('research_priority', 'normal')})"
            ]
            if field.get("description"):
                parts.append(f"Description: {field['description']}")
            if field.get("extraction_instruction"):
                parts.append(f"Instruction: {field['extraction_instruction']}")
            rule = field.get("validation_rule") or {}
            if isinstance(rule, dict) and rule.get("allowed_values"):
                parts.append(f"Allowed values: {rule['allowed_values']}")
            lines.append(" | ".join(parts))
        return "\n".join(lines)
