"""Unit tests for voice exception hierarchy."""

from __future__ import annotations

import pytest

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
)


class TestVoiceExceptions:
    """Tests verifying inheritance and attributes of voice domain exceptions."""

    def test_audio_exceptions(self) -> None:
        err = AudioError("Generic audio issue")
        assert isinstance(err, Exception)

        dev_err = AudioDeviceError("Microphone not found")
        assert isinstance(dev_err, AudioError)

        empty_err = EmptyAudioError("Zero bytes recorded")
        assert isinstance(empty_err, AudioError)

    def test_stt_exceptions(self) -> None:
        base_err = STTError("STT generic")
        assert isinstance(base_err, Exception)

        prov_err = STTProviderError("STT failed", provider="whisper", status_code=500)
        assert isinstance(prov_err, STTError)
        assert prov_err.provider == "whisper"
        assert prov_err.status_code == 500

        auth_err = STTAuthenticationError("Invalid API key", provider="whisper", status_code=401)
        assert isinstance(auth_err, STTProviderError)

        rate_err = STTRateLimitError("Too many audio requests", provider="whisper", status_code=429)
        assert isinstance(rate_err, STTProviderError)

        timeout_err = STTTimeoutError("Transcription took too long", provider="whisper")
        assert isinstance(timeout_err, STTProviderError)

    def test_tts_exceptions(self) -> None:
        base_err = TTSError("TTS generic")
        assert isinstance(base_err, Exception)

        prov_err = TTSProviderError("TTS failed", provider="openai-tts", status_code=502)
        assert isinstance(prov_err, TTSError)
        assert prov_err.provider == "openai-tts"
        assert prov_err.status_code == 502

        auth_err = TTSAuthenticationError("TTS Auth failed", provider="openai-tts", status_code=401)
        assert isinstance(auth_err, TTSProviderError)

        rate_err = TTSRateLimitError("TTS quota exceeded", provider="openai-tts", status_code=429)
        assert isinstance(rate_err, TTSProviderError)

        timeout_err = TTSTimeoutError("TTS synthesis timed out", provider="openai-tts")
        assert isinstance(timeout_err, TTSProviderError)
