# -*- coding: utf-8 -*-
import re
from typing import Any, List, Optional


LEGAL_SUFFIX_PATTERN = re.compile(
    r"\b(co\.?,?\s*ltd\.?|ltd\.?|llc|inc\.?|corp\.?|corporation|jsc|tnhh|cổ phần|gmbh|pte\.?\s*ltd\.?)\b",
    re.IGNORECASE,
)


def normalize_company_name(name: Optional[str]) -> Optional[str]:
    if not name or not isinstance(name, str):
        return None
    cleaned = re.sub(r"\s+", " ", name).strip()
    return cleaned or None


def company_name_match_key(name: Optional[str]) -> str:
    """Return simplified lowercase key for company name duplicate comparison."""
    cleaned = normalize_company_name(name)
    if not cleaned:
        return ""
    stripped = LEGAL_SUFFIX_PATTERN.sub("", cleaned.lower())
    stripped = re.sub(r"[^a-z0-9\u00C0-\u024F\u1E00-\u1EFF]+", " ", stripped)
    return re.sub(r"\s+", " ", stripped).strip()


def normalize_email(email: Optional[str]) -> Optional[str]:
    if not email or not isinstance(email, str):
        return None
    cleaned = email.strip().lower()
    return cleaned or None


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    if not phone or not isinstance(phone, str):
        return None
    cleaned = re.sub(r"\s+", " ", phone).strip()
    return cleaned or None


def phone_digits(phone: Optional[str]) -> str:
    if not phone:
        return ""
    return re.sub(r"\D", "", str(phone))


def normalize_list_values(values: Any) -> Optional[List[str]]:
    if values is None:
        return None
    if isinstance(values, str):
        items = [part.strip() for part in re.split(r"[,;\n]+", values) if part.strip()]
    elif isinstance(values, (list, tuple)):
        items = [str(item).strip() for item in values if item is not None and str(item).strip()]
    else:
        return None

    deduped: List[str] = []
    seen: set[str] = set()
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped or None
