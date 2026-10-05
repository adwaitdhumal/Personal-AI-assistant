"""Unit tests for OpenUrlTool."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.tools.windows.open_url import OpenUrlTool


class TestOpenUrlTool:
    """Tests for OpenUrlTool scheme validation and safe execution."""

    async def test_tool_metadata(self) -> None:
        tool = OpenUrlTool()
        assert tool.name == "open_url"
        assert tool.permission_tier == "safe"
        assert "url" in tool.parameters_schema["required"]

    @patch("webbrowser.open", return_value=True)
    async def test_open_valid_https_url(self, mock_browser: MagicMock) -> None:
        tool = OpenUrlTool()
        result = await tool.execute({"url": "https://www.youtube.com"})

        assert result.success is True
        assert result.result_data["url"] == "https://www.youtube.com"
        assert result.result_data["status"] == "opened"
        mock_browser.assert_called_once_with("https://www.youtube.com", new=2)

    @patch("webbrowser.open", return_value=True)
    async def test_open_valid_url_without_scheme_prepends_https(self, mock_browser: MagicMock) -> None:
        tool = OpenUrlTool()
        result = await tool.execute({"url": "github.com"})

        assert result.success is True
        assert result.result_data["url"] == "https://github.com"
        mock_browser.assert_called_once_with("https://github.com", new=2)

    async def test_rejects_empty_url(self) -> None:
        tool = OpenUrlTool()
        result = await tool.execute({"url": ""})

        assert result.success is False
        assert "cannot be empty" in str(result.error)

    @pytest.mark.parametrize(
        "bad_url",
        [
            "file:///C:/Windows/System32/cmd.exe",
            "javascript:alert(1)",
            "data:text/html,<html></html>",
            "ms-settings:privacy",
            "cmd:something",
            "powershell:script",
            "about:blank",
        ],
    )
    async def test_rejects_dangerous_schemes(self, bad_url: str) -> None:
        tool = OpenUrlTool()
        result = await tool.execute({"url": bad_url})

        assert result.success is False
        assert "Prohibited URL scheme" in str(result.error)

    async def test_rejects_missing_host(self) -> None:
        tool = OpenUrlTool()
        result = await tool.execute({"url": "https://"})

        assert result.success is False
        assert "must include a valid domain" in str(result.error)
