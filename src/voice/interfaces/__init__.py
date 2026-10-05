"""Voice subsystem interfaces — protocols, models, and exceptions."""

from src.voice.interfaces.exceptions import (
    AudioDeviceError,
    AudioError,
    EmptyAudioError,
    STTAuthenticationError,
    STTError,
    STTProviderError,
    STTRateLimitError,
    STTTimeoutError,
    TTSAuthenticationError,
    TTSError,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
    VoiceError,
    InvalidStateTransitionError,
)
from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse
from src.voice.interfaces.stt import STTProvider
from src.voice.interfaces.tts import TTSProvider

__all__ = [
    "AudioData",
    "AudioDeviceError",
    "AudioError",
    "EmptyAudioError",
    "InvalidStateTransitionError",
    "STTAuthenticationError",
    "STTError",
    "STTProvider",
    "STTProviderError",
    "STTRateLimitError",
    "STTResponse",
    "STTTimeoutError",
    "TTSAuthenticationError",
    "TTSError",
    "TTSProvider",
    "TTSProviderError",
    "TTSRateLimitError",
    "TTSResponse",
    "TTSTimeoutError",
    "VoiceError",
]

