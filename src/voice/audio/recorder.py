"""Audio recorder for microphone capture.

Captures audio into in-memory AudioData objects without saving raw files to disk.
"""

from __future__ import annotations

import asyncio

from src.voice.interfaces.exceptions import AudioDeviceError, EmptyAudioError
from src.voice.interfaces.models import AudioData


class AudioRecorder:
    """Records microphone audio into in-memory AudioData."""

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        device: int | None = None,
        device_index: int | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.device = device if device is not None else device_index

    async def record(self, duration: float = 5.0) -> AudioData:
        """Record audio for a fixed duration in seconds.

        Args:
            duration: Recording duration in seconds.

        Returns:
            An in-memory AudioData object containing the recorded audio as WAV.

        Raises:
            AudioDeviceError: If the microphone device fails to open or record.
            EmptyAudioError: If zero bytes were captured.
        """
        if duration <= 0:
            raise ValueError("Recording duration must be greater than zero.")

        loop = asyncio.get_running_loop()

        def _do_record() -> bytes:
            try:
                import sounddevice as sd

                # Record 16-bit PCM integer samples (int16 = 2 bytes per sample)
                frames = int(duration * self.sample_rate)
                recording = sd.rec(
                    frames,
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="int16",
                    device=self.device,
                )
                sd.wait()
                return bytes(recording.tobytes())
            except Exception as e:
                raise AudioDeviceError(f"Microphone recording failed: {e}") from e

        raw_pcm = await loop.run_in_executor(None, _do_record)

        if not raw_pcm:
            raise EmptyAudioError("Recording produced zero audio bytes.")

        return AudioData.from_pcm(
            pcm_bytes=raw_pcm,
            sample_rate=self.sample_rate,
            channels=self.channels,
            sample_width=2,
        )

    async def record_chunk(self, duration: float = 0.1) -> AudioData:
        """Record a short chunk of audio into in-memory AudioData."""
        return await self.record(duration=duration)

    async def stream_chunks(
        self,
        chunk_duration: float = 0.1,
    ):
        """Continuously yield in-memory AudioData chunks from the microphone.

        Args:
            chunk_duration: Duration of each chunk in seconds (default 100ms).

        Yields:
            AudioData chunks for real-time wake word processing.
        """
        while True:
            yield await self.record(duration=chunk_duration)

