# -*- coding: utf-8 -*-
import socket
from unittest.mock import MagicMock, patch

from odoo.tests.common import TransactionCase, tagged

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.crawler_service import CrawlerService
from ..utils.security_utils import is_public_ip, pinned_dns_context, validate_and_pin_url
from ..utils.url_utils import extract_domain, is_same_domain, normalize_url


def _make_response(status_code=200, body="", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
    resp.encoding = "utf-8"
    resp.apparent_encoding = "utf-8"
    raw = body.encode("utf-8")
    resp.iter_content = MagicMock(return_value=[raw] if raw else [])
    resp.close = MagicMock()
    return resp


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestCrawlerService(TransactionCase):
    def test_url_normalization_and_validation(self):
        self.assertEqual(
            normalize_url("HTTPS://WWW.Example.COM:443/about/?utm_source=fb&b=2&a=1#team"),
            "https://www.example.com/about?a=1&b=2",
        )
        self.assertEqual(extract_domain("https://www.example.com/contact"), "example.com")

        with self.assertRaises(AICRMError) as ctx:
            normalize_url("ftp://example.com/file")
        self.assertEqual(ctx.exception.error_code, ErrorCode.INVALID_URL.value)

        with self.assertRaises(AICRMError) as ctx2:
            normalize_url("https://user:pass@example.com/")
        self.assertEqual(ctx2.exception.error_code, ErrorCode.BLOCKED_URL.value)

    def test_ssrf_blocks_private_and_metadata_ips(self):
        self.assertFalse(is_public_ip("127.0.0.1"))
        self.assertFalse(is_public_ip("10.0.0.1"))
        self.assertFalse(is_public_ip("172.16.5.4"))
        self.assertFalse(is_public_ip("192.168.1.10"))
        self.assertFalse(is_public_ip("169.254.169.254"))
        self.assertFalse(is_public_ip("::1"))
        self.assertFalse(is_public_ip("::ffff:127.0.0.1"))
        self.assertTrue(is_public_ip("93.184.216.34"))

        for bad_url in (
            "http://localhost/admin",
            "http://127.0.0.1/status",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
        ):
            with self.assertRaises(AICRMError) as ctx:
                validate_and_pin_url(normalize_url(bad_url))
            self.assertEqual(ctx.exception.error_code, ErrorCode.BLOCKED_URL.value)

    def test_dns_rebinding_pinning_and_private_dns_rejection(self):
        fake_private_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 443))]
        with patch("odoo.addons.ai_crm_agent.utils.security_utils._ORIG_GETADDRINFO", return_value=fake_private_dns):
            with self.assertRaises(AICRMError) as ctx:
                validate_and_pin_url("https://rebind.example.com/")
            self.assertEqual(ctx.exception.error_code, ErrorCode.BLOCKED_URL.value)

        fake_public_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("odoo.addons.ai_crm_agent.utils.security_utils._ORIG_GETADDRINFO", return_value=fake_public_dns):
            host, pinned_ip = validate_and_pin_url("https://example.com/")
            self.assertEqual(host, "example.com")
            self.assertEqual(pinned_ip, "93.184.216.34")
            with pinned_dns_context(host, pinned_ip):
                res = socket.getaddrinfo("example.com", 443)
                self.assertEqual(res[0][4][0], "93.184.216.34")

    def test_redirect_to_private_or_external_domain_blocked(self):
        session = MagicMock()
        session.get.return_value = _make_response(
            status_code=302,
            headers={"Location": "http://127.0.0.1/internal", "Content-Type": "text/html"},
        )
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        with patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("example.com", "93.184.216.34")):
            with self.assertRaises(AICRMError) as ctx:
                crawler.fetch_page("https://example.com/", allowed_domains={"example.com"}, page_id=1)
            self.assertEqual(ctx.exception.error_code, ErrorCode.BLOCKED_URL.value)

    def test_initial_crawl_extracts_footer_contacts_and_json_ld(self):
        home_html = """
        <html>
            <head>
                <title>ABC Manufacturing Co., Ltd</title>
                <script type="application/ld+json">
                    {"@type": "Organization", "name": "ABC Manufacturing Co., Ltd"}
                </script>
            </head>
            <body>
                <main><h1>Welcome to ABC Manufacturing</h1><p>Industrial equipment supplier.</p></main>
                <nav><a href="/contact">Contact Us</a> <a href="https://evil.com/out">External</a></nav>
                <footer>Address: 123 Industrial Zone, Ho Chi Minh City</footer>
            </body>
        </html>
        """
        contact_html = """
        <html>
            <head><title>Contact - ABC Manufacturing</title></head>
            <body>
                <main><p>Reach us at sales@abcmfg.com or +84 28 3812 3456.</p></main>
            </body>
        </html>
        """

        def fake_get(url, **kwargs):
            if url.endswith("/robots.txt"):
                return _make_response(404, "")
            if url.endswith("/contact"):
                return _make_response(200, contact_html)
            return _make_response(200, home_html)

        session = MagicMock()
        session.get.side_effect = fake_get
        crawler = CrawlerService(rate_limit_delay=0, session=session)

        with patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("abcmfg.com", "93.184.216.34")):
            result = crawler.initial_crawl("https://abcmfg.com", initial_crawl_pages=3, max_crawl_depth=2)

        self.assertEqual(result["normalized_domain"], "abcmfg.com")
        self.assertEqual(len(result["pages"]), 2)
        home_page, contact_page = result["pages"]
        self.assertEqual(home_page.structured_data[0]["name"], "ABC Manufacturing Co., Ltd")
        self.assertIn("123 Industrial Zone", home_page.cleaned_content)
        self.assertIn("sales@abcmfg.com", contact_page.contact_info["emails"])
        # External link should not be included when allow_external_domains=False
        self.assertFalse(any("evil.com" in link["url"] for link in home_page.discovered_links))

    def test_redirect_preserves_trailing_slash_and_same_domain_prefix(self):
        self.assertTrue(is_same_domain("https://www.webco.com/about", {"www.webco.com"}))
        self.assertTrue(is_same_domain("https://webco.com/about", {"www.webco.com"}))

        def fake_get(url, **kwargs):
            if url.endswith("/robots.txt"):
                return _make_response(404, "")
            if url == "https://duykhanh.example/vi":
                return _make_response(
                    status_code=302,
                    headers={"Location": "https://duykhanh.example/vi/", "Content-Type": "text/html"},
                )
            if url == "https://duykhanh.example/vi/":
                return _make_response(
                    status_code=200,
                    body="<html><head><title>Duy Khanh</title></head><body><main>Duy Khanh Co Ltd</main></body></html>",
                )
            return _make_response(404, "")

        session = MagicMock()
        session.get.side_effect = fake_get
        crawler = CrawlerService(rate_limit_delay=0, session=session)
        with patch("odoo.addons.ai_crm_agent.services.crawler_service.validate_and_pin_url", return_value=("duykhanh.example", "93.184.216.34")):
            page = crawler.fetch_page("https://duykhanh.example/vi", allowed_domains={"duykhanh.example"}, page_id=1)

        self.assertEqual(page.page_url, "https://duykhanh.example/vi/")
        self.assertIn("Duy Khanh Co Ltd", page.cleaned_content)
