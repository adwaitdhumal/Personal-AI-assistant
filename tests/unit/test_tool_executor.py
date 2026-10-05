"""Unit tests for ToolExecutor."""

from __future__ import annotations

from typing import Any

import pytest

from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolCall, ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry


class MultiplyTool(BaseTool):
    @property
    def name(self) -> str:
        return "multiply"

    @property
    def description(self) -> str:
        return "Multiply two numbers."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "a": {"type": "number"},
                "b": {"type": "number"},
            },
            "required": ["a", "b"],
            "additionalProperties": False,
        }

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        a = arguments["a"]
        b = arguments["b"]
        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data={"product": a * b},
        )


class ExplodingTool(BaseTool):
    @property
    def name(self) -> str:
        return "explode"

    @property
    def description(self) -> str:
        return "A tool that raises an unexpected exception."

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        raise RuntimeError("Unexpected failure during hardware execution!")


class TestToolExecutor:
    """Tests for ToolExecutor validation, permissions, and execution containment."""

    @pytest.fixture
    def setup_executor(self) -> tuple[ToolRegistry, ToolExecutor]:
        registry = ToolRegistry()
        registry.register_tool(MultiplyTool())
        registry.register_tool(ExplodingTool())
        executor = ToolExecutor(registry)
        return registry, executor

    async def test_execute_success(self, setup_executor: tuple[ToolRegistry, ToolExecutor]) -> None:
        _, executor = setup_executor
        result = await executor.execute("multiply", {"a": 6, "b": 7})

        assert result.success is True
        assert result.tool_name == "multiply"
        assert result.result_data == {"product": 42}
        assert "duration_ms" in result.execution_metadata

    async def test_execute_call_helper(self, setup_executor: tuple[ToolRegistry, ToolExecutor]) -> None:
        _, executor = setup_executor
        call = ToolCall(id="call_1", tool_name="multiply", arguments={"a": 3, "b": 4})
        result = await executor.execute_call(call)

        assert result.success is True
        assert result.result_data == {"product": 12}

    async def test_unregistered_tool_returns_failure(self, setup_executor: tuple[ToolRegistry, ToolExecutor]) -> None:
        _, executor = setup_executor
        result = await executor.execute("nonexistent_tool")

        assert result.success is False
        assert "not registered" in str(result.error)

    async def test_missing_required_argument_fails_validation(
        self, setup_executor: tuple[ToolRegistry, ToolExecutor]
    ) -> None:
        _, executor = setup_executor
        result = await executor.execute("multiply", {"a": 5})

        assert result.success is False
        assert "Missing required parameter 'b'" in str(result.error)

    async def test_argument_type_mismatch_fails_validation(
        self, setup_executor: tuple[ToolRegistry, ToolExecutor]
    ) -> None:
        _, executor = setup_executor
        result = await executor.execute("multiply", {"a": 5, "b": "not_a_number"})

        assert result.success is False
        assert "must be a number" in str(result.error)

    async def test_blocked_by_permission_manager(self) -> None:
        registry = ToolRegistry()
        registry.register_tool(MultiplyTool())

        policy = PermissionPolicy(tool_overrides={"multiply": PermissionTier.BLOCKED})
        pm = PermissionManager(policy)
        executor = ToolExecutor(registry, permission_manager=pm)

        result = await executor.execute("multiply", {"a": 2, "b": 3})
        assert result.success is False
        assert "prohibited by security policy" in str(result.error)

    async def test_tool_exception_is_contained_and_returns_failure(
        self, setup_executor: tuple[ToolRegistry, ToolExecutor]
    ) -> None:
        _, executor = setup_executor
        # Should not raise RuntimeError, but return a failed ToolResult
        result = await executor.execute("explode")

        assert result.success is False
        assert result.tool_name == "explode"
        assert "Unexpected failure" in str(result.error)
        assert "duration_ms" in result.execution_metadata
