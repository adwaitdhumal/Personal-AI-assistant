"""Tool protocol and base class definitions."""

from __future__ import annotations

import abc
from typing import Any, Protocol, runtime_checkable

from src.tools.interfaces.models import ToolDefinition, ToolResult


@runtime_checkable
class Tool(Protocol):
    """Protocol for tools invokable by the assistant.

    Structural subtyping allows any conforming class to be registered
    as a tool without forced inheritance.
    """

    @property
    def name(self) -> str:
        """Unique identifier of the tool (e.g. 'get_system_info')."""
        ...

    @property
    def description(self) -> str:
        """Human-readable description of what the tool does and when to use it."""
        ...

    @property
    def parameters_schema(self) -> dict[str, Any]:
        """JSON Schema defining the expected arguments."""
        ...

    @property
    def permission_tier(self) -> str:
        """Permission classification: 'safe', 'confirmation_required', or 'blocked'."""
        ...

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the tool with the given validated arguments."""
        ...


class BaseTool(abc.ABC):
    """Convenience base class for tool implementations."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Unique identifier of the tool."""
        ...

    @property
    @abc.abstractmethod
    def description(self) -> str:
        """Description of the tool."""
        ...

    @property
    def parameters_schema(self) -> dict[str, Any]:
        """JSON Schema defining expected arguments. Default is empty object."""
        return {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        """Permission tier. Defaults to 'safe'."""
        return "safe"

    @abc.abstractmethod
    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute the tool asynchronously."""
        ...

    def to_definition(self) -> ToolDefinition:
        """Export as a ToolDefinition model."""
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters_schema=self.parameters_schema,
            permission_tier=self.permission_tier,
        )
