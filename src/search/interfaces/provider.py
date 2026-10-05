"""WebSearchProvider protocol definition."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.search.interfaces.models import SearchRequest, WebSearchResponse


@runtime_checkable
class WebSearchProvider(Protocol):
    """Protocol defining structural interface for web search providers.

    Conforms to the Clean Architecture abstraction principle:
    tools and orchestrators depend on this protocol, never concrete vendors.
    """

    @property
    def provider_name(self) -> str:
        """Return the unique identifier of this search provider."""
        ...

    async def search(self, request: SearchRequest) -> WebSearchResponse:
        """Execute a web search query and return structured results.

        Args:
            request: Typed search query parameters and constraints.

        Returns:
            WebSearchResponse containing structured result items and latency metrics.

        Raises:
            WebSearchConfigError: If credentials or settings are invalid.
            WebSearchTimeoutError: If request exceeds allowed duration.
            WebSearchRateLimitError: If rate limit is encountered.
            WebSearchProviderError: On upstream API errors or failure parsing results.
            WebSearchError: On other search-related failures.
        """
        ...
