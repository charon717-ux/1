"""Async-safe URL validation and bounded fetch for public ``.gov.cn`` content.

Extracted from ``app/cli/policy_source_snapshots.py`` so runtime services
(e.g. the P2-6B web search tool) reuse the same security posture without
importing a CLI module:

* HTTPS + ``.gov.cn`` host only — no credentials in the URL, port 443 only;
* DNS rebinding protection — the host resolves to global IP addresses only
  (never loopback / private / link-local / multicast);
* bounded streaming download with a hard byte cap;
* PDF / HTML visible-text extraction.

These are runtime versions of the snapshot pipeline's sync helpers. The
semantics match the CLI exactly; only the transport is ``httpx.AsyncClient``.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from app.parsers.pdf import PdfDocumentParser


class WebFetchError(RuntimeError):
    """Stable, machine-readable failure for a bounded web fetch."""

    def __init__(self, message: str, *, code: str = "WEB_FETCH_FAILED") -> None:
        self.code = code
        super().__init__(message)


async def validate_gov_url(url: str) -> None:
    """Reject anything that is not an HTTPS ``.gov.cn`` host reaching the public net.

    Checks the *current* URL (after each redirect hop) so a redirect cannot
    escape to a non-government host. Raises :class:`WebFetchError` on any
    violation. DNS resolution uses ``asyncio`` so the event loop is never
    blocked.
    """

    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, 443}
        or not (hostname == "gov.cn" or hostname.endswith(".gov.cn"))
    ):
        raise WebFetchError(
            "URL must be an HTTPS government (gov.cn) host with no credentials", code="UNSAFE_URL"
        )
    import asyncio

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise WebFetchError("host could not be resolved", code="DNS_RESOLUTION_FAILED") from exc
    addresses = {item[4][0] for item in infos}
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise WebFetchError("host resolved to a non-public address", code="NON_PUBLIC_ADDRESS")


async def fetch_bounded(
    client: httpx.AsyncClient,
    url: str,
    *,
    max_bytes: int,
    max_redirects: int = 5,
) -> tuple[str, bytes]:
    """Stream a single page with a hard byte cap and per-hop URL validation.

    Returns ``(final_url, content)``. Raises :class:`WebFetchError` on size
    overflow, excessive redirects, or any non-government redirect target.
    """

    current_url = url
    for redirect_count in range(max_redirects + 1):
        await validate_gov_url(current_url)
        async with client.stream("GET", current_url, follow_redirects=False) as response:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location or redirect_count >= max_redirects:
                    raise WebFetchError(
                        "exceeded the redirect limit", code="REDIRECT_LIMIT_EXCEEDED"
                    )
                current_url = urljoin(current_url, location)
                continue
            response.raise_for_status()
            declared_size = response.headers.get("content-length")
            if declared_size is not None and int(declared_size) > max_bytes:
                raise WebFetchError("exceeds the size limit", code="SIZE_LIMIT_EXCEEDED")
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise WebFetchError("exceeds the size limit", code="SIZE_LIMIT_EXCEEDED")
            return str(response.url), bytes(content)
    raise WebFetchError("exceeded the redirect limit", code="REDIRECT_LIMIT_EXCEEDED")


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._hidden_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.casefold() in {"script", "style", "noscript", "svg"}:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style", "noscript", "svg"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._hidden_depth == 0 and data.strip():
            self.parts.append(data.strip())


def extract_visible_text(content: bytes, content_type: str) -> str:
    """Extract readable text from a PDF or HTML document body."""

    if content.startswith(b"%PDF-"):
        return PdfDocumentParser().parse(content).text
    sample = content[:1_024].lower()
    if (
        "html" not in content_type.casefold()
        and b"<html" not in sample
        and b"<!doctype" not in sample
    ):
        raise WebFetchError("content is neither a PDF nor an HTML page", code="UNSUPPORTED_TYPE")
    encoding_match = re.search(rb"charset=[\"']?([a-zA-Z0-9_-]+)", content[:4_096], re.I)
    encoding = encoding_match.group(1).decode("ascii") if encoding_match else "utf-8"
    try:
        html = content.decode(encoding, errors="replace")
    except LookupError:
        html = content.decode("utf-8", errors="replace")
    parser = _VisibleTextParser()
    parser.feed(html)
    return "\n".join(parser.parts)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
