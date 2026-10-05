"""Exception hierarchy for web search subsystem."""

from __future__ import annotations


class WebSearchError(Exception):
    """Base exception for all web search errors."""

    def __init__(self, message: str, provider: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider


class WebSearchConfigError(WebSearchError):
    """Raised when search provider configuration (e.g. API key) is missing or invalid."""


class WebSearchRateLimitError(WebSearchError):
    """Raised when search requests exceed upstream rate limits or quota."""


class WebSearchTimeoutError(WebSearchError):
    """Raised when an upstream search request times out."""


class WebSearchProviderError(WebSearchError):
    """Raised when the upstream search provider returns an HTTP error or malformed payload."""
