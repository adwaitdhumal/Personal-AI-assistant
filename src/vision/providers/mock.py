"""Mock vision provider for testing and offline development (M7).

Produces deterministic, structured VisionResponse objects without making
external API requests or requiring real vision API credentials.
"""

from __future__ import annotations

import asyncio
from typing import Any

from src.config.logging import get_logger
from src.vision.exceptions import (
    VisionProviderError,
    VisionProviderTimeoutError,
)
from src.vision.models import Screenshot, VisionResponse

logger = get_logger("vision.providers.mock")


class MockVisionProvider:
    """Deterministic, configurable mock vision provider."""

    def __init__(
        self,
        default_response: VisionResponse | None = None,
        should_fail: bool = False,
        failure_exception: Exception | None = None,
        should_timeout: bool = False,
        latency_seconds: float = 0.0,
    ) -> None:
        self._default_response = default_response
        self.should_fail = should_fail
        self.failure_exception = failure_exception
        self.should_timeout = should_timeout
        self.latency_seconds = latency_seconds
        self.call_count = 0
        self.recorded_calls: list[dict[str, Any]] = []

    @property
    def provider_name(self) -> str:
        return "mock"

    async def analyze(
        self,
        screenshot: Screenshot,
        prompt: str,
        **kwargs: Any,
    ) -> VisionResponse:
        """Analyze a screenshot deterministically based on prompt keywords."""
        self.call_count += 1
        self.recorded_calls.append(
            {
                "prompt": prompt,
                "screenshot_size": (screenshot.width, screenshot.height),
                "kwargs": kwargs,
            }
        )

        logger.info(
            "mock_vision_analysis_started",
            prompt_length=len(prompt),
            image_width=screenshot.width,
            image_height=screenshot.height,
        )

        if self.latency_seconds > 0:
            await asyncio.sleep(self.latency_seconds)

        if self.should_timeout:
            logger.warning("mock_vision_analysis_timed_out")
            raise VisionProviderTimeoutError("Mock vision request timed out after deadline.", provider="mock")

        if self.should_fail:
            logger.warning("mock_vision_analysis_failed")
            if self.failure_exception:
                raise self.failure_exception
            raise VisionProviderError("Mock vision provider simulated failure.", provider="mock")

        if self._default_response:
            logger.info("mock_vision_analysis_completed_canned")
            return self._default_response

        # Context-sensitive dynamic mock responses
        p_lower = prompt.lower()
        if "error" in p_lower:
            response = VisionResponse(
                answer=(
                    "The screen displays an error dialog: 'Connection timed out on port 8080'. "
                    "The application failed to establish a handshake with the local backend service."
                ),
                detected_text=[
                    "Error: Connection timed out on port 8080",
                    "Failed to connect to backend",
                    "Retry / Cancel",
                ],
                objects=["Error modal dialog", "Retry button", "Cancel button"],
                applications=["Terminal", "VS Code"],
                confidence=0.98,
                metadata={"provider": "mock", "scenario": "error_dialog"},
            )
        elif "app" in p_lower or "application" in p_lower:
            response = VisionResponse(
                answer="The screen is currently displaying Google Chrome and Visual Studio Code side-by-side.",
                detected_text=[
                    "Visual Studio Code",
                    "Personal AI Desktop Assistant",
                    "Chrome - Documentation",
                ],
                objects=["Browser window", "Code editor window", "Windows taskbar"],
                applications=["Google Chrome", "Visual Studio Code"],
                confidence=0.95,
                metadata={"provider": "mock", "scenario": "active_applications"},
            )
        elif "read" in p_lower or "text" in p_lower:
            response = VisionResponse(
                answer="The visible text on the screen reads: 'System Status: All services operational. 0 warnings, 0 critical alerts.'",
                detected_text=[
                    "System Status: All services operational",
                    "0 warnings",
                    "0 critical alerts",
                ],
                objects=["Status panel", "Metrics chart"],
                applications=["System Dashboard"],
                confidence=0.99,
                metadata={"provider": "mock", "scenario": "read_text"},
            )
        elif "button" in p_lower or "ui" in p_lower:
            response = VisionResponse(
                answer="The requested settings button is located in the top-right corner of the application toolbar, represented by a gear icon.",
                detected_text=["Settings", "Profile", "File", "Edit"],
                objects=["Gear icon button", "Toolbar", "Menu header"],
                applications=["Desktop App"],
                confidence=0.94,
                metadata={"provider": "mock", "scenario": "ui_element"},
            )
        else:
            response = VisionResponse(
                answer=f"Screen analysis complete: The display shows an active workspace with application windows and taskbar elements.",
                detected_text=["Personal AI Desktop Assistant", "Ready"],
                objects=["Application window", "Desktop background", "Taskbar"],
                applications=["Personal AI Assistant"],
                confidence=0.90,
                metadata={"provider": "mock", "scenario": "general_inspection"},
            )

        logger.info(
            "mock_vision_analysis_completed",
            detected_apps=len(response.applications),
            detected_text_lines=len(response.detected_text),
        )
        return response

