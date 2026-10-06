"""Search memory tool implementation (M8).

Allows the assistant to retrieve relevant user memories using keyword matching.
"""

from __future__ import annotations

from typing import Any

from src.memory.models import MemoryCategory
from src.memory.service import MemoryService
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class SearchMemoryTool(BaseTool):
    """Tool for searching stored long-term memories."""

    def __init__(self, service: MemoryService | None = None) -> None:
        self._service = service or MemoryService()

    @property
    def name(self) -> str:
        return "search_memory"

    @property
    def description(self) -> str:
        return "Search stored long-term user memories using keyword or topic matching."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query or keywords to look up in memory.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "Maximum number of memories to return (default: 5).",
                },
                "category": {
                    "type": "string",
                    "enum": [c.value for c in MemoryCategory],
                    "description": "Optional category filter.",
                },
            },
            "required": ["query"],
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        query = arguments.get("query")
        if not query or not isinstance(query, str) or not query.strip():
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Parameter 'query' is required and must be a non-empty string.",
            )

        limit = arguments.get("limit", 5)
        if not isinstance(limit, int):
            try:
                limit = int(limit)
            except (ValueError, TypeError):
                limit = 5
        limit = max(1, min(limit, 20))

        category = arguments.get("category")
        if category and category not in [c.value for c in MemoryCategory]:
            category = None

        try:
            results = await self._service.search(
                query=query.strip(),
                limit=limit,
                category=category,
            )
            items = [
                {
                    "id": r.memory.id,
                    "content": r.memory.content,
                    "category": r.memory.category.value,
                    "importance": r.memory.importance,
                    "score": r.score,
                    "created_at": r.memory.created_at.isoformat(),
                }
                for r in results
            ]
            return ToolResult(
                tool_name=self.name,
                success=True,
                result_data={
                    "query": query.strip(),
                    "memories": items,
                    "count": len(items),
                },
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Failed to search memories: {exc}",
            )
