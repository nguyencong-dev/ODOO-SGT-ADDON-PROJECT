# -*- coding: utf-8 -*-
import re
from typing import Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode

TRACKING_QUERY_PARAMS = frozenset({
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "_ga",
    "_gl",
    "ref",
    "source",
})

SKIP_EXTENSIONS = frozenset({
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".rar", ".7z", ".tar", ".gz",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp",
    ".mp3", ".mp4", ".avi", ".mov", ".wmv", ".wav",
    ".css", ".js", ".woff", ".woff2", ".ttf", ".eot",
    ".xml", ".json", ".exe", ".dmg", ".apk",
})

PAGINATION_FILTER_PATTERNS = (
    re.compile(r"[?&](page|p|paged|offset|limit|sort|order|filter)="),
    re.compile(r"/page/\d+/?$"),
)

PAGE_TYPE_RULES: List[Tuple[str, int, Tuple[str, ...]]] = [
    ("contact", 100, ("contact", "lien-he", "liên hệ", "get-in-touch", "reach-us", "support")),
    ("about", 95, ("about", "gioi-thieu", "giới thiệu", "who-we-are", "our-story", "overview")),
    ("company_profile", 90, ("company-profile", "profile", "ho-so", "hồ sơ", "enterprise", "corporate")),
    ("products", 70, ("product", "san-pham", "sản phẩm", "catalog", "catalogue", "solutions")),
    ("services", 70, ("service", "dich-vu", "dịch vụ", "capabilities", "what-we-do")),
    ("team", 65, ("team", "leadership", "management", "doi-ngu", "đội ngũ", "founders")),
    ("news", 25, ("news", "tin-tuc", "tin tức", "press", "media")),
    ("blog", 20, ("blog", "article", "bai-viet", "bài viết", "insights")),
]


def normalize_url(
    raw_url: str,
    preserve_trailing_slash: bool = False,
    preserve_query_params: bool = False,
) -> str:
    """Validate syntax/protocol and return canonical normalized HTTP(S) URL."""
    if not raw_url or not isinstance(raw_url, str):
        raise AICRMError(ErrorCode.INVALID_URL, "Website URL is required.")

    candidate = raw_url.strip()
    if "://" not in candidate and not candidate.startswith(("mailto:", "javascript:", "ftp:", "file:")):
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise AICRMError(
            ErrorCode.INVALID_URL,
            "Only HTTP and HTTPS website URLs are supported.",
            f"Unsupported scheme: {scheme}",
        )

    if parsed.username or parsed.password:
        raise AICRMError(
            ErrorCode.BLOCKED_URL,
            "Website URL must not contain embedded credentials.",
        )

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname or "." not in hostname and hostname != "localhost":
        raise AICRMError(
            ErrorCode.INVALID_URL,
            "Website URL must contain a valid domain name.",
            f"Invalid hostname in URL: {raw_url}",
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise AICRMError(ErrorCode.INVALID_URL, "Invalid port in website URL.", str(exc)) from exc

    if port is not None and port not in (80, 443, 8080, 8443):
        raise AICRMError(
            ErrorCode.BLOCKED_URL,
            "Only standard web ports (80, 443, 8080, 8443) are permitted.",
            f"Blocked port: {port}",
        )

    netloc = hostname
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{hostname}:{port}"

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if not preserve_trailing_slash and path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    if preserve_query_params:
        query = parsed.query
    else:
        filtered_qs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in TRACKING_QUERY_PARAMS and not k.lower().startswith("utm_")
        ]
        filtered_qs.sort(key=lambda item: (item[0], item[1]))
        query = urlencode(filtered_qs)

    return urlunparse((scheme, netloc, path, "", query, ""))


def resolve_redirect_url(base_url: str, location: str) -> Optional[str]:
    """Resolve an HTTP redirect Location preserving exact path trailing slash and query string."""
    if not location or not isinstance(location, str):
        return None
    cleaned = location.strip()
    if not cleaned or cleaned.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None
    joined = urljoin(base_url, cleaned)
    try:
        return normalize_url(joined, preserve_trailing_slash=True, preserve_query_params=True)
    except AICRMError:
        return None


def extract_domain(url: str) -> str:
    """Return normalized lowercase hostname without leading www."""
    hostname = (urlparse(url).hostname or "").lower().rstrip(".")
    if hostname.startswith("www."):
        return hostname[4:]
    return hostname


def is_same_domain(url: str, allowed_domains: Iterable[str]) -> bool:
    domain = extract_domain(url)
    if not domain:
        return False
    normalized_allowed = set()
    for d in allowed_domains:
        if not d:
            continue
        low = d.lower().rstrip(".")
        normalized_allowed.add(low[4:] if low.startswith("www.") else low)
    return domain in normalized_allowed


def resolve_internal_url(base_url: str, href: str) -> Optional[str]:
    """Resolve relative href against base_url and return normalized URL or None if non-crawlable."""
    if not href or not isinstance(href, str):
        return None
    cleaned = href.strip()
    if not cleaned or cleaned.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None
    joined = urljoin(base_url, cleaned)
    try:
        normalized = normalize_url(joined)
    except AICRMError:
        return None

    path_lower = urlparse(normalized).path.lower()
    if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return None
    return normalized


def is_pagination_or_filter_trap(url: str) -> bool:
    parsed = urlparse(url)
    path_and_query = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path
    return any(pattern.search(path_and_query.lower()) for pattern in PAGINATION_FILTER_PATTERNS)


def classify_page_type(url: str, anchor_text: str = "") -> Tuple[str, int]:
    """Classify page type and return (page_type, priority_score)."""
    parsed = urlparse(url)
    path = (parsed.path or "/").strip("/")
    if not path and not parsed.query:
        return "homepage", 100

    haystack = f"{parsed.path} {anchor_text}".lower()
    for page_type, priority, keywords in PAGE_TYPE_RULES:
        if any(kw in haystack for kw in keywords):
            return page_type, priority

    if is_pagination_or_filter_trap(url):
        return "other", 5
    return "other", 40
