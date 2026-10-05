"""Wake word detector protocol interface."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.voice.interfaces.models import AudioData
from src.voice.wake.interfaces.models import WakeDetectionResult, WakeWordState


@runtime_checkable
class WakeWordDetector(Protocol):
    """Protocol defining the interface for wake-word detection backends.

    Implementations can be offline neural models (openWakeWord), phonetic/lattice spotters,
    or deterministic test doubles (MockWakeWordDetector). The core assistant remains
    fully decoupled from any specific detection engine.
    """

    @property
    def is_available(self) -> bool:
        """True if the detector backend is installed and initialized."""
        ...

    @property
    def state(self) -> WakeWordState:
        """Current lifecycle state of the detector."""
        ...

    @property
    def phrase(self) -> str:
        """Primary wake phrase monitored by this detector."""
        ...

    async def start(self) -> None:
        """Start or initialize detector resources and models."""
        ...

    async def stop(self) -> None:
        """Stop detection and release resources."""
        ...

    async def detect(self, audio: AudioData) -> WakeDetectionResult:
        """Analyze an audio buffer/chunk and determine if the wake word is present.

        Args:
            audio: In-memory AudioData chunk (typically 80ms - 1000ms of PCM audio).

        Returns:
            A WakeDetectionResult indicating detection status, confidence, and
            any remaining audio (for one-shot utterance support).
        """
        ...

    async def cancel(self) -> None:
        """Cancel any ongoing detection and reset state."""
        ...

