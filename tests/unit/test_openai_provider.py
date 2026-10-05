"""Unit tests for the concrete OpenAIProvider implementation."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import openai
import pytest

from src.llm.interfaces.exceptions import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from src.llm.interfaces.models import Message, MessageRole
from src.llm.interfaces.provider import LLMProvider
from src.llm.providers.openai_provider import OpenAIProvider


def _build_mock_completion_response(
    content: str = "Test response",
    model: str = "gpt-4o-mini",
    prompt_tokens: int = 15,
    completion_tokens: int = 25,
    finish_reason: str = "stop",
) -> MagicMock:
    """Build a mock OpenAI chat completion response."""
    choice = MagicMock()
    choice.message.content = content
    choice.finish_reason = finish_reason

    usage = MagicMock()
    usage.prompt_tokens = prompt_tokens
    usage.completion_tokens = completion_tokens

    response = MagicMock()
    response.choices = [choice]
    response.model = model
    response.usage = usage
    return response


def _build_mock_stream_chunk(
    content: str = "",
    model: str = "gpt-4o-mini",
    finish_reason: str = "",
) -> MagicMock:
    """Build a mock OpenAI chat completion chunk for streaming."""
    choice = MagicMock()
    choice.delta.content = content
    choice.finish_reason = finish_reason

    chunk = MagicMock()
    chunk.choices = [choice]
    chunk.model = model
    return chunk


class TestOpenAIProvider:
    """Tests for OpenAIProvider."""

    def test_satisfies_llm_provider_protocol(self) -> None:
        mock_client = MagicMock()
        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        assert isinstance(provider, LLMProvider)
        assert provider.provider_name == "openai"
        assert provider.model_name == "gpt-4o-mini"

    def test_requires_api_key_when_no_client_provided(self) -> None:
        with pytest.raises(LLMAuthenticationError) as exc_info:
            OpenAIProvider(api_key="")
        assert "OpenAI API key is required" in str(exc_info.value)

    async def test_complete_success(self) -> None:
        mock_client = MagicMock()
        mock_response = _build_mock_completion_response(
            content="Hello from AI",
            model="gpt-4o-mini",
            prompt_tokens=10,
            completion_tokens=20,
        )
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [
            Message(role=MessageRole.SYSTEM, content="System prompt"),
            Message(role=MessageRole.USER, content="Hello"),
        ]

        response = await provider.complete(messages)

        assert response.content == "Hello from AI"
        assert response.model == "gpt-4o-mini"
        assert response.usage.prompt_tokens == 10
        assert response.usage.completion_tokens == 20
        assert response.usage.total_tokens == 30
        assert response.finish_reason == "stop"

        # Verify arguments passed to client
        mock_client.chat.completions.create.assert_awaited_once()
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == "gpt-4o-mini"
        assert call_kwargs["stream"] is False
        assert call_kwargs["messages"] == [
            {"role": "system", "content": "System prompt"},
            {"role": "user", "content": "Hello"},
        ]

    async def test_complete_stream_success(self) -> None:
        mock_client = MagicMock()

        chunks = [
            _build_mock_stream_chunk(content="Hello"),
            _build_mock_stream_chunk(content=" world"),
            _build_mock_stream_chunk(content="!", finish_reason="stop"),
        ]

        async def mock_chunk_generator() -> Any:
            for c in chunks:
                yield c

        mock_client.chat.completions.create = AsyncMock(return_value=mock_chunk_generator())

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Stream me")]

        collected_tokens: list[str] = []
        async for chunk in provider.complete_stream(messages):
            collected_tokens.append(chunk.content)

        assert "".join(collected_tokens) == "Hello world!"

    async def test_authentication_error_translation(self) -> None:
        mock_client = MagicMock()
        err = openai.AuthenticationError(
            message="Incorrect API key provided",
            response=MagicMock(status_code=401),
            body=None,
        )
        mock_client.chat.completions.create = AsyncMock(side_effect=err)

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Test")]

        with pytest.raises(LLMAuthenticationError) as exc_info:
            await provider.complete(messages)
        assert exc_info.value.provider == "openai"
        assert exc_info.value.status_code == 401

    async def test_rate_limit_error_translation(self) -> None:
        mock_client = MagicMock()
        err = openai.RateLimitError(
            message="Rate limit exceeded",
            response=MagicMock(status_code=429),
            body=None,
        )
        mock_client.chat.completions.create = AsyncMock(side_effect=err)

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Test")]

        with pytest.raises(LLMRateLimitError) as exc_info:
            await provider.complete(messages)
        assert exc_info.value.status_code == 429

    async def test_timeout_error_translation(self) -> None:
        mock_client = MagicMock()
        err = openai.APITimeoutError(request=MagicMock())
        mock_client.chat.completions.create = AsyncMock(side_effect=err)

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Test")]

        with pytest.raises(LLMTimeoutError) as exc_info:
            await provider.complete(messages)
        assert exc_info.value.provider == "openai"

    async def test_connection_error_translation(self) -> None:
        mock_client = MagicMock()
        err = openai.APIConnectionError(request=MagicMock())
        mock_client.chat.completions.create = AsyncMock(side_effect=err)

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Test")]

        with pytest.raises(LLMConnectionError) as exc_info:
            await provider.complete(messages)
        assert exc_info.value.provider == "openai"

    async def test_generic_api_error_translation(self) -> None:
        mock_client = MagicMock()
        err = openai.APIError(
            message="Internal server error",
            request=MagicMock(),
            body=None,
        )
        mock_client.chat.completions.create = AsyncMock(side_effect=err)

        provider = OpenAIProvider(api_key="test-key", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Test")]

        with pytest.raises(LLMProviderError) as exc_info:
            await provider.complete(messages)
        assert exc_info.value.provider == "openai"
