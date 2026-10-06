"""List memories tool implementation (M8).

Allows the assistant to list stored memories with optional category filtering.
"""

from __future__ import annotations

from typing import Any

from src.memory.models import MemoryCategory
from src.memory.service import MemoryService
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class ListMemoriesTool(BaseTool):
    """Tool for listing stored user memories."""

    def __init__(self, service: MemoryService | None = None) -> None:
        self._service = service or MemoryService()

    @property
    def name(self) -> str:
        return "list_memories"

    @property
    def description(self) -> str:
        return "List stored user memories with optional category filtering."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "description": "Maximum number of memories to return (default: 10).",
                },
                "category": {
                    "type": "string",
                    "enum": [c.value for c in MemoryCategory],
                    "description": "Optional category filter.",
                },
            },
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        limit = arguments.get("limit", 10)
        if not isinstance(limit, int):
            try:
                limit = int(limit)
            except (ValueError, TypeError):
                limit = 10
        limit = max(1, min(limit, 50))

        category = arguments.get("category")
        if category and category not in [c.value for c in MemoryCategory]:
            category = None

        try:
            memories = await self._service.list_memories(limit=limit, category=category)
            items = [
                {
                    "id": m.id,
                    "content": m.content,
                    "category": m.category.value,
                    "importance": m.importance,
                    "created_at": m.created_at.isoformat(),
                }
                for m in memories
            ]
            return ToolResult(
                tool_name=self.name,
                success=True,
                result_data={
                    "memories": items,
                    "count": len(items),
                },
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Failed to list memories: {exc}",
            )
