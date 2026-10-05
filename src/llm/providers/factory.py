"""LLM provider factory.

Centralized instantiation of concrete LLMProvider implementations
based on application configuration.
"""

from __future__ import annotations

from src.config.settings import LLMSettings
from src.llm.interfaces.provider import LLMProvider
from src.llm.providers.openai_provider import OpenAIProvider


def create_llm_provider(settings: LLMSettings) -> LLMProvider:
    """Create an LLMProvider instance based on the provided settings.

    Args:
        settings: The LLMSettings configuration object.

    Returns:
        An instantiated object satisfying the LLMProvider protocol.

    Raises:
        ValueError: If the configured provider is unrecognized or unsupported.
    """
    provider_name = (settings.provider or "").strip().lower()

    if provider_name == "openai":
        return OpenAIProvider(
            api_key=settings.api_key,
            model=settings.model or "gpt-4o-mini",
            base_url=settings.base_url,
            timeout=settings.timeout,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
        )

    raise ValueError(
        f"Unsupported or unconfigured LLM provider: '{settings.provider}'. "
        "Supported providers in M1: 'openai'."
    )
