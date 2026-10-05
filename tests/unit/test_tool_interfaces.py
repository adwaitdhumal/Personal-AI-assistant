"""Unit tests for tool models, protocol, and exception hierarchy."""

from __future__ import annotations

from typing import Any

import pytest

from src.tools.interfaces.exceptions import (
    ConfirmationRequiredError,
    PermissionDeniedError,
    ToolError,
    ToolExecutionError,
    ToolNotFoundError,
    ToolValidationError,
)
from src.tools.interfaces.models import ToolDefinition, ToolResult
from src.tools.interfaces.tool import BaseTool, Tool


class DummyConformingTool:
    @property
    def name(self) -> str:
        return "dummy_tool"

    @property
    def description(self) -> str:
        return "A dummy test tool."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(success=True, tool_name=self.name, result_data={"echo": arguments})


class TestToolProtocol:
    """Tests for Tool protocol structural subtyping."""

    def test_conforming_class_is_tool(self) -> None:
        tool = DummyConformingTool()
        assert isinstance(tool, Tool)

    def test_non_conforming_class_is_not_tool(self) -> None:
        class IncompleteTool:
            name = "incomplete"

        assert not isinstance(IncompleteTool(), Tool)


class TestBaseTool:
    """Tests for BaseTool convenience class."""

    def test_subclass_defaults_and_to_definition(self) -> None:
        class SimpleTool(BaseTool):
            @property
            def name(self) -> str:
                return "simple"

            @property
            def description(self) -> str:
                return "Simple description"

            async def execute(self, arguments: dict[str, Any]) -> ToolResult:
                return ToolResult(success=True, tool_name=self.name)

        tool = SimpleTool()
        assert tool.permission_tier == "safe"
        assert tool.parameters_schema == {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }

        defn = tool.to_definition()
        assert isinstance(defn, ToolDefinition)
        assert defn.name == "simple"
        assert defn.description == "Simple description"
        assert defn.permission_tier == "safe"

        openai_schema = defn.to_openai_schema()
        assert openai_schema["type"] == "function"
        assert openai_schema["function"]["name"] == "simple"


class TestToolResult:
    """Tests for ToolResult data model."""

    def test_success_result(self) -> None:
        result = ToolResult(
            success=True,
            tool_name="test_tool",
            result_data={"val": 42},
            execution_metadata={"duration_ms": 12.5},
        )
        assert result.success is True
        assert result.tool_name == "test_tool"
        assert result.result_data == {"val": 42}
        assert result.error is None
        assert result.execution_metadata["duration_ms"] == 12.5

    def test_failure_result(self) -> None:
        result = ToolResult(
            success=False,
            tool_name="test_tool",
            error="Something failed",
        )
        assert result.success is False
        assert result.error == "Something failed"
        assert result.result_data is None


class TestToolExceptions:
    """Tests for tool exception hierarchy."""

    def test_exception_inheritance(self) -> None:
        err = ToolNotFoundError("not found", tool_name="my_tool")
        assert isinstance(err, ToolError)
        assert err.tool_name == "my_tool"

        assert issubclass(ToolValidationError, ToolError)
        assert issubclass(ToolExecutionError, ToolError)
        assert issubclass(PermissionDeniedError, ToolError)
        assert issubclass(ConfirmationRequiredError, ToolError)
