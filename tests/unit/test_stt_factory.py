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

    def test_create_faster_whisper_provider(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", model="base")
        provider = create_stt_provider(settings)
        assert isinstance(provider, STTProvider)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider.model_name == "base"
        assert provider.provider_name == "faster-whisper"

    def test_create_faster_whisper_aliases(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        for alias in ("faster_whisper", "local"):
            settings = STTSettings(provider=alias)
            provider = create_stt_provider(settings)
            assert isinstance(provider, FasterWhisperSTTProvider)

    def test_faster_whisper_legacy_whisper1_fallback(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", model="whisper-1")
        provider = create_stt_provider(settings)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider.model_name == "base"

    def test_faster_whisper_empty_model_fallback(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", model="")
        provider = create_stt_provider(settings)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider.model_name == "base"

    def test_faster_whisper_custom_model_preserved(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", model="small.en")
        provider = create_stt_provider(settings)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider.model_name == "small.en"

    def test_faster_whisper_unset_language_defaults_to_en(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", language=None)
        provider = create_stt_provider(settings)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider._language == "en"

        settings_empty = STTSettings(provider="faster-whisper", language="")
        provider_empty = create_stt_provider(settings_empty)
        assert isinstance(provider_empty, FasterWhisperSTTProvider)
        assert provider_empty._language == "en"

    def test_faster_whisper_explicit_language_preserved(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", language="es")
        provider = create_stt_provider(settings)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider._language == "es"

    def test_faster_whisper_auto_language_preserved(self) -> None:
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        settings = STTSettings(provider="faster-whisper", language="auto")
        provider = create_stt_provider(settings)
        assert isinstance(provider, FasterWhisperSTTProvider)
        assert provider._language == "auto"

    def test_unconfigured_provider_raises_actionable_error(self) -> None:
        settings = STTSettings(provider="")
        with pytest.raises(ValueError, match="Speech-to-text.*is not configured"):
            create_stt_provider(settings)

    def test_unsupported_provider_raises_value_error(self) -> None:
        settings = STTSettings(provider="unknown-stt")
        with pytest.raises(ValueError, match="Unsupported STT provider"):
            create_stt_provider(settings)
