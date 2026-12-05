"""Unit tests for VolumeControlTool."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.windows.volume_control import VolumeControlTool


class TestVolumeControlTool:
    """Tests for VolumeControlTool audio level queries, setting, and permissions."""

    async def test_tool_metadata(self) -> None:
        tool = VolumeControlTool()
        assert tool.name == "manage_volume"
        assert tool.permission_tier == "safe"
        assert "action" in tool.parameters_schema["required"]

    async def test_invalid_action_rejected(self) -> None:
        tool = VolumeControlTool()
        result = await tool.execute({"action": "boost_bass"})
        assert result.success is False
        assert "Invalid action" in str(result.error)

    async def test_missing_audio_endpoint_device(self) -> None:
        tool = VolumeControlTool()
        with patch.object(tool, "_get_endpoint_volume", return_value=None):
            result = await tool.execute({"action": "get"})
            assert result.success is False
            assert "Audio endpoint device not available" in str(result.error)

    async def test_get_volume_success(self) -> None:
        tool = VolumeControlTool()
        mock_ev = MagicMock()
        mock_ev.GetMasterVolumeLevelScalar.return_value = 0.65
        mock_ev.GetMute.return_value = 0

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            result = await tool.execute({"action": "get"})

            assert result.success is True
            assert result.result_data["volume_percent"] == 65
            assert result.result_data["is_muted"] is False

    async def test_set_volume_success(self) -> None:
        tool = VolumeControlTool()
        mock_ev = MagicMock()
        mock_ev.GetMasterVolumeLevelScalar.return_value = 0.45

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            result = await tool.execute({"action": "set", "level_percent": 45})

            assert result.success is True
            assert result.result_data["volume_percent"] == 45
            assert result.result_data["requested_percent"] == 45
            assert result.result_data["status"] == "updated"
            mock_ev.SetMasterVolumeLevelScalar.assert_called_once_with(0.45, None)
            mock_ev.GetMasterVolumeLevelScalar.assert_called_once()

    async def test_set_volume_range_validation(self) -> None:
        tool = VolumeControlTool()
        mock_ev = MagicMock()

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            result_high = await tool.execute({"action": "set", "level_percent": 150})
            assert result_high.success is False
            assert "out of range" in str(result_high.error)

            result_low = await tool.execute({"action": "set", "level_percent": -10})
            assert result_low.success is False
            assert "out of range" in str(result_low.error)

            result_none = await tool.execute({"action": "set"})
            assert result_none.success is False
            assert "requires parameter 'level_percent'" in str(result_none.error)

    async def test_mute_and_unmute(self) -> None:
        tool = VolumeControlTool()
        mock_ev = MagicMock()

        with patch.object(tool, "_get_endpoint_volume", return_value=mock_ev):
            result_mute = await tool.execute({"action": "mute"})
            assert result_mute.success is True
            assert result_mute.result_data["is_muted"] is True
            mock_ev.SetMute.assert_called_with(1, None)

            result_unmute = await tool.execute({"action": "unmute"})
            assert result_unmute.success is True
            assert result_unmute.result_data["is_muted"] is False
            mock_ev.SetMute.assert_called_with(0, None)

    def test_permission_manager_evaluates_set_volume_as_confirmation_required(self) -> None:
        tool = VolumeControlTool()
        pm = PermissionManager()

        # Querying volume is safe
        decision_get = pm.evaluate(tool, {"action": "get"})
        assert decision_get.allowed is True
        assert decision_get.tier == PermissionTier.SAFE

        # Setting volume requires explicit confirmation
        decision_set_unconfirmed = pm.evaluate(tool, {"action": "set", "level_percent": 50}, user_confirmed=False)
        assert decision_set_unconfirmed.allowed is False
        assert decision_set_unconfirmed.tier == PermissionTier.CONFIRMATION_REQUIRED
        assert decision_set_unconfirmed.requires_confirmation is True

        # When confirmed by user, setting volume is approved
        decision_set_confirmed = pm.evaluate(tool, {"action": "set", "level_percent": 50}, user_confirmed=True)
        assert decision_set_confirmed.allowed is True
        assert decision_set_confirmed.tier == PermissionTier.CONFIRMATION_REQUIRED
