"""Interfaces and models for web search abstraction."""

from src.search.interfaces.exceptions import (
    WebSearchConfigError,
    WebSearchError,
    WebSearchProviderError,
    WebSearchRateLimitError,
    WebSearchTimeoutError,
)
from src.search.interfaces.models import (
    SearchRequest,
    SearchResultItem,
    WebSearchResponse,
)
from src.search.interfaces.provider import WebSearchProvider

__all__ = [
    "SearchRequest",
    "SearchResultItem",
    "WebSearchConfigError",
    "WebSearchError",
    "WebSearchProvider",
    "WebSearchProviderError",
    "WebSearchRateLimitError",
    "WebSearchResponse",
    "WebSearchTimeoutError",
]
