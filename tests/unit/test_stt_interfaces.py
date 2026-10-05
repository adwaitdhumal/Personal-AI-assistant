"""Unit tests verifying STTProvider protocol satisfaction."""

from __future__ import annotations

import pytest

from src.voice.interfaces.models import AudioData, STTResponse
from src.voice.interfaces.stt import STTProvider
from src.voice.stt.mock_provider import MockSTTProvider


class ConformingSTT:
    @property
    def provider_name(self) -> str:
        return "conforming-stt"

    async def transcribe(self, audio: AudioData, **kwargs: object) -> STTResponse:
        return STTResponse(text="test")


class NonConformingSTT:
    pass


class TestSTTProtocol:
    """Tests for the STTProvider protocol."""

    def test_mock_satisfies_protocol(self) -> None:
        provider = MockSTTProvider()
        assert isinstance(provider, STTProvider)
        assert provider.provider_name == "mock-stt"

    def test_conforming_class_satisfies_protocol(self) -> None:
        assert isinstance(ConformingSTT(), STTProvider)

    def test_non_conforming_class_rejected(self) -> None:
        assert not isinstance(NonConformingSTT(), STTProvider)
