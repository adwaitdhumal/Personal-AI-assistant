"""Text-to-Speech provider factory."""

from __future__ import annotations

from src.config.settings import TTSSettings
from src.voice.interfaces.tts import TTSProvider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.tts.openai_tts_provider import OpenAITTSProvider
from src.voice.tts.sapi_tts_provider import WindowsSapiTTSProvider


def create_tts_provider(settings: TTSSettings) -> TTSProvider:
    """Create a TTSProvider instance based on the provided configuration.

    Args:
        settings: TTSSettings configuration object.

    Returns:
        An instantiated object conforming to the TTSProvider protocol.

    Raises:
        ValueError: If the provider is unrecognized.
    """
    provider_name = (settings.provider or "").strip().lower()

    if provider_name in ("openai", "openai-tts"):
        return OpenAITTSProvider(
            api_key=settings.api_key,
            model=settings.model or "tts-1",
            voice=settings.voice or "alloy",
            base_url=settings.base_url,
            timeout=settings.timeout,
        )

    if provider_name in ("sapi", "windows", "windows-sapi", "local"):
        return WindowsSapiTTSProvider()

    import sys
    if not provider_name and sys.platform == "win32":
        return WindowsSapiTTSProvider()

    if provider_name == "mock":
        return MockTTSProvider()

    raise ValueError(
        f"Unsupported or unconfigured TTS provider: '{settings.provider}'. "
        "Supported providers in M2: 'openai', 'sapi', 'mock'."
    )
