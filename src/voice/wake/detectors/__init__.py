"""Wake word detector implementations."""

from src.voice.wake.detectors.factory import create_wake_word_detector
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector

__all__ = [
    "MockWakeWordDetector",
    "OpenWakeWordDetector",
    "create_wake_word_detector",
]

