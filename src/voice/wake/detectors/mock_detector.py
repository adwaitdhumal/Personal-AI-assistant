"""Mock wake word detector for deterministic testing and development."""

from __future__ import annotations

import time
from typing import Any

from src.voice.interfaces.models import AudioData
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.models import (
    WakeDetectionResult,
    WakeWordConfig,
    WakeWordState,
)


class MockWakeWordDetector:
    """Deterministic, in-memory mock wake word detector.

    Supports configurable detection timing, simulated confidence, error injection,
    and simulated remaining audio for one-shot utterance testing without physical
    microphone or ML models.
    """

    def __init__(
        self,
        phrase: str = "Hey Addy",
        detect_after_n_chunks: int = 1,
        simulated_confidence: float = 0.95,
        simulated_remaining_audio: AudioData | None = None,
        simulate_error: Exception | None = None,
        is_available: bool = True,
        config: WakeWordConfig | None = None,
    ) -> None:
        self._phrase = phrase
        self._detect_after_n_chunks = detect_after_n_chunks
        self._simulated_confidence = simulated_confidence
        self._simulated_remaining_audio = simulated_remaining_audio
        self._simulate_error = simulate_error
        self._is_available = is_available
        self._config = config or WakeWordConfig(phrase=phrase)

        self._state: WakeWordState = WakeWordState.IDLE
        self._recorded_chunks: list[AudioData] = []
        self._detect_calls: int = 0
        self._detections_count: int = 0

    @property
    def is_available(self) -> bool:
        """True if the mock detector is configured as available."""
        return self._is_available

    @property
    def state(self) -> WakeWordState:
        """Current lifecycle state."""
        return self._state

    @property
    def phrase(self) -> str:
        """Configured wake phrase."""
        return self._phrase

    @property
    def recorded_chunks(self) -> list[AudioData]:
        """List of audio chunks received by detect()."""
        return self._recorded_chunks

    @property
    def detect_calls(self) -> int:
        """Total number of detect() calls executed."""
        return self._detect_calls

    @property
    def detections_count(self) -> int:
        """Total number of positive wake detections emitted."""
        return self._detections_count

    async def start(self) -> None:
        """Start listening."""
        if self._simulate_error is not None:
            self._state = WakeWordState.ERROR
            raise self._simulate_error

        self._detect_calls = 0
        self._state = WakeWordState.LISTENING

    async def stop(self) -> None:
        """Stop listening."""
        self._state = WakeWordState.STOPPED

    async def cancel(self) -> None:
        """Cancel listening and reset state."""
        self._state = WakeWordState.IDLE

    async def detect(self, audio: AudioData) -> WakeDetectionResult:
        """Evaluate an audio chunk for the wake word."""
        if self._simulate_error is not None:
            self._state = WakeWordState.ERROR
            raise self._simulate_error

        self._recorded_chunks.append(audio)
        self._detect_calls += 1

        if (
            self._detect_after_n_chunks > 0
            and self._detect_calls >= self._detect_after_n_chunks
        ):
            self._state = WakeWordState.DETECTED
            self._detections_count += 1
            return WakeDetectionResult(
                detected=True,
                phrase=self._phrase,
                confidence=self._simulated_confidence,
                timestamp=time.time(),
                audio_offset_ms=float(len(self._recorded_chunks) * 80),
                remaining_audio=self._simulated_remaining_audio,
                metadata={"mock": True, "call_count": self._detect_calls},
            )

        self._state = WakeWordState.LISTENING
        return WakeDetectionResult(
            detected=False,
            phrase=self._phrase,
            confidence=0.0,
            timestamp=time.time(),
            metadata={"mock": True, "call_count": self._detect_calls},
        )

    def reset(self) -> None:
        """Reset internal counters and chunks."""
        self._recorded_chunks.clear()
        self._detect_calls = 0
        self._detections_count = 0
        self._state = WakeWordState.IDLE

    def close(self) -> None:
        """Synchronously release resources."""
        self.reset()
        self._state = WakeWordState.STOPPED


# Verify protocol conformance at module import
assert isinstance(MockWakeWordDetector(), WakeWordDetector)

