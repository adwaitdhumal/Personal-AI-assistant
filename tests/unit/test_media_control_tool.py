"""Unit tests for MediaControlTool."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.tools.windows.media_control import MediaControlTool


class TestMediaControlTool:
    """Tests for MediaControlTool virtual key event generation."""

    async def test_tool_metadata(self) -> None:
        tool = MediaControlTool()
        assert tool.name == "control_media"
        assert tool.permission_tier == "safe"
        assert "action" in tool.parameters_schema["required"]

    @pytest.mark.parametrize(
        "action,expected_vk",
        [
            ("play_pause", 0xB3),
            ("next", 0xB0),
            ("previous", 0xB1),
            ("stop", 0xB2),
        ],
    )
    async def test_valid_media_actions_trigger_keys(self, action: str, expected_vk: int) -> None:
        tool = MediaControlTool()
        with patch.object(tool, "_send_virtual_key") as mock_send:
            result = await tool.execute({"action": action})

            assert result.success is True
            assert result.result_data["action"] == action
            assert result.result_data["status"] == "triggered"
            mock_send.assert_called_once_with(expected_vk)

    async def test_invalid_action_rejected(self) -> None:
        tool = MediaControlTool()
        result = await tool.execute({"action": "rewind_and_delete"})

        assert result.success is False
        assert "Unsupported media action" in str(result.error)

    async def test_failure_handling(self) -> None:
        tool = MediaControlTool()
        with patch.object(tool, "_send_virtual_key", side_effect=RuntimeError("user32 failure")):
            result = await tool.execute({"action": "play_pause"})

            assert result.success is False
            assert "user32 failure" in str(result.error)
