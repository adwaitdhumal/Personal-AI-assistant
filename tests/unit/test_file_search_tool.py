"""Unit tests for FileSearchTool."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.tools.windows.file_search import FileSearchTool


class TestFileSearchTool:
    """Tests for FileSearchTool bounded read-only search."""

    @pytest.fixture
    def test_dir(self, tmp_path: Path) -> Path:
        """Create a directory structure for testing search."""
        (tmp_path / "resume_2026.pdf").write_text("dummy resume")
        (tmp_path / "resume_draft.docx").write_text("draft")
        (tmp_path / "notes.txt").write_text("meeting notes")

        sub = tmp_path / "subfolder"
        sub.mkdir()
        (sub / "resume_backup.pdf").write_text("backup")

        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        (git_dir / "resume_in_git.txt").write_text("ignored")

        return tmp_path

    async def test_tool_metadata(self) -> None:
        tool = FileSearchTool()
        assert tool.name == "search_files"
        assert tool.permission_tier == "safe"
        assert "query" in tool.parameters_schema["required"]

    async def test_empty_query_fails(self) -> None:
        tool = FileSearchTool()
        result = await tool.execute({"query": ""})
        assert result.success is False
        assert "cannot be empty" in str(result.error)

    async def test_search_finds_matching_files(self, test_dir: Path) -> None:
        tool = FileSearchTool(default_root=test_dir)
        result = await tool.execute({"query": "resume", "directory": str(test_dir)})

        assert result.success is True
        data = result.result_data
        assert data["match_count"] >= 3
        names = [m["name"] for m in data["matches"]]
        assert "resume_2026.pdf" in names
        assert "resume_draft.docx" in names
        assert "resume_backup.pdf" in names
        # .git should be excluded
        assert "resume_in_git.txt" not in names

    async def test_search_respects_max_results(self, test_dir: Path) -> None:
        tool = FileSearchTool(default_root=test_dir)
        result = await tool.execute({"query": "resume", "directory": str(test_dir), "max_results": 2})

        assert result.success is True
        assert len(result.result_data["matches"]) == 2

    async def test_path_traversal_blocked(self, test_dir: Path) -> None:
        tool = FileSearchTool(default_root=test_dir)
        result = await tool.execute({"query": "test", "directory": "../../etc"})

        assert result.success is False
        assert "Path traversal" in str(result.error)

    async def test_nonexistent_directory_fails(self, test_dir: Path) -> None:
        tool = FileSearchTool(default_root=test_dir)
        result = await tool.execute({"query": "test", "directory": str(test_dir / "does_not_exist")})

        assert result.success is False
        assert "does not exist" in str(result.error)
