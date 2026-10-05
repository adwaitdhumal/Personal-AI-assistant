"""Unit tests for AgentOrchestrator."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.exceptions import LLMAuthenticationError, LLMTimeoutError
from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    MessageRole,
    TokenUsage,
)
from src.llm.interfaces.provider import LLMProvider


class MockLLMProvider:
    """Mock provider satisfying LLMProvider protocol for unit testing."""

    def __init__(self, responses: list[str] | None = None) -> None:
        self._responses = responses or ["Mock assistant reply"]
        self._call_count = 0
        self.received_messages: list[list[Message]] = []

    @property
    def provider_name(self) -> str:
        return "mock"

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        self.received_messages.append(messages)
        idx = min(self._call_count, len(self._responses) - 1)
        content = self._responses[idx]
        self._call_count += 1
        return LLMResponse(
            content=content,
            model="mock-v1",
            usage=TokenUsage(prompt_tokens=5, completion_tokens=10),
            finish_reason="stop",
        )

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        self.received_messages.append(messages)
        idx = min(self._call_count, len(self._responses) - 1)
        full_text = self._responses[idx]
        self._call_count += 1
        for word in full_text.split(" "):
            yield LLMResponseChunk(content=word + " ", model="mock-v1")


class FailingMockLLMProvider:
    """Mock provider that simulates API failures."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    @property
    def provider_name(self) -> str:
        return "failing-mock"

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        raise self._error

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        raise self._error
        yield LLMResponseChunk()  # pragma: no cover


class TestAgentOrchestrator:
    """Tests for AgentOrchestrator."""

    def test_satisfies_contract_and_initialization(self) -> None:
        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider, system_prompt="System instructions")
        assert orchestrator.provider is provider
        assert orchestrator.context.system_prompt == "System instructions"
        assert orchestrator.context.message_count == 0

    async def test_handle_message_success(self) -> None:
        provider = MockLLMProvider(responses=["The capital of France is Paris."])
        orchestrator = AgentOrchestrator(provider=provider)

        result = await orchestrator.handle_message("What is the capital of France?")

        assert result == "The capital of France is Paris."
        assert orchestrator.context.message_count == 2  # 1 user + 1 assistant

        messages = orchestrator.context.get_messages()
        assert messages[0].role == MessageRole.USER
        assert messages[0].content == "What is the capital of France?"
        assert messages[1].role == MessageRole.ASSISTANT
        assert messages[1].content == "The capital of France is Paris."

    async def test_handle_message_multi_turn(self) -> None:
        provider = MockLLMProvider(
            responses=["My name is Assistant.", "You asked what my name is."]
        )
        orchestrator = AgentOrchestrator(provider=provider)

        reply1 = await orchestrator.handle_message("Who are you?")
        assert reply1 == "My name is Assistant."

        reply2 = await orchestrator.handle_message("What did I just ask?")
        assert reply2 == "You asked what my name is."

        assert orchestrator.context.message_count == 4
        # Verify provider received cumulative history on turn 2
        assert len(provider.received_messages[1]) == 3  # user1, assistant1, user2

    async def test_empty_user_input_raises_value_error(self) -> None:
        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider)

        with pytest.raises(ValueError) as exc_info:
            await orchestrator.handle_message("")
        assert "User input cannot be empty" in str(exc_info.value)

        with pytest.raises(ValueError):
            await orchestrator.handle_message("   ")

    async def test_handle_message_stream_success(self) -> None:
        provider = MockLLMProvider(responses=["Hello beautiful world"])
        orchestrator = AgentOrchestrator(provider=provider)

        tokens: list[str] = []
        async for token in orchestrator.handle_message_stream("Greet the world"):
            tokens.append(token)

        assert "".join(tokens).strip() == "Hello beautiful world"
        # Context should contain the full accumulated response
        assert orchestrator.context.message_count == 2
        last_msg = orchestrator.context.get_messages()[-1]
        assert last_msg.role == MessageRole.ASSISTANT
        assert last_msg.content.strip() == "Hello beautiful world"

    async def test_empty_input_on_stream_raises_value_error(self) -> None:
        provider = MockLLMProvider()
        orchestrator = AgentOrchestrator(provider=provider)

        with pytest.raises(ValueError):
            async for _ in orchestrator.handle_message_stream("   "):
                pass  # pragma: no cover

    async def test_error_propagation_authentication(self) -> None:
        failing_provider = FailingMockLLMProvider(
            LLMAuthenticationError("Bad credentials", provider="test", status_code=401)
        )
        orchestrator = AgentOrchestrator(provider=failing_provider)

        with pytest.raises(LLMAuthenticationError) as exc_info:
            await orchestrator.handle_message("Hi")
        assert exc_info.value.status_code == 401

    async def test_error_propagation_timeout(self) -> None:
        failing_provider = FailingMockLLMProvider(
            LLMTimeoutError("Timed out after 30s", provider="test")
        )
        orchestrator = AgentOrchestrator(provider=failing_provider)

        with pytest.raises(LLMTimeoutError):
            await orchestrator.handle_message("Hi")
