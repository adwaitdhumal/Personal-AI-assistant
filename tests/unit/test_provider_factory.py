"""Unit tests for the LLM provider factory."""

from __future__ import annotations

import pytest

from src.config.settings import LLMSettings
from src.llm.interfaces.provider import LLMProvider
from src.llm.providers.factory import create_llm_provider
from src.llm.providers.openai_provider import OpenAIProvider


class TestProviderFactory:
    """Tests for create_llm_provider."""

    def test_create_openai_provider(self) -> None:
        settings = LLMSettings(
            provider="openai",
            model="gpt-4o-mini",
            api_key="test-api-key",
            timeout=45.0,
        )
        provider = create_llm_provider(settings)
        assert isinstance(provider, LLMProvider)
        assert isinstance(provider, OpenAIProvider)
        assert provider.provider_name == "openai"
        assert provider.model_name == "gpt-4o-mini"

    def test_unsupported_provider_raises_value_error(self) -> None:
        settings = LLMSettings(
            provider="unsupported-provider",
            api_key="test-key",
        )
        with pytest.raises(ValueError) as exc_info:
            create_llm_provider(settings)
        assert "Unsupported or unconfigured LLM provider" in str(exc_info.value)

    def test_empty_provider_raises_value_error(self) -> None:
        settings = LLMSettings(provider="")
        with pytest.raises(ValueError) as exc_info:
            create_llm_provider(settings)
        assert "Unsupported or unconfigured LLM provider" in str(exc_info.value)
