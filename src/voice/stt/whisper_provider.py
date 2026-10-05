"""OpenAI Whisper Speech-to-Text provider.

Transcribes in-memory AudioData using the OpenAI Whisper audio API
or any compatible endpoint (e.g. Faster-Whisper server, LocalAI) via base_url.
"""

from __future__ import annotations

import io
from typing import Any

import openai
from openai import AsyncOpenAI

from src.voice.interfaces.exceptions import (
    EmptyAudioError,
    STTAuthenticationError,
    STTProviderError,
    STTRateLimitError,
    STTTimeoutError,
)
from src.voice.interfaces.models import AudioData, STTResponse


class OpenAIWhisperSTTProvider:
    """STTProvider implementing OpenAI Whisper transcription."""

    def __init__(
        self,
        api_key: str = "",
        model: str = "whisper-1",
        base_url: str | None = None,
        timeout: float = 30.0,
        language: str | None = None,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._model = model or "whisper-1"
        self._timeout = timeout
        self._language = language
        self._base_url = base_url

        if client is not None:
            self._client = client
        else:
            if not api_key or not api_key.strip():
                raise STTAuthenticationError(
                    "API key is required for Whisper STT provider.",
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
        return "openai-whisper"

    async def transcribe(
        self,
        audio: AudioData,
        **kwargs: object,
    ) -> STTResponse:
        """Transcribe in-memory AudioData into text."""
        if audio.is_empty:
            raise EmptyAudioError("Cannot transcribe empty audio buffer.")

        # Prepare in-memory file tuple for the multipart upload
        file_name = f"audio.{audio.format}"
        file_tuple = (file_name, io.BytesIO(audio.content), f"audio/{audio.format}")

        request_params: dict[str, Any] = {
            "model": kwargs.pop("model", self._model),
            "file": file_tuple,
            **kwargs,
        }
        if self._language and "language" not in request_params:
            request_params["language"] = self._language

        try:
            response = await self._client.audio.transcriptions.create(**request_params)
        except openai.AuthenticationError as e:
            raise STTAuthenticationError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 401),
            ) from e
        except openai.RateLimitError as e:
            raise STTRateLimitError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", 429),
            ) from e
        except openai.APITimeoutError as e:
            raise STTTimeoutError(str(e), provider=self.provider_name) from e
        except openai.APIConnectionError as e:
            raise STTProviderError(
                f"Connection error: {e}",
                provider=self.provider_name,
            ) from e
        except openai.APIError as e:
            raise STTProviderError(
                str(e),
                provider=self.provider_name,
                status_code=getattr(e, "status_code", None),
            ) from e
        except Exception as e:
            raise STTProviderError(
                f"Unexpected error in {self.provider_name}: {e}",
                provider=self.provider_name,
            ) from e

        text = getattr(response, "text", "") or ""
        return STTResponse(
            text=text.strip(),
            duration=audio.duration_seconds,
        )
