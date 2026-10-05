"""Data models for the LLM layer.

These models define the standard shapes for messages, responses, and
streaming chunks that all LLM providers must produce. Using pydantic
ensures runtime validation and serialization.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MessageRole(str, Enum):
    """Role of a message participant."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ToolCall(BaseModel):
    """A tool invocation requested by the model."""

    id: str = ""
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    """A single message in a conversation."""

    role: MessageRole
    content: str = ""
    name: str | None = None  # optional sender/tool name
    tool_call_id: str | None = None  # id matching ToolCall.id
    tool_calls: list[ToolCall] | None = None  # tool calls issued by assistant


class TokenUsage(BaseModel):
    """Token usage statistics for an LLM call."""

    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMResponse(BaseModel):
    """Complete response from an LLM provider.

    Every provider implementation must return this model so the rest
    of the application is decoupled from provider-specific formats.
    """

    content: str = ""
    model: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    finish_reason: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)


class LLMResponseChunk(BaseModel):
    """A single chunk from a streaming LLM response.

    Used by ``LLMProvider.complete_stream`` to yield incremental tokens.
    """

    content: str = ""
    model: str = ""
    finish_reason: str = ""

