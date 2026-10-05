"""Factory function for creating WebSearchProvider instances."""

from __future__ import annotations

from src.config.settings import AppSettings, get_settings
from src.search.interfaces.provider import WebSearchProvider
from src.search.providers.duckduckgo_provider import DuckDuckGoSearchProvider
from src.search.providers.mock_provider import MockWebSearchProvider
from src.search.providers.tavily_provider import TavilySearchProvider


def create_web_search_provider(
    settings: AppSettings | None = None,
    provider_name: str | None = None,
) -> WebSearchProvider:
    """Create and return a configured WebSearchProvider instance.

    Args:
        settings: Application settings. If None, default cached settings are loaded.
        provider_name: Optional explicit provider name override ('duckduckgo', 'tavily', 'mock').

    Returns:
        Instance conforming to the WebSearchProvider protocol.

    Raises:
        ValueError: If the requested provider name is not recognized.
    """
    app_settings = settings or get_settings()
    name = (provider_name or app_settings.search.provider or "duckduckgo").strip().lower()

    if name == "mock":
        return MockWebSearchProvider()

    if name in ("duckduckgo", "ddg"):
        return DuckDuckGoSearchProvider(timeout=app_settings.search.timeout)

    if name == "tavily":
        return TavilySearchProvider(
            api_key=app_settings.search.api_key,
            timeout=app_settings.search.timeout,
        )

    raise ValueError(
        f"Unsupported web search provider: '{name}'. "
        "Supported providers: 'duckduckgo', 'tavily', 'mock'."
    )
