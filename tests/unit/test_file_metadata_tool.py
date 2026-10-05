"""Unit tests for FileMetadataTool."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.tools.windows.file_metadata import FileMetadataTool


class TestFileMetadataTool:
    """Tests for FileMetadataTool attributes inspection."""

    async def test_tool_metadata(self) -> None:
        tool = FileMetadataTool()
        assert tool.name == "get_file_metadata"
        assert tool.permission_tier == "safe"
        assert "path" in tool.parameters_schema["required"]

    async def test_empty_path_fails(self) -> None:
        tool = FileMetadataTool()
        result = await tool.execute({"path": ""})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    async def test_path_traversal_fails(self) -> None:
        tool = FileMetadataTool()
        result = await tool.execute({"path": "../secret.txt"})
        assert result.success is False
        assert "Path traversal" in str(result.error)

    async def test_nonexistent_path_fails(self, tmp_path: Path) -> None:
        tool = FileMetadataTool()
        missing = tmp_path / "not_there.txt"
        result = await tool.execute({"path": str(missing)})
        assert result.success is False
        assert "does not exist" in str(result.error)

    async def test_valid_file_metadata(self, tmp_path: Path) -> None:
        test_file = tmp_path / "sample.txt"
        test_file.write_text("Hello World! Sample file content.")

        tool = FileMetadataTool()
        result = await tool.execute({"path": str(test_file)})

        assert result.success is True
        data = result.result_data
        assert data["name"] == "sample.txt"
        assert data["is_file"] is True
        assert data["is_directory"] is False
        assert data["size_bytes"] == len("Hello World! Sample file content.")
        assert "created_at" in data
        assert "modified_at" in data
        assert data["extension"] == ".txt"

    async def test_valid_directory_metadata(self, tmp_path: Path) -> None:
        test_dir = tmp_path / "my_folder"
        test_dir.mkdir()

        tool = FileMetadataTool()
        result = await tool.execute({"path": str(test_dir)})

        assert result.success is True
        data = result.result_data
        assert data["name"] == "my_folder"
        assert data["is_file"] is False
        assert data["is_directory"] is True
