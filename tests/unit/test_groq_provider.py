"""Unit tests for the concrete GroqProvider implementation."""

from __future__ import annotations

import json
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
from src.llm.interfaces.models import Message, MessageRole, ToolCall
from src.llm.interfaces.provider import LLMProvider
from src.llm.providers.groq_provider import GroqProvider


def _build_mock_completion_response(
    content: str = "Test response from Groq",
    model: str = "openai/gpt-oss-120b",
    prompt_tokens: int = 12,
    completion_tokens: int = 20,
    finish_reason: str = "stop",
    tool_calls: list[Any] | None = None,
) -> MagicMock:
    """Build a mock OpenAI chat completion response for Groq."""
    choice = MagicMock()
    choice.message.content = content
    choice.finish_reason = finish_reason
    choice.message.tool_calls = tool_calls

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
    model: str = "openai/gpt-oss-120b",
    finish_reason: str = "",
) -> MagicMock:
    """Build a mock OpenAI chat completion chunk for Groq streaming."""
    choice = MagicMock()
    choice.delta.content = content
    choice.finish_reason = finish_reason

    chunk = MagicMock()
    chunk.choices = [choice]
    chunk.model = model
    return chunk


class TestGroqProvider:
    """Tests for GroqProvider."""

    def test_satisfies_llm_provider_protocol(self) -> None:
        mock_client = MagicMock()
        provider = GroqProvider(api_key="gsk-test-key", client=mock_client)
        assert isinstance(provider, LLMProvider)
        assert provider.provider_name == "groq"
        assert provider.model_name == "openai/gpt-oss-120b"

    def test_default_constants(self) -> None:
        assert GroqProvider.DEFAULT_BASE_URL == "https://api.groq.com/openai/v1"
        assert GroqProvider.DEFAULT_MODEL == "openai/gpt-oss-120b"

    def test_custom_model_and_base_url(self) -> None:
        mock_client = MagicMock()
        provider = GroqProvider(
            api_key="gsk-test",
            model="mixtral-8x7b-32768",
            base_url="https://custom.groq.url/v1",
            timeout=60.0,
            temperature=0.2,
            max_tokens=2048,
            client=mock_client,
        )
        assert provider.provider_name == "groq"
        assert provider.model_name == "mixtral-8x7b-32768"
        assert provider._base_url == "https://custom.groq.url/v1"
        assert provider._timeout == 60.0
        assert provider._temperature == 0.2
        assert provider._max_tokens == 2048

    def test_requires_api_key_when_no_client_provided(self) -> None:
        with pytest.raises(LLMAuthenticationError) as exc_info:
            GroqProvider(api_key="")
        assert "Groq API key is required" in str(exc_info.value)
        assert exc_info.value.provider == "groq"

    async def test_complete_success(self) -> None:
        mock_client = MagicMock()
        mock_response = _build_mock_completion_response(
            content="Fast inference from Groq",
            model="openai/gpt-oss-120b",
            prompt_tokens=10,
            completion_tokens=20,
        )
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        provider = GroqProvider(api_key="gsk-test", client=mock_client)
        messages = [
            Message(role=MessageRole.SYSTEM, content="You are Addy."),
            Message(role=MessageRole.USER, content="Hello"),
        ]

        response = await provider.complete(messages)

        assert response.content == "Fast inference from Groq"
        assert response.model == "openai/gpt-oss-120b"
        assert response.usage.prompt_tokens == 10
        assert response.usage.completion_tokens == 20
        assert response.usage.total_tokens == 30
        assert response.finish_reason == "stop"

        mock_client.chat.completions.create.assert_awaited_once()
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == "openai/gpt-oss-120b"
        assert len(call_kwargs["messages"]) == 2
        assert call_kwargs["stream"] is False

    async def test_complete_with_tool_calls(self) -> None:
        mock_client = MagicMock()
        mock_tc = MagicMock()
        mock_tc.id = "call_abc123"
        mock_tc.function.name = "get_system_info"
        mock_tc.function.arguments = json.dumps({"include_disk": True})

        mock_response = _build_mock_completion_response(
            content="",
            tool_calls=[mock_tc],
            finish_reason="tool_calls",
        )
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        provider = GroqProvider(api_key="gsk-test", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="System status")]

        response = await provider.complete(messages)

        assert len(response.tool_calls) == 1
        tc = response.tool_calls[0]
        assert tc.id == "call_abc123"
        assert tc.tool_name == "get_system_info"
        assert tc.arguments == {"include_disk": True}
        assert response.finish_reason == "tool_calls"

    async def test_complete_stream_success(self) -> None:
        mock_client = MagicMock()
        chunks = [
            _build_mock_stream_chunk(content="Hello"),
            _build_mock_stream_chunk(content=" from"),
            _build_mock_stream_chunk(content=" Groq!"),
        ]

        async def _mock_stream():
            for c in chunks:
                yield c

        mock_client.chat.completions.create = AsyncMock(return_value=_mock_stream())

        provider = GroqProvider(api_key="gsk-test", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Hi")]

        yielded_content: list[str] = []
        async for chunk in provider.complete_stream(messages):
            yielded_content.append(chunk.content)

        assert "".join(yielded_content) == "Hello from Groq!"

    async def test_complete_authentication_error(self) -> None:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.AuthenticationError(
                "Invalid Groq API key",
                response=MagicMock(status_code=401),
                body=None,
            )
        )
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        with pytest.raises(LLMAuthenticationError) as exc_info:
            await provider.complete([Message(role=MessageRole.USER, content="Hi")])
        assert exc_info.value.provider == "groq"
        assert exc_info.value.status_code == 401

    async def test_complete_rate_limit_error(self) -> None:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.RateLimitError(
                "Groq rate limit exceeded",
                response=MagicMock(status_code=429),
                body=None,
            )
        )
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        with pytest.raises(LLMRateLimitError) as exc_info:
            await provider.complete([Message(role=MessageRole.USER, content="Hi")])
        assert exc_info.value.provider == "groq"
        assert exc_info.value.status_code == 429

    async def test_complete_timeout_error(self) -> None:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.APITimeoutError(request=MagicMock())
        )
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        with pytest.raises(LLMTimeoutError) as exc_info:
            await provider.complete([Message(role=MessageRole.USER, content="Hi")])
        assert exc_info.value.provider == "groq"

    async def test_complete_connection_error(self) -> None:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.APIConnectionError(request=MagicMock())
        )
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        with pytest.raises(LLMConnectionError) as exc_info:
            await provider.complete([Message(role=MessageRole.USER, content="Hi")])
        assert exc_info.value.provider == "groq"

    async def test_complete_generic_api_error(self) -> None:
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.APIError(
                "Internal Groq error",
                request=MagicMock(),
                body=None,
            )
        )
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        with pytest.raises(LLMProviderError) as exc_info:
            await provider.complete([Message(role=MessageRole.USER, content="Hi")])
        assert exc_info.value.provider == "groq"

    async def test_complete_strips_orchestration_params_and_preserves_sdk_kwargs(self) -> None:
        """Groq provider strips orchestration params while preserving valid SDK kwargs."""
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=_build_mock_completion_response(content="Groq response")
        )
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        async def fake_confirm(tool_call: Any) -> bool:
            return True

        def fake_activity(tool_name: str, desc: str) -> None:
            pass

        response = await provider.complete(
            [Message(role=MessageRole.USER, content="Hi")],
            on_confirmation=fake_confirm,
            on_tool_activity=fake_activity,
            use_planning=True,
            cancellation_event=MagicMock(),
            cancellation_token=MagicMock(),
            cancel_event=MagicMock(),
            seed=10,
        )

        assert response.content == "Groq response"
        mock_client.chat.completions.create.assert_awaited_once()
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["seed"] == 10
        for forbidden in (
            "on_confirmation",
            "on_tool_activity",
            "use_planning",
            "cancellation_event",
            "cancellation_token",
            "cancel_event",
        ):
            assert forbidden not in call_kwargs

    async def test_complete_stream_strips_orchestration_params_and_preserves_sdk_kwargs(self) -> None:
        """Groq streaming strips orchestration params without raising unexpected kwarg errors."""
        mock_client = MagicMock()

        async def mock_chunk_generator() -> Any:
            yield _build_mock_stream_chunk(content="Groq stream token")

        mock_client.chat.completions.create = AsyncMock(return_value=mock_chunk_generator())
        provider = GroqProvider(api_key="gsk-test", client=mock_client)

        chunks = []
        async for chunk in provider.complete_stream(
            [Message(role=MessageRole.USER, content="Hi")],
            on_confirmation=MagicMock(),
            on_tool_activity=MagicMock(),
            use_planning=True,
            cancellation_event=MagicMock(),
            temperature=0.4,
        ):
            chunks.append(chunk.content)

        assert "".join(chunks) == "Groq stream token"
        mock_client.chat.completions.create.assert_awaited_once()
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["temperature"] == 0.4
        assert "on_confirmation" not in call_kwargs
        assert "on_tool_activity" not in call_kwargs
        assert "use_planning" not in call_kwargs
        assert "cancellation_event" not in call_kwargs

    async def test_complete_stream_cancellation_closes_underlying_stream(self) -> None:
        """Breaking from Groq stream iteration safely invokes close() on the underlying stream."""
        mock_client = MagicMock()
        mock_stream = MagicMock()
        mock_stream.close = AsyncMock()

        async def mock_chunk_generator() -> Any:
            yield _build_mock_stream_chunk(content="Token 1")
            yield _build_mock_stream_chunk(content="Token 2")

        mock_stream.__aiter__ = lambda self: mock_chunk_generator()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_stream)

        provider = GroqProvider(api_key="gsk-test", client=mock_client)
        messages = [Message(role=MessageRole.USER, content="Stream")]

        received = []
        gen = provider.complete_stream(messages)
        async for chunk in gen:
            received.append(chunk.content)
            break
        await gen.aclose()

        assert received == ["Token 1"]
        mock_stream.close.assert_awaited_once()

