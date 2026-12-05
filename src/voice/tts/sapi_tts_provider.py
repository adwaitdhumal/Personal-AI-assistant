"""Windows SAPI (System.Speech) Text-to-Speech provider.

Synthesizes speech locally on Windows using the operating system's built-in
speech synthesis engine. Requires zero network access and zero external API keys.
"""

from __future__ import annotations

import asyncio
import base64
import subprocess

from src.voice.interfaces.exceptions import TTSProviderError
from src.voice.interfaces.models import AudioData, TTSResponse


class WindowsSapiTTSProvider:
    """Local, offline TTSProvider leveraging Windows built-in speech synthesis."""

    def __init__(self, voice_name: str | None = None) -> None:
        self._voice_name = voice_name

    @property
    def provider_name(self) -> str:
        """Identifier for this provider."""
        return "windows-sapi"

    async def synthesize(
        self,
        text: str,
        **kwargs: object,
    ) -> TTSResponse:
        """Synthesize text into WAV AudioData using Windows SAPI."""
        if not text or not text.strip():
            raise ValueError("Text to synthesize cannot be empty or whitespace.")

        clean_text = text.strip()

        # Encode speech text as Base64 UTF-8 to prevent quote interpolation,
        # backslash escaping, and shell interpretation issues in PowerShell.
        b64_text = base64.b64encode(clean_text.encode("utf-8")).decode("ascii")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$ms = New-Object System.IO.MemoryStream; "
            "$synth.SetOutputToWaveStream($ms); "
            f"$text = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{b64_text}')); "
            "$synth.Speak($text); "
            "[System.Convert]::ToBase64String($ms.ToArray())"
        )

        try:
            # Run PowerShell in an async thread pool executor
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                None,
                lambda: subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30.0,
                ),
            )
        except subprocess.TimeoutExpired as e:
            raise TTSProviderError("Windows SAPI synthesis timed out.", provider=self.provider_name) from e
        except Exception as e:
            raise TTSProviderError(f"Windows SAPI synthesis failed: {e}", provider=self.provider_name) from e

        if result.returncode != 0:
            raise TTSProviderError(
                f"Windows SAPI error: {result.stderr.strip()}",
                provider=self.provider_name,
            )

        # Extract base64 payload from output lines (filter out any CLIXML progress lines)
        b64_lines = [
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip() and not line.startswith(("<", "#", "Preparing"))
        ]
        if not b64_lines:
            raise TTSProviderError("Windows SAPI produced no audio output.", provider=self.provider_name)

        try:
            audio_bytes = base64.b64decode("".join(b64_lines))
        except Exception as e:
            raise TTSProviderError(f"Failed to decode SAPI audio output: {e}", provider=self.provider_name) from e

        audio = AudioData(
            content=audio_bytes,
            format="wav",
            sample_rate=22050,
            channels=1,
            sample_width=2,
        )

        return TTSResponse(
            audio_data=audio,
            content_type="audio/wav",
            duration=audio.duration_seconds,
        )
