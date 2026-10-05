"""Audio hardware device manager.

Discovers and validates input (microphone) and output (speaker) devices.
Decouples device queries from the higher-level voice assistant.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from src.voice.interfaces.exceptions import AudioDeviceError


class AudioDeviceInfo(BaseModel):
    """Metadata describing an audio device."""

    id: int
    name: str
    max_input_channels: int
    max_output_channels: int
    default_sample_rate: float
    is_input: bool
    is_output: bool


class AudioDeviceManager:
    """Manages audio hardware device discovery and inspection."""

    def __init__(self) -> None:
        pass

    def list_devices(self) -> list[AudioDeviceInfo]:
        """Enumerate all available audio devices on the host system."""
        try:
            import sounddevice as sd

            devices = sd.query_devices()
        except Exception as e:
            raise AudioDeviceError(f"Failed to query audio devices: {e}") from e

        results: list[AudioDeviceInfo] = []
        for idx, dev in enumerate(devices):
            max_in = int(dev.get("max_input_channels", 0))
            max_out = int(dev.get("max_output_channels", 0))
            results.append(
                AudioDeviceInfo(
                    id=idx,
                    name=str(dev.get("name", f"Device {idx}")),
                    max_input_channels=max_in,
                    max_output_channels=max_out,
                    default_sample_rate=float(dev.get("default_samplerate", 44100.0)),
                    is_input=max_in > 0,
                    is_output=max_out > 0,
                )
            )
        return results

    def list_input_devices(self) -> list[AudioDeviceInfo]:
        """Enumerate available microphone/input devices."""
        return [d for d in self.list_devices() if d.is_input]

    def list_output_devices(self) -> list[AudioDeviceInfo]:
        """Enumerate available speaker/output devices."""
        return [d for d in self.list_devices() if d.is_output]

    def get_default_input_device(self) -> AudioDeviceInfo | None:
        """Return the system default input device, or None if unavailable."""
        try:
            import sounddevice as sd

            default_idx = sd.default.device[0]
            if default_idx is not None and default_idx >= 0:
                dev = sd.query_devices(default_idx)
                return AudioDeviceInfo(
                    id=int(default_idx),
                    name=str(dev.get("name", "Default Input")),
                    max_input_channels=int(dev.get("max_input_channels", 0)),
                    max_output_channels=int(dev.get("max_output_channels", 0)),
                    default_sample_rate=float(dev.get("default_samplerate", 44100.0)),
                    is_input=True,
                    is_output=int(dev.get("max_output_channels", 0)) > 0,
                )
        except Exception:
            pass

        inputs = self.list_input_devices()
        return inputs[0] if inputs else None

    def get_default_output_device(self) -> AudioDeviceInfo | None:
        """Return the system default output device, or None if unavailable."""
        try:
            import sounddevice as sd

            default_idx = sd.default.device[1]
            if default_idx is not None and default_idx >= 0:
                dev = sd.query_devices(default_idx)
                return AudioDeviceInfo(
                    id=int(default_idx),
                    name=str(dev.get("name", "Default Output")),
                    max_input_channels=int(dev.get("max_input_channels", 0)),
                    max_output_channels=int(dev.get("max_output_channels", 0)),
                    default_sample_rate=float(dev.get("default_samplerate", 44100.0)),
                    is_input=int(dev.get("max_input_channels", 0)) > 0,
                    is_output=True,
                )
        except Exception:
            pass

        outputs = self.list_output_devices()
        return outputs[0] if outputs else None
