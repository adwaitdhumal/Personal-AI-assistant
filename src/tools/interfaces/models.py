"""Domain models for tools.

Typed representations of tool definitions, calls, and execution results.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from src.llm.interfaces.models import ToolCall


class ToolResult(BaseModel):
    """Structured result returned by any tool execution.

    Decouples callers from tool implementation details and ensures
    uniform handling of successes, failures, and metadata.
    """

    success: bool
    tool_name: str
    result_data: Any = None
    error: str | None = None
    execution_metadata: dict[str, Any] = Field(default_factory=dict)


class ToolDefinition(BaseModel):
    """Declarative specification of a tool exposed to LLM providers."""

    name: str
    description: str
    parameters_schema: dict[str, Any] = Field(default_factory=dict)
    permission_tier: str = "safe"

    def to_openai_schema(self) -> dict[str, Any]:
        """Convert to OpenAI function/tool format."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema,
            },
        }
