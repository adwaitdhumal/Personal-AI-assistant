"""Unit tests for AppLauncherTool."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.tools.windows.app_launcher import AppLauncherTool


class TestAppLauncherTool:
    """Tests for AppLauncherTool whitelist enforcement and execution safety."""

    async def test_tool_metadata(self) -> None:
        tool = AppLauncherTool()
        assert tool.name == "open_application"
        assert tool.permission_tier == "safe"
        assert "application" in tool.parameters_schema["required"]

    async def test_empty_app_name_fails(self) -> None:
        tool = AppLauncherTool()
        result = await tool.execute({"application": "   "})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    async def test_unapproved_app_rejected_by_whitelist(self) -> None:
        tool = AppLauncherTool()
        result = await tool.execute({"application": "malicious_script.bat"})
        assert result.success is False
        assert "not in the approved whitelist" in str(result.error)

    @patch("shutil.which", return_value="C:\\Windows\\notepad.exe")
    @patch("asyncio.create_subprocess_exec")
    async def test_approved_app_launch_success(
        self,
        mock_create_proc: MagicMock,
        mock_which: MagicMock,
    ) -> None:
        mock_proc = MagicMock()
        mock_proc.pid = 12345
        mock_create_proc.return_value = mock_proc

        tool = AppLauncherTool()
        result = await tool.execute({"application": "notepad"})

        assert result.success is True
        assert result.result_data["status"] == "launched"
        assert result.result_data["pid"] == 12345
        assert result.result_data["application"] == "notepad"

        # Verify that create_subprocess_exec was called directly without shell=True
        mock_create_proc.assert_called_once()
        args, kwargs = mock_create_proc.call_args
        assert args[0] == "C:\\Windows\\notepad.exe"
        assert "shell" not in kwargs or kwargs["shell"] is False

    @patch("shutil.which", return_value=None)
    async def test_approved_app_missing_executable_fails(self, mock_which: MagicMock) -> None:
        # Custom whitelist with nonexistent binary
        tool = AppLauncherTool(approved_apps={"custom_app": ["nonexistent_binary"]})
        result = await tool.execute({"application": "custom_app"})

        assert result.success is False
        assert "Could not locate executable" in str(result.error)

    @patch("shutil.which", return_value="C:\\Windows\\notepad.exe")
    @patch("asyncio.create_subprocess_exec", side_effect=OSError("Access denied by OS"))
    async def test_launch_process_error_handled_gracefully(
        self, mock_proc: MagicMock, mock_which: MagicMock
    ) -> None:
        tool = AppLauncherTool()
        result = await tool.execute({"application": "notepad"})

        assert result.success is False
        assert "Access denied by OS" in str(result.error)
