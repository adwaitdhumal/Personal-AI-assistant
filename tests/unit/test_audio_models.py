"""Unit tests for AudioData, STTResponse, and TTSResponse models."""

from __future__ import annotations

import io
import wave

import pytest

from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse


class TestAudioData:
    """Tests for AudioData model."""

    def test_empty_audio(self) -> None:
        audio = AudioData(content=b"", format="wav")
        assert audio.is_empty is True
        assert audio.size_bytes == 0
        assert audio.duration_seconds == 0.0

    def test_from_pcm_creates_valid_wav(self) -> None:
        # 16000 samples of 16-bit PCM (1 second at 16kHz, 1 channel) = 32000 bytes
        raw_pcm = b"\x00\x00" * 16000
        audio = AudioData.from_pcm(
            pcm_bytes=raw_pcm,
            sample_rate=16000,
            channels=1,
            sample_width=2,
        )

        assert audio.is_empty is False
        assert audio.format == "wav"
        assert audio.sample_rate == 16000
        assert audio.channels == 1
        assert audio.sample_width == 2
        assert audio.size_bytes == 32044  # 32000 pcm + 44 byte WAV header
        assert abs(audio.duration_seconds - 1.0) < 0.01

        # Verify WAV header parseability with stdlib wave module
        with wave.open(io.BytesIO(audio.content), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 16000
            assert wf.getnframes() == 16000

    def test_raw_format_duration(self) -> None:
        raw_pcm = b"\x01\x00" * 8000
        audio = AudioData(
            content=raw_pcm,
            format="raw",
            sample_rate=16000,
            channels=1,
            sample_width=2,
        )
        assert abs(audio.duration_seconds - 0.5) < 0.01


class TestVoiceResponses:
    """Tests for STTResponse and TTSResponse models."""

    def test_stt_response_fields(self) -> None:
        resp = STTResponse(text="Hello world", language="en", confidence=0.98, duration=1.5)
        assert resp.text == "Hello world"
        assert resp.language == "en"
        assert resp.confidence == 0.98
        assert resp.duration == 1.5

    def test_tts_response_fields(self) -> None:
        audio = AudioData(content=b"RIFF...", format="wav")
        resp = TTSResponse(audio_data=audio, content_type="audio/wav", duration=2.0)
        assert resp.audio_data is audio
        assert resp.content_type == "audio/wav"
        assert resp.duration == 2.0
