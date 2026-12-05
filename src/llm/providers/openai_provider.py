"""OpenAI LLM provider implementation.

Implements the LLMProvider protocol using the official AsyncOpenAI client.
Supports OpenAI models and any OpenAI-compatible endpoints via `base_url`.
Translates vendor-specific exceptions into domain LLMError exceptions.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import AsyncIterator
from typing import Any

import openai
from openai import AsyncOpenAI

from src.llm.interfaces.exceptions import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    TokenUsage,
    ToolCall,
)


class OpenAIProvider:
    """Concrete LLMProvider implementing OpenAI API integration."""

    def __init__(
        self,
        api_key: str = "",
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
        timeout: float = 30.0,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        client: AsyncOpenAI | None = None,
        provider_name: str = "openai",
    ) -> None:
        self._provider_name = provider_name or "openai"
        self._model = model or "gpt-4o-mini"
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._timeout = timeout
        self._base_url = base_url

        if client is not None:
            self._client = client
        else:
            if not api_key or not api_key.strip():
                display_name = "OpenAI" if self._provider_name == "openai" else self._provider_name.capitalize()
                raise LLMAuthenticationError(
                    f"{display_name} API key is required but was not provided.",
                    provider=self.provider_name,
                    status_code=401,
                )
            self._client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
                max_retries=0,
            )

    @property
    def provider_name(self) -> str:
        """Human-readable provider identifier."""
        return self._provider_name

    @property
    def model_name(self) -> str:
        """Default model configured for this provider."""
        return self._model

    def _format_messages(self, messages: list[Message]) -> list[dict[str, Any]]:
        """Convert domain Message models to the wire format expected by OpenAI."""
        formatted: list[dict[str, Any]] = []
        for msg in messages:
            entry: dict[str, Any] = {
                "role": msg.role.value,
                "content": msg.content,
            }
            if msg.name:
                entry["name"] = msg.name
            if msg.tool_call_id:
                entry["tool_call_id"] = msg.tool_call_id
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.tool_name,
                            "arguments": json.dumps(tc.arguments) if isinstance(tc.arguments, dict) else str(tc.arguments),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            formatted.append(entry)
        return formatted

    ORCHESTRATION_ARGUMENTS: frozenset[str] = frozenset({
        "on_confirmation",
        "on_tool_activity",
        "use_planning",
        "cancellation_token",
        "cancellation_event",
        "cancel_event",
    })

    @classmethod
    def _strip_orchestration_kwargs(cls, kwargs: dict[str, Any]) -> dict[str, Any]:
        """Strip known orchestration arguments from kwargs at the provider boundary.

        Orchestration parameters (e.g. on_confirmation, on_tool_activity, use_planning,
        cancellation_event) belong to the application orchestrator layer and must not
        be forwarded to the OpenAI chat completions client.

        Other parameters are preserved for the SDK, ensuring unsupported programming
        arguments are not silently masked.
        """
        return {k: v for k, v in kwargs.items() if k not in cls.ORCHESTRATION_ARGUMENTS}

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        """Send a list of messages and return a full LLMResponse.

        Raises:
            LLMAuthenticationError: When credentials are invalid or unauthorized.
            LLMRateLimitError: When quota or rate limits are reached.
            LLMTimeoutError: When the request exceeds the timeout threshold.
            LLMConnectionError: When a network connection cannot be established.
            LLMProviderError: On any other API or provider failure.
        """
        filtered_kwargs = self._strip_orchestration_kwargs(dict(kwargs))
        request_params: dict[str, Any] = {
            "model": filtered_kwargs.pop("model", self._model),
            "temperature": filtered_kwargs.pop("temperature", self._temperature),
            "max_tokens": filtered_kwargs.pop("max_tokens", self._max_tokens),
            "messages": self._format_messages(messages),
            "stream": False,
            **filtered_kwargs,
        }

        try:
            response = await self._client.chat.completions.create(**request_params)
        except openai.AuthenticationError as e:
            raise LLMAuthenticationError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 401),
            ) from e
        except openai.RateLimitError as e:
            raise LLMRateLimitError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 429),
            ) from e
        except openai.APITimeoutError as e:
            raise LLMTimeoutError(
                str(e),
                provider=self.provider_name,
            ) from e
        except openai.APIConnectionError as e:
            raise LLMConnectionError(
                str(e),
                provider=self.provider_name,
            ) from e
        except openai.APIError as e:
            raise LLMProviderError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", None),
            ) from e
        except Exception as e:
            raise LLMProviderError(
                f"Unexpected error in {self.provider_name}: {e}",
                provider=self.provider_name,
            ) from e

        choice = response.choices[0] if response.choices else None
        content = choice.message.content or "" if choice and choice.message else ""
        finish_reason = choice.finish_reason or "" if choice else ""

        parsed_tool_calls: list[ToolCall] = []
        if choice and choice.message and getattr(choice.message, "tool_calls", None):
            for tc in choice.message.tool_calls:
                fn = tc.function
                try:
                    args = json.loads(fn.arguments) if fn.arguments else {}
                except Exception:
                    args = {}
                parsed_tool_calls.append(
                    ToolCall(
                        id=tc.id or "",
                        tool_name=fn.name or "",
                        arguments=args,
                    )
                )

        usage = TokenUsage()
        if response.usage:
            usage = TokenUsage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
            )

        return LLMResponse(
            content=content,
            model=response.model or self._model,
            usage=usage,
            finish_reason=finish_reason,
            tool_calls=parsed_tool_calls,
        )

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> AsyncIterator[LLMResponseChunk]:
        """Stream chunks from OpenAI as tokens are generated."""
        filtered_kwargs = self._strip_orchestration_kwargs(dict(kwargs))
        request_params: dict[str, Any] = {
            "model": filtered_kwargs.pop("model", self._model),
            "temperature": filtered_kwargs.pop("temperature", self._temperature),
            "max_tokens": filtered_kwargs.pop("max_tokens", self._max_tokens),
            "messages": self._format_messages(messages),
            "stream": True,
            **filtered_kwargs,
        }

        try:
            stream = await self._client.chat.completions.create(**request_params)
        except openai.AuthenticationError as e:
            raise LLMAuthenticationError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 401),
            ) from e
        except openai.RateLimitError as e:
            raise LLMRateLimitError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 429),
            ) from e
        except openai.APITimeoutError as e:
            raise LLMTimeoutError(
                str(e),
                provider=self.provider_name,
            ) from e
        except openai.APIConnectionError as e:
            raise LLMConnectionError(
                str(e),
                provider=self.provider_name,
            ) from e
        except openai.APIError as e:
            raise LLMProviderError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", None),
            ) from e
        except Exception as e:
            raise LLMProviderError(
                f"Unexpected error in {self.provider_name}: {e}",
                provider=self.provider_name,
            ) from e

        try:
            async for chunk in stream:
                choice = chunk.choices[0] if chunk.choices else None
                delta_content = choice.delta.content or "" if (choice and choice.delta) else ""
                finish_reason = choice.finish_reason or "" if choice else ""

                yield LLMResponseChunk(
                    content=delta_content,
                    model=chunk.model or self._model,
                    finish_reason=finish_reason,
                )
        except openai.APITimeoutError as e:
            raise LLMTimeoutError(str(e), provider=self.provider_name) from e
        except openai.APIConnectionError as e:
            raise LLMConnectionError(str(e), provider=self.provider_name) from e
        except openai.APIError as e:
            raise LLMProviderError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", None),
            ) from e
        except Exception as e:
            raise LLMProviderError(
                f"Stream error in {self.provider_name}: {e}",
                provider=self.provider_name,
            ) from e
        finally:
            if hasattr(stream, "close") and callable(getattr(stream, "close")):
                try:
                    close_fn = getattr(stream, "close")
                    if inspect.iscoroutinefunction(close_fn):
                        await close_fn()
                    else:
                        close_res = close_fn()
                        if inspect.isawaitable(close_res):
                            await close_res
                except Exception:
                    pass
