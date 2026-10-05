"""Unit tests for create_stt_provider factory."""

from __future__ import annotations

import pytest

from src.config.settings import STTSettings
from src.voice.interfaces.stt import STTProvider
from src.voice.stt.factory import create_stt_provider
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.stt.whisper_provider import OpenAIWhisperSTTProvider


class TestSTTFactory:
    """Tests for create_stt_provider."""

    def test_create_whisper_provider(self) -> None:
        settings = STTSettings(provider="whisper", api_key="sk-test", model="whisper-1")
        provider = create_stt_provider(settings)
        assert isinstance(provider, STTProvider)
        assert isinstance(provider, OpenAIWhisperSTTProvider)

    def test_create_mock_provider(self) -> None:
        settings = STTSettings(provider="mock")
        provider = create_stt_provider(settings)
        assert isinstance(provider, MockSTTProvider)

    def test_unsupported_provider_raises_value_error(self) -> None:
        settings = STTSettings(provider="unknown-stt")
        with pytest.raises(ValueError):
            create_stt_provider(settings)
