"""Mock Speech-to-Text provider for testing and offline environments."""

from __future__ import annotations

from src.voice.interfaces.exceptions import EmptyAudioError
from src.voice.interfaces.models import AudioData, STTResponse


class MockSTTProvider:
    """Mock STT provider returning deterministic transcriptions."""

    def __init__(self, transcription: str = "Mock transcription of user speech") -> None:
        self.transcription = transcription
        self.call_count = 0

    @property
    def provider_name(self) -> str:
        return "mock-stt"

    async def transcribe(
        self,
        audio: AudioData,
        **kwargs: object,
    ) -> STTResponse:
        if audio.is_empty:
            raise EmptyAudioError("Cannot transcribe empty audio buffer.")

        self.call_count += 1
        return STTResponse(
            text=self.transcription,
            duration=audio.duration_seconds,
            confidence=0.99,
        )
