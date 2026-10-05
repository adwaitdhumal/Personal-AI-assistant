"""Application status tool checking running Windows processes."""

from __future__ import annotations

from typing import Any

import psutil

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class AppStatusTool(BaseTool):
    """Tool that checks if an application or process is currently active."""

    @property
    def name(self) -> str:
        return "get_application_status"

    @property
    def description(self) -> str:
        return (
            "Check if a desktop application is currently running on the system "
            "and inspect process details (PID, count, active status)."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "application": {
                    "type": "string",
                    "description": "Name of the application or executable (e.g. 'chrome', 'notepad', 'code').",
                }
            },
            "required": ["application"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Query running processes matching the application name."""
        app_name = str(arguments.get("application", "")).strip().lower()

        if not app_name:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Application name cannot be empty.",
            )

        # Normalize query: remove .exe if present
        query_base = app_name.removesuffix(".exe")

        matching_pids: list[int] = []

        try:
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    proc_name = (proc.info.get("name") or "").lower()
                    if query_base in proc_name:
                        matching_pids.append(proc.info["pid"])
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            is_running = len(matching_pids) > 0
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "application": app_name,
                    "is_running": is_running,
                    "process_count": len(matching_pids),
                    "pids": matching_pids[:10],  # Return up to first 10 PIDs
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to check application status: {exc}",
            )
