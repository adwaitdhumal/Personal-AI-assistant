"""Unit tests for the LLM provider factory."""

from __future__ import annotations

import pytest

from src.config.settings import LLMSettings
from src.llm.interfaces.provider import LLMProvider
from src.llm.providers.factory import create_llm_provider
from src.llm.providers.groq_provider import GroqProvider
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

    def test_create_groq_provider_default(self) -> None:
        settings = LLMSettings(
            provider="groq",
            api_key="gsk-test-key",
            timeout=45.0,
        )
        provider = create_llm_provider(settings)
        assert isinstance(provider, LLMProvider)
        assert isinstance(provider, GroqProvider)
        assert provider.provider_name == "groq"
        assert provider.model_name == "openai/gpt-oss-120b"
        assert provider._base_url == "https://api.groq.com/openai/v1"

    def test_create_groq_provider_custom(self) -> None:
        settings = LLMSettings(
            provider="groq",
            model="mixtral-8x7b-32768",
            api_key="gsk-test-key",
            base_url="https://custom.groq.endpoint/v1",
            timeout=60.0,
        )
        provider = create_llm_provider(settings)
        assert isinstance(provider, GroqProvider)
        assert provider.provider_name == "groq"
        assert provider.model_name == "mixtral-8x7b-32768"
        assert provider._base_url == "https://custom.groq.endpoint/v1"
        assert provider._timeout == 60.0

    def test_create_groq_provider_env_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GROQ_API_KEY", "gsk-env-fallback-key")
        settings = LLMSettings(
            provider="groq",
            api_key="",
        )
        provider = create_llm_provider(settings)
        assert isinstance(provider, GroqProvider)
        assert provider.provider_name == "groq"
        assert provider._client.api_key == "gsk-env-fallback-key"

    def test_unsupported_provider_raises_value_error(self) -> None:
        settings = LLMSettings(
            provider="unsupported-provider",
            api_key="test-key",
        )
        with pytest.raises(ValueError) as exc_info:
            create_llm_provider(settings)
        assert "Unsupported or unconfigured LLM provider" in str(exc_info.value)
        assert "'openai'" in str(exc_info.value)
        assert "'groq'" in str(exc_info.value)

    def test_empty_provider_raises_value_error(self) -> None:
        settings = LLMSettings(provider="")
        with pytest.raises(ValueError) as exc_info:
            create_llm_provider(settings)
        assert "Unsupported or unconfigured LLM provider" in str(exc_info.value)
