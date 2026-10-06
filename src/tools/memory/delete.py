"""Delete memory tool implementation (M8).

Allows the assistant to delete a specific memory by its ID on user confirmation.
"""

from __future__ import annotations

from typing import Any

from src.memory.service import MemoryService
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class DeleteMemoryTool(BaseTool):
    """Tool for deleting a specific stored memory."""

    def __init__(self, service: MemoryService | None = None) -> None:
        self._service = service or MemoryService()

    @property
    def name(self) -> str:
        return "delete_memory"

    @property
    def description(self) -> str:
        return "Delete a specific memory by its unique ID. Requires confirmation."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "memory_id": {
                    "type": "string",
                    "description": "The unique ID of the memory to delete.",
                },
            },
            "required": ["memory_id"],
        }

    @property
    def permission_tier(self) -> str:
        return "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        memory_id = arguments.get("memory_id")
        if not memory_id or not isinstance(memory_id, str) or not memory_id.strip():
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Parameter 'memory_id' is required and must be a non-empty string.",
            )

        try:
            deleted = await self._service.delete(memory_id.strip())
            if not deleted:
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    error=f"Memory with ID '{memory_id}' was not found.",
                )

            return ToolResult(
                tool_name=self.name,
                success=True,
                result_data={
                    "memory_id": memory_id.strip(),
                    "deleted": True,
                },
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Failed to delete memory: {exc}",
            )
