"""Tool executor for validating and executing tools safely."""

from __future__ import annotations

import time
from typing import Any

from src.config.logging import get_logger
from src.tools.interfaces.models import ToolCall, ToolResult
from src.tools.interfaces.tool import Tool
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionDecision
from src.tools.registry.registry import ToolRegistry


class ToolExecutor:
    """Safely executes registered tools with validation and permission checks."""

    def __init__(
        self,
        registry: ToolRegistry,
        permission_manager: PermissionManager | None = None,
    ) -> None:
        self._registry = registry
        self._permission_manager = permission_manager or PermissionManager()
        self._logger = get_logger("tools.executor")

    @property
    def registry(self) -> ToolRegistry:
        """The underlying tool registry."""
        return self._registry

    @property
    def permission_manager(self) -> PermissionManager:
        """The underlying permission manager."""
        return self._permission_manager

    def validate_arguments(self, tool: Tool, arguments: dict[str, Any]) -> tuple[bool, str]:
        """Validate arguments against tool JSON Schema definition.

        Checks:
        1. Required fields are present.
        2. Expected primitive types match schema specification.
        """
        schema = tool.parameters_schema
        required_fields = schema.get("required", [])

        # Check required fields
        for field in required_fields:
            if field not in arguments:
                return False, f"Missing required parameter '{field}' for tool '{tool.name}'."

        # Check basic property types
        properties = schema.get("properties", {})
        for key, val in arguments.items():
            if key in properties:
                prop_type = properties[key].get("type")
                if prop_type == "string" and not isinstance(val, str):
                    return False, f"Parameter '{key}' must be a string, got {type(val).__name__}."
                elif prop_type == "integer" and not isinstance(val, int):
                    return False, f"Parameter '{key}' must be an integer, got {type(val).__name__}."
                elif prop_type == "number" and not isinstance(val, (int, float)):
                    return False, f"Parameter '{key}' must be a number, got {type(val).__name__}."
                elif prop_type == "boolean" and not isinstance(val, bool):
                    return False, f"Parameter '{key}' must be a boolean, got {type(val).__name__}."
                elif prop_type == "array" and not isinstance(val, list):
                    return False, f"Parameter '{key}' must be a list/array, got {type(val).__name__}."
                elif prop_type == "object" and not isinstance(val, dict):
                    return False, f"Parameter '{key}' must be a dict/object, got {type(val).__name__}."

        return True, ""

    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        user_confirmed: bool = False,
    ) -> ToolResult:
        """Execute a tool by name with arguments and security validation.

        Args:
            tool_name: The name of the tool to execute.
            arguments: Dictionary of arguments for the tool.
            user_confirmed: True if explicit user confirmation was granted.

        Returns:
            Structured ToolResult containing output or error information.
        """
        args = arguments or {}
        start_time = time.perf_counter()

        # Step 1: Look up tool in registry
        tool = self._registry.get_tool(tool_name)
        if not tool:
            self._logger.warn("tool_not_found", tool_name=tool_name)
            return ToolResult(
                success=False,
                tool_name=tool_name,
                error=f"Tool '{tool_name}' is not registered.",
                execution_metadata={"duration_ms": 0.0},
            )

        # Step 2: Validate arguments against schema
        is_valid, validation_error = self.validate_arguments(tool, args)
        if not is_valid:
            self._logger.warn(
                "tool_argument_validation_failed",
                tool_name=tool_name,
                reason=validation_error,
            )
            return ToolResult(
                success=False,
                tool_name=tool_name,
                error=validation_error,
                execution_metadata={"duration_ms": 0.0},
            )

        # Step 3: Evaluate security permission policy
        decision: PermissionDecision = self._permission_manager.evaluate(
            tool,
            args,
            user_confirmed=user_confirmed,
        )
        if not decision.allowed:
            self._logger.warn(
                "tool_execution_disallowed",
                tool_name=tool_name,
                tier=decision.tier.value,
                reason=decision.reason,
            )
            return ToolResult(
                success=False,
                tool_name=tool_name,
                error=decision.reason,
                execution_metadata={
                    "duration_ms": 0.0,
                    "permission_tier": decision.tier.value,
                    "requires_confirmation": decision.requires_confirmation,
                    "blocked": decision.tier.value == "blocked",
                },
            )

        # Step 4: Execute the tool safely
        self._logger.info("tool_executing", tool_name=tool_name)
        try:
            result = await tool.execute(args)
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            result.execution_metadata["duration_ms"] = duration_ms
            self._logger.info(
                "tool_execution_succeeded",
                tool_name=tool_name,
                duration_ms=duration_ms,
                success=result.success,
            )
            return result
        except Exception as exc:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            self._logger.error(
                "tool_execution_failed",
                tool_name=tool_name,
                error_type=type(exc).__name__,
                error_message=str(exc),
                duration_ms=duration_ms,
            )
            return ToolResult(
                success=False,
                tool_name=tool_name,
                error=f"Execution of '{tool_name}' failed: {exc}",
                execution_metadata={"duration_ms": duration_ms},
            )

    async def execute_call(
        self,
        call: ToolCall,
        user_confirmed: bool = False,
    ) -> ToolResult:
        """Execute a structured ToolCall request."""
        return await self.execute(
            tool_name=call.tool_name,
            arguments=call.arguments,
            user_confirmed=user_confirmed,
        )
