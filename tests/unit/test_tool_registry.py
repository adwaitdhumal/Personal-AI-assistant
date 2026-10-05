"""Unit tests for ToolRegistry."""

from __future__ import annotations

from typing import Any

import pytest

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.registry.registry import ToolRegistry


class DummyTool(BaseTool):
    def __init__(self, name: str = "sample_tool", desc: str = "A sample tool") -> None:
        self._name = name
        self._desc = desc

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._desc

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"arg": {"type": "string"}},
            "required": ["arg"],
        }

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(success=True, tool_name=self.name, result_data=arguments)


class TestToolRegistry:
    """Tests for ToolRegistry operations."""

    def test_register_and_lookup_tool(self) -> None:
        registry = ToolRegistry()
        tool = DummyTool("tool1")
        registry.register_tool(tool)

        assert registry.has_tool("tool1") is True
        assert registry.get_tool("tool1") is tool
        assert registry.tool_names == ["tool1"]
        assert len(registry.list_tools()) == 1

    def test_register_empty_name_raises_value_error(self) -> None:
        registry = ToolRegistry()
        tool = DummyTool("")
        with pytest.raises(ValueError, match="cannot be empty"):
            registry.register_tool(tool)

    def test_duplicate_registration_without_overwrite_raises_value_error(self) -> None:
        registry = ToolRegistry()
        tool1 = DummyTool("my_tool", "version 1")
        tool2 = DummyTool("my_tool", "version 2")

        registry.register_tool(tool1)
        with pytest.raises(ValueError, match="already registered"):
            registry.register_tool(tool2)

    def test_duplicate_registration_with_overwrite(self) -> None:
        registry = ToolRegistry()
        tool1 = DummyTool("my_tool", "version 1")
        tool2 = DummyTool("my_tool", "version 2")

        registry.register_tool(tool1)
        registry.register_tool(tool2, overwrite=True)

        stored = registry.get_tool("my_tool")
        assert stored is not None
        assert stored.description == "version 2"

    def test_unregister_tool(self) -> None:
        registry = ToolRegistry()
        tool = DummyTool("tool_to_remove")
        registry.register_tool(tool)

        assert registry.unregister_tool("tool_to_remove") is True
        assert registry.has_tool("tool_to_remove") is False
        assert registry.unregister_tool("nonexistent") is False

    def test_get_schemas_and_definitions(self) -> None:
        registry = ToolRegistry()
        tool = DummyTool("lookup_tool", "Lookup info")
        registry.register_tool(tool)

        schemas = registry.get_schemas()
        assert len(schemas) == 1
        assert schemas[0]["type"] == "function"
        assert schemas[0]["function"]["name"] == "lookup_tool"
        assert schemas[0]["function"]["description"] == "Lookup info"

        definitions = registry.get_definitions()
        assert len(definitions) == 1
        assert definitions[0].name == "lookup_tool"

    def test_clear_registry(self) -> None:
        registry = ToolRegistry()
        registry.register_tool(DummyTool("t1"))
        registry.register_tool(DummyTool("t2"))
        assert len(registry.list_tools()) == 2

        registry.clear()
        assert len(registry.list_tools()) == 0
