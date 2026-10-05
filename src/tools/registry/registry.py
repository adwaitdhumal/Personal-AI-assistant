"""Tool registry for registering and discovering available tools."""

from __future__ import annotations

from typing import Any

from src.config.logging import get_logger
from src.tools.interfaces.models import ToolDefinition
from src.tools.interfaces.tool import Tool


class ToolRegistry:
    """Registry maintaining available tools and their schema definitions."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._logger = get_logger("tools.registry")

    def register_tool(self, tool: Tool, overwrite: bool = False) -> None:
        """Register a tool instance with the registry.

        Args:
            tool: Object satisfying the Tool protocol.
            overwrite: If True, replace an existing tool with the same name.

        Raises:
            ValueError: If tool with same name already exists and overwrite is False.
        """
        name = tool.name
        if not name or not name.strip():
            raise ValueError("Tool name cannot be empty.")

        if name in self._tools and not overwrite:
            raise ValueError(f"Tool '{name}' is already registered. Set overwrite=True to replace.")

        self._tools[name] = tool
        self._logger.info("tool_registered", tool_name=name)

    def unregister_tool(self, name: str) -> bool:
        """Remove a tool by name. Returns True if removed, False if not found."""
        if name in self._tools:
            del self._tools[name]
            self._logger.info("tool_unregistered", tool_name=name)
            return True
        return False

    def get_tool(self, name: str) -> Tool | None:
        """Look up a tool by its registered name."""
        return self._tools.get(name)

    def has_tool(self, name: str) -> bool:
        """Check whether a tool with the given name is registered."""
        return name in self._tools

    def list_tools(self) -> list[Tool]:
        """Return a list of all registered tools."""
        return list(self._tools.values())

    @property
    def tool_names(self) -> list[str]:
        """List of all registered tool names."""
        return list(self._tools.keys())

    def get_schemas(self) -> list[dict[str, Any]]:
        """Export OpenAI-compatible tool schemas for all registered tools."""
        schemas: list[dict[str, Any]] = []
        for tool in self._tools.values():
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters_schema,
                    },
                }
            )
        return schemas

    def get_definitions(self) -> list[ToolDefinition]:
        """Export tool definitions as ToolDefinition models."""
        definitions: list[ToolDefinition] = []
        for tool in self._tools.values():
            definitions.append(
                ToolDefinition(
                    name=tool.name,
                    description=tool.description,
                    parameters_schema=tool.parameters_schema,
                    permission_tier=getattr(tool, "permission_tier", "safe"),
                )
            )
        return definitions

    def clear(self) -> None:
        """Remove all tools from the registry."""
        self._tools.clear()
