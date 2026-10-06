"""Screen capture implementations for the Screen Vision subsystem (M7).

Provides:
- MssScreenCaptureProvider: High-performance, in-memory capture using mss
  (with PIL fallback), multi-monitor support, and bounded resolution downsampling.
- MockScreenCaptureProvider: Deterministic offline capture provider for unit/integration testing.
"""

from __future__ import annotations

import asyncio
import io
from datetime import datetime, timezone
from typing import Any

from PIL import Image

from src.config.logging import get_logger
from src.vision.exceptions import (
    InvalidMonitorError,
    ScreenCaptureError,
    ScreenCapturePermissionError,
)
from src.vision.models import Screenshot
from src.vision.protocols import ScreenCaptureProvider

logger = get_logger("vision.capture")


class MssScreenCaptureProvider:
    """Real screen capture provider utilizing mss with PIL fallback.

    Guarantees:
    - Purely in-memory capture with zero disk persistence.
    - Asynchronous non-blocking capture using asyncio.to_thread.
    - Resolution bounding: automatically scales down high-resolution (e.g. 4K)
      displays to configurable bounds while preserving text readability.
    - Multi-monitor discovery and bounds validation.
    """

    def __init__(
        self,
        max_width: int = 1920,
        max_height: int = 1080,
        max_image_size_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        self._max_width = max_width
        self._max_height = max_height
        self._max_image_size_bytes = max_image_size_bytes

    def get_available_monitors(self) -> list[int]:
        """Return list of valid 1-based monitor indices."""
        try:
            import mss

            with mss.mss() as sct:
                # sct.monitors[0] is the virtual union monitor; sct.monitors[1:] are physical displays
                count = len(sct.monitors) - 1
                return list(range(1, count + 1)) if count > 0 else [1]
        except Exception:
            return [1]

    def _capture_sync(self, monitor_idx: int | None = None) -> Screenshot:
        """Synchronous capture routine intended to run inside asyncio.to_thread."""
        target_idx = 1 if monitor_idx is None else monitor_idx

        # 1. Capture raw pixels via mss
        try:
            import mss
            import mss.tools

            with mss.mss() as sct:
                available = list(range(1, len(sct.monitors))) if len(sct.monitors) > 1 else [1]
                if target_idx not in available and target_idx != 1:
                    raise InvalidMonitorError(
                        f"Monitor {target_idx} is not valid. Available monitors: {available}",
                        monitor=target_idx,
                    )

                monitor_geom = sct.monitors[target_idx] if target_idx < len(sct.monitors) else sct.monitors[0]
                shot = sct.grab(monitor_geom)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

        except InvalidMonitorError:
            raise
        except Exception as exc:
            # Fallback to PIL ImageGrab if mss fails
            try:
                from PIL import ImageGrab

                img = ImageGrab.grab()
            except Exception as grab_exc:
                logger.error("screen_capture_failed", error=str(grab_exc))
                raise ScreenCaptureError(
                    f"Screen capture failed (display may be locked or session non-interactive): {grab_exc}",
                    monitor=target_idx,
                ) from grab_exc

        # 2. Bound resolution if exceeding max dimensions
        orig_w, orig_h = img.size
        if orig_w > self._max_width or orig_h > self._max_height:
            img.thumbnail((self._max_width, self._max_height), Image.Resampling.LANCZOS)
            logger.debug(
                "screenshot_resized",
                original_w=orig_w,
                original_h=orig_h,
                scaled_w=img.width,
                scaled_h=img.height,
            )

        # 3. Encode to in-memory PNG bytes
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()

        if len(png_bytes) > self._max_image_size_bytes:
            raise ScreenCaptureError(
                f"Captured image exceeds maximum allowed size ({len(png_bytes)} > {self._max_image_size_bytes} bytes).",
                monitor=target_idx,
            )

        return Screenshot(
            image_bytes=png_bytes,
            width=img.width,
            height=img.height,
            monitor=target_idx,
            timestamp=datetime.now(timezone.utc),
            format="PNG",
        )

    async def capture(self, monitor: int | None = None) -> Screenshot:
        """Capture screen asynchronously without blocking the event loop."""
        logger.info("screen_capture_requested", monitor=monitor)
        try:
            screenshot = await asyncio.to_thread(self._capture_sync, monitor)
            logger.info(
                "screen_capture_completed",
                width=screenshot.width,
                height=screenshot.height,
                monitor=screenshot.monitor,
                size_bytes=screenshot.size_bytes,
            )
            return screenshot
        except (InvalidMonitorError, ScreenCaptureError):
            raise
        except Exception as exc:
            logger.error("screen_capture_unexpected_failure", error=str(exc))
            raise ScreenCaptureError(f"Unexpected screen capture failure: {exc}", monitor=monitor) from exc


class MockScreenCaptureProvider:
    """Mock capture provider producing deterministic in-memory synthetic images.

    Useful for unit testing, CI pipelines, and environments without an active display.
    """

    def __init__(
        self,
        width: int = 1280,
        height: int = 720,
        color: tuple[int, int, int] = (40, 50, 70),
        monitors: list[int] | None = None,
        should_fail: bool = False,
        failure_exception: Exception | None = None,
    ) -> None:
        self.width = width
        self.height = height
        self.color = color
        self.monitors = monitors or [1, 2]
        self.should_fail = should_fail
        self.failure_exception = failure_exception
        self.captured_count = 0
        self.last_requested_monitor: int | None = None

    def get_available_monitors(self) -> list[int]:
        return list(self.monitors)

    def _generate_synthetic_png(self, width: int, height: int) -> bytes:
        img = Image.new("RGB", (width, height), color=self.color)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    async def capture(self, monitor: int | None = None) -> Screenshot:
        self.captured_count += 1
        self.last_requested_monitor = monitor
        logger.info("mock_screen_capture_requested", monitor=monitor)

        if self.should_fail:
            if self.failure_exception:
                raise self.failure_exception
            raise ScreenCaptureError("Mock display capture failed.", monitor=monitor)

        target_idx = 1 if monitor is None else monitor
        if target_idx not in self.monitors:
            raise InvalidMonitorError(
                f"Monitor {target_idx} is not valid. Available monitors: {self.monitors}",
                monitor=target_idx,
            )

        png_bytes = self._generate_synthetic_png(self.width, self.height)
        screenshot = Screenshot(
            image_bytes=png_bytes,
            width=self.width,
            height=self.height,
            monitor=target_idx,
            timestamp=datetime.now(timezone.utc),
            format="PNG",
        )
        logger.info(
            "mock_screen_capture_completed",
            width=screenshot.width,
            height=screenshot.height,
            monitor=screenshot.monitor,
            size_bytes=screenshot.size_bytes,
        )
        return screenshot

