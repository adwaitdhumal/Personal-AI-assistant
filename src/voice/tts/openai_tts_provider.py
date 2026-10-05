"""OpenAI Text-to-Speech provider.

Synthesizes speech using the OpenAI audio speech API or any OpenAI-compatible
endpoint via base_url.
"""

from __future__ import annotations

from typing import Any

import openai
from openai import AsyncOpenAI

from src.voice.interfaces.exceptions import (
    TTSAuthenticationError,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
)
from src.voice.interfaces.models import AudioData, TTSResponse


class OpenAITTSProvider:
    """TTSProvider implementing OpenAI neural speech synthesis."""

    def __init__(
        self,
        api_key: str = "",
        model: str = "tts-1",
        voice: str = "alloy",
        base_url: str | None = None,
        timeout: float = 30.0,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._model = model or "tts-1"
        self._voice = voice or "alloy"
        self._timeout = timeout
        self._base_url = base_url

        if client is not None:
            self._client = client
        else:
            if not api_key or not api_key.strip():
                raise TTSAuthenticationError(
                    "API key is required for OpenAI TTS provider.",
                    provider=self.provider_name,
                    status_code=401,
                )
            self._client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
            )

    @property
    def provider_name(self) -> str:
        """Identifier for this provider."""
        return "openai-tts"

    @property
    def voice_name(self) -> str:
        """Active voice identifier."""
        return self._voice

    async def synthesize(
        self,
        text: str,
        **kwargs: object,
    ) -> TTSResponse:
        """Synthesize text into speech AudioData."""
        if not text or not text.strip():
            raise ValueError("Text to synthesize cannot be empty or whitespace.")

        clean_text = text.strip()
        request_params: dict[str, Any] = {
            "model": kwargs.pop("model", self._model),
            "voice": kwargs.pop("voice", self._voice),
            "input": clean_text,
            "response_format": kwargs.pop("response_format", "wav"),
            **kwargs,
        }

        try:
            response = await self._client.audio.speech.create(**request_params)
            audio_bytes = await response.aread()
        except openai.AuthenticationError as e:
            raise TTSAuthenticationError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 401),
            ) from e
        except openai.RateLimitError as e:
            raise TTSRateLimitError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 429),
            ) from e
        except openai.APITimeoutError as e:
            raise TTSTimeoutError(str(e), provider=self.provider_name) from e
        except openai.APIConnectionError as e:
            raise TTSProviderError(
                f"Connection error: {e}",
                provider=self.provider_name,
            ) from e
        except openai.APIError as e:
            raise TTSProviderError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", None),
            ) from e
        except Exception as e:
            raise TTSProviderError(
                f"Unexpected error in {self.provider_name}: {e}",
                provider=self.provider_name,
            ) from e

        audio_format = str(request_params.get("response_format", "wav"))
        audio = AudioData(
            content=audio_bytes,
            format=audio_format,
            sample_rate=24000,
            channels=1,
            sample_width=2,
        )

        return TTSResponse(
            audio_data=audio,
            content_type=f"audio/{audio_format}",
            duration=audio.duration_seconds,
        )
