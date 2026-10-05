"""Agent orchestrator.

The core application layer for M1. Coordinates:
  Text Input -> Conversation Context -> LLMProvider -> Text Response.

Completely decoupled from specific LLM providers, audio devices, and UI frameworks.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from src.agent.context.conversation import ConversationContext
from src.config.logging import get_logger
from src.llm.interfaces.exceptions import LLMError
from src.llm.interfaces.provider import LLMProvider


class AgentOrchestrator:
    """Orchestrates conversations between user text input and an LLM provider."""

    def __init__(
        self,
        provider: LLMProvider,
        context: ConversationContext | None = None,
        system_prompt: str | None = None,
    ) -> None:
        """Initialize the agent orchestrator.

        Args:
            provider: Any concrete object satisfying the LLMProvider protocol.
            context: Optional pre-configured ConversationContext.
            system_prompt: Optional default system prompt if context is not provided.
        """
        self._provider = provider
        self._context = context or ConversationContext(system_prompt=system_prompt)
        self._logger = get_logger("agent.orchestrator")

    @property
    def provider(self) -> LLMProvider:
        """The underlying LLMProvider instance."""
        return self._provider

    @property
    def context(self) -> ConversationContext:
        """The conversation context tracking message history."""
        return self._context

    async def handle_message(
        self,
        user_input: str,
        **kwargs: object,
    ) -> str:
        """Process a user text input and return the assistant response.

        Args:
            user_input: User message string.
            **kwargs: Optional model parameters passed to provider.complete().

        Returns:
            The complete response text from the assistant.

        Raises:
            ValueError: If user_input is empty or whitespace.
            LLMError: Any provider or network error encountered during execution.
        """
        if not user_input or not user_input.strip():
            raise ValueError("User input cannot be empty or whitespace.")

        clean_input = user_input.strip()
        self._context.add_user_message(clean_input)
        messages = self._context.get_messages()

        self._logger.debug(
            "dispatching_completion",
            provider=self._provider.provider_name,
            message_count=len(messages),
        )

        try:
            response = await self._provider.complete(messages, **kwargs)
        except LLMError as err:
            self._logger.error(
                "completion_failed",
                provider=self._provider.provider_name,
                error_type=type(err).__name__,
                error_message=str(err),
            )
            raise

        self._context.add_assistant_message(response.content)

        self._logger.info(
            "completion_successful",
            provider=self._provider.provider_name,
            model=response.model,
            prompt_tokens=response.usage.prompt_tokens,
            completion_tokens=response.usage.completion_tokens,
            total_tokens=response.usage.total_tokens,
            finish_reason=response.finish_reason,
        )

        return response.content

    async def handle_message_stream(
        self,
        user_input: str,
        **kwargs: object,
    ) -> AsyncIterator[str]:
        """Stream the assistant response token-by-token for the given user input.

        Args:
            user_input: User message string.
            **kwargs: Optional model parameters passed to complete_stream().

        Yields:
            Incremental text tokens as they arrive.

        Raises:
            ValueError: If user_input is empty or whitespace.
            LLMError: If any failure occurs during stream initiation or consumption.
        """
        if not user_input or not user_input.strip():
            raise ValueError("User input cannot be empty or whitespace.")

        clean_input = user_input.strip()
        self._context.add_user_message(clean_input)
        messages = self._context.get_messages()

        self._logger.debug(
            "dispatching_stream",
            provider=self._provider.provider_name,
            message_count=len(messages),
        )

        accumulated_chunks: list[str] = []

        try:
            stream = self._provider.complete_stream(messages, **kwargs)
            async for chunk in stream:
                if chunk.content:
                    accumulated_chunks.append(chunk.content)
                    yield chunk.content
        except LLMError as err:
            self._logger.error(
                "stream_failed",
                provider=self._provider.provider_name,
                error_type=type(err).__name__,
                error_message=str(err),
            )
            raise

        full_content = "".join(accumulated_chunks)
        self._context.add_assistant_message(full_content)

        self._logger.info(
            "stream_completed",
            provider=self._provider.provider_name,
            chunk_count=len(accumulated_chunks),
            total_chars=len(full_content),
        )
