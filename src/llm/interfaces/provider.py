"""LLM provider protocol.

Defines the structural interface that every LLM provider must satisfy.
Uses ``typing.Protocol`` for structural subtyping — providers don't need
to inherit from this class, they just need to implement the methods.

Async-first: LLM calls are I/O-bound, so the interface is async by default.
"""

from __future__ import annotations

from typing import AsyncIterator, Protocol, runtime_checkable

from src.llm.interfaces.models import LLMResponse, LLMResponseChunk, Message


@runtime_checkable
class LLMProvider(Protocol):
    """Protocol for LLM provider implementations.

    Any class that implements ``complete`` and ``complete_stream`` with
    compatible signatures satisfies this protocol via structural subtyping.

    Example::

        class MyProvider:
            @property
            def provider_name(self) -> str:
                return "my-provider"

            async def complete(
                self,
                messages: list[Message],
                **kwargs: object,
            ) -> LLMResponse:
                ...

            async def complete_stream(
                self,
                messages: list[Message],
                **kwargs: object,
            ) -> AsyncIterator[LLMResponseChunk]:
                ...
    """

    @property
    def provider_name(self) -> str:
        """Human-readable name identifying this provider (e.g. ``'openai'``)."""
        ...

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        """Send a list of messages and return a complete response.

        Args:
            messages: Conversation history as a list of ``Message`` objects.
            **kwargs: Provider-specific overrides (temperature, max_tokens, etc.).

        Returns:
            An ``LLMResponse`` containing the generated text and metadata.

        Raises:
            LLMProviderError: (defined per-provider) on API or network failure.
        """
        ...

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        """Send messages and yield response chunks as they arrive.

        Args:
            messages: Conversation history as a list of ``Message`` objects.
            **kwargs: Provider-specific overrides.

        Yields:
            ``LLMResponseChunk`` objects as tokens are generated.

        Raises:
            LLMProviderError: (defined per-provider) on API or network failure.
        """
        ...
