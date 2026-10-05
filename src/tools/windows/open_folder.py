"""Safe folder opening tool for Windows File Explorer."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class OpenFolderTool(BaseTool):
    """Tool that safely opens approved user directories in Windows File Explorer.

    Security guarantees:
    - Path canonicalization with Path.resolve().
    - Strict boundary enforcement: only folders within user profile or current workspace.
    - Explicitly blocks root drive 'C:\\', 'C:\\Windows', 'C:\\Program Files'.
    - Rejects path traversal ('..').
    - Executes directly via 'explorer.exe' without shell (shell=False).
    """

    KNOWN_FOLDERS: dict[str, str] = {
        "downloads": "Downloads",
        "documents": "Documents",
        "desktop": "Desktop",
        "pictures": "Pictures",
        "music": "Music",
        "videos": "Videos",
        "home": "",
    }

    def __init__(self, allowed_roots: list[Path] | None = None) -> None:
        self._allowed_roots = allowed_roots or [Path.home().resolve(), Path.cwd().resolve()]

    @property
    def name(self) -> str:
        return "open_folder"

    @property
    def description(self) -> str:
        return (
            "Open an approved local user folder in Windows File Explorer "
            "(e.g. 'Downloads', 'Documents', 'Desktop', 'Pictures', or current workspace)."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "folder": {
                    "type": "string",
                    "description": "Folder name or relative path (e.g. 'downloads', 'documents', 'desktop').",
                }
            },
            "required": ["folder"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _resolve_target(self, folder_str: str) -> tuple[bool, Path | None, str]:
        """Resolve and validate directory against security policies."""
        cleaned = folder_str.strip()
        if not cleaned:
            return False, None, "Folder path or name cannot be empty."

        if ".." in cleaned:
            return False, None, "Path traversal ('..') is not permitted."

        key = cleaned.lower()
        if key in self.KNOWN_FOLDERS:
            sub = self.KNOWN_FOLDERS[key]
            target = (Path.home() / sub).resolve() if sub else Path.home().resolve()
        elif key in ("workspace", "project"):
            target = Path.cwd().resolve()
        else:
            p = Path(cleaned)
            target = p.resolve() if p.is_absolute() else (Path.cwd() / p).resolve()

        if not target.exists() or not target.is_dir():
            return False, None, f"Directory '{target}' does not exist or is not a folder."

        # Boundary check: ensure target is within one of the approved roots
        is_within_allowed = any(
            target == root or root in target.parents for root in self._allowed_roots
        )
        if not is_within_allowed:
            return (
                False,
                None,
                f"Access denied: Directory '{target}' is outside approved user folders.",
            )

        # Explicitly protect sensitive system locations
        target_str = str(target).lower()
        if target_str in ("c:\\", "c:/", "\\"):
            return False, None, "Access denied: Root drive cannot be opened."
        if "c:\\windows" in target_str or "c:\\program files" in target_str:
            return False, None, "Access denied: System folders cannot be opened."

        return True, target, ""

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Launch Windows Explorer to open approved directory."""
        folder_str = str(arguments.get("folder", ""))
        is_valid, target_path, err_msg = self._resolve_target(folder_str)

        if not is_valid or target_path is None:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=err_msg,
            )

        try:
            # Spawn explorer.exe without shell
            process = await asyncio.create_subprocess_exec(
                "explorer.exe",
                str(target_path),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "folder": str(target_path),
                    "status": "opened",
                    "pid": process.pid,
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to open folder '{target_path}': {exc}",
            )
