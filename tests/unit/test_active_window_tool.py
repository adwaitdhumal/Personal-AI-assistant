"""Unit tests for ActiveWindowTool."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.tools.windows.active_window import ActiveWindowTool


class TestActiveWindowTool:
    """Tests for ActiveWindowTool foreground process inspection."""

    async def test_tool_metadata(self) -> None:
        tool = ActiveWindowTool()
        assert tool.name == "get_active_window"
        assert tool.permission_tier == "safe"

    async def test_inspect_active_window_success(self) -> None:
        tool = ActiveWindowTool()
        fake_info = {
            "hwnd": 123456,
            "title": "Visual Studio Code - Personal AI Assistant",
            "pid": 7890,
            "process_name": "Code.exe",
            "is_focused": True,
        }

        with patch.object(tool, "_get_active_window_info", return_value=fake_info):
            result = await tool.execute({})

            assert result.success is True
            assert result.result_data["title"] == "Visual Studio Code - Personal AI Assistant"
            assert result.result_data["process_name"] == "Code.exe"
            assert result.result_data["pid"] == 7890
            assert result.result_data["is_focused"] is True

    async def test_no_active_window_handled(self) -> None:
        tool = ActiveWindowTool()
        fake_info = {
            "title": "",
            "pid": 0,
            "process_name": "none",
            "is_focused": False,
        }

        with patch.object(tool, "_get_active_window_info", return_value=fake_info):
            result = await tool.execute({})

            assert result.success is True
            assert result.result_data["is_focused"] is False

    async def test_failure_handling(self) -> None:
        tool = ActiveWindowTool()
        with patch.object(tool, "_get_active_window_info", side_effect=RuntimeError("user32 error")):
            result = await tool.execute({})

            assert result.success is False
            assert "user32 error" in str(result.error)
