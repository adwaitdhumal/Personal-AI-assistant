"""Active foreground window inspection tool."""

from __future__ import annotations

import ctypes
import platform
from typing import Any

import psutil

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class ActiveWindowTool(BaseTool):
    """Tool that inspects the currently active foreground window and process on Windows.

    Security guarantees:
    - Pure read-only inspection; zero window hijacking, clicking, or manipulation.
    - Pure Windows user32 APIs and psutil; zero shell execution.
    """

    @property
    def name(self) -> str:
        return "get_active_window"

    @property
    def description(self) -> str:
        return (
            "Query the currently focused (active foreground) window title, "
            "process name, and PID on Windows."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _get_active_window_info(self) -> dict[str, Any]:
        """Fetch foreground window metadata via user32 and psutil."""
        if platform.system() != "Windows":
            return {"title": "Unknown (Non-Windows)", "pid": 0, "process_name": "unknown"}

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return {"title": "", "pid": 0, "process_name": "none", "is_focused": False}

        # Window title buffer
        buffer = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buffer, 512)
        title = buffer.value

        # Process ID
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process_id = pid.value

        process_name = "unknown"
        if process_id > 0:
            try:
                proc = psutil.Process(process_id)
                process_name = proc.name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                process_name = "system"

        return {
            "hwnd": hwnd,
            "title": title,
            "pid": process_id,
            "process_name": process_name,
            "is_focused": True,
        }

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Inspect foreground window and return metadata."""
        try:
            info = self._get_active_window_info()
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data=info,
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to inspect active window: {exc}",
            )
