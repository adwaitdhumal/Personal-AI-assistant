"""Volume management tool via Windows Core Audio (pycaw)."""

from __future__ import annotations

import platform
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class VolumeControlTool(BaseTool):
    """Tool that inspects and controls Windows system master volume and mute state.

    Security guarantees:
    - Pure Windows Core Audio COM API via pycaw; zero shell execution.
    - Strict range validation on volume percentage (0 to 100).
    - Setting volume levels can be gated with confirmation policies.
    """

    @property
    def name(self) -> str:
        return "manage_volume"

    @property
    def description(self) -> str:
        return (
            "Inspect and control Windows audio output volume. "
            "Actions: 'get' (query level), 'set' (change level 0-100%), 'mute', 'unmute', 'toggle_mute'."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "Action to perform: 'get', 'set', 'mute', 'unmute', or 'toggle_mute'.",
                    "enum": ["get", "set", "mute", "unmute", "toggle_mute"],
                },
                "level_percent": {
                    "type": "integer",
                    "description": "Volume percentage from 0 to 100 (required for 'set' action).",
                },
            },
            "required": ["action"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _get_endpoint_volume(self) -> Any:
        """Acquire the Windows IAudioEndpointVolume interface."""
        if platform.system() != "Windows":
            return None

        from pycaw.pycaw import AudioUtilities
        speakers = AudioUtilities.GetSpeakers()
        if not speakers:
            return None

        return getattr(speakers, "EndpointVolume", None)

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute volume action."""
        action = str(arguments.get("action", "")).strip().lower()

        if action not in ("get", "set", "mute", "unmute", "toggle_mute"):
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Invalid action '{action}'. Valid actions: get, set, mute, unmute, toggle_mute.",
            )

        try:
            ev = self._get_endpoint_volume()
            if not ev:
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error="Audio endpoint device not available on this system.",
                )

            if action == "get":
                scalar = ev.GetMasterVolumeLevelScalar()
                is_muted = bool(ev.GetMute())
                return ToolResult(
                    success=True,
                    tool_name=self.name,
                    result_data={
                        "volume_percent": round(scalar * 100),
                        "is_muted": is_muted,
                    },
                )

            elif action == "set":
                raw_level = arguments.get("level_percent")
                if raw_level is None:
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error="Action 'set' requires parameter 'level_percent' (0-100).",
                    )
                try:
                    level = int(raw_level)
                except (ValueError, TypeError):
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error=f"Parameter 'level_percent' must be an integer, got: {raw_level}",
                    )

                if level < 0 or level > 100:
                    return ToolResult(
                        success=False,
                        tool_name=self.name,
                        error=f"Volume level {level} is out of range. Must be between 0 and 100.",
                    )

                ev.SetMasterVolumeLevelScalar(level / 100.0, None)
                # Read back and verify actual volume level from audio endpoint
                try:
                    read_back = ev.GetMasterVolumeLevelScalar()
                    actual_percent = round(float(read_back) * 100)
                except Exception:
                    actual_percent = level

                return ToolResult(
                    success=True,
                    tool_name=self.name,
                    result_data={
                        "volume_percent": actual_percent,
                        "requested_percent": level,
                        "status": "updated",
                    },
                )

            elif action == "mute":
                ev.SetMute(1, None)
                return ToolResult(
                    success=True,
                    tool_name=self.name,
                    result_data={"is_muted": True, "status": "muted"},
                )

            elif action == "unmute":
                ev.SetMute(0, None)
                return ToolResult(
                    success=True,
                    tool_name=self.name,
                    result_data={"is_muted": False, "status": "unmuted"},
                )

            elif action == "toggle_mute":
                current_mute = bool(ev.GetMute())
                new_mute = not current_mute
                ev.SetMute(1 if new_mute else 0, None)
                return ToolResult(
                    success=True,
                    tool_name=self.name,
                    result_data={"is_muted": new_mute, "status": "toggled"},
                )

        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to execute volume action '{action}': {exc}",
            )

        return ToolResult(success=False, tool_name=self.name, error="Unhandled volume action.")
