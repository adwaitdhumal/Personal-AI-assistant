"""Screen Vision tool enabling controlled, on-demand visual understanding (M7).

Security guarantees:
- Captures the screen only upon explicit authorized tool invocation.
- Classified under CONFIRMATION_REQUIRED permission tier to guard user privacy.
- Purely in-memory image capture; zero persistent disk writes.
- Never streams or continuously monitors the screen.
- Decoupled from concrete vision models via ScreenVisionService.
"""

from __future__ import annotations

from typing import Any

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.vision.exceptions import (
    InvalidMonitorError,
    ScreenCaptureError,
    VisionError,
    VisionProviderConfigurationError,
    VisionProviderError,
    VisionProviderTimeoutError,
)
from src.vision.service import ScreenVisionService


class ScreenVisionTool(BaseTool):
    """Tool enabling Addy to inspect and understand the user's computer screen."""

    def __init__(
        self,
        service: ScreenVisionService | None = None,
    ) -> None:
        self._service_override = service

    @property
    def _service(self) -> ScreenVisionService:
        """Lazily instantiate service if not injected."""
        if self._service_override is None:
            self._service_override = ScreenVisionService()
        return self._service_override

    @property
    def name(self) -> str:
        return "screen_vision"

    @property
    def description(self) -> str:
        return (
            "Inspect and analyze the contents of the user's computer screen "
            "(e.g. read displayed text, diagnose errors, identify open applications, locate UI controls). "
            "Use when the user asks what is on their screen, asks to read screen text, "
            "or asks to explain an on-screen error or code snippet."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "instruction": {
                    "type": "string",
                    "description": (
                        "Specific question or instruction about what to analyze on screen "
                        "(e.g. 'What error is shown?', 'Read the text on screen', 'What app is open?')."
                    ),
                },
                "monitor": {
                    "type": "integer",
                    "description": "Optional 1-based monitor number to capture. Defaults to the primary monitor (1).",
                },
            },
            "required": ["instruction"],
            "additionalProperties": False,
        }

    @property
    def permission_tier(self) -> str:
        return "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Execute screen inspection safely and return structured answer."""
        # 1. Validate instruction parameter
        instruction = arguments.get("instruction")
        if not instruction or not isinstance(instruction, str) or not instruction.strip():
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Parameter 'instruction' is required and must be a non-empty string.",
            )

        if len(instruction) > 1000:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Parameter 'instruction' exceeds maximum allowed length of 1000 characters.",
            )

        # 2. Validate optional monitor parameter
        monitor = arguments.get("monitor")
        if monitor is not None:
            if not isinstance(monitor, int) or isinstance(monitor, bool) or monitor < 1:
                return ToolResult(
                    success=False,
                    tool_name=self.name,
                    error="Parameter 'monitor' must be a positive integer.",
                )

        # 3. Perform screen inspection via service
        try:
            response = await self._service.inspect_screen(
                instruction=instruction.strip(),
                monitor=monitor,
            )
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data={
                    "answer": response.answer,
                    "detected_text": response.detected_text,
                    "objects": response.objects,
                    "applications": response.applications,
                    "confidence": response.confidence,
                    "metadata": response.metadata,
                },
            )

        except InvalidMonitorError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Invalid monitor requested: {exc.message}",
            )

        except ScreenCaptureError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Screen capture failed: {exc.message}",
            )

        except VisionProviderTimeoutError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Vision model timed out: {exc.message}",
            )

        except VisionProviderConfigurationError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Vision provider configuration error: {exc.message}",
            )

        except VisionProviderError as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Vision analysis failed: {exc.message}",
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error=f"Unexpected screen vision error: {exc}",
            )
