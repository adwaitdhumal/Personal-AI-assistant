"""Unit tests for AudioDeviceManager."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.voice.audio.device_manager import AudioDeviceInfo, AudioDeviceManager
from src.voice.interfaces.exceptions import AudioDeviceError


class TestAudioDeviceManager:
    """Tests for AudioDeviceManager."""

    def test_list_devices(self) -> None:
        mock_devices = [
            {
                "name": "Built-in Microphone",
                "max_input_channels": 2,
                "max_output_channels": 0,
                "default_samplerate": 44100.0,
            },
            {
                "name": "Built-in Speakers",
                "max_input_channels": 0,
                "max_output_channels": 2,
                "default_samplerate": 48000.0,
            },
        ]

        with patch("sounddevice.query_devices", return_value=mock_devices):
            manager = AudioDeviceManager()
            devices = manager.list_devices()

        assert len(devices) == 2
        assert devices[0].name == "Built-in Microphone"
        assert devices[0].is_input is True
        assert devices[0].is_output is False
        assert devices[1].name == "Built-in Speakers"
        assert devices[1].is_input is False
        assert devices[1].is_output is True

    def test_list_input_and_output_devices(self) -> None:
        mock_devices = [
            {"name": "Mic", "max_input_channels": 1, "max_output_channels": 0, "default_samplerate": 16000.0},
            {"name": "Spk", "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 44100.0},
        ]

        with patch("sounddevice.query_devices", return_value=mock_devices):
            manager = AudioDeviceManager()
            inputs = manager.list_input_devices()
            outputs = manager.list_output_devices()

        assert len(inputs) == 1
        assert inputs[0].name == "Mic"
        assert len(outputs) == 1
        assert outputs[0].name == "Spk"

    def test_query_devices_failure_raises_audio_device_error(self) -> None:
        with patch("sounddevice.query_devices", side_effect=RuntimeError("PortAudio init error")):
            manager = AudioDeviceManager()
            with pytest.raises(AudioDeviceError):
                manager.list_devices()
