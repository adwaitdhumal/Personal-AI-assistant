"""Unit tests for AppStatusTool."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.tools.windows.app_status import AppStatusTool


class TestAppStatusTool:
    """Tests for AppStatusTool process query logic."""

    async def test_tool_metadata(self) -> None:
        tool = AppStatusTool()
        assert tool.name == "get_application_status"
        assert tool.permission_tier == "safe"
        assert "application" in tool.parameters_schema["required"]

    async def test_empty_app_name_fails(self) -> None:
        tool = AppStatusTool()
        result = await tool.execute({"application": ""})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    @patch("psutil.process_iter")
    async def test_running_process_found(self, mock_process_iter: MagicMock) -> None:
        p1 = MagicMock()
        p1.info = {"pid": 1001, "name": "chrome.exe"}
        p2 = MagicMock()
        p2.info = {"pid": 1002, "name": "chrome.exe"}
        p3 = MagicMock()
        p3.info = {"pid": 2001, "name": "explorer.exe"}

        mock_process_iter.return_value = [p1, p2, p3]

        tool = AppStatusTool()
        result = await tool.execute({"application": "chrome"})

        assert result.success is True
        data = result.result_data
        assert data["is_running"] is True
        assert data["process_count"] == 2
        assert data["pids"] == [1001, 1002]

    @patch("psutil.process_iter")
    async def test_non_running_process(self, mock_process_iter: MagicMock) -> None:
        p1 = MagicMock()
        p1.info = {"pid": 2001, "name": "explorer.exe"}
        mock_process_iter.return_value = [p1]

        tool = AppStatusTool()
        result = await tool.execute({"application": "notepad"})

        assert result.success is True
        data = result.result_data
        assert data["is_running"] is False
        assert data["process_count"] == 0
        assert data["pids"] == []

    @patch("psutil.process_iter", side_effect=RuntimeError("psutil access error"))
    async def test_process_iter_exception_handled(self, mock_process_iter: MagicMock) -> None:
        tool = AppStatusTool()
        result = await tool.execute({"application": "chrome"})

        assert result.success is False
        assert "psutil access error" in str(result.error)
