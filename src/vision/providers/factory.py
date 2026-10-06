"""Vision provider factory (M7).

Constructs the configured VisionProvider instance based on layered configuration.
"""

from __future__ import annotations

from src.config.settings import VisionSettings, get_settings
from src.vision.exceptions import VisionProviderConfigurationError
from src.vision.protocols import VisionProvider
from src.vision.providers.mock import MockVisionProvider
from src.vision.providers.openai import OpenAIVisionProvider


def create_vision_provider(
    settings: VisionSettings | None = None,
) -> VisionProvider:
    """Create and return a configured VisionProvider.

    Args:
        settings: Optional VisionSettings override. If omitted, uses app settings.

    Returns:
        Instance conforming to the VisionProvider protocol.

    Raises:
        VisionProviderConfigurationError: If provider name is unsupported or configuration invalid.
    """
    if settings is None:
        app_settings = get_settings()
        settings = app_settings.vision
        llm_api_key = app_settings.llm.api_key
    else:
        llm_api_key = ""

    provider_name = (settings.provider or "mock").strip().lower()

    if provider_name == "mock":
        return MockVisionProvider()

    elif provider_name == "openai":
        api_key = settings.api_key or llm_api_key
        return OpenAIVisionProvider(
            api_key=api_key,
            model=settings.model,
            base_url=settings.base_url,
            timeout=settings.timeout,
            detail=settings.detail,
        )

    else:
        raise VisionProviderConfigurationError(
            f"Unsupported vision provider '{provider_name}'. Supported providers: 'mock', 'openai'.",
            provider=provider_name,
        )

