"""DuckDuckGo web search provider using lightweight HTML endpoint."""

from __future__ import annotations

import time
import urllib.parse
from html.parser import HTMLParser
from typing import Any

import httpx

from src.config.logging import get_logger
from src.search.interfaces.exceptions import (
    WebSearchError,
    WebSearchProviderError,
    WebSearchTimeoutError,
)
from src.search.interfaces.models import (
    SearchRequest,
    SearchResultItem,
    WebSearchResponse,
)


class _DDGHTMLParser(HTMLParser):
    """Minimal, robust HTML parser for DuckDuckGo HTML search results."""

    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._in_title = False
        self._in_snippet = False
        self._curr: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_dict = {k: v or "" for k, v in attrs}
        classes = attr_dict.get("class", "").split()

        if tag == "a" and "result__snippet" in classes:
            self._in_snippet = True
        elif tag == "a" and "result__a" in classes:
            self._in_title = True
            raw_href = attr_dict.get("href", "")
            clean_url = self._extract_clean_url(raw_href)
            self._curr = {
                "url": clean_url,
                "title": "",
                "snippet": "",
            }

    def handle_endtag(self, tag: str) -> None:
        if self._in_title and tag == "a":
            self._in_title = False
        elif self._in_snippet and tag == "a":
            self._in_snippet = False
            if self._curr and self._curr.get("url"):
                self.results.append(self._curr)
                self._curr = {}

    def handle_data(self, data: str) -> None:
        if self._in_title and self._curr:
            self._curr["title"] += data
        elif self._in_snippet and self._curr:
            self._curr["snippet"] += data

    @staticmethod
    def _extract_clean_url(raw_url: str) -> str:
        """Extract the destination URL if wrapped in DuckDuckGo redirect."""
        if not raw_url:
            return ""
        if "uddg=" in raw_url:
            parsed = urllib.parse.urlparse(raw_url)
            qs = urllib.parse.parse_qs(parsed.query)
            if "uddg" in qs and qs["uddg"]:
                return qs["uddg"][0]
        if raw_url.startswith("//"):
            return "https:" + raw_url
        return raw_url


class DuckDuckGoSearchProvider:
    """Async web search provider querying DuckDuckGo's public HTML interface.

    Key properties:
    - Zero API key required; practical for development and testing.
    - Zero heavy browser or driver frameworks (pure HTTP via httpx).
    - Lightweight, non-destructive, read-only.
    """

    SEARCH_ENDPOINT = "https://html.duckduckgo.com/html/"
    DEFAULT_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(self, timeout: float = 10.0) -> None:
        self._default_timeout = timeout
        self._logger = get_logger("search.duckduckgo")

    @property
    def provider_name(self) -> str:
        return "duckduckgo"

    async def search(self, request: SearchRequest) -> WebSearchResponse:
        """Perform search request and parse structured response."""
        timeout_val = request.timeout or self._default_timeout
        start_time = time.perf_counter()

        self._logger.info("web_search_initiated", query=request.query, max_results=request.max_results)

        try:
            async with httpx.AsyncClient(
                headers=self.DEFAULT_HEADERS,
                timeout=timeout_val,
                follow_redirects=True,
            ) as client:
                response = await client.post(
                    self.SEARCH_ENDPOINT,
                    data={"q": request.query},
                )
                response.raise_for_status()
                html_content = response.text
        except httpx.TimeoutException as exc:
            self._logger.warn("web_search_timeout", query=request.query, error=str(exc))
            raise WebSearchTimeoutError(
                f"DuckDuckGo search timed out after {timeout_val} seconds.",
                provider=self.provider_name,
            ) from exc
        except httpx.HTTPStatusError as exc:
            self._logger.error("web_search_http_error", status_code=exc.response.status_code, error=str(exc))
            raise WebSearchProviderError(
                f"DuckDuckGo search failed with HTTP status {exc.response.status_code}.",
                provider=self.provider_name,
            ) from exc
        except httpx.RequestError as exc:
            self._logger.error("web_search_network_error", error=str(exc))
            raise WebSearchProviderError(
                f"DuckDuckGo network connection failed: {exc}",
                provider=self.provider_name,
            ) from exc
        except Exception as exc:
            self._logger.error("web_search_unexpected_error", error=str(exc))
            raise WebSearchProviderError(
                f"Unexpected error executing DuckDuckGo search: {exc}",
                provider=self.provider_name,
            ) from exc

        # Parse HTML results
        parser = _DDGHTMLParser()
        try:
            parser.feed(html_content)
        except Exception as exc:
            self._logger.warn("web_search_parse_warning", error=str(exc))

        items: list[SearchResultItem] = []
        for raw_item in parser.results[: request.max_results]:
            url = raw_item.get("url", "").strip()
            title = raw_item.get("title", "").strip()
            snippet = raw_item.get("snippet", "").strip()

            if not url or not title:
                continue

            # Extract host domain
            domain = urllib.parse.urlparse(url).netloc or "duckduckgo.com"

            items.append(
                SearchResultItem(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source=domain,
                )
            )

        duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        self._logger.info(
            "web_search_completed",
            query=request.query,
            result_count=len(items),
            duration_ms=duration_ms,
        )

        return WebSearchResponse(
            query=request.query,
            results=items,
            total_results=len(items),
            provider_name=self.provider_name,
            latency_ms=duration_ms,
        )
