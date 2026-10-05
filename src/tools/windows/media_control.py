"""Media playback control tool via native Windows virtual key events."""

from __future__ import annotations

import ctypes
import platform
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class MediaControlTool(BaseTool):
    """Tool that controls system media playback via native Windows key events.

    Security guarantees:
    - Zero shell or subprocess execution.
    - Pure Windows virtual key codes (VK_MEDIA_PLAY_PAUSE, etc.).
    - Strict action validation against pre-defined enum values.
    """

    VK_CODES: dict[str, int] = {
        "play_pause": 0xB3,  # VK_MEDIA_PLAY_PAUSE
        "play": 0xB3,
        "pause": 0xB3,
        "next": 0xB0,        # VK_MEDIA_NEXT_TRACK
        "next_track": 0xB0,
        "previous": 0xB1,    # VK_MEDIA_PREV_TRACK
        "prev": 0xB1,
        "previous_track": 0xB1,
        "stop": 0xB2,        # VK_MEDIA_STOP
    }

    KEYEVENTF_KEYUP: int = 0x0002

    @property
    def name(self) -> str:
        return "control_media"

    @property
    def description(self) -> str:
        return (
            "Control system media playback on Windows. "
            "Supported actions: 'play_pause', 'next', 'previous', 'stop'."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "Media action to trigger: 'play_pause', 'next', 'previous', or 'stop'.",
                    "enum": ["play_pause", "next", "previous", "stop"],
                }
            },
            "required": ["action"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _send_virtual_key(self, vk_code: int) -> None:
        """Send virtual key down and up event using user32."""
        if platform.system() == "Windows":
            user32 = ctypes.windll.user32
            user32.keybd_event(vk_code, 0, 0, 0)
            user32.keybd_event(vk_code, 0, self.KEYEVENTF_KEYUP, 0)

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Trigger media playback action."""
        action_raw = str(arguments.get("action", "")).strip().lower()

        if action_raw not in self.VK_CODES:
            valid_actions = ["play_pause", "next", "previous", "stop"]
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Unsupported media action '{action_raw}'. Valid actions: {', '.join(valid_actions)}.",
            )

        vk_code = self.VK_CODES[action_raw]

        try:
            self._send_virtual_key(vk_code)
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "action": action_raw,
                    "status": "triggered",
                },
            )
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Failed to trigger media control '{action_raw}': {exc}",
            )
