"""Mock WebSearchProvider for deterministic, network-free testing."""

from __future__ import annotations

import time
from typing import Any

from src.search.interfaces.exceptions import WebSearchError
from src.search.interfaces.models import (
    SearchRequest,
    SearchResultItem,
    WebSearchResponse,
)


class MockWebSearchProvider:
    """Deterministic mock provider that fulfills WebSearchProvider protocol."""

    def __init__(
        self,
        canned_results: list[SearchResultItem] | None = None,
        simulate_error: Exception | None = None,
        latency_ms: float = 5.0,
    ) -> None:
        self._canned_results = canned_results
        self._simulate_error = simulate_error
        self._latency_ms = latency_ms
        self.recorded_requests: list[SearchRequest] = []

    @property
    def provider_name(self) -> str:
        return "mock"

    async def search(self, request: SearchRequest) -> WebSearchResponse:
        self.recorded_requests.append(request)

        if self._simulate_error:
            raise self._simulate_error

        if self._canned_results is not None:
            results = self._canned_results[: request.max_results]
        else:
            # Generate default mock results based on query
            results = [
                SearchResultItem(
                    title=f"Result 1 for {request.query}",
                    url=f"https://example.com/search?q=1",
                    snippet=f"Primary informative snippet for query: '{request.query}'.",
                    source="example.com",
                ),
                SearchResultItem(
                    title=f"Documentation on {request.query}",
                    url=f"https://docs.example.org/{request.query.replace(' ', '_')}",
                    snippet=f"Reference manual and technical documentation regarding {request.query}.",
                    source="docs.example.org",
                ),
                SearchResultItem(
                    title=f"Latest news about {request.query}",
                    url=f"https://news.example.net/article",
                    snippet=f"Recent developments and announcements concerning {request.query}.",
                    source="news.example.net",
                ),
            ][: request.max_results]

        return WebSearchResponse(
            query=request.query,
            results=results,
            total_results=len(results),
            provider_name=self.provider_name,
            latency_ms=self._latency_ms,
        )
