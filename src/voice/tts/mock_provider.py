"""Mock Text-to-Speech provider for testing."""

from __future__ import annotations

from src.voice.interfaces.models import AudioData, TTSResponse


class MockTTSProvider:
    """Mock TTS provider returning synthetic AudioData."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self.call_count = 0
        self.last_text: str = ""

    @property
    def provider_name(self) -> str:
        return "mock-tts"

    async def synthesize(
        self,
        text: str,
        **kwargs: object,
    ) -> TTSResponse:
        if not text or not text.strip():
            raise ValueError("Text to synthesize cannot be empty or whitespace.")

        self.call_count += 1
        self.last_text = text

        # Generate 0.5s of silent PCM audio for testing
        duration = 0.5
        total_samples = int(self.sample_rate * duration)
        pcm_bytes = b"\x00\x00" * total_samples

        audio = AudioData.from_pcm(
            pcm_bytes=pcm_bytes,
            sample_rate=self.sample_rate,
            channels=1,
            sample_width=2,
        )

        return TTSResponse(
            audio_data=audio,
            content_type="audio/wav",
            duration=duration,
        )
