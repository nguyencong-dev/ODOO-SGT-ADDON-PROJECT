# -*- coding: utf-8 -*-
import json
import logging
import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
import trafilatura
from bs4 import BeautifulSoup

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..utils.security_utils import pinned_dns_context, validate_and_pin_url
from ..utils.text_utils import (
    SOCIAL_URL_PATTERNS,
    clean_whitespace,
    compute_content_hash,
    extract_emails_from_text,
    extract_phones_from_text,
    extract_social_links,
    truncate_text,
)
from ..utils.url_utils import (
    classify_page_type,
    extract_domain,
    is_pagination_or_filter_trap,
    is_same_domain,
    normalize_url,
    resolve_internal_url,
    resolve_redirect_url,
)

_logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "OdooAICRMAgent/1.0 (+internal-company-research)"
MAX_REDIRECTS = 5
MAX_SITEMAP_FILES = 3
MAX_SITEMAP_URLS = 200


@dataclass
class CrawledPage:
    page_id: int
    page_url: str
    normalized_url: str
    page_title: str
    page_type: str
    cleaned_content: str
    metadata: Dict[str, Any]
    structured_data: List[Dict[str, Any]]
    content_hash: str
    crawl_depth: int
    http_status: int
    crawl_status: str
    discovered_links: List[Dict[str, Any]] = field(default_factory=list)
    contact_info: Dict[str, Any] = field(default_factory=dict)
    error_message: str = ""


class CrawlerService:
    """Secure SSRF-hardened website crawler and HTML/JSON-LD extractor."""

    def __init__(
        self,
        connect_timeout: int = 5,
        read_timeout: int = 15,
        max_response_size_bytes: int = 2 * 1024 * 1024,
        max_cleaned_content_chars: int = 100000,
        allow_external_domains: bool = False,
        enable_dynamic_crawling: bool = False,
        rate_limit_delay: float = 0.2,
        session: Optional[requests.Session] = None,
    ):
        self.connect_timeout = max(1, int(connect_timeout))
        self.read_timeout = max(1, int(read_timeout))
        self.max_response_size_bytes = max(1024, int(max_response_size_bytes))
        self.max_cleaned_content_chars = max(1000, int(max_cleaned_content_chars))
        self.allow_external_domains = bool(allow_external_domains)
        self.enable_dynamic_crawling = bool(enable_dynamic_crawling)
        self.rate_limit_delay = max(0.0, float(rate_limit_delay))
        self._last_domain_request: Dict[str, float] = {}
        self._robots_cache: Dict[str, Optional[RobotFileParser]] = {}
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": DEFAULT_USER_AGENT})

    def _apply_rate_limit(self, domain: str) -> None:
        if self.rate_limit_delay <= 0 or not domain:
            return
        last_ts = self._last_domain_request.get(domain)
        if last_ts is not None:
            elapsed = time.monotonic() - last_ts
            if elapsed < self.rate_limit_delay:
                time.sleep(self.rate_limit_delay - elapsed)
        self._last_domain_request[domain] = time.monotonic()

    def _safe_http_get(
        self,
        url: str,
        allowed_domains: Set[str],
        enforce_scope: bool = True,
    ) -> Tuple[str, int, str, str]:
        """Fetch URL safely with SSRF check, DNS pinning, redirect validation, and size cap."""
        current_url = normalize_url(url, preserve_trailing_slash=True, preserve_query_params=True)
        seen_redirect_urls: Set[str] = {current_url}

        for _redirect_step in range(MAX_REDIRECTS + 1):
            if enforce_scope and not self.allow_external_domains:
                if not is_same_domain(current_url, allowed_domains):
                    raise AICRMError(
                        ErrorCode.BLOCKED_URL,
                        "Redirect or URL points outside allowed website domain.",
                        f"Out-of-scope URL: {current_url}",
                    )

            hostname, pinned_ip = validate_and_pin_url(current_url)
            self._apply_rate_limit(extract_domain(current_url))

            try:
                with pinned_dns_context(hostname, pinned_ip):
                    response = self.session.get(
                        current_url,
                        timeout=(self.connect_timeout, self.read_timeout),
                        allow_redirects=False,
                        stream=True,
                    )
            except requests.Timeout as exc:
                raise AICRMError(
                    ErrorCode.CRAWL_TIMEOUT,
                    "Website took too long to respond.",
                    f"Timeout fetching {current_url}: {exc}",
                ) from exc
            except requests.RequestException as exc:
                raise AICRMError(
                    ErrorCode.WEBSITE_UNAVAILABLE,
                    "Unable to connect to the target website.",
                    f"Request error for {current_url}: {exc}",
                ) from exc

            status = response.status_code
            if 300 <= status < 400 and response.headers.get("Location"):
                location = response.headers["Location"]
                response.close()
                next_url = resolve_redirect_url(current_url, location)
                if not next_url:
                    raise AICRMError(
                        ErrorCode.BLOCKED_URL,
                        "Website redirected to an invalid or unsupported URL.",
                        f"Invalid redirect from {current_url} -> {location}",
                    )
                if next_url in seen_redirect_urls:
                    raise AICRMError(
                        ErrorCode.WEBSITE_UNAVAILABLE,
                        "Website entered a redirect loop.",
                        f"Redirect loop at {current_url} -> {next_url}",
                    )
                seen_redirect_urls.add(next_url)
                current_url = next_url
                continue

            if status in (401, 403):
                response.close()
                raise AICRMError(
                    ErrorCode.WEBSITE_ACCESS_DENIED,
                    f"Website denied access (HTTP {status}).",
                    f"HTTP {status} at {current_url}",
                )
            if status >= 400:
                response.close()
                raise AICRMError(
                    ErrorCode.WEBSITE_UNAVAILABLE,
                    f"Website returned HTTP {status}.",
                    f"HTTP {status} at {current_url}",
                )

            content_length = response.headers.get("Content-Length")
            if content_length and content_length.isdigit():
                if int(content_length) > self.max_response_size_bytes:
                    response.close()
                    raise AICRMError(
                        ErrorCode.CONTENT_TOO_LARGE,
                        "Website response exceeds configured size limit.",
                        f"Content-Length {content_length} > {self.max_response_size_bytes}",
                    )

            chunks: List[bytes] = []
            total_bytes = 0
            try:
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    if total_bytes > self.max_response_size_bytes:
                        raise AICRMError(
                            ErrorCode.CONTENT_TOO_LARGE,
                            "Website response exceeds configured size limit.",
                            f"Downloaded > {self.max_response_size_bytes} bytes from {current_url}",
                        )
                    chunks.append(chunk)
            finally:
                response.close()

            encoding = response.encoding or response.apparent_encoding or "utf-8"
            body = b"".join(chunks).decode(encoding, errors="replace")
            content_type = (response.headers.get("Content-Type") or "").lower()
            return current_url, status, content_type, body

        raise AICRMError(
            ErrorCode.WEBSITE_UNAVAILABLE,
            "Too many redirects while accessing the website.",
            f"Exceeded {MAX_REDIRECTS} redirects from {url}",
        )

    def _get_robots_parser(self, base_url: str, allowed_domains: Set[str]) -> Optional[RobotFileParser]:
        domain = extract_domain(base_url)
        if domain in self._robots_cache:
            return self._robots_cache[domain]
        parsed = urlparse(base_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        parser: Optional[RobotFileParser] = None
        try:
            _, status, _, body = self._safe_http_get(
                robots_url, allowed_domains=allowed_domains, enforce_scope=True
            )
            if status == 200 and body:
                rp = RobotFileParser()
                rp.parse(body.splitlines())
                parser = rp
        except AICRMError:
            parser = None
        self._robots_cache[domain] = parser
        return parser

    def is_allowed_by_robots(self, url: str, allowed_domains: Set[str]) -> bool:
        parser = self._get_robots_parser(url, allowed_domains)
        if not parser:
            return True
        return parser.can_fetch(DEFAULT_USER_AGENT, url)

    @staticmethod
    def _extract_json_ld(soup: BeautifulSoup) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            raw = (script.string or script.get_text() or "").strip()
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    results.append(parsed)
                elif isinstance(parsed, list):
                    results.extend(item for item in parsed if isinstance(item, dict))
            except json.JSONDecodeError:
                continue
        return results

    @staticmethod
    def _extract_metadata(soup: BeautifulSoup, page_url: str) -> Dict[str, Any]:
        meta: Dict[str, Any] = {
            "title": "",
            "description": "",
            "canonical_url": "",
            "og": {},
        }
        if soup.title and soup.title.string:
            meta["title"] = clean_whitespace(soup.title.string)

        for tag in soup.find_all("meta"):
            name = (tag.get("name") or "").strip().lower()
            prop = (tag.get("property") or "").strip().lower()
            content = (tag.get("content") or "").strip()
            if not content:
                continue
            if name == "description" and not meta["description"]:
                meta["description"] = content
            elif prop.startswith("og:"):
                meta["og"][prop] = content

        canonical = soup.find("link", rel=lambda val: val and "canonical" in [v.lower() for v in (val if isinstance(val, list) else [val])])
        if canonical and canonical.get("href"):
            resolved = resolve_internal_url(page_url, canonical["href"])
            if resolved:
                meta["canonical_url"] = resolved

        return meta

    def _extract_links(
        self,
        soup: BeautifulSoup,
        page_url: str,
        allowed_domains: Set[str],
    ) -> List[Dict[str, Any]]:
        links: List[Dict[str, Any]] = []
        seen: Set[str] = set()
        for idx, anchor in enumerate(soup.find_all("a", href=True), start=1):
            resolved = resolve_internal_url(page_url, anchor.get("href", ""))
            if not resolved or resolved in seen:
                continue
            if not self.allow_external_domains and not is_same_domain(resolved, allowed_domains):
                continue
            if is_pagination_or_filter_trap(resolved):
                continue
            seen.add(resolved)
            anchor_text = clean_whitespace(anchor.get_text(" ", strip=True))[:120]
            page_type, priority = classify_page_type(resolved, anchor_text)
            links.append({
                "link_id": f"lnk_{idx}",
                "url": resolved,
                "anchor_text": anchor_text,
                "page_type": page_type,
                "priority": priority,
            })
        links.sort(key=lambda item: (-item["priority"], len(item["url"])))
        return links

    def parse_html(
        self,
        html_body: str,
        page_url: str,
        allowed_domains: Set[str],
        page_id: int,
        crawl_depth: int,
        http_status: int,
    ) -> CrawledPage:
        soup = BeautifulSoup(html_body or "", "html.parser")
        metadata = self._extract_metadata(soup, page_url)
        structured_data = self._extract_json_ld(soup)
        discovered_links = self._extract_links(soup, page_url, allowed_domains)

        # Preserve footer text because company emails, phones, tax codes often live in <footer>
        footer_texts: List[str] = []
        for footer in soup.find_all("footer"):
            txt = clean_whitespace(footer.get_text(" ", strip=True))
            if txt:
                footer_texts.append(txt)

        # Also extract mailto:, tel:, and external social profile/group links before stripping noise tags
        href_contacts: List[str] = []
        href_socials: List[str] = []
        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if href.lower().startswith(("mailto:", "tel:")):
                href_contacts.append(href.split(":", 1)[1].split("?", 1)[0].strip())
            elif any(pattern.search(href) for pattern in SOCIAL_URL_PATTERNS.values()):
                href_socials.append(href)

        main_text = ""
        try:
            main_text = trafilatura.extract(
                html_body or "",
                include_comments=False,
                include_tables=True,
                no_fallback=False,
            ) or ""
        except Exception:
            main_text = ""

        if not main_text:
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            main_text = soup.get_text("\n", strip=True)

        parts = [clean_whitespace(main_text)]
        for ftxt in footer_texts:
            if ftxt and ftxt not in parts[0]:
                parts.append(f"[Footer]\n{ftxt}")
        if href_contacts:
            parts.append("[Contact Links]\n" + "\n".join(dict.fromkeys(href_contacts)))
        if href_socials:
            parts.append("[Social Links]\n" + "\n".join(dict.fromkeys(href_socials)))

        combined_content = truncate_text(
            clean_whitespace("\n\n".join(p for p in parts if p)),
            self.max_cleaned_content_chars,
        )

        contact_text = f"{combined_content}\n" + "\n".join(href_contacts)
        all_links_text = " ".join(l["url"] for l in discovered_links) + " " + (html_body or "")
        social_links = extract_social_links(all_links_text)
        contact_info = {
            "emails": extract_emails_from_text(contact_text),
            "phones": extract_phones_from_text(contact_text),
            "social_links": social_links,
        }

        page_type, _ = classify_page_type(page_url, metadata.get("title", ""))
        normalized_url = normalize_url(page_url)

        return CrawledPage(
            page_id=page_id,
            page_url=page_url,
            normalized_url=normalized_url,
            page_title=metadata.get("title") or normalized_url,
            page_type=page_type,
            cleaned_content=combined_content,
            metadata=metadata,
            structured_data=structured_data,
            content_hash=compute_content_hash(combined_content),
            crawl_depth=crawl_depth,
            http_status=http_status,
            crawl_status="fetched",
            discovered_links=discovered_links,
            contact_info=contact_info,
        )

    @staticmethod
    def _looks_like_thin_spa_html(html_body: str) -> bool:
        """Detect client-rendered SPA shells that contain almost no static readable text."""
        if not html_body:
            return True
        if not re.search(
            r"""(?:id\s*=\s*["'](?:root|app|__next)["']|__nuxt__|type\s*=\s*["']module["'])""",
            html_body,
            re.IGNORECASE,
        ):
            return False
        soup = BeautifulSoup(html_body, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        visible_text = clean_whitespace(soup.get_text(" ", strip=True))
        return len(visible_text) < 250

    def _render_dynamic_html(self, url: str, allowed_domains: Set[str]) -> Optional[str]:
        """Best-effort JS rendering via optional Playwright, enforcing SSRF/domain scope."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            _logger.debug(
                "Dynamic crawling enabled, but playwright is not installed; keeping static HTML for %s",
                url,
            )
            return None

        timeout_ms = max(3000, self.read_timeout * 1000)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    context = browser.new_context(user_agent=DEFAULT_USER_AGENT)
                    page = context.new_page()

                    def _route_guard(route):
                        req_url = route.request.url
                        if not req_url.startswith(("http://", "https://")):
                            route.abort()
                            return
                        try:
                            if not self.allow_external_domains and not is_same_domain(req_url, allowed_domains):
                                route.abort()
                                return
                            validate_and_pin_url(req_url)
                        except AICRMError:
                            route.abort()
                            return
                        route.continue_()

                    page.route("**/*", _route_guard)
                    page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                    return page.content()
                finally:
                    browser.close()
        except Exception as exc:
            _logger.warning("Dynamic Playwright rendering failed for %s: %s", url, exc)
            return None

    def fetch_page(
        self,
        url: str,
        allowed_domains: Set[str],
        page_id: int,
        crawl_depth: int = 0,
    ) -> CrawledPage:
        normalized = normalize_url(url)
        if not self.is_allowed_by_robots(normalized, allowed_domains):
            raise AICRMError(
                ErrorCode.WEBSITE_ACCESS_DENIED,
                "Crawling this path is disallowed by website robots.txt.",
                f"robots.txt disallow: {normalized}",
            )
        final_url, status, content_type, body = self._safe_http_get(
            normalized, allowed_domains=allowed_domains, enforce_scope=True
        )
        if "text/html" not in content_type and "xhtml" not in content_type and "<html" not in body[:500].lower():
            raise AICRMError(
                ErrorCode.EMPTY_WEBSITE_CONTENT,
                "URL did not return HTML content.",
                f"Content-Type={content_type} for {final_url}",
            )
        if self.enable_dynamic_crawling and self._looks_like_thin_spa_html(body):
            rendered = self._render_dynamic_html(final_url, allowed_domains)
            if rendered and len(rendered) > len(body):
                body = rendered
        return self.parse_html(
            html_body=body,
            page_url=final_url,
            allowed_domains=allowed_domains,
            page_id=page_id,
            crawl_depth=crawl_depth,
            http_status=status,
        )

    def search_sitemap(
        self,
        start_url: str,
        allowed_domains: Set[str],
        keywords: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        parsed = urlparse(normalize_url(start_url))
        candidate_sitemaps = deque([f"{parsed.scheme}://{parsed.netloc}/sitemap.xml"])
        visited_sitemaps: Set[str] = set()
        found_urls: List[Dict[str, Any]] = []
        seen_urls: Set[str] = set()
        kw_lower = [k.strip().lower() for k in (keywords or []) if k and k.strip()]

        while candidate_sitemaps and len(visited_sitemaps) < MAX_SITEMAP_FILES:
            sm_url = candidate_sitemaps.popleft()
            if sm_url in visited_sitemaps:
                continue
            visited_sitemaps.add(sm_url)
            try:
                _, status, _, body = self._safe_http_get(
                    sm_url, allowed_domains=allowed_domains, enforce_scope=True
                )
                if status != 200 or not body:
                    continue
            except AICRMError:
                continue

            soup = BeautifulSoup(body, "xml")
            for sub in soup.find_all("sitemap"):
                loc = sub.find("loc")
                if loc and loc.text:
                    sub_norm = resolve_internal_url(sm_url, loc.text.strip())
                    if sub_norm and is_same_domain(sub_norm, allowed_domains):
                        candidate_sitemaps.append(sub_norm)

            for url_tag in soup.find_all("url"):
                loc = url_tag.find("loc")
                if not loc or not loc.text:
                    continue
                norm = resolve_internal_url(sm_url, loc.text.strip())
                if not norm or norm in seen_urls:
                    continue
                if not self.allow_external_domains and not is_same_domain(norm, allowed_domains):
                    continue
                if kw_lower and not any(kw in norm.lower() for kw in kw_lower):
                    continue
                seen_urls.add(norm)
                page_type, priority = classify_page_type(norm)
                found_urls.append({
                    "url": norm,
                    "page_type": page_type,
                    "priority": priority,
                })
                if len(found_urls) >= MAX_SITEMAP_URLS:
                    break

        found_urls.sort(key=lambda item: (-item["priority"], len(item["url"])))
        return found_urls[:50]

    def initial_crawl(
        self,
        start_url: str,
        initial_crawl_pages: int = 3,
        max_crawl_depth: int = 2,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """Run deterministic priority-based BFS initial crawl starting at start_url."""
        normalized_start = normalize_url(start_url)
        allowed_domains = {extract_domain(normalized_start)}
        pages: List[CrawledPage] = []
        visited_urls: Set[str] = set()
        seen_hashes: Set[str] = set()
        discovered_pool: Dict[str, Dict[str, Any]] = {}

        # Queue of (priority, depth, url)
        frontier: List[Tuple[int, int, str]] = [(1000, 0, normalized_start)]
        next_page_id = 1

        while frontier and len(pages) < max(1, initial_crawl_pages):
            if cancel_check and cancel_check():
                raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")

            frontier.sort(key=lambda item: (-item[0], item[1], len(item[2])))
            _, depth, target_url = frontier.pop(0)
            if target_url in visited_urls or depth > max_crawl_depth:
                continue

            visited_urls.add(target_url)
            try:
                page = self.fetch_page(
                    target_url,
                    allowed_domains=allowed_domains,
                    page_id=next_page_id,
                    crawl_depth=depth,
                )
            except AICRMError as exc:
                if len(pages) == 0 and target_url == normalized_start:
                    raise
                _logger.info("Skipping %s during initial crawl: %s", target_url, exc.technical_detail)
                continue

            next_page_id += 1
            if page.content_hash and page.content_hash in seen_hashes:
                page.crawl_status = "duplicate"
            else:
                if page.content_hash:
                    seen_hashes.add(page.content_hash)
                pages.append(page)

            for link in page.discovered_links:
                l_url = link["url"]
                if l_url not in discovered_pool:
                    discovered_pool[l_url] = link
                if (
                    l_url not in visited_urls
                    and depth + 1 <= max_crawl_depth
                    and link["priority"] >= 60
                ):
                    frontier.append((link["priority"], depth + 1, l_url))

        if not pages:
            raise AICRMError(
                ErrorCode.EMPTY_WEBSITE_CONTENT,
                "Could not collect readable content from the website.",
            )

        return {
            "normalized_start_url": normalized_start,
            "normalized_domain": extract_domain(normalized_start),
            "allowed_domains": sorted(allowed_domains),
            "pages": pages,
            "visited_urls": sorted(visited_urls),
            "discovered_links": sorted(
                discovered_pool.values(), key=lambda x: (-x["priority"], len(x["url"]))
            ),
        }
