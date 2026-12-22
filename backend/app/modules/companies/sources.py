"""Bounded website check for URLs explicitly added and approved by a user."""
from __future__ import annotations

import ipaddress
import json
import socket
import subprocess
import sys

import httpx
from fastapi import HTTPException

from app.modules.identity.keyring import runtime_keys
from app.modules.companies.files import parse_website_html
from app.modules.competitors.discovery_provider import DiscoverySettings

MAX_PAGE_BYTES = 1_000_000
MAX_FIRECRAWL_TEXT_CHARS = 200_000


def check_approved_website(url: str, *, navigation: dict | None = None, safe_http: bool = False) -> tuple[str, str, str | None, str | None]:
    """Fetch one page without following redirects, rejecting local/private hosts."""
    try:
        source = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise HTTPException(status_code=422, detail="Invalid website source URL") from exc
    host = source.raw_host.decode("ascii")
    if source.scheme not in {"http", "https"} or not host or source.userinfo:
        raise HTTPException(status_code=422, detail="Only approved HTTP or HTTPS sources can be checked")
    pdf = navigation is not None and source.path.lower().endswith(".pdf")
    safe_http = safe_http or pdf
    provider_mode = "SAFE_HTTP" if safe_http else _fetch_mode()
    port = source.port or (443 if source.scheme == "https" else 80)
    try:
        resolved = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return "UNAVAILABLE", provider_mode, None, "DNS_LOOKUP_FAILED"
    addresses = [ipaddress.ip_address(item[4][0]) for item in resolved]
    if not addresses or any(
        not address.is_global or address.is_multicast or address.is_reserved or "%" in str(address)
        for address in addresses
    ):
        return "ACCESS_ISSUE", provider_mode, None, "NON_PUBLIC_ADDRESS_BLOCKED"

    discovery_settings = runtime_keys(DiscoverySettings())
    firecrawl_key = discovery_settings.FIRECRAWL_API_KEY.get_secret_value().strip()
    use_firecrawl = discovery_settings.WEBSITE_FETCH_PROVIDER == "firecrawl" or (
        discovery_settings.WEBSITE_FETCH_PROVIDER == "auto" and bool(firecrawl_key)
    )
    if not safe_http and discovery_settings.WEBSITE_FETCH_PROVIDER == "firecrawl" and not firecrawl_key:
        return "UNAVAILABLE", "FIRECRAWL", None, "FIRECRAWL_NOT_CONFIGURED"
    if use_firecrawl and not safe_http:
        if navigation is not None:
            return _check_with_firecrawl(str(source), firecrawl_key, navigation)
        return _check_with_firecrawl(str(source), firecrawl_key)

    # Connect to a validated address while keeping the original HTTP and TLS hostname.
    authority = f"[{host}]" if ":" in host else host
    if source.port is not None:
        authority = f"{authority}:{source.port}"
    destination = source.copy_with(host=str(addresses[0]))
    try:
        with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client, client.stream(
            "GET", destination,
            headers={"Host": authority, "User-Agent": "MarketingIntelligenceSourceCheck/1.0"},
            extensions={"sni_hostname": host},
        ) as response:
            if response.is_redirect:
                return "NEEDS_REFRESH", "SAFE_HTTP", None, "REDIRECT_NOT_FOLLOWED"
            if response.status_code < 200 or response.status_code >= 300:
                return "ACCESS_ISSUE", "SAFE_HTTP", None, f"HTTP_{response.status_code}"
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if pdf and content_type != "application/pdf":
                return "PARTIAL", "SAFE_HTTP", None, "EXPECTED_PDF"
            if not pdf and content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
                return "PARTIAL", "SAFE_HTTP", None, "UNSUPPORTED_CONTENT_TYPE"
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > (5 * MAX_PAGE_BYTES if pdf else MAX_PAGE_BYTES):
                    return "PARTIAL", "SAFE_HTTP", None, "CONTENT_LIMIT_EXCEEDED"
                chunks.append(chunk)
            if pdf:
                return _read_pdf(b"".join(chunks), source.path.rsplit("/", 1)[-1])
            body = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
            if content_type == "text/plain":
                return "HEALTHY", "SAFE_HTTP", None, body[:200000]
            if navigation is not None:
                navigation["html"] = body
            title, text = parse_website_html(body)
            return "HEALTHY" if text else "PARTIAL", "SAFE_HTTP", title, text or None
    except httpx.TimeoutException:
        return "NEEDS_REFRESH", "SAFE_HTTP", None, "REQUEST_TIMEOUT"
    except httpx.HTTPError:
        return "UNAVAILABLE", "SAFE_HTTP", None, "REQUEST_FAILED"


def _read_pdf(data: bytes, name: str):
    if not data.startswith(b"%PDF-"):
        return "PARTIAL", "PDF", name, "INVALID_PDF"
    try:
        result = subprocess.run(
            [sys.executable, "-m", "app.modules.companies.pdf_text"], input=data,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return "PARTIAL", "PDF", name, "PDF_UNREADABLE_OR_TOO_LARGE"
    text = result.stdout.decode("utf8").strip()
    if not text:
        return "PARTIAL", "PDF", name, "NO_EXTRACTABLE_TEXT"
    return "HEALTHY", "PDF", name, text


def _fetch_mode() -> str:
    settings = runtime_keys(DiscoverySettings())
    key_set = bool(settings.FIRECRAWL_API_KEY.get_secret_value().strip())
    if settings.WEBSITE_FETCH_PROVIDER == "firecrawl" or (
        settings.WEBSITE_FETCH_PROVIDER == "auto" and key_set
    ):
        return "FIRECRAWL"
    return "SAFE_HTTP"


def _check_with_firecrawl(
    url: str,
    api_key: str,
    navigation: dict | None = None,
) -> tuple[str, str, str | None, str | None]:
    try:
        with httpx.Client(timeout=35) as client, client.stream(
            "POST",
            "https://api.firecrawl.dev/v2/scrape",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"url": url, "formats": ["markdown"]} if navigation is None else {
                "url": url, "formats": ["markdown", "links", "html"],
                "onlyMainContent": False, "maxAge": 0,
            },
        ) as response:
            if not response.is_success:
                error = (
                    "FIRECRAWL_AUTH_FAILED"
                    if response.status_code in {401, 403}
                    else "FIRECRAWL_RATE_LIMITED"
                    if response.status_code == 429
                    else f"FIRECRAWL_HTTP_{response.status_code}"
                )
                return "UNAVAILABLE", "FIRECRAWL", None, error
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > (5 * MAX_PAGE_BYTES if navigation is not None else MAX_PAGE_BYTES):
                    return "PARTIAL", "FIRECRAWL", None, "CONTENT_LIMIT_EXCEEDED"
                body.extend(chunk)
    except httpx.TimeoutException:
        return "NEEDS_REFRESH", "FIRECRAWL", None, "REQUEST_TIMEOUT"
    except httpx.RequestError:
        return "UNAVAILABLE", "FIRECRAWL", None, "REQUEST_FAILED"

    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "UNAVAILABLE", "FIRECRAWL", None, "INVALID_PROVIDER_RESPONSE"
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return "UNAVAILABLE", "FIRECRAWL", None, "PROVIDER_REQUEST_FAILED"
    data = payload.get("data")
    if not isinstance(data, dict):
        return "UNAVAILABLE", "FIRECRAWL", None, "INVALID_PROVIDER_RESPONSE"
    markdown = data.get("markdown")
    if not isinstance(markdown, str):
        return "UNAVAILABLE", "FIRECRAWL", None, "INVALID_PROVIDER_RESPONSE"
    metadata = data.get("metadata")
    if navigation is not None:
        if not isinstance(metadata, dict) or not metadata.get("url"):
            return "ACCESS_ISSUE", "FIRECRAWL", None, "UNVERIFIED_DESTINATION"
        if httpx.URL(metadata["url"]).copy_with(fragment=None) != httpx.URL(url).copy_with(fragment=None):
            return "ACCESS_ISSUE", "FIRECRAWL", None, "REDIRECT_REJECTED"
        if not 200 <= int(metadata.get("statusCode", 200)) < 300:
            return "ACCESS_ISSUE", "FIRECRAWL", None, "PAGE_UNAVAILABLE"
        navigation.update(html=data.get("html") or "", links=data.get("links") or [])
    title = metadata.get("title") if isinstance(metadata, dict) else None
    title = title[:500] if isinstance(title, str) and title.strip() else None
    content = markdown.strip()[:MAX_FIRECRAWL_TEXT_CHARS]
    return (
        "HEALTHY" if content else "PARTIAL",
        "FIRECRAWL",
        title,
        content or None,
    )
