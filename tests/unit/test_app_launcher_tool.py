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
        # With explicit whitelist override
        tool_with_whitelist = AppLauncherTool(approved_apps={"notepad": ["notepad.exe"]})
        result = await tool_with_whitelist.execute({"application": "malicious_script.bat"})
        assert result.success is False
        assert "not in the approved whitelist" in str(result.error)

        # With default dynamic resolver
        tool_dynamic = AppLauncherTool()
        result_dyn = await tool_dynamic.execute({"application": "malicious_script.bat"})
        assert result_dyn.success is False
        assert "unsupported script" in str(result_dyn.error).lower() or "could not find" in str(result_dyn.error).lower()

        result_nonexistent = await tool_dynamic.execute({"application": "nonexistent_app_xyz"})
        assert result_nonexistent.success is False
        assert "could not find application" in str(result_nonexistent.error).lower()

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
        assert result.result_data["application"].lower() == "notepad"

        # Verify that create_subprocess_exec was called directly without shell=True
        mock_create_proc.assert_called_once()
        args, kwargs = mock_create_proc.call_args
        assert "notepad.exe" in args[0].lower()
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
        tool = AppLauncherTool(approved_apps={"notepad": ["notepad.exe"]})
        result = await tool.execute({"application": "notepad"})

        assert result.success is False
        assert "Access denied by OS" in str(result.error)

    def test_spotify_and_alias_resolution(self) -> None:
        tool = AppLauncherTool()
        target = tool.resolver.resolve("spotify")
        assert target is not None
        assert target.status in {"executable", "uri", "shortcut"}
        assert "spotify" in target.display_name.lower() or "spotify" in target.target.lower()

    @patch("os.path.isfile", return_value=True)
    @patch("asyncio.create_subprocess_exec")
    async def test_spotify_argument_list_launch_success(
        self, mock_create_proc: MagicMock, mock_isfile: MagicMock
    ) -> None:
        mock_proc = MagicMock()
        mock_proc.pid = 9999
        mock_create_proc.return_value = mock_proc

        tool = AppLauncherTool(approved_apps={"spotify": ["C:\\FakePath\\spotify.exe"]})
        result = await tool.execute({"application": "spotify"})

        assert result.success is True
        assert result.result_data["status"] == "launched"
        assert result.result_data["pid"] == 9999
        assert result.result_data["executable"] == "C:\\FakePath\\spotify.exe"

        mock_create_proc.assert_called_once()
        args, kwargs = mock_create_proc.call_args
        assert args[0] == "C:\\FakePath\\spotify.exe"
        assert "shell" not in kwargs or kwargs["shell"] is False

    @patch("shutil.which", return_value=None)
    @patch("os.path.isfile", return_value=False)
    @patch("os.startfile")
    async def test_spotify_uri_fallback_launch_success(
        self, mock_startfile: MagicMock, mock_isfile: MagicMock, mock_which: MagicMock
    ) -> None:
        tool = AppLauncherTool(approved_apps={"spotify": ["spotify.exe"]})
        result = await tool.execute({"application": "spotify"})

        assert result.success is True
        assert result.result_data["status"] == "launched_via_uri"
        assert result.result_data["uri"] == "spotify:"
        mock_startfile.assert_called_once_with("spotify:")

    @patch("shutil.which", return_value=None)
    @patch("os.path.isfile", return_value=False)
    @patch("os.startfile", side_effect=OSError("No application is associated with the specified file"))
    async def test_spotify_missing_uri_and_exec_produces_clear_error(
        self, mock_startfile: MagicMock, mock_isfile: MagicMock, mock_which: MagicMock
    ) -> None:
        tool = AppLauncherTool(approved_apps={"spotify": ["spotify.exe"]})
        result = await tool.execute({"application": "spotify"})

        assert result.success is False
        assert "Failed to launch 'spotify' via protocol 'spotify:'" in str(result.error)

    async def test_arbitrary_command_injection_rejected(self) -> None:
        tool = AppLauncherTool()
        injections = [
            "notepad & calc",
            "spotify | dir",
            "calc; calc",
            "notepad.exe`calc`",
            "calc && notepad",
            "powershell -Command Start-Process calc",
            "cmd /c calc",
        ]
        for injection in injections:
            result = await tool.execute({"application": injection})
            assert result.success is False
            assert (
                "dangerous characters" in str(result.error).lower()
                or "directory separators" in str(result.error).lower()
                or "path traversal" in str(result.error).lower()
                or "unsupported script" in str(result.error).lower()
                or "could not find" in str(result.error).lower()
            )

    @patch("os.startfile")
    async def test_bootstrapper_app_launches_via_startfile_shortcut(self, mock_startfile: MagicMock) -> None:
        tool = AppLauncherTool()
        # Mock resolver resolving to shortcut
        tool._resolver._start_menu_shortcuts["discord"] = r"C:\Programs\Discord.lnk"

        with patch.object(
            tool._resolver,
            "resolve",
            return_value=MagicMock(
                status="shortcut",
                display_name="Discord",
                target=r"C:\Programs\Discord.lnk",
            ),
        ):
            result = await tool.execute({"application": "discord"})
            assert result.success is True
            assert result.result_data["status"] == "launched_via_shortcut"
            assert result.result_data["shortcut"] == r"C:\Programs\Discord.lnk"
            mock_startfile.assert_called_once_with(r"C:\Programs\Discord.lnk")
