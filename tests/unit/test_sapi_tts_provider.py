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

    async def test_sapi_script_does_not_speak_directly_to_audio_output(self) -> None:
        provider = WindowsSapiTTSProvider()
        fake_wav = b"RIFFfakebytes"
        fake_b64 = base64.b64encode(fake_wav).decode("ascii")

        mock_completed = MagicMock()
        mock_completed.returncode = 0
        mock_completed.stdout = fake_b64
        mock_completed.stderr = ""

        with patch("subprocess.run", return_value=mock_completed) as mock_run:
            await provider.synthesize("Single speak test")

        assert mock_run.called
        cmd_args = mock_run.call_args[0][0]
        script_text = cmd_args[-1]

        # Verify only one Speak call exists in the script (no duplicate direct speaker output)
        assert script_text.count("$synth.Speak(") == 1

        # Verify SetOutputToWaveStream occurs before Speak
        set_output_pos = script_text.find("$synth.SetOutputToWaveStream($ms)")
        speak_pos = script_text.find("$synth.Speak(")
        assert set_output_pos != -1
        assert speak_pos != -1
        assert set_output_pos < speak_pos

    async def test_sapi_script_uses_base64_decoding_for_input_text(self) -> None:
        provider = WindowsSapiTTSProvider()
        test_text = 'Hello "world"!\nLine 2 with $100 & accents: café.'
        fake_wav = b"RIFFfakebytes"
        fake_b64 = base64.b64encode(fake_wav).decode("ascii")

        mock_completed = MagicMock()
        mock_completed.returncode = 0
        mock_completed.stdout = fake_b64
        mock_completed.stderr = ""

        with patch("subprocess.run", return_value=mock_completed) as mock_run:
            await provider.synthesize(test_text)

        assert mock_run.called
        cmd_args = mock_run.call_args[0][0]
        script_text = cmd_args[-1]

        # Verify Base64 decoding logic is present in the PowerShell script
        assert "FromBase64String" in script_text
        assert "System.Text.Encoding]::UTF8.GetString" in script_text

        # Verify the expected Base64 payload is embedded without unescaped raw quotes or newlines
        expected_b64 = base64.b64encode(test_text.strip().encode("utf-8")).decode("ascii")
        assert expected_b64 in script_text
        assert f"FromBase64String('{expected_b64}')" in script_text
