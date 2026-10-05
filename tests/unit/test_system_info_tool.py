"""Unit tests for SystemInfoTool."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.tools.windows.system_info import SystemInfoTool


class TestSystemInfoTool:
    """Tests for SystemInfoTool querying CPU, RAM, disk, and OS info."""

    async def test_tool_properties(self) -> None:
        tool = SystemInfoTool()
        assert tool.name == "get_system_info"
        assert tool.permission_tier == "safe"
        assert "category" in tool.parameters_schema["properties"]

    @patch("psutil.cpu_percent", return_value=15.5)
    @patch("psutil.cpu_count", side_effect=[8, 4])
    @patch("psutil.virtual_memory")
    @patch("psutil.disk_usage")
    @patch("platform.system", return_value="Windows")
    @patch("platform.release", return_value="11")
    @patch("platform.version", return_value="10.0.22631")
    @patch("platform.machine", return_value="AMD64")
    async def test_execute_all_metrics(
        self,
        mock_machine: MagicMock,
        mock_version: MagicMock,
        mock_release: MagicMock,
        mock_sys: MagicMock,
        mock_disk: MagicMock,
        mock_vm: MagicMock,
        mock_cpu_count: MagicMock,
        mock_cpu_perc: MagicMock,
    ) -> None:
        mock_vm.return_value = MagicMock(
            total=16 * (1024**3),
            used=8 * (1024**3),
            free=8 * (1024**3),
            percent=50.0,
        )
        mock_disk.return_value = MagicMock(
            total=500 * (1024**3),
            used=250 * (1024**3),
            free=250 * (1024**3),
            percent=50.0,
        )

        tool = SystemInfoTool()
        result = await tool.execute({"category": "all"})

        assert result.success is True
        assert result.tool_name == "get_system_info"
        data = result.result_data

        assert "cpu" in data
        assert data["cpu"]["usage_percent"] == 15.5
        assert data["cpu"]["logical_cores"] == 8

        assert "memory" in data
        assert data["memory"]["total_gb"] == 16.0
        assert data["memory"]["percent_used"] == 50.0

        assert "disk" in data
        assert data["disk"]["total_gb"] == 500.0

        assert "os" in data
        assert data["os"]["system"] == "Windows"

    @patch("psutil.cpu_percent", side_effect=RuntimeError("psutil error"))
    async def test_execute_handles_failure(self, mock_cpu: MagicMock) -> None:
        tool = SystemInfoTool()
        result = await tool.execute({"category": "cpu"})

        assert result.success is False
        assert "psutil error" in str(result.error)
