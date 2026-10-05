"""End-to-end integration tests for the Personal AI Assistant (M1).

Verifies the full pipeline:
  User text -> ConversationContext -> AgentOrchestrator -> LLMProvider -> Text response
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    TokenUsage,
)
from src.llm.interfaces.provider import LLMProvider
from src.llm.providers.openai_provider import OpenAIProvider


class E2EConformingProvider:
    """A deterministic provider conforming to LLMProvider protocol for E2E tests."""

    def __init__(self) -> None:
        self.call_count = 0
        self.last_received_messages: list[Message] = []

    @property
    def provider_name(self) -> str:
        return "e2e-test-provider"

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        self.call_count += 1
        self.last_received_messages = list(messages)
        last_user_msg = messages[-1].content
        return LLMResponse(
            content=f"Echo: {last_user_msg} (turn {self.call_count})",
            model="e2e-model-v1",
            usage=TokenUsage(prompt_tokens=10, completion_tokens=15),
            finish_reason="stop",
        )

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        self.call_count += 1
        self.last_received_messages = list(messages)
        last_user_msg = messages[-1].content
        tokens = [f"StreamEcho: ", f"{last_user_msg} ", f"(turn {self.call_count})"]
        for t in tokens:
            yield LLMResponseChunk(content=t, model="e2e-model-v1")


class TestAssistantEndToEnd:
    """Integration test suite for the complete text assistant pipeline."""

    async def test_full_conversation_lifecycle(self) -> None:
        """Simulate a complete 3-turn interactive conversation with clear action."""
        provider = E2EConformingProvider()
        context = ConversationContext(system_prompt="You are a personal assistant.")
        orchestrator = AgentOrchestrator(provider=provider, context=context)

        # Turn 1: standard completion
        resp1 = await orchestrator.handle_message("Hello, how are you?")
        assert "Echo: Hello, how are you? (turn 1)" in resp1
        assert context.message_count == 2

        # Turn 2: streaming completion
        chunks: list[str] = []
        async for chunk in orchestrator.handle_message_stream("Tell me about Python."):
            chunks.append(chunk)
        streamed_text = "".join(chunks)
        assert "StreamEcho: Tell me about Python. (turn 2)" in streamed_text
        assert context.message_count == 4

        # Turn 3: check context accumulation
        resp3 = await orchestrator.handle_message("Summarize what we discussed.")
        assert "turn 3" in resp3
        assert context.message_count == 6

        # Verify that all messages including system prompt were delivered to the provider
        delivered = provider.last_received_messages
        assert len(delivered) == 6  # 1 system + 5 conversation turns before turn 3's assistant reply
        assert delivered[0].role.value == "system"
        assert delivered[0].content == "You are a personal assistant."

        # Clear context
        context.clear()
        assert context.message_count == 0
        remaining_messages = context.get_messages()
        assert len(remaining_messages) == 1
        assert remaining_messages[0].role.value == "system"

    @pytest.mark.skipif(
        not os.getenv("LLM_API_KEY"),
        reason="LLM_API_KEY environment variable not set. Skipping live provider integration test.",
    )
    async def test_live_openai_provider(self) -> None:  # pragma: no cover
        """Live integration test against OpenAI API when API key is present."""
        api_key = os.environ["LLM_API_KEY"]
        model = os.getenv("LLM_MODEL", "gpt-4o-mini")
        provider = OpenAIProvider(api_key=api_key, model=model, timeout=15.0)

        orchestrator = AgentOrchestrator(
            provider=provider,
            system_prompt="Respond in exactly 3 words.",
        )

        reply = await orchestrator.handle_message("Say hello.")
        assert len(reply.strip()) > 0
        assert orchestrator.context.message_count == 2
