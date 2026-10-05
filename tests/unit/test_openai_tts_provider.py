"""Unit tests for OpenAITTSProvider."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import openai
import pytest

from src.voice.interfaces.exceptions import (
    TTSAuthenticationError,
    TTSProviderError,
    TTSRateLimitError,
    TTSTimeoutError,
)
from src.voice.interfaces.tts import TTSProvider
from src.voice.tts.openai_tts_provider import OpenAITTSProvider


class TestOpenAITTSProvider:
    """Tests for OpenAITTSProvider."""

    def test_satisfies_protocol(self) -> None:
        mock_client = MagicMock()
        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)
        assert isinstance(provider, TTSProvider)
        assert provider.provider_name == "openai-tts"
        assert provider.voice_name == "alloy"

    def test_missing_api_key_raises_auth_error(self) -> None:
        with pytest.raises(TTSAuthenticationError):
            OpenAITTSProvider(api_key="")

    async def test_synthesize_empty_text_raises_error(self) -> None:
        mock_client = MagicMock()
        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)

        with pytest.raises(ValueError):
            await provider.synthesize("")

        with pytest.raises(ValueError):
            await provider.synthesize("   ")

    async def test_synthesize_success(self) -> None:
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.aread = AsyncMock(return_value=b"RIFFsynthwavbytes")
        mock_client.audio.speech.create = AsyncMock(return_value=mock_response)

        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)
        result = await provider.synthesize("Hello world")

        assert result.audio_data.content == b"RIFFsynthwavbytes"
        assert result.audio_data.format == "wav"
        assert result.content_type == "audio/wav"

        mock_client.audio.speech.create.assert_awaited_once()
        call_kwargs = mock_client.audio.speech.create.call_args.kwargs
        assert call_kwargs["input"] == "Hello world"
        assert call_kwargs["model"] == "tts-1"
        assert call_kwargs["voice"] == "alloy"

    async def test_synthesize_authentication_error(self) -> None:
        mock_client = MagicMock()
        err = openai.AuthenticationError(
            message="Invalid API key",
            response=MagicMock(status_code=401),
            body=None,
        )
        mock_client.audio.speech.create = AsyncMock(side_effect=err)

        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)

        with pytest.raises(TTSAuthenticationError) as exc_info:
            await provider.synthesize("Test")
        assert exc_info.value.status_code == 401

    async def test_synthesize_rate_limit_error(self) -> None:
        mock_client = MagicMock()
        err = openai.RateLimitError(
            message="Quota exceeded",
            response=MagicMock(status_code=429),
            body=None,
        )
        mock_client.audio.speech.create = AsyncMock(side_effect=err)

        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)

        with pytest.raises(TTSRateLimitError) as exc_info:
            await provider.synthesize("Test")
        assert exc_info.value.status_code == 429

    async def test_synthesize_timeout_error(self) -> None:
        mock_client = MagicMock()
        err = openai.APITimeoutError(request=MagicMock())
        mock_client.audio.speech.create = AsyncMock(side_effect=err)

        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)

        with pytest.raises(TTSTimeoutError):
            await provider.synthesize("Test")

    async def test_synthesize_api_error(self) -> None:
        mock_client = MagicMock()
        err = openai.APIError(message="Server error", request=MagicMock(), body=None)
        mock_client.audio.speech.create = AsyncMock(side_effect=err)

        provider = OpenAITTSProvider(api_key="sk-test", client=mock_client)

        with pytest.raises(TTSProviderError):
            await provider.synthesize("Test")
