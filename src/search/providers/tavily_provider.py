"""Tavily search provider implementation for agentic AI search."""

from __future__ import annotations

import time
import urllib.parse
from typing import Any

import httpx

from src.config.logging import get_logger
from src.search.interfaces.exceptions import (
    WebSearchConfigError,
    WebSearchProviderError,
    WebSearchRateLimitError,
    WebSearchTimeoutError,
)
from src.search.interfaces.models import (
    SearchRequest,
    SearchResultItem,
    WebSearchResponse,
)


class TavilySearchProvider:
    """Web search provider using Tavily's dedicated Search API."""

    ENDPOINT = "https://api.tavily.com/search"

    def __init__(self, api_key: str | None = None, timeout: float = 10.0) -> None:
        self._api_key = (api_key or "").strip()
        self._default_timeout = timeout
        self._logger = get_logger("search.tavily")

    @property
    def provider_name(self) -> str:
        return "tavily"

    async def search(self, request: SearchRequest) -> WebSearchResponse:
        """Execute Tavily search query."""
        if not self._api_key:
            raise WebSearchConfigError(
                "Tavily search provider requires an API key. Set SEARCH_API_KEY in .env.",
                provider=self.provider_name,
            )

        timeout_val = request.timeout or self._default_timeout
        start_time = time.perf_counter()

        payload = {
            "api_key": self._api_key,
            "query": request.query,
            "max_results": request.max_results,
            "search_depth": "basic",
            "include_answer": False,
        }

        try:
            async with httpx.AsyncClient(timeout=timeout_val) as client:
                response = await client.post(self.ENDPOINT, json=payload)
                if response.status_code in (401, 403):
                    raise WebSearchConfigError(
                        f"Tavily authentication failed (HTTP {response.status_code}). Verify your SEARCH_API_KEY.",
                        provider=self.provider_name,
                    )
                if response.status_code == 429:
                    raise WebSearchRateLimitError(
                        "Tavily search rate limit or quota exceeded.",
                        provider=self.provider_name,
                    )
                response.raise_for_status()
                data = response.json()
        except (WebSearchConfigError, WebSearchRateLimitError):
            raise
        except httpx.TimeoutException as exc:
            raise WebSearchTimeoutError(
                f"Tavily search timed out after {timeout_val} seconds.",
                provider=self.provider_name,
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise WebSearchProviderError(
                f"Tavily search failed with HTTP status {exc.response.status_code}.",
                provider=self.provider_name,
            ) from exc
        except httpx.RequestError as exc:
            raise WebSearchProviderError(
                f"Tavily network error: {exc}",
                provider=self.provider_name,
            ) from exc
        except Exception as exc:
            raise WebSearchProviderError(
                f"Unexpected error executing Tavily search: {exc}",
                provider=self.provider_name,
            ) from exc

        raw_results = data.get("results", [])
        items: list[SearchResultItem] = []
        for r in raw_results[: request.max_results]:
            url = r.get("url", "")
            title = r.get("title", "")
            snippet = r.get("content", "")
            domain = urllib.parse.urlparse(url).netloc or "tavily.com"

            items.append(
                SearchResultItem(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source=domain,
                )
            )

        duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        return WebSearchResponse(
            query=request.query,
            results=items,
            total_results=len(items),
            provider_name=self.provider_name,
            latency_ms=duration_ms,
        )
