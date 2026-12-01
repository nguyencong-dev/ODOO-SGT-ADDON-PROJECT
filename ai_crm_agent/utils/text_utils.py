# -*- coding: utf-8 -*-
import hashlib
import html
import re
from typing import Any, Dict, List

EMAIL_REGEX = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
PHONE_REGEX = re.compile(r"(?:\+?\d[\d\s.\-()]{7,18}\d)")

SOCIAL_URL_PATTERNS = {
    "facebook": re.compile(r"https?://(?:www\.|m\.)?facebook\.com/[^\s\"'<>]+", re.IGNORECASE),
    "linkedin": re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:company|in)/[^\s\"'<>]+", re.IGNORECASE),
    "zalo": re.compile(r"https?://(?:oa\.)?zalo\.me/[^\s\"'<>]+", re.IGNORECASE),
    "whatsapp": re.compile(r"https?://(?:wa\.me|chat\.whatsapp\.com|api\.whatsapp\.com)/[^\s\"'<>]+", re.IGNORECASE),
}

IGNORED_EMAIL_DOMAINS = frozenset({
    "example.com",
    "example.org",
    "sentry.io",
    "wixpress.com",
})


def clean_whitespace(text: str) -> str:
    if not text:
        return ""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    non_empty = [line for line in lines if line]
    return "\n".join(non_empty)


def compute_content_hash(content: str) -> str:
    return hashlib.sha256((content or "").encode("utf-8", errors="ignore")).hexdigest()


def truncate_text(text: str, max_chars: int) -> str:
    if not text or max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    return text[:max_chars]


def extract_emails_from_text(text: str) -> List[str]:
    if not text:
        return []
    found: List[str] = []
    seen: set[str] = set()
    for match in EMAIL_REGEX.findall(text):
        email = match.strip().lower().rstrip(".")
        domain = email.split("@", 1)[-1]
        if domain in IGNORED_EMAIL_DOMAINS:
            continue
        if email.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")):
            continue
        if email not in seen:
            seen.add(email)
            found.append(email)
    return found


def extract_phones_from_text(text: str) -> List[str]:
    if not text:
        return []
    found: List[str] = []
    seen: set[str] = set()
    for match in PHONE_REGEX.findall(text):
        raw = match.strip()
        digits = re.sub(r"\D", "", raw)
        if not (8 <= len(digits) <= 15):
            continue
        # Skip obvious date patterns like 2020-01-01
        if re.match(r"^(19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}$", raw):
            continue
        normalized = re.sub(r"\s+", " ", raw)
        if normalized not in seen:
            seen.add(normalized)
            found.append(normalized)
    return found


def extract_social_links(text: str) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {"facebook": [], "linkedin": [], "zalo": [], "whatsapp": []}
    if not text:
        return result
    for platform, pattern in SOCIAL_URL_PATTERNS.items():
        seen: set[str] = set()
        for url in pattern.findall(text):
            cleaned = url.rstrip(".,;)")
            if cleaned not in seen:
                seen.add(cleaned)
                result[platform].append(cleaned)
    return result


def search_excerpts(content: str, keywords: List[str], window: int = 260, max_excerpts: int = 5) -> List[str]:
    """Find short text snippets around keyword matches without RAG/embeddings."""
    if not content or not keywords:
        return []
    lower_content = content.lower()
    excerpts: List[str] = []
    used_ranges: List[tuple[int, int]] = []
    for kw in keywords:
        term = (kw or "").strip().lower()
        if len(term) < 2:
            continue
        start_pos = 0
        while len(excerpts) < max_excerpts:
            idx = lower_content.find(term, start_pos)
            if idx == -1:
                break
            left = max(0, idx - window // 2)
            right = min(len(content), idx + len(term) + window // 2)
            if not any(not (right < u_l or left > u_r) for u_l, u_r in used_ranges):
                used_ranges.append((left, right))
                excerpts.append(content[left:right].strip())
            start_pos = idx + len(term)
    return excerpts


def escape_html_text(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)
