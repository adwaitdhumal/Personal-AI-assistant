"""Unit tests for FileReadTool."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.tools.windows.file_read import FileReadTool


class TestFileReadTool:
    """Tests for FileReadTool safe read-only operations."""

    async def test_tool_metadata(self) -> None:
        tool = FileReadTool()
        assert tool.name == "read_file_text"
        assert tool.permission_tier == "safe"
        assert "path" in tool.parameters_schema["required"]

    async def test_empty_path_fails(self) -> None:
        tool = FileReadTool()
        result = await tool.execute({"path": ""})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    async def test_path_traversal_fails(self) -> None:
        tool = FileReadTool()
        result = await tool.execute({"path": "../../config.sys"})
        assert result.success is False
        assert "Path traversal" in str(result.error)

    async def test_nonexistent_file_fails(self, tmp_path: Path) -> None:
        tool = FileReadTool()
        missing = tmp_path / "ghost.txt"
        result = await tool.execute({"path": str(missing)})
        assert result.success is False
        assert "does not exist" in str(result.error)

    async def test_read_valid_text_file(self, tmp_path: Path) -> None:
        test_file = tmp_path / "document.txt"
        test_file.write_text("This is test document content.\nLine 2.")

        tool = FileReadTool()
        result = await tool.execute({"path": str(test_file)})

        assert result.success is True
        data = result.result_data
        assert data["content"].replace("\r\n", "\n") == "This is test document content.\nLine 2."
        assert data["truncated"] is False
        assert data["bytes_read"] > 0

    async def test_read_truncated_text_file(self, tmp_path: Path) -> None:
        test_file = tmp_path / "long.txt"
        test_file.write_text("A" * 500)

        tool = FileReadTool()
        result = await tool.execute({"path": str(test_file), "max_bytes": 100})

        assert result.success is True
        data = result.result_data
        assert len(data["content"]) == 100
        assert data["truncated"] is True

    async def test_binary_file_rejected(self, tmp_path: Path) -> None:
        binary_file = tmp_path / "image.bin"
        binary_file.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

        tool = FileReadTool()
        result = await tool.execute({"path": str(binary_file)})

        assert result.success is False
        assert "appears to be a binary file" in str(result.error)
