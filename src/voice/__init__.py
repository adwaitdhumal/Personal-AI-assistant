"""Voice subsystem for Speech-to-Text and Text-to-Speech."""

from src.voice.audio.device_manager import AudioDeviceInfo, AudioDeviceManager
from src.voice.audio.player import AudioPlayer
from src.voice.audio.recorder import AudioRecorder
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
)
from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse
from src.voice.interfaces.stt import STTProvider
from src.voice.interfaces.tts import TTSProvider
from src.voice.service.voice_assistant import VoiceAssistant, VoiceTurnResult
from src.voice.stt.factory import create_stt_provider
from src.voice.tts.factory import create_tts_provider

__all__ = [
    "AudioData",
    "AudioDeviceError",
    "AudioDeviceInfo",
    "AudioDeviceManager",
    "AudioError",
    "AudioPlayer",
    "AudioRecorder",
    "EmptyAudioError",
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
    "VoiceAssistant",
    "VoiceTurnResult",
    "create_stt_provider",
    "create_tts_provider",
]

