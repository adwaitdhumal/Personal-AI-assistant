"""Unit tests for ScreenshotTool."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from src.tools.windows.screenshot import ScreenshotTool


class TestScreenshotTool:
    """Tests for ScreenshotTool bounded in-memory capture."""

    async def test_tool_metadata(self) -> None:
        tool = ScreenshotTool()
        assert tool.name == "capture_screenshot"
        assert tool.permission_tier == "safe"
        assert "save_path" in tool.parameters_schema["properties"]

    async def test_in_memory_capture_success(self) -> None:
        tool = ScreenshotTool()
        fake_png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRtest_data"

        with patch.object(tool, "_capture_raw", return_value=(fake_png_bytes, 1920, 1080)):
            result = await tool.execute({})

            assert result.success is True
            data = result.result_data
            assert data["width"] == 1920
            assert data["height"] == 1080
            assert data["format"] == "png"
            assert data["size_bytes"] == len(fake_png_bytes)
            assert data["saved_to"] is None
            assert "data_base64_preview" in data
            assert "timestamp" in data

    async def test_save_to_safe_file_path(self, tmp_path: Path) -> None:
        tool = ScreenshotTool()
        fake_png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRtest_data"
        save_file = tmp_path / "screenshot.png"

        with patch.object(tool, "_capture_raw", return_value=(fake_png_bytes, 1920, 1080)):
            result = await tool.execute({"save_path": str(save_file)})

            assert result.success is True
            assert result.result_data["saved_to"] == str(save_file.resolve())
            assert save_file.exists()
            assert save_file.read_bytes() == fake_png_bytes

    async def test_path_traversal_blocked(self) -> None:
        tool = ScreenshotTool()
        fake_png_bytes = b"\x89PNG..."

        with patch.object(tool, "_capture_raw", return_value=(fake_png_bytes, 1920, 1080)):
            result = await tool.execute({"save_path": "../../escape.png"})

            assert result.success is False
            assert "Path traversal" in str(result.error)

    async def test_capture_failure_handled_gracefully(self) -> None:
        tool = ScreenshotTool()
        with patch.object(tool, "_capture_raw", side_effect=RuntimeError("Display device unavailable")):
            result = await tool.execute({})

            assert result.success is False
            assert "Screen capture failed" in str(result.error)
