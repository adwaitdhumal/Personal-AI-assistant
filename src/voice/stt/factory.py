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

    if provider_name in ("openai", "whisper", "openai-whisper"):
        return OpenAIWhisperSTTProvider(
            api_key=settings.api_key,
            model=settings.model or "whisper-1",
            base_url=settings.base_url,
            timeout=settings.timeout,
            language=settings.language,
        )

    if provider_name == "mock":
        return MockSTTProvider()

    raise ValueError(
        f"Unsupported or unconfigured STT provider: '{settings.provider}'. "
        "Supported providers in M2: 'openai', 'whisper', 'mock'."
    )
