"""Unit tests for OpenFolderTool."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.tools.windows.open_folder import OpenFolderTool


class TestOpenFolderTool:
    """Tests for OpenFolderTool directory resolution and security boundary."""

    async def test_tool_metadata(self) -> None:
        tool = OpenFolderTool()
        assert tool.name == "open_folder"
        assert tool.permission_tier == "safe"
        assert "folder" in tool.parameters_schema["required"]

    async def test_empty_folder_fails(self) -> None:
        tool = OpenFolderTool()
        result = await tool.execute({"folder": "   "})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    async def test_path_traversal_blocked(self) -> None:
        tool = OpenFolderTool()
        result = await tool.execute({"folder": "../../etc"})
        assert result.success is False
        assert "Path traversal" in str(result.error)

    @patch("asyncio.create_subprocess_exec")
    async def test_open_known_downloads_folder(self, mock_subprocess: MagicMock, tmp_path: Path) -> None:
        mock_proc = MagicMock()
        mock_proc.pid = 4321
        mock_subprocess.return_value = mock_proc

        tool = OpenFolderTool(allowed_roots=[Path.home().resolve()])
        result = await tool.execute({"folder": "home"})

        assert result.success is True
        assert result.result_data["status"] == "opened"
        mock_subprocess.assert_called_once()
        args, kwargs = mock_subprocess.call_args
        assert args[0] == "explorer.exe"
        assert "shell" not in kwargs or kwargs["shell"] is False

    async def test_block_system_and_root_drive(self) -> None:
        tool = OpenFolderTool(allowed_roots=[Path("C:/").resolve(), Path.home().resolve()])

        result_win = await tool.execute({"folder": "C:/Windows"})
        assert result_win.success is False
        assert "Access denied" in str(result_win.error)

        result_root = await tool.execute({"folder": "C:/"})
        assert result_root.success is False
        assert "Access denied" in str(result_root.error)

    async def test_block_unapproved_outside_directory(self, tmp_path: Path) -> None:
        sandbox_dir = tmp_path / "sandbox"
        sandbox_dir.mkdir()
        outside_dir = tmp_path / "outside_sandbox"
        outside_dir.mkdir()

        # Only allow sandbox_dir as root
        tool = OpenFolderTool(allowed_roots=[sandbox_dir.resolve()])
        result = await tool.execute({"folder": str(outside_dir)})

        assert result.success is False
        assert "outside approved user folders" in str(result.error)
