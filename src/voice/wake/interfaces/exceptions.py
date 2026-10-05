"""Domain exceptions for wake word detection."""

from __future__ import annotations

from src.voice.interfaces.exceptions import VoiceError


class WakeWordError(VoiceError):
    """Base exception for wake-word errors."""


class WakeWordConfigError(WakeWordError):
    """Configuration error in wake-word detection."""


class WakeWordTimeoutError(WakeWordError):
    """Wake-word detection timed out."""


class WakeWordEngineUnavailableError(WakeWordError):
    """The requested wake-word engine is not installed or available."""

