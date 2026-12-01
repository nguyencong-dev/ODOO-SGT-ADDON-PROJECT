# -*- coding: utf-8 -*-
import contextlib
import ipaddress
import socket
import threading
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode

BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
})

BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
    ".arpa",
)

# AWS/GCP/Azure/Alibaba metadata IPs & CGNAT range
CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
AWS_IPV6_METADATA = ipaddress.ip_address("fd00:ec2::254")

_PINNED_DNS_LOCAL = threading.local()
_ORIG_GETADDRINFO = socket.getaddrinfo


def _get_pinned_map() -> Dict[str, str]:
    mapping = getattr(_PINNED_DNS_LOCAL, "host_ip_map", None)
    if mapping is None:
        mapping = {}
        _PINNED_DNS_LOCAL.host_ip_map = mapping
    return mapping


def _pinned_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    mapping = getattr(_PINNED_DNS_LOCAL, "host_ip_map", None)
    if mapping and isinstance(host, str):
        pinned_ip = mapping.get(host.lower())
        if pinned_ip:
            ip_obj = ipaddress.ip_address(pinned_ip)
            af = socket.AF_INET6 if ip_obj.version == 6 else socket.AF_INET
            socktype = type or socket.SOCK_STREAM
            effective_port = int(port) if port else 0
            sockaddr = (pinned_ip, effective_port, 0, 0) if ip_obj.version == 6 else (pinned_ip, effective_port)
            return [(af, socktype, proto or socket.IPPROTO_TCP, "", sockaddr)]
    return _ORIG_GETADDRINFO(host, port, family, type, proto, flags)


# Install thread-local-aware DNS pinner wrapper once at import time
socket.getaddrinfo = _pinned_getaddrinfo


def is_public_ip(ip_str: str) -> bool:
    """Return True only if IP is globally routable and not private/reserved/metadata."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        return False

    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in CGNAT_NETWORK:
        return False
    if ip_obj == AWS_IPV6_METADATA:
        return False
    return True


def validate_hostname_syntax(hostname: str) -> None:
    if not hostname:
        raise AICRMError(ErrorCode.INVALID_URL, "Missing hostname in URL.")

    host = hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES or any(host.endswith(suffix) for suffix in BLOCKED_SUFFIXES):
        raise AICRMError(
            ErrorCode.BLOCKED_URL,
            "Access to internal or local hostnames is blocked.",
            f"Blocked hostname: {host}",
        )

    # Reject raw IP literals that are non-public
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return

    if not is_public_ip(host):
        raise AICRMError(
            ErrorCode.BLOCKED_URL,
            "Access to private or reserved IP addresses is blocked.",
            f"Blocked IP literal: {host}",
        )


def resolve_and_validate_host(hostname: str, port: int = 443) -> str:
    """Resolve DNS using original getaddrinfo, validate all returned IPs, and return primary public IP."""
    validate_hostname_syntax(hostname)
    host = hostname.lower().rstrip(".")
    try:
        addr_infos = _ORIG_GETADDRINFO(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise AICRMError(
            ErrorCode.WEBSITE_UNAVAILABLE,
            "Unable to resolve website domain name.",
            f"DNS resolution failed for {host}: {exc}",
        ) from exc

    resolved_ips: List[str] = []
    for info in addr_infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip_str = sockaddr[0]
        if not is_public_ip(ip_str):
            raise AICRMError(
                ErrorCode.BLOCKED_URL,
                "Website resolves to a restricted network address.",
                f"SSRF blocked {host} -> {ip_str}",
            )
        if ip_str not in resolved_ips:
            resolved_ips.append(ip_str)

    if not resolved_ips:
        raise AICRMError(
            ErrorCode.WEBSITE_UNAVAILABLE,
            "Website domain did not resolve to any reachable public IP.",
            f"Empty DNS answer for {host}",
        )

    return resolved_ips[0]


def validate_and_pin_url(url: str) -> Tuple[str, str]:
    """Validate URL host/port and resolve+validate its public IP for connection pinning."""
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower().rstrip(".")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    pinned_ip = resolve_and_validate_host(hostname, port)
    return hostname, pinned_ip


@contextlib.contextmanager
def pinned_dns_context(hostname: str, pinned_ip: str):
    """Pin DNS resolution in the current thread so urllib3 connects strictly to the validated IP."""
    mapping = _get_pinned_map()
    key = hostname.lower().rstrip(".")
    previous = mapping.get(key)
    mapping[key] = pinned_ip
    try:
        yield
    finally:
        if previous is None:
            mapping.pop(key, None)
        else:
            mapping[key] = previous
