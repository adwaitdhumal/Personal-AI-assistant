"""File search tool for bounded, read-only filesystem searches."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class FileSearchTool(BaseTool):
    """Tool that safely searches for files matching a pattern or query.

    Security guarantees:
    - Strictly read-only file enumeration.
    - Path traversal ('..') is rejected.
    - High-volume and system directories (AppData, Windows, node_modules, .git)
      are skipped to avoid unbounded scanning.
    - Max results is strictly capped.
    """

    EXCLUDED_DIRS: set[str] = {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "appdata",
        "$recycle.bin",
        "system volume information",
        "windows",
    }

    def __init__(self, default_root: Path | None = None) -> None:
        self._default_root = default_root or Path.home()

    @property
    def name(self) -> str:
        return "search_files"

    @property
    def description(self) -> str:
        return (
            "Search for files by filename query or pattern (e.g. 'resume', '*.pdf', 'notes.txt'). "
            "Searches read-only within user directories."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Filename keyword or pattern to search for (e.g. 'resume', '*.pdf').",
                },
                "directory": {
                    "type": "string",
                    "description": "Optional directory to search in. Defaults to user home directory.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of results to return (1-50). Default is 10.",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute bounded file search."""
        query = str(arguments.get("query", "")).strip()
        if not query:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Search query cannot be empty.",
            )

        max_results = min(max(int(arguments.get("max_results", 10)), 1), 50)
        custom_dir = arguments.get("directory")

        if custom_dir:
            if ".." in str(custom_dir):
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error="Path traversal ('..') is not permitted.",
                )
            search_path = Path(custom_dir).resolve()
        else:
            search_path = self._default_root.resolve()

        if not search_path.exists() or not search_path.is_dir():
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Directory '{search_path}' does not exist or is not a directory.",
            )

        matches: list[dict[str, Any]] = []
        pattern = f"*{query}*" if "*" not in query and "?" not in query else query

        try:
            for root, dirs, files in os.walk(search_path):
                # Filter out excluded directories in-place to avoid descending into them
                dirs[:] = [
                    d for d in dirs
                    if d.lower() not in self.EXCLUDED_DIRS and not d.startswith(".")
                ]

                for file in files:
                    if fnmatch.fnmatch(file.lower(), pattern.lower()):
                        file_path = Path(root) / file
                        try:
                            size = file_path.stat().st_size
                        except OSError:
                            size = 0

                        matches.append(
                            {
                                "name": file,
                                "path": str(file_path),
                                "size_bytes": size,
                            }
                        )
                        if len(matches) >= max_results:
                            break

                if len(matches) >= max_results:
                    break

            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "query": query,
                    "searched_directory": str(search_path),
                    "match_count": len(matches),
                    "matches": matches,
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Error during file search: {exc}",
            )
