"""Data models for audio, speech-to-text, and text-to-speech."""

from __future__ import annotations

import io
import wave
from typing import Literal

from pydantic import BaseModel, Field


class AudioData(BaseModel):
    """Encapsulates in-memory audio data and its encoding properties.

    Designed for clean decoupling: audio is passed as in-memory buffers
    without requiring permanent disk writes.
    """

    content: bytes
    format: str = "wav"  # wav, mp3, ogg, raw
    sample_rate: int = 16000
    channels: int = 1
    sample_width: int = 2  # 16-bit PCM = 2 bytes

    @property
    def is_empty(self) -> bool:
        """True if the audio buffer has zero length."""
        return len(self.content) == 0

    @property
    def size_bytes(self) -> int:
        """Size of audio payload in bytes."""
        return len(self.content)

    @property
    def duration_seconds(self) -> float:
        """Estimated audio duration in seconds based on PCM parameters."""
        if self.format.lower() == "wav" and len(self.content) > 44:
            # If standard WAV header is present, compute from data chunk
            pcm_bytes = len(self.content) - 44
        else:
            pcm_bytes = len(self.content)

        bytes_per_second = self.sample_rate * self.channels * self.sample_width
        if bytes_per_second == 0:
            return 0.0
        return max(0.0, pcm_bytes / bytes_per_second)

    @classmethod
    def from_pcm(
        cls,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        channels: int = 1,
        sample_width: int = 2,
    ) -> AudioData:
        """Create a WAV formatted AudioData instance from raw PCM bytes."""
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(channels)
            wav_file.setsampwidth(sample_width)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(pcm_bytes)

        return cls(
            content=buffer.getvalue(),
            format="wav",
            sample_rate=sample_rate,
            channels=channels,
            sample_width=sample_width,
        )


class STTResponse(BaseModel):
    """Result of transcribing audio to text."""

    text: str
    language: str | None = None
    confidence: float | None = None
    duration: float | None = None


class TTSResponse(BaseModel):
    """Result of synthesizing text to audio."""

    audio_data: AudioData
    content_type: str = "audio/wav"
    duration: float | None = None
