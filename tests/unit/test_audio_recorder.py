"""Unit tests for AudioRecorder."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.voice.audio.recorder import AudioRecorder
from src.voice.interfaces.exceptions import AudioDeviceError, EmptyAudioError


class TestAudioRecorder:
    """Tests for AudioRecorder."""

    def test_invalid_duration_raises_value_error(self) -> None:
        recorder = AudioRecorder()
        with pytest.raises(ValueError):
            import asyncio

            asyncio.run(recorder.record(duration=-1.0))

    async def test_record_success_returns_audio_data(self) -> None:
        recorder = AudioRecorder(sample_rate=16000, channels=1)
        mock_pcm_array = np.zeros(16000, dtype=np.int16)

        with patch("sounddevice.rec", return_value=mock_pcm_array) as mock_rec, patch("sounddevice.wait"):
            audio = await recorder.record(duration=1.0)

        assert audio.is_empty is False
        assert audio.format == "wav"
        assert audio.sample_rate == 16000
        mock_rec.assert_called_once()

    async def test_record_hardware_failure_raises_device_error(self) -> None:
        recorder = AudioRecorder()
        with patch("sounddevice.rec", side_effect=RuntimeError("Mic open error")):
            with pytest.raises(AudioDeviceError):
                await recorder.record(duration=1.0)
