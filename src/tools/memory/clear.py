"""Clear memory tool implementation (M8).

Allows the assistant to clear all stored user memories on explicit user confirmation.
"""

from __future__ import annotations

from typing import Any

from src.memory.service import MemoryService
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class ClearMemoryTool(BaseTool):
    """Tool for wiping all stored long-term memories."""

    def __init__(self, service: MemoryService | None = None) -> None:
        self._service = service or MemoryService()

    @property
    def name(self) -> str:
        return "clear_memory"

    @property
    def description(self) -> str:
        return (
            "Clear ALL stored user memories from the persistent database. "
            "This operation is irreversible and requires explicit confirmation."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "confirm": {
                    "type": "boolean",
                    "description": "Must be set to true to confirm wiping all memories.",
                },
            },
            "required": ["confirm"],
        }

    @property
    def permission_tier(self) -> str:
        return "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        confirm = arguments.get("confirm")
        if confirm is not True:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Parameter 'confirm' must be explicitly set to True to clear all memories.",
            )

        try:
            count = await self._service.clear()
            return ToolResult(
                tool_name=self.name,
                success=True,
                result_data={
                    "cleared": True,
                    "count": count,
                },
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Failed to clear memories: {exc}",
            )
