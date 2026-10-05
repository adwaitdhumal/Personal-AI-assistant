"""Read-only text file viewing tool."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class FileReadTool(BaseTool):
    """Tool that safely reads contents of text files (read-only).

    Security guarantees:
    - Strictly read-only; no modification or write capability.
    - Path traversal ('..') is rejected.
    - File size is strictly capped (max 50 KB) to prevent memory exhaustion.
    - Rejects binary files containing null bytes.
    """

    MAX_BYTES_LIMIT: int = 50 * 1024  # 50 KB

    @property
    def name(self) -> str:
        return "read_file_text"

    @property
    def description(self) -> str:
        return (
            "Read the textual content of a local file (read-only). "
            "Truncates files larger than the maximum byte limit and rejects binary files."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to the text file to read.",
                },
                "max_bytes": {
                    "type": "integer",
                    "description": "Maximum number of bytes to read (default 10240, max 51200).",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Safely read text file content."""
        raw_path = str(arguments.get("path", "")).strip()

        if not raw_path:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="File path cannot be empty.",
            )

        if ".." in raw_path:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Path traversal ('..') is not permitted.",
            )

        target = Path(raw_path).resolve()
        if not target.exists() or not target.is_file():
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"File '{target}' does not exist or is not a regular file.",
            )

        max_bytes = min(
            max(int(arguments.get("max_bytes", 10240)), 1),
            self.MAX_BYTES_LIMIT,
        )

        try:
            with open(target, "rb") as f:
                raw_data = f.read(max_bytes + 1)

            # Binary detection: check for null bytes
            if b"\x00" in raw_data:
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error=f"File '{target.name}' appears to be a binary file and cannot be read as text.",
                )

            truncated = len(raw_data) > max_bytes
            data_to_decode = raw_data[:max_bytes] if truncated else raw_data
            content = data_to_decode.decode("utf-8", errors="replace")

            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "path": str(target),
                    "name": target.name,
                    "content": content,
                    "truncated": truncated,
                    "bytes_read": len(data_to_decode),
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to read file '{target}': {exc}",
            )
