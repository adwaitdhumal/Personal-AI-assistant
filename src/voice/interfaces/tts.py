"""Text-to-Speech provider protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.voice.interfaces.models import TTSResponse


@runtime_checkable
class TTSProvider(Protocol):
    """Protocol that every Text-to-Speech provider must satisfy."""

    @property
    def provider_name(self) -> str:
        """Identifier for this TTS provider."""
        ...

    async def synthesize(
        self,
        text: str,
        **kwargs: object,
    ) -> TTSResponse:
        """Synthesize text into speech audio.

        Args:
            text: The text to be converted to speech.
            **kwargs: Optional provider-specific overrides (voice, speed, format).

        Returns:
            A TTSResponse containing synthesized AudioData and content-type.

        Raises:
            TTSAuthenticationError: If API credentials fail.
            TTSRateLimitError: If service quotas are exceeded.
            TTSTimeoutError: If the request exceeds timeout threshold.
            TTSProviderError: On any other provider failure.
        """
        ...
