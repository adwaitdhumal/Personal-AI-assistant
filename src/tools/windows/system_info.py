"""System information tool for Windows metrics."""

from __future__ import annotations

import platform
from typing import Any

import psutil

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class SystemInfoTool(BaseTool):
    """Tool that queries CPU, RAM, disk, and OS platform metrics."""

    @property
    def name(self) -> str:
        return "get_system_info"

    @property
    def description(self) -> str:
        return (
            "Query system hardware and OS metrics such as CPU usage percentage, "
            "RAM memory (total, used, free, percentage), disk storage, and operating system info."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Specific metric to query: 'all', 'cpu', 'memory', or 'disk'. Defaults to 'all'.",
                    "enum": ["all", "cpu", "memory", "disk"],
                }
            },
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Fetch system metrics safely."""
        category = arguments.get("category", "all")

        try:
            data: dict[str, Any] = {}

            if category in ("all", "cpu"):
                data["cpu"] = {
                    "usage_percent": psutil.cpu_percent(interval=0.1),
                    "logical_cores": psutil.cpu_count(logical=True),
                    "physical_cores": psutil.cpu_count(logical=False),
                }

            if category in ("all", "memory"):
                vm = psutil.virtual_memory()
                data["memory"] = {
                    "total_gb": round(vm.total / (1024**3), 2),
                    "used_gb": round(vm.used / (1024**3), 2),
                    "free_gb": round(vm.free / (1024**3), 2),
                    "percent_used": vm.percent,
                }

            if category in ("all", "disk"):
                disk = psutil.disk_usage("C:\\" if platform.system() == "Windows" else "/")
                data["disk"] = {
                    "total_gb": round(disk.total / (1024**3), 2),
                    "used_gb": round(disk.used / (1024**3), 2),
                    "free_gb": round(disk.free / (1024**3), 2),
                    "percent_used": disk.percent,
                }

            if category == "all":
                data["os"] = {
                    "system": platform.system(),
                    "release": platform.release(),
                    "version": platform.version(),
                    "architecture": platform.machine(),
                }

            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data=data,
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to query system information: {exc}",
            )
