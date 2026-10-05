"""Voice subsystem for Speech-to-Text, Text-to-Speech, and Wake Word detection."""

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
    VoiceError,
)
from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse
from src.voice.interfaces.stt import STTProvider
from src.voice.interfaces.tts import TTSProvider
from src.voice.service.state_machine import (
    InvalidStateTransitionError,
    StateTransition,
    VoiceState,
    VoiceStateMachine,
)
from src.voice.service.voice_assistant import VoiceAssistant, VoiceTurnResult
from src.voice.stt.factory import create_stt_provider
from src.voice.tts.factory import create_tts_provider
from src.voice.wake.detectors.factory import create_wake_word_detector
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.exceptions import (
    WakeWordConfigError,
    WakeWordEngineUnavailableError,
    WakeWordError,
    WakeWordTimeoutError,
)
from src.voice.wake.interfaces.models import (
    WakeDetectionResult,
    WakeWordConfig,
    WakeWordState,
)

__all__ = [
    "AudioData",
    "AudioDeviceError",
    "AudioDeviceInfo",
    "AudioDeviceManager",
    "AudioError",
    "AudioPlayer",
    "AudioRecorder",
    "EmptyAudioError",
    "InvalidStateTransitionError",
    "MockWakeWordDetector",
    "OpenWakeWordDetector",
    "STTAuthenticationError",
    "STTError",
    "STTProvider",
    "STTProviderError",
    "STTRateLimitError",
    "STTResponse",
    "STTTimeoutError",
    "StateTransition",
    "TTSAuthenticationError",
    "TTSError",
    "TTSProvider",
    "TTSProviderError",
    "TTSRateLimitError",
    "TTSResponse",
    "TTSTimeoutError",
    "VoiceAssistant",
    "VoiceError",
    "VoiceState",
    "VoiceStateMachine",
    "VoiceTurnResult",
    "WakeDetectionResult",
    "WakeWordConfig",
    "WakeWordConfigError",
    "WakeWordDetector",
    "WakeWordEngineUnavailableError",
    "WakeWordError",
    "WakeWordState",
    "WakeWordTimeoutError",
    "create_stt_provider",
    "create_tts_provider",
    "create_wake_word_detector",
]
