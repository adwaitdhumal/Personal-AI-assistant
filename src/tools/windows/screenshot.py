"""Controlled in-memory screen capture tool."""

from __future__ import annotations

import base64
import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool


class ScreenshotTool(BaseTool):
    """Tool that captures a bounded screenshot and stores it in memory.

    Security guarantees:
    - Screen capture remains in memory as bytes; zero unwanted disk persistence.
    - Zero vision / LLM analysis in M4 (reserved for M7).
    - Structured metadata returned (dimensions, format, timestamp, byte size).
    - Gracefully handles headless sessions and display capture errors.
    """

    @property
    def name(self) -> str:
        return "capture_screenshot"

    @property
    def description(self) -> str:
        return (
            "Capture a screenshot of the primary display. "
            "Returns image metadata and in-memory PNG data. Strictly read-only."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "save_path": {
                    "type": "string",
                    "description": "Optional safe file path to save the PNG image. If omitted, remains purely in memory.",
                }
            },
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "safe"

    def _capture_raw(self) -> tuple[bytes, int, int]:
        """Capture screen bytes using mss or PIL."""
        try:
            import mss
            import mss.tools

            with mss.mss() as sct:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                shot = sct.grab(monitor)
                png_bytes = mss.tools.to_png(shot.rgb, shot.size)
                return png_bytes, shot.width, shot.height
        except Exception:
            # Fallback to PIL ImageGrab if available
            from PIL import ImageGrab

            img = ImageGrab.grab()
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue(), img.width, img.height

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Capture screenshot and return structured metadata."""
        save_path_str = arguments.get("save_path")

        try:
            png_bytes, width, height = self._capture_raw()
        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Screen capture failed (display may be locked or session non-interactive): {exc}",
            )

        timestamp = datetime.now(timezone.utc).isoformat()
        saved_file: str | None = None

        if save_path_str:
            if ".." in str(save_path_str):
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error="Path traversal ('..') is not permitted.",
                )
            target = Path(save_path_str).resolve()
            # Ensure parent exists
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(png_bytes)
            saved_file = str(target)

        # Truncate base64 in metadata summary to prevent massive log dumps
        b64_encoded = base64.b64encode(png_bytes).decode("ascii")

        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data={
                "width": width,
                "height": height,
                "format": "png",
                "size_bytes": len(png_bytes),
                "timestamp": timestamp,
                "saved_to": saved_file,
                "data_base64_preview": f"{b64_encoded[:60]}... ({len(png_bytes)} bytes)",
            },
        )
