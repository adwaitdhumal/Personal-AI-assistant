"""Wake word detection and hands-free activation subsystem (M6)."""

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
    "MockWakeWordDetector",
    "OpenWakeWordDetector",
    "WakeDetectionResult",
    "WakeWordConfig",
    "WakeWordConfigError",
    "WakeWordDetector",
    "WakeWordEngineUnavailableError",
    "WakeWordError",
    "WakeWordState",
    "WakeWordTimeoutError",
    "create_wake_word_detector",
]

