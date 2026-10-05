"""Domain exceptions for audio devices, speech-to-text, and text-to-speech."""

from __future__ import annotations


class VoiceError(Exception):
    """Root base exception for all voice, audio, and wake-word operations."""


# --- Audio Hardware / I/O Exceptions ---

class AudioError(VoiceError):
    """Base exception for all audio capture and playback operations."""


class AudioDeviceError(AudioError):
    """Raised when an audio input or output device is missing or fails to open."""


class EmptyAudioError(AudioError):
    """Raised when audio capture yielded zero bytes or silence below threshold."""


# --- Speech-to-Text Exceptions ---

class STTError(VoiceError):
    """Base exception for all speech-to-text operations."""


class STTProviderError(STTError):
    """Raised when an STT provider encounters an API or execution error."""

    def __init__(
        self,
        message: str,
        provider: str = "",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class STTAuthenticationError(STTProviderError):
    """Raised when STT credentials or API keys are invalid."""


class STTRateLimitError(STTProviderError):
    """Raised when STT rate limits or quotas are exceeded."""


class STTTimeoutError(STTProviderError):
    """Raised when an STT request exceeds the allowed timeout threshold."""


# --- Text-to-Speech Exceptions ---

class TTSError(VoiceError):
    """Base exception for all text-to-speech operations."""


class TTSProviderError(TTSError):
    """Raised when a TTS provider encounters an API or execution error."""

    def __init__(
        self,
        message: str,
        provider: str = "",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class TTSAuthenticationError(TTSProviderError):
    """Raised when TTS credentials or API keys are invalid."""


class TTSRateLimitError(TTSProviderError):
    """Raised when TTS rate limits or quotas are exceeded."""


class TTSTimeoutError(TTSProviderError):
    """Raised when a TTS request exceeds the allowed timeout threshold."""


# --- Voice State Machine Exceptions (M6) ---

class InvalidStateTransitionError(VoiceError):
    """Raised when an illegal voice lifecycle state transition is attempted."""

