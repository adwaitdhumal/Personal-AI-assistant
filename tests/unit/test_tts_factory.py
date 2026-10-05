"""Unit tests for create_tts_provider factory."""

from __future__ import annotations

import pytest

from src.config.settings import TTSSettings
from src.voice.interfaces.tts import TTSProvider
from src.voice.tts.factory import create_tts_provider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.tts.openai_tts_provider import OpenAITTSProvider
from src.voice.tts.sapi_tts_provider import WindowsSapiTTSProvider


class TestTTSFactory:
    """Tests for create_tts_provider."""

    def test_create_openai_tts(self) -> None:
        settings = TTSSettings(provider="openai", api_key="sk-test", voice="alloy")
        provider = create_tts_provider(settings)
        assert isinstance(provider, TTSProvider)
        assert isinstance(provider, OpenAITTSProvider)

    def test_create_sapi_tts(self) -> None:
        settings = TTSSettings(provider="sapi")
        provider = create_tts_provider(settings)
        assert isinstance(provider, TTSProvider)
        assert isinstance(provider, WindowsSapiTTSProvider)

    def test_create_mock_tts(self) -> None:
        settings = TTSSettings(provider="mock")
        provider = create_tts_provider(settings)
        assert isinstance(provider, MockTTSProvider)

    def test_unsupported_provider_raises_value_error(self) -> None:
        settings = TTSSettings(provider="unknown-tts")
        with pytest.raises(ValueError):
            create_tts_provider(settings)
