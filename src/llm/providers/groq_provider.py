"""Groq LLM provider implementation.

Implements the LLMProvider protocol using the official AsyncOpenAI client
targeting the OpenAI-compatible Groq API endpoint.
"""

from __future__ import annotations

from openai import AsyncOpenAI

from src.llm.providers.openai_provider import OpenAIProvider


class GroqProvider(OpenAIProvider):
    """Concrete LLMProvider implementing Groq API integration via OpenAI-compatible endpoint."""

    DEFAULT_BASE_URL: str = "https://api.groq.com/openai/v1"
    DEFAULT_MODEL: str = "openai/gpt-oss-120b"

    def __init__(
        self,
        api_key: str = "",
        model: str = DEFAULT_MODEL,
        base_url: str | None = None,
        timeout: float = 30.0,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        client: AsyncOpenAI | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model or self.DEFAULT_MODEL,
            base_url=base_url or self.DEFAULT_BASE_URL,
            timeout=timeout,
            temperature=temperature,
            max_tokens=max_tokens,
            client=client,
            provider_name="groq",
        )

