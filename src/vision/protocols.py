"""Protocols for the Screen Vision and Understanding subsystem (M7).

Defines runtime-checkable protocols for screen capture and vision providers.
Enables pluggable, testable, and replaceable provider implementations
without direct vendor coupling.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from src.vision.models import Screenshot, VisionResponse


@runtime_checkable
class ScreenCaptureProvider(Protocol):
    """Protocol for screen capture providers."""

    async def capture(
        self,
        monitor: int | None = None,
    ) -> Screenshot:
        """Capture the screen in memory and return typed Screenshot.

        Args:
            monitor: Optional 1-based monitor index. None defaults to primary monitor.

        Returns:
            Screenshot instance containing in-memory image bytes and metadata.

        Raises:
            ScreenCaptureError: If capture fails or display is inaccessible.
            InvalidMonitorError: If the specified monitor index does not exist.
        """
        ...

    def get_available_monitors(self) -> list[int]:
        """Return list of valid 1-based monitor indices available for capture."""
        ...


@runtime_checkable
class VisionProvider(Protocol):
    """Protocol for multimodal vision understanding providers."""

    @property
    def provider_name(self) -> str:
        """Name of the vision provider (e.g. 'openai', 'mock')."""
        ...

    async def analyze(
        self,
        screenshot: Screenshot,
        prompt: str,
        **kwargs: Any,
    ) -> VisionResponse:
        """Analyze a screenshot with a natural language prompt.

        Args:
            screenshot: In-memory Screenshot to inspect.
            prompt: Question or instruction describing what to inspect.
            **kwargs: Provider-specific options (e.g. detail, max_tokens).

        Returns:
            VisionResponse with structured understanding and answer.

        Raises:
            VisionProviderError: If the vision service request fails.
            VisionProviderTimeoutError: If the request times out.
            VisionProviderConfigurationError: If provider lacks valid credentials.
        """
        ...

