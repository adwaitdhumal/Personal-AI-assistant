"""File metadata tool providing detailed file attributes."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class FileMetadataTool(BaseTool):
    """Tool that queries file size, timestamps, and attributes without modifying anything."""

    @property
    def name(self) -> str:
        return "get_file_metadata"

    @property
    def description(self) -> str:
        return (
            "Get file or folder metadata including size (bytes, KB, MB), creation time, "
            "last modified time, file type, and permissions. Strictly read-only."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to the file or folder to inspect.",
                }
            },
            "required": ["path"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        """Format bytes into human-readable string."""
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024**2:
            return f"{size_bytes / 1024:.2f} KB"
        elif size_bytes < 1024**3:
            return f"{size_bytes / (1024**2):.2f} MB"
        return f"{size_bytes / (1024**3):.2f} GB"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Inspect file metadata safely."""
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
        if not target.exists():
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Path '{target}' does not exist.",
            )

        try:
            stat = target.stat()
            created = datetime.fromtimestamp(stat.st_ctime, tz=timezone.utc).isoformat()
            modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()

            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "path": str(target),
                    "name": target.name,
                    "is_file": target.is_file(),
                    "is_directory": target.is_dir(),
                    "size_bytes": stat.st_size if target.is_file() else 0,
                    "size_readable": self._format_size(stat.st_size if target.is_file() else 0),
                    "created_at": created,
                    "modified_at": modified,
                    "extension": target.suffix,
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to read metadata for '{target}': {exc}",
            )
