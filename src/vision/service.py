"""Screen vision coordination service (M7).

Coordinates screen capture and vision understanding into a unified,
secure, privacy-respecting service.
Enforces that screenshots are captured strictly on demand, held in memory,
and analyzed without unwanted disk persistence or logging of screen contents.
"""

from __future__ import annotations

import time
from typing import Any

from src.config.logging import get_logger
from src.config.settings import get_settings
from src.vision.capture import MssScreenCaptureProvider
from src.vision.exceptions import (
    ScreenCaptureError,
    VisionError,
    VisionProviderError,
)
from src.vision.models import VisionRequest, VisionResponse
from src.vision.protocols import ScreenCaptureProvider, VisionProvider
from src.vision.providers.factory import create_vision_provider

logger = get_logger("vision.service")


class ScreenVisionService:
    """Coordinates screen capture and multimodal vision understanding.

    Security & Privacy Guarantees:
    - Never captures screen autonomously in the background.
    - Zero continuous surveillance or streaming.
    - Captures purely in memory upon explicit authorized request.
    - Never logs image bytes, pixels, or full raw OCR dumps.
    """

    def __init__(
        self,
        capture_provider: ScreenCaptureProvider | None = None,
        vision_provider: VisionProvider | None = None,
    ) -> None:
        self._capture_provider = capture_provider or MssScreenCaptureProvider()
        self._vision_provider = vision_provider or create_vision_provider()

    @property
    def capture_provider(self) -> ScreenCaptureProvider:
        return self._capture_provider

    @property
    def vision_provider(self) -> VisionProvider:
        return self._vision_provider

    def get_available_monitors(self) -> list[int]:
        """Return list of valid 1-based monitor indices."""
        return self._capture_provider.get_available_monitors()

    async def inspect_screen(
        self,
        instruction: str,
        monitor: int | None = None,
        **kwargs: Any,
    ) -> VisionResponse:
        """Capture the user's screen and analyze it against the provided instruction.

        Args:
            instruction: User's question or instruction about screen contents.
            monitor: Optional 1-based monitor index. None defaults to primary.
            **kwargs: Additional parameters passed to vision provider.

        Returns:
            VisionResponse with structured understanding and answer.

        Raises:
            ValueError: If instruction is empty or invalid.
            ScreenCaptureError: If display capture fails.
            VisionProviderError: If the vision model analysis fails.
        """
        cleaned_instruction = (instruction or "").strip()
        if not cleaned_instruction:
            raise ValueError("Vision instruction cannot be empty.")

        req = VisionRequest(instruction=cleaned_instruction, monitor=monitor)

        start_time = time.perf_counter()
        logger.info(
            "screen_inspection_requested",
            instruction_length=len(cleaned_instruction),
            monitor=monitor,
            provider=self._vision_provider.provider_name,
        )

        # 1. Capture screen in memory
        try:
            screenshot = await self._capture_provider.capture(monitor=monitor)
        except ScreenCaptureError:
            raise
        except Exception as exc:
            logger.error("screen_capture_service_failure", error=str(exc))
            raise ScreenCaptureError(f"Failed to capture screen: {exc}", monitor=monitor) from exc

        # 2. Analyze screen using configured VisionProvider
        try:
            response = await self._vision_provider.analyze(
                screenshot=screenshot,
                prompt=cleaned_instruction,
                **kwargs,
            )
        except VisionProviderError:
            raise
        except Exception as exc:
            logger.error("vision_provider_service_failure", error=str(exc))
            raise VisionProviderError(f"Failed to analyze screen: {exc}", provider=self._vision_provider.provider_name) from exc

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        logger.info(
            "screen_inspection_completed",
            latency_ms=elapsed_ms,
            provider=self._vision_provider.provider_name,
            confidence=response.confidence,
        )
        return response

