"""Application launcher tool with strict whitelisting."""

from __future__ import annotations

import asyncio
import os
import shutil
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class AppLauncherTool(BaseTool):
    """Tool that launches explicitly approved Windows desktop applications.

    Security guarantees:
    - Only pre-approved application identifiers are permitted.
    - Executables are resolved directly via shutil.which or known paths.
    - Never executes via shell (shell=False).
    - Rejects arbitrary paths, arguments, or shell chaining.
    """

    # Approved applications whitelist: canonical name -> executable aliases
    DEFAULT_APPROVED_APPS: dict[str, list[str]] = {
        "notepad": ["notepad.exe", "notepad"],
        "calculator": ["calc.exe", "calc"],
        "calc": ["calc.exe", "calc"],
        "chrome": ["chrome.exe", "chrome"],
        "google chrome": ["chrome.exe", "chrome"],
        "edge": ["msedge.exe", "msedge"],
        "microsoft edge": ["msedge.exe", "msedge"],
        "code": ["code.cmd", "code.exe", "code"],
        "vscode": ["code.cmd", "code.exe", "code"],
        "vs code": ["code.cmd", "code.exe", "code"],
        "explorer": ["explorer.exe", "explorer"],
        "file explorer": ["explorer.exe", "explorer"],
        "paint": ["mspaint.exe", "mspaint"],
        "terminal": ["wt.exe", "wt"],
    }

    def __init__(self, approved_apps: dict[str, list[str]] | None = None) -> None:
        self._approved_apps = approved_apps or self.DEFAULT_APPROVED_APPS

    @property
    def name(self) -> str:
        return "open_application"

    @property
    def description(self) -> str:
        return (
            "Launch an approved desktop application on Windows (e.g. Chrome, Notepad, "
            "Calculator, VS Code, File Explorer). Arbitrary executables are strictly rejected."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "application": {
                    "type": "string",
                    "description": "Name of the approved application to open (e.g. 'chrome', 'notepad', 'calculator', 'code').",
                }
            },
            "required": ["application"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _resolve_executable(self, app_key: str) -> str | None:
        """Find executable path for an approved app key."""
        candidates = self._approved_apps.get(app_key.lower().strip())
        if not candidates:
            return None

        for candidate in candidates:
            path = shutil.which(candidate)
            if path:
                return path

        # For Windows system utilities like notepad/calc/explorer, candidate name is directly executable
        first = candidates[0]
        if first.endswith(".exe"):
            return first
        return None

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Launch the requested approved application."""
        app_name = str(arguments.get("application", "")).strip().lower()

        if not app_name:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Application name cannot be empty.",
            )

        if app_name not in self._approved_apps:
            allowed = ", ".join(sorted(set(self._approved_apps.keys())))
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Application '{app_name}' is not in the approved whitelist. Approved applications: {allowed}.",
            )

        executable = self._resolve_executable(app_name)
        if not executable:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Could not locate executable for '{app_name}' on this system.",
            )

        try:
            # Launch without shell=True to prevent command injection
            process = await asyncio.create_subprocess_exec(
                executable,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "application": app_name,
                    "executable": executable,
                    "pid": process.pid,
                    "status": "launched",
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to launch '{app_name}': {exc}",
            )
