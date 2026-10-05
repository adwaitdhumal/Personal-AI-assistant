"""Unit tests for WindowsSapiTTSProvider."""

from __future__ import annotations

import base64
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from src.voice.interfaces.exceptions import TTSProviderError
from src.voice.interfaces.tts import TTSProvider
from src.voice.tts.sapi_tts_provider import WindowsSapiTTSProvider


class TestWindowsSapiTTSProvider:
    """Tests for WindowsSapiTTSProvider."""

    def test_satisfies_protocol(self) -> None:
        provider = WindowsSapiTTSProvider()
        assert isinstance(provider, TTSProvider)
        assert provider.provider_name == "windows-sapi"

    async def test_empty_text_raises_value_error(self) -> None:
        provider = WindowsSapiTTSProvider()
        with pytest.raises(ValueError):
            await provider.synthesize("")

    async def test_synthesize_with_mocked_subprocess(self) -> None:
        provider = WindowsSapiTTSProvider()
        fake_wav = b"RIFFfakebytes"
        fake_b64 = base64.b64encode(fake_wav).decode("ascii")

        mock_completed = MagicMock()
        mock_completed.returncode = 0
        mock_completed.stdout = f"#< CLIXML\n{fake_b64}\n"
        mock_completed.stderr = ""

        with patch("subprocess.run", return_value=mock_completed):
            result = await provider.synthesize("Hello")

        assert result.audio_data.content == fake_wav
        assert result.audio_data.format == "wav"
        assert result.content_type == "audio/wav"

    async def test_subprocess_error_raises_tts_provider_error(self) -> None:
        provider = WindowsSapiTTSProvider()

        mock_completed = MagicMock()
        mock_completed.returncode = 1
        mock_completed.stdout = ""
        mock_completed.stderr = "PowerShell execution failure"

        with patch("subprocess.run", return_value=mock_completed):
            with pytest.raises(TTSProviderError) as exc_info:
                await provider.synthesize("Hello")
        assert "Windows SAPI error" in str(exc_info.value)
