"""Unit tests for LLM exception hierarchy."""

from __future__ import annotations

import pytest

from src.llm.interfaces.exceptions import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)


class TestLLMExceptions:
    """Tests for the LLM exception hierarchy."""

    def test_base_exception_inheritance(self) -> None:
        err = LLMError("Base error")
        assert isinstance(err, Exception)
        assert str(err) == "Base error"

    def test_provider_error_attributes(self) -> None:
        err = LLMProviderError("Provider failed", provider="openai", status_code=500)
        assert isinstance(err, LLMError)
        assert err.provider == "openai"
        assert err.status_code == 500
        assert str(err) == "Provider failed"

    def test_authentication_error_inheritance(self) -> None:
        err = LLMAuthenticationError("Bad API key", provider="openai", status_code=401)
        assert isinstance(err, LLMProviderError)
        assert isinstance(err, LLMError)
        assert err.status_code == 401

    def test_rate_limit_error_inheritance(self) -> None:
        err = LLMRateLimitError("Quota exceeded", provider="openai", status_code=429)
        assert isinstance(err, LLMProviderError)
        assert err.status_code == 429

    def test_timeout_error_inheritance(self) -> None:
        err = LLMTimeoutError("Request timed out", provider="openai")
        assert isinstance(err, LLMProviderError)
        assert err.provider == "openai"
        assert err.status_code is None

    def test_connection_error_inheritance(self) -> None:
        err = LLMConnectionError("DNS failure", provider="openai")
        assert isinstance(err, LLMProviderError)
        assert err.provider == "openai"
