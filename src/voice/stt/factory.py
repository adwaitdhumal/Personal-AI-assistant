"""Speech-to-Text provider factory."""

from __future__ import annotations

from src.config.settings import STTSettings
from src.voice.interfaces.stt import STTProvider
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.stt.whisper_provider import OpenAIWhisperSTTProvider


def create_stt_provider(settings: STTSettings) -> STTProvider:
    """Create an STTProvider instance based on the provided settings.

    Args:
        settings: STTSettings configuration object.

    Returns:
        An instance conforming to the STTProvider protocol.

    Raises:
        ValueError: If the provider is unrecognized or unsupported.
    """
    provider_name = (settings.provider or "").strip().lower()

    if provider_name in ("faster-whisper", "faster_whisper", "local"):
        from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider

        # Map persisted or OpenAI model name 'whisper-1' to local default 'base'
        raw_model = (settings.model or "").strip()
        model_name = "base" if raw_model in ("", "whisper-1") else raw_model

        # Default unset/empty language to English ('en') to prevent multilingual
        # misclassification hallucinations while preserving explicit user overrides.
        raw_lang = (settings.language or "").strip()
        effective_lang = raw_lang if raw_lang else "en"

        return FasterWhisperSTTProvider(
            model=model_name,
            device=getattr(settings, "device", "cpu"),
            compute_type=getattr(settings, "compute_type", "int8"),
            language=effective_lang,
            timeout=settings.timeout,
        )

    if provider_name in ("openai", "whisper", "openai-whisper"):
        raw_lang = (settings.language or "").strip()
        effective_lang = raw_lang if raw_lang else "en"
        return OpenAIWhisperSTTProvider(
            api_key=settings.api_key,
            model=settings.model or "whisper-1",
            base_url=settings.base_url,
            timeout=settings.timeout,
            language=None if effective_lang == "auto" else effective_lang,
        )

    if provider_name == "mock":
        return MockSTTProvider()

    if not provider_name:
        raise ValueError(
            "Speech-to-text (STT) provider is not configured. "
            "Please configure an STT provider ('faster-whisper', 'whisper', 'mock') in Settings."
        )

    raise ValueError(
        f"Unsupported STT provider: '{settings.provider}'. "
        "Supported providers: 'faster-whisper', 'whisper', 'mock'."
    )
