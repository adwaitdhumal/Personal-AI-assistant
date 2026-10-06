"""Remember tool implementation (M8).

Allows the assistant to persist user-approved personal preferences, facts,
or instructions into long-term memory on explicit request.
"""

from __future__ import annotations

from typing import Any

from src.memory.exceptions import (
    MemoryValidationError,
    SecretDetectedError,
)
from src.memory.models import MemoryCategory
from src.memory.service import MemoryService
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class RememberTool(BaseTool):
    """Tool for saving explicit user memories."""

    def __init__(self, service: MemoryService | None = None) -> None:
        self._service = service or MemoryService()

    @property
    def name(self) -> str:
        return "remember"

    @property
    def description(self) -> str:
        return (
            "Store a user-approved personal preference, fact, or instruction into "
            "long-term memory on explicit user request. Do NOT call this automatically "
            "unless the user explicitly asked you to remember or store the information."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "The information to remember (1 to 1000 characters).",
                },
                "category": {
                    "type": "string",
                    "enum": [c.value for c in MemoryCategory],
                    "description": "Semantic category (default: preference).",
                },
                "importance": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 5,
                    "description": "Importance rating from 1 to 5 (default: 1).",
                },
            },
            "required": ["content"],
        }

    @property
    def permission_tier(self) -> str:
        return "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        content = arguments.get("content")
        if not content or not isinstance(content, str) or not content.strip():
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Parameter 'content' is required and must be a non-empty string.",
            )

        category = arguments.get("category", "preference")
        if category not in [c.value for c in MemoryCategory]:
            category = "preference"

        importance = arguments.get("importance", 1)
        if not isinstance(importance, int):
            try:
                importance = int(importance)
            except (ValueError, TypeError):
                importance = 1
        importance = max(1, min(importance, 5))

        try:
            memory = await self._service.remember(
                content=content.strip(),
                category=category,
                importance=importance,
            )
            return ToolResult(
                tool_name=self.name,
                success=True,
                result_data={
                    "memory_id": memory.id,
                    "content": memory.content,
                    "category": memory.category.value,
                    "importance": memory.importance,
                    "status": "stored",
                },
            )
        except SecretDetectedError as sec_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Cannot remember content: {sec_err.message}",
            )
        except MemoryValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Validation error: {val_err.message}",
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Failed to store memory: {exc}",
            )
