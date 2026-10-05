"""Unit tests for AudioPlayer."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.voice.audio.player import AudioPlayer
from src.voice.interfaces.exceptions import AudioDeviceError
from src.voice.interfaces.models import AudioData


class TestAudioPlayer:
    """Tests for AudioPlayer."""

    async def test_play_empty_audio_is_noop(self) -> None:
        player = AudioPlayer()
        empty_audio = AudioData(content=b"", format="wav")
        with patch("sounddevice.play") as mock_play:
            await player.play(empty_audio)
        mock_play.assert_not_called()

    async def test_play_valid_wav_audio(self) -> None:
        player = AudioPlayer()
        audio = AudioData.from_pcm(pcm_bytes=b"\x00\x00" * 1000, sample_rate=16000)

        with patch("sounddevice.play") as mock_play, patch("sounddevice.wait"):
            await player.play(audio)

        mock_play.assert_called_once()

    async def test_play_hardware_failure_raises_device_error(self) -> None:
        player = AudioPlayer()
        audio = AudioData.from_pcm(pcm_bytes=b"\x00\x00" * 1000, sample_rate=16000)

        with patch("sounddevice.play", side_effect=RuntimeError("Speaker device error")):
            with pytest.raises(AudioDeviceError):
                await player.play(audio)
