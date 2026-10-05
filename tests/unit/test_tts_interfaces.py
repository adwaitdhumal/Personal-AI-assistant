"""Unit tests verifying TTSProvider protocol satisfaction."""

from __future__ import annotations

import pytest

from src.voice.interfaces.models import AudioData, TTSResponse
from src.voice.interfaces.tts import TTSProvider
from src.voice.tts.mock_provider import MockTTSProvider


class ConformingTTS:
    @property
    def provider_name(self) -> str:
        return "conforming-tts"

    async def synthesize(self, text: str, **kwargs: object) -> TTSResponse:
        return TTSResponse(audio_data=AudioData(content=b"", format="wav"))


class NonConformingTTS:
    pass


class TestTTSProtocol:
    """Tests for the TTSProvider protocol."""

    def test_mock_satisfies_protocol(self) -> None:
        provider = MockTTSProvider()
        assert isinstance(provider, TTSProvider)
        assert provider.provider_name == "mock-tts"

    def test_conforming_class_satisfies_protocol(self) -> None:
        assert isinstance(ConformingTTS(), TTSProvider)

    def test_non_conforming_class_rejected(self) -> None:
        assert not isinstance(NonConformingTTS(), TTSProvider)
