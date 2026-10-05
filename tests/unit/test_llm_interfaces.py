"""Unit tests for the LLM interface models and protocol."""

from __future__ import annotations

from typing import AsyncIterator

import pytest

from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    MessageRole,
    TokenUsage,
)
from src.llm.interfaces.provider import LLMProvider


class TestMessageRole:
    """Tests for MessageRole enum."""

    def test_all_roles_exist(self) -> None:
        assert MessageRole.SYSTEM == "system"
        assert MessageRole.USER == "user"
        assert MessageRole.ASSISTANT == "assistant"
        assert MessageRole.TOOL == "tool"


class TestMessage:
    """Tests for the Message model."""

    def test_basic_message(self) -> None:
        msg = Message(role=MessageRole.USER, content="Hello")
        assert msg.role == MessageRole.USER
        assert msg.content == "Hello"
        assert msg.name is None

    def test_tool_message_with_name(self) -> None:
        msg = Message(role=MessageRole.TOOL, content="result", name="search")
        assert msg.name == "search"

    def test_serialization(self) -> None:
        msg = Message(role=MessageRole.USER, content="Hello")
        data = msg.model_dump()
        assert data["role"] == "user"
        assert data["content"] == "Hello"

    def test_deserialization(self) -> None:
        msg = Message.model_validate({"role": "assistant", "content": "Hi"})
        assert msg.role == MessageRole.ASSISTANT


class TestTokenUsage:
    """Tests for TokenUsage model."""

    def test_defaults(self) -> None:
        usage = TokenUsage()
        assert usage.prompt_tokens == 0
        assert usage.completion_tokens == 0
        assert usage.total_tokens == 0

    def test_total_computed(self) -> None:
        usage = TokenUsage(prompt_tokens=100, completion_tokens=50)
        assert usage.total_tokens == 150


class TestLLMResponse:
    """Tests for LLMResponse model."""

    def test_minimal(self) -> None:
        resp = LLMResponse(content="Hello!", model="test-model")
        assert resp.content == "Hello!"
        assert resp.model == "test-model"
        assert resp.usage.total_tokens == 0
        assert resp.finish_reason == ""

    def test_full(self) -> None:
        resp = LLMResponse(
            content="Answer",
            model="gpt-4o",
            usage=TokenUsage(prompt_tokens=10, completion_tokens=20),
            finish_reason="stop",
        )
        assert resp.usage.total_tokens == 30
        assert resp.finish_reason == "stop"


class TestLLMResponseChunk:
    """Tests for LLMResponseChunk model."""

    def test_empty_defaults(self) -> None:
        chunk = LLMResponseChunk()
        assert chunk.content == ""
        assert chunk.model == ""
        assert chunk.finish_reason == ""

    def test_with_content(self) -> None:
        chunk = LLMResponseChunk(content="Hello", model="gpt-4o")
        assert chunk.content == "Hello"


class TestLLMProviderProtocol:
    """Tests that the LLMProvider protocol works with structural subtyping."""

    def test_conforming_class_is_instance(self) -> None:
        """A class implementing the right methods satisfies the protocol."""

        class FakeProvider:
            @property
            def provider_name(self) -> str:
                return "fake"

            async def complete(
                self,
                messages: list[Message],
                **kwargs: object,
            ) -> LLMResponse:
                return LLMResponse(content="ok", model="fake-1")

            async def complete_stream(
                self,
                messages: list[Message],
                **kwargs: object,
            ) -> AsyncIterator[LLMResponseChunk]:
                yield LLMResponseChunk(content="ok")  # pragma: no cover

        provider = FakeProvider()
        assert isinstance(provider, LLMProvider)

    def test_non_conforming_class_is_not_instance(self) -> None:
        """A class missing methods should not satisfy the protocol."""

        class NotAProvider:
            pass

        assert not isinstance(NotAProvider(), LLMProvider)

    async def test_fake_provider_complete(self) -> None:
        """Integration-style: verify a fake provider actually works."""

        class FakeProvider:
            @property
            def provider_name(self) -> str:
                return "fake"

            async def complete(
                self,
                messages: list[Message],
                **kwargs: object,
            ) -> LLMResponse:
                return LLMResponse(
                    content=f"echo: {messages[-1].content}",
                    model="fake-1",
                    usage=TokenUsage(prompt_tokens=5, completion_tokens=3),
                    finish_reason="stop",
                )

            async def complete_stream(
                self,
                messages: list[Message],
                **kwargs: object,
            ) -> AsyncIterator[LLMResponseChunk]:
                yield LLMResponseChunk(content="chunk")

        provider = FakeProvider()
        messages = [Message(role=MessageRole.USER, content="Hello")]
        response = await provider.complete(messages)

        assert response.content == "echo: Hello"
        assert response.model == "fake-1"
        assert response.usage.total_tokens == 8
        assert response.finish_reason == "stop"
