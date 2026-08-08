"""Unit tests for the async ``app/security/web_fetch`` utilities (P2-6B).

These mirror the sync CLI guards from ``policy_source_snapshots.py`` but in an
async transport. We assert the SSRF posture (unsafe host / non-HTTPS rejected),
bounded streaming (size cap enforced), and PDF/HTML text extraction.
"""

from __future__ import annotations

import httpx
import pytest

from app.security.web_fetch import (
    WebFetchError,
    extract_visible_text,
    fetch_bounded,
    validate_gov_url,
)

PUBLIC_IP = ("93.184.216.34", 443)


@pytest.fixture(autouse=True)
def mock_public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.security.web_fetch.socket.getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", PUBLIC_IP)],
    )


@pytest.mark.asyncio
async def test_validate_gov_url_accepts_https_gov_host() -> None:
    await validate_gov_url("https://www.jinan.gov.cn/art/2024/11/6/art_1.html")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://www.jinan.gov.cn/x",  # not https
        "https://example.com/x",  # not gov.cn
        "https://www.jinan.gov.cn:8080/x",  # non-443 port
        "https://user:pass@www.jinan.gov.cn/x",  # embedded credentials
    ],
)
async def test_validate_gov_url_rejects_unsafe(url: str) -> None:
    with pytest.raises(WebFetchError, match="government|credentials"):
        await validate_gov_url(url)


@pytest.mark.asyncio
async def test_validate_gov_url_rejects_non_public_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.security.web_fetch.socket.getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(WebFetchError, match="non-public"):
        await validate_gov_url("https://www.jinan.gov.cn/x")


@pytest.mark.asyncio
async def test_fetch_bounded_enforces_size_cap() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"<html><body>" + b"x" * 2_000 + b"</body></html>",
            headers={"content-type": "text/html"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    ) as client:
        final_url, content = await fetch_bounded(
            client,
            "https://www.jinan.gov.cn/x",
            max_bytes=10_000,
        )
    assert final_url == "https://www.jinan.gov.cn/x"
    assert content


@pytest.mark.asyncio
async def test_fetch_bounded_rejects_oversized_response() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"y" * 5_000, headers={"content-type": "text/html"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    ) as client:
        with pytest.raises(WebFetchError, match="size limit"):
            await fetch_bounded(client, "https://www.jinan.gov.cn/x", max_bytes=100)


@pytest.mark.asyncio
async def test_fetch_bounded_rejects_redirect_to_unsafe_host() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host.endswith(".gov.cn"):
            return httpx.Response(302, headers={"location": "https://evil.example.com/x"})
        return httpx.Response(200, content=b"<html>no</html>")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    ) as client:
        with pytest.raises(WebFetchError, match="government|credentials"):
            await fetch_bounded(client, "https://www.jinan.gov.cn/x", max_bytes=10_000)


def test_extract_visible_text_strips_script_and_style() -> None:
    html = (
        "<!doctype html><html><body><p>公开正文内容</p>"
        "<script>var secret = 1;</script><style>.x{color:red}</style></body></html>"
    ).encode()
    text = extract_visible_text(html, "text/html; charset=utf-8")
    assert "公开正文内容" in text
    assert "secret" not in text
    assert "color" not in text


def test_extract_visible_text_rejects_unknown_type() -> None:
    with pytest.raises(WebFetchError, match="neither a PDF nor an HTML"):
        extract_visible_text(b"plain binary blob", "application/octet-stream")
