"""Exceptions for the LLM layer.

Domain-level exceptions that decouple the rest of the application
from vendor-specific client libraries (e.g., openai, anthropic, google-genai).
"""

from __future__ import annotations


class LLMError(Exception):
    """Base exception for all LLM-related errors."""


class LLMProviderError(LLMError):
    """Raised when an LLM provider encounters an execution or API error."""

    def __init__(
        self,
        message: str,
        provider: str = "",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class LLMAuthenticationError(LLMProviderError):
    """Raised when authentication with the LLM provider fails (e.g., invalid/missing API key)."""


class LLMRateLimitError(LLMProviderError):
    """Raised when rate limits or quotas are exceeded."""


class LLMTimeoutError(LLMProviderError):
    """Raised when a request to the LLM provider times out."""


class LLMConnectionError(LLMProviderError):
    """Raised when network connection to the LLM provider fails."""
