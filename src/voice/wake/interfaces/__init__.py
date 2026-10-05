"""Wake word interfaces and data contracts."""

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
    "WakeDetectionResult",
    "WakeWordConfig",
    "WakeWordConfigError",
    "WakeWordDetector",
    "WakeWordEngineUnavailableError",
    "WakeWordError",
    "WakeWordState",
    "WakeWordTimeoutError",
]

