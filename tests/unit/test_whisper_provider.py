"""Unit tests for OpenAIWhisperSTTProvider."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import openai
import pytest

from src.voice.interfaces.exceptions import (
    EmptyAudioError,
    STTAuthenticationError,
    STTProviderError,
    STTRateLimitError,
    STTTimeoutError,
)
from src.voice.interfaces.models import AudioData
from src.voice.interfaces.stt import STTProvider
from src.voice.stt.whisper_provider import OpenAIWhisperSTTProvider


class TestWhisperSTTProvider:
    """Tests for OpenAIWhisperSTTProvider."""

    def test_satisfies_protocol(self) -> None:
        mock_client = MagicMock()
        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        assert isinstance(provider, STTProvider)
        assert provider.provider_name == "openai-whisper"

    def test_missing_api_key_raises_auth_error(self) -> None:
        with pytest.raises(STTAuthenticationError):
            OpenAIWhisperSTTProvider(api_key="")

    async def test_transcribe_empty_audio_raises_error(self) -> None:
        mock_client = MagicMock()
        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        empty_audio = AudioData(content=b"", format="wav")

        with pytest.raises(EmptyAudioError):
            await provider.transcribe(empty_audio)

    async def test_transcribe_success(self) -> None:
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "Good morning assistant"
        mock_client.audio.transcriptions.create = AsyncMock(return_value=mock_resp)

        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        audio = AudioData(content=b"RIFFdummywavbytes", format="wav", sample_rate=16000)

        result = await provider.transcribe(audio)

        assert result.text == "Good morning assistant"
        mock_client.audio.transcriptions.create.assert_awaited_once()
        call_kwargs = mock_client.audio.transcriptions.create.call_args.kwargs
        assert call_kwargs["model"] == "whisper-1"
        assert "file" in call_kwargs

    async def test_transcribe_authentication_error(self) -> None:
        mock_client = MagicMock()
        err = openai.AuthenticationError(
            message="Invalid key",
            response=MagicMock(status_code=401),
            body=None,
        )
        mock_client.audio.transcriptions.create = AsyncMock(side_effect=err)

        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        audio = AudioData(content=b"RIFFbytes", format="wav")

        with pytest.raises(STTAuthenticationError) as exc_info:
            await provider.transcribe(audio)
        assert exc_info.value.status_code == 401

    async def test_transcribe_rate_limit_error(self) -> None:
        mock_client = MagicMock()
        err = openai.RateLimitError(
            message="Quota exceeded",
            response=MagicMock(status_code=429),
            body=None,
        )
        mock_client.audio.transcriptions.create = AsyncMock(side_effect=err)

        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        audio = AudioData(content=b"RIFFbytes", format="wav")

        with pytest.raises(STTRateLimitError) as exc_info:
            await provider.transcribe(audio)
        assert exc_info.value.status_code == 429

    async def test_transcribe_timeout_error(self) -> None:
        mock_client = MagicMock()
        err = openai.APITimeoutError(request=MagicMock())
        mock_client.audio.transcriptions.create = AsyncMock(side_effect=err)

        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        audio = AudioData(content=b"RIFFbytes", format="wav")

        with pytest.raises(STTTimeoutError):
            await provider.transcribe(audio)

    async def test_transcribe_generic_api_error(self) -> None:
        mock_client = MagicMock()
        err = openai.APIError(message="Service unavailable", request=MagicMock(), body=None)
        mock_client.audio.transcriptions.create = AsyncMock(side_effect=err)

        provider = OpenAIWhisperSTTProvider(api_key="sk-test", client=mock_client)
        audio = AudioData(content=b"RIFFbytes", format="wav")

        with pytest.raises(STTProviderError):
            await provider.transcribe(audio)
