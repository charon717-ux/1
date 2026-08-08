"""Runtime web search over public ``.gov.cn`` sources (P2-6B).

The system's policy evidence today comes from an *offline* sha256-locked corpus
(:mod:`app.cli.policy_source_snapshots`). This service adds a *live* layer:

1. **Discovery** — a query is matched against a curated registry of verified
   public ``.gov.cn`` policy sources (reused from ``phase8_sources.json``, the
   same inventory the offline pipeline locks). The registry is version-controlled
   and already constrained to HTTPS ``.gov.cn`` hosts, so discovery is honest
   and deterministic — it never invents URLs.
2. **Fetch** — each discovered page is fetched live (or served from a verified
   cache), extracted to visible text, sanitized (PII masked) and returned.

The tool never fabricates results: an empty discovery set returns
``status="none"`` truthfully. Every outbound fetch is gated by
``settings.allow_web_search`` and protected by the same SSRF/size/timeout
guards as the snapshot pipeline (see :mod:`app.security.web_fetch`).
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

import httpx

from app.config import Settings
from app.schemas.web_search import (
    WebSearchArgs,
    WebSearchOutput,
    WebSearchResult,
)
from app.security.content import SensitiveDataDetector
from app.security.web_fetch import (
    WebFetchError,
    extract_visible_text,
    fetch_bounded,
    sha256_hex,
    validate_gov_url,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INVENTORY = PROJECT_ROOT / "data" / "public" / "policies" / "phase8_sources.json"
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "public" / "web_search"
#: Re-fetch a cached page once it is older than this TTL.
CACHE_TTL_SECONDS = 24 * 60 * 60
#: Discovery keyword weight; a source scores the number of query bigrams it shares.
#: Chinese has no whitespace tokenizer here, so we use character bigrams — a
#: deterministic, language-agnostic overlap that works without a segmentation
#: library (e.g. "济南市低空经济实施方案" shares most bigrams with the title
#: "济南市低空经济高质量发展实施方案" despite the extra "高质量").
_BIGRAM_RE = re.compile(r"[\w一-鿿]{2,}")


@dataclass(frozen=True)
class _CachedPage:
    url: str
    sha256: str
    text: str
    fetched_at: str


@dataclass(frozen=True)
class _FetchedContent:
    raw: bytes
    content_type: str


class WebSearchService:
    """Live ``.gov.cn`` search with a verified on-disk cache."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
        cache_dir: Path | None = None,
        inventory_path: Path | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self._raw_dir = self._cache_dir / "raw"
        self._processed_dir = self._cache_dir / "processed"
        self._index_path = self._cache_dir / "web_search.index.json"
        self._inventory_path = inventory_path or DEFAULT_INVENTORY
        self._registry: list[dict[str, str]] = self._load_registry()
        # Serializes cache index read-modify-write so concurrent requests for
        # the same uncached URL don't race on the index file.
        self._cache_lock = asyncio.Lock()

    # ------------------------------------------------------------------ #
    # public entrypoint
    # ------------------------------------------------------------------ #
    async def search(self, args: WebSearchArgs) -> WebSearchOutput:
        if not self._settings.allow_web_search:
            return WebSearchOutput(
                query=args.query,
                status="error",
                error_code="WEB_SEARCH_DISABLED",
            )
        matches = self._discover(args.query, args.jurisdiction_id)
        if not matches:
            return WebSearchOutput(query=args.query, status="none")
        results: list[WebSearchResult] = []
        for match in matches[: args.top_k]:
            try:
                page = await self._fetch_or_cached(match["url"])
            except (WebFetchError, httpx.HTTPError):
                # A failed page does not void the whole search — keep the hits
                # that succeeded and let the caller decide. Never fabricate.
                continue
            sanitized = self._sanitize(page.text)
            results.append(
                WebSearchResult(
                    title=match["title"],
                    url=match["url"],
                    snippet=sanitized[:2000],
                    content_hash=sha256_hex(sanitized.encode("utf-8")),
                    source_host=self._host_of(match["url"]),
                )
            )
        total = len(results)
        status = "found" if total >= 1 else "none"
        return WebSearchOutput(
            query=args.query,
            results=results,
            total_found=total,
            status=status,
        )

    # ------------------------------------------------------------------ #
    # discovery (registry keyword match — deterministic, honest)
    # ------------------------------------------------------------------ #
    def _discover(self, query: str, jurisdiction_id: str | None) -> list[dict[str, str]]:
        query_bigrams = _bigrams(query)
        scored: list[tuple[int, dict[str, str]]] = []
        for source in self._registry:
            jurisdiction = source.get("jurisdiction_id", "")
            if jurisdiction_id and jurisdiction_id.casefold() != jurisdiction.casefold():
                # Jurisdiction narrowing: non-matching jurisdiction is a hard miss
                # only when the caller explicitly scoped the search.
                continue
            title = source.get("title", "")
            document_type = source.get("document_type", "")
            haystack_bigrams = _bigrams(f"{title} {document_type}")
            score = len(query_bigrams & haystack_bigrams)
            if score > 0:
                scored.append((score, source))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [source for _, source in scored]

    # ------------------------------------------------------------------ #
    # fetch with verified cache
    # ------------------------------------------------------------------ #
    async def _fetch_or_cached(self, url: str) -> _CachedPage:
        async with self._cache_lock:
            index = self._load_index()
            entry = index.get(url)
            if entry is not None and self._is_fresh(entry.get("fetched_at", "")):
                cached = self._read_verified(url, entry)
                if cached is not None:
                    return cached
            content = await self._fetch(url)
            text = extract_visible_text(content.raw, content.content_type)
            if len(text.strip()) < 20:
                raise WebFetchError("extracted text is too short", code="EMPTY_CONTENT")
            sha256 = sha256_hex(content.raw)
            text_hash = sha256_hex(text.encode("utf-8"))
            self._write_cache(url, content.raw, content.content_type, text, sha256, text_hash)
            return _CachedPage(url=url, sha256=sha256, text=text, fetched_at=_now_iso())

    async def _fetch(self, url: str) -> _FetchedContent:
        await validate_gov_url(url)
        owned_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=self._settings.web_search_timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": "low-altitude-requirement-agent/0.3 public-source-sync"},
        )
        try:
            _final_url, raw = await fetch_bounded(
                client,
                url,
                max_bytes=self._settings.web_search_max_bytes,
            )
        finally:
            if owned_client:
                await client.aclose()
        return _FetchedContent(raw=raw, content_type=self._guess_content_type(raw))

    # ------------------------------------------------------------------ #
    # cache I/O (verified snapshot semantics)
    # ------------------------------------------------------------------ #
    def _load_index(self) -> dict[str, dict[str, str]]:
        if not self._index_path.exists():
            return {}
        try:
            data = json.loads(self._index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_index(self, index: dict[str, dict[str, str]]) -> None:
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._index_path.write_text(
            json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
        )

    def _is_fresh(self, fetched_at: str) -> bool:
        try:
            fetched = datetime.fromisoformat(fetched_at)
        except ValueError:
            return False
        return datetime.now(UTC) - fetched < timedelta(seconds=CACHE_TTL_SECONDS)

    def _read_verified(self, url: str, entry: dict[str, str]) -> _CachedPage | None:
        filename = entry.get("filename", "")
        raw_path = self._raw_dir / filename
        text_path = self._processed_dir / (filename.rsplit(".", 1)[0] + ".txt")
        try:
            raw = raw_path.read_bytes()
            text = text_path.read_text(encoding="utf-8")
        except OSError:
            return None
        if sha256_hex(raw) != entry.get("sha256", ""):
            return None
        if sha256_hex(text.encode("utf-8")) != entry.get("text_hash", ""):
            return None
        return _CachedPage(
            url=url, sha256=entry["sha256"], text=text, fetched_at=entry["fetched_at"]
        )

    def _write_cache(
        self,
        url: str,
        raw: bytes,
        content_type: str,
        text: str,
        sha256: str,
        text_hash: str,
    ) -> None:
        extension = ".pdf" if content_type == "application/pdf" else ".html"
        filename = f"{sha256}{extension}"
        self._raw_dir.mkdir(parents=True, exist_ok=True)
        self._processed_dir.mkdir(parents=True, exist_ok=True)
        (self._raw_dir / filename).write_bytes(raw)
        (self._processed_dir / f"{sha256}.txt").write_text(text, encoding="utf-8", newline="\n")
        index = self._load_index()
        index[url] = {
            "filename": filename,
            "sha256": sha256,
            "text_hash": text_hash,
            "fetched_at": _now_iso(),
        }
        self._save_index(index)

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _load_registry(self) -> list[dict[str, str]]:
        try:
            data = json.loads(self._inventory_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        sources = data.get("sources", [])
        if not isinstance(sources, list):
            return []
        return [
            {
                "title": str(s.get("title", "")),
                "url": str(s.get("url", "")),
                "jurisdiction_id": str(s.get("jurisdiction_id", "")),
                "document_type": str(s.get("document_type", "")),
            }
            for s in sources
            if isinstance(s, dict)
        ]

    def _sanitize(self, text: str) -> str:
        sanitized = text
        for finding in reversed(SensitiveDataDetector().scan(text)):
            sanitized = sanitized[: finding.start] + finding.masked_value + sanitized[finding.end :]
        return sanitized

    @staticmethod
    def _host_of(url: str) -> str:
        try:
            from urllib.parse import urlparse

            return urlparse(url).hostname or ""
        except ValueError:
            return ""

    @staticmethod
    def _guess_content_type(content: bytes) -> str:
        return "application/pdf" if content.startswith(b"%PDF-") else "text/html"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _bigrams(text: str) -> set[str]:
    """Character bigrams of every token run (Chinese has no whitespace)."""
    bigrams: set[str] = set()
    for run in _BIGRAM_RE.findall(text.casefold()):
        for index in range(len(run) - 1):
            bigrams.add(run[index : index + 2])
    return bigrams


class WebSearchServiceProtocol(Protocol):
    async def search(self, args: WebSearchArgs) -> WebSearchOutput: ...


class FakeWebSearchService:
    """Deterministic web search double for tests and demos — no network calls.

    Matches query keywords against a fixed set of .gov.cn results; returns a
    truthful ``none`` status for unrecognized queries (never fabricates hits).
    """

    _DEMO_RESULTS = (
        {
            "title": "济南市低空经济高质量发展实施方案（2024-2026年）",
            "url": "https://www.jinan.gov.cn/art/2024/11/6/art_1870_5654.html",
            "jurisdiction_id": "jinan",
            "document_type": "local_policy",
        },
        {
            "title": "山东省低空经济高质量发展行动方案（2025-2027年）",
            "url": "https://www.shandong.gov.cn/art/2025/3/14/art_126000_2128.html",
            "jurisdiction_id": "shandong",
            "document_type": "local_policy",
        },
    )

    def __init__(self, allow_web_search: bool = True) -> None:
        self._allow_web_search = allow_web_search

    async def search(self, args: WebSearchArgs) -> WebSearchOutput:
        if not self._allow_web_search:
            return WebSearchOutput(
                query=args.query, status="error", error_code="WEB_SEARCH_DISABLED"
            )
        query_bigrams = _bigrams(args.query)
        hits: list[dict[str, str]] = []
        for source in self._DEMO_RESULTS:
            haystack = _bigrams(f"{source['title']} {source['document_type']}")
            if len(query_bigrams & haystack) > 0:
                hits.append(source)
        if not hits:
            return WebSearchOutput(query=args.query, status="none")
        results = [
            WebSearchResult(
                title=hit["title"],
                url=hit["url"],
                snippet=f"{hit['title']}（公开政策文件摘要，演示用）。",
                content_hash=sha256_hex(hit["url"].encode("utf-8")),
                source_host=hit["url"].split("/")[2],
            )
            for hit in hits[: args.top_k]
        ]
        return WebSearchOutput(
            query=args.query,
            results=results,
            total_found=len(results),
            status="found" if results else "none",
        )
