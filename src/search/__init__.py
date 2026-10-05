"""Web search intelligence subsystem."""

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
from src.search.providers.duckduckgo_provider import DuckDuckGoSearchProvider
from src.search.providers.factory import create_web_search_provider
from src.search.providers.mock_provider import MockWebSearchProvider
from src.search.providers.tavily_provider import TavilySearchProvider

__all__ = [
    "DuckDuckGoSearchProvider",
    "MockWebSearchProvider",
    "SearchRequest",
    "SearchResultItem",
    "TavilySearchProvider",
    "WebSearchConfigError",
    "WebSearchError",
    "WebSearchProvider",
    "WebSearchProviderError",
    "WebSearchRateLimitError",
    "WebSearchResponse",
    "WebSearchTimeoutError",
    "create_web_search_provider",
]
