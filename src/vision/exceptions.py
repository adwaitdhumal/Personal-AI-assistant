"""Exceptions for the Screen Vision and Understanding subsystem (M7).

Follows the project's Clean Architecture exception hierarchy.
All vision-related exceptions inherit from VisionError.
Internal provider details and vendor secrets are never leaked.
"""

from __future__ import annotations


class VisionError(Exception):
    """Base exception for all vision subsystem errors."""

    def __init__(self, message: str, provider: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider


class ScreenCaptureError(VisionError):
    """Raised when display screen capture fails (e.g. non-interactive or driver error)."""

    def __init__(self, message: str, monitor: int | None = None) -> None:
        super().__init__(message)
        self.monitor = monitor


class ScreenCapturePermissionError(ScreenCaptureError):
    """Raised when the OS or environment denies access to display contents."""


class InvalidMonitorError(ScreenCaptureError):
    """Raised when a requested monitor index is invalid or unavailable."""


class VisionProviderError(VisionError):
    """Base exception for vision provider execution failures."""

    def __init__(
        self,
        message: str,
        provider: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message, provider=provider)
        self.status_code = status_code


class VisionProviderTimeoutError(VisionProviderError):
    """Raised when a vision provider request exceeds its allotted timeout."""


class VisionProviderConfigurationError(VisionProviderError):
    """Raised when a vision provider is misconfigured or missing credentials."""


class VisionProviderRateLimitError(VisionProviderError):
    """Raised when a vision provider request is throttled or rate-limited."""


class VisionAnalysisError(VisionProviderError):
    """Raised when vision provider output is malformed or cannot be parsed."""

