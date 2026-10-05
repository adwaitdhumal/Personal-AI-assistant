"""Speech-to-Text provider protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.voice.interfaces.models import AudioData, STTResponse


@runtime_checkable
class STTProvider(Protocol):
    """Protocol that every Speech-to-Text provider must satisfy."""

    @property
    def provider_name(self) -> str:
        """Identifier for this STT provider."""
        ...

    async def transcribe(
        self,
        audio: AudioData,
        **kwargs: object,
    ) -> STTResponse:
        """Transcribe an AudioData object into text.

        Args:
            audio: In-memory audio payload with format and sampling metadata.
            **kwargs: Optional provider-specific overrides (language, prompt, temperature).

        Returns:
            An STTResponse containing the transcribed text and metadata.

        Raises:
            STTAuthenticationError: If API credentials fail.
            STTRateLimitError: If service quotas are exceeded.
            STTTimeoutError: If the request exceeds timeout threshold.
            STTProviderError: On any other provider failure.
        """
        ...
