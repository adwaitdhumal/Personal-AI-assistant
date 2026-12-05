"""Audio recorder for microphone capture.

Captures audio into in-memory AudioData objects without saving raw files to disk.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator

from src.config.logging import get_logger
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
        self._lock = asyncio.Lock()
        self._active_stream: Any | None = None
        self._active_stream_queue: asyncio.Queue[bytes] | None = None
        self._logger = get_logger("voice.audio.recorder")

    @property
    def is_locked(self) -> bool:
        """True if the microphone hardware lock is currently acquired."""
        return self._lock.locked()

    @property
    def is_streaming(self) -> bool:
        """True if a continuous microphone input stream is active."""
        return self._active_stream is not None and getattr(self._active_stream, "active", False)

    def _stop_active_stream_unlocked(self) -> None:
        """Stop and close the active stream and signal queue consumers."""
        stream = self._active_stream
        queue = self._active_stream_queue
        self._active_stream = None
        self._active_stream_queue = None

        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

        if queue is not None:
            try:
                queue.put_nowait(b"")
            except Exception:
                pass

    def close(self) -> None:
        """Synchronously release any active stream and microphone resources."""
        self._stop_active_stream_unlocked()

    async def record(self, duration: float = 5.0) -> AudioData:
        """Record audio for a fixed duration in seconds.

        Args:
            duration: Recording duration in seconds.

        Returns:
            An in-memory AudioData object containing the recorded audio as WAV.

        Raises:
            ValueError: If duration is <= 0.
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

        async with self._lock:
            # Preempt any active streaming stream so the hardware is completely free
            self._stop_active_stream_unlocked()

            try:
                raw_pcm = await loop.run_in_executor(None, _do_record)
            except AudioDeviceError:
                raise
            except Exception as e:
                raise AudioDeviceError(f"Microphone recording execution failed: {e}") from e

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

    @staticmethod
    def _compute_pcm_rms(pcm_bytes: bytes) -> float:
        """Calculate Root Mean Square (RMS) signal level from 16-bit PCM bytes."""
        if not pcm_bytes:
            return 0.0
        try:
            import numpy as np

            samples = np.frombuffer(pcm_bytes, dtype=np.int16)
            if len(samples) == 0:
                return 0.0
            return float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
        except Exception:
            import math
            import struct

            count = len(pcm_bytes) // 2
            if count == 0:
                return 0.0
            shorts = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
            sum_squares = sum(s * s for s in shorts)
            return math.sqrt(sum_squares / count)

    async def stream_chunks(
        self,
        chunk_duration: float = 0.1,
    ) -> AsyncIterator[AudioData]:
        """Continuously yield in-memory AudioData chunks from the microphone.

        Maintains a persistent sounddevice.InputStream for zero-drop, low-latency
        streaming without reopening PortAudio on every slice.

        Args:
            chunk_duration: Duration of each chunk in seconds (default 100ms).

        Yields:
            AudioData chunks for real-time wake word processing.

        Raises:
            ValueError: If chunk_duration is <= 0.
            AudioDeviceError: If opening or starting the stream fails.
        """
        if chunk_duration <= 0:
            raise ValueError("Chunk duration must be greater than zero.")

        loop = asyncio.get_running_loop()
        block_frames = max(1, int(chunk_duration * self.sample_rate))
        queue: asyncio.Queue[bytes] = asyncio.Queue()
        last_status_warning_time = 0.0

        def _audio_callback(indata: Any, frames: int, time_info: Any, status: Any) -> None:
            nonlocal last_status_warning_time
            if status:
                now_mono = time.monotonic()
                if now_mono - last_status_warning_time >= 2.0:
                    last_status_warning_time = now_mono
                    status_desc = str(status)
                    try:
                        loop.call_soon_threadsafe(
                            lambda s=status_desc: self._logger.warning(
                                "microphone_callback_status",
                                status=s,
                            )
                        )
                    except RuntimeError:
                        pass
            try:
                loop.call_soon_threadsafe(queue.put_nowait, bytes(indata.tobytes()))
            except RuntimeError:
                # Loop closed or shutting down
                pass

        async with self._lock:
            self._stop_active_stream_unlocked()

            try:
                import sounddevice as sd

                stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="int16",
                    blocksize=block_frames,
                    device=self.device,
                    callback=_audio_callback,
                )
            except Exception as e:
                raise AudioDeviceError(f"Failed to open microphone stream: {e}") from e

            try:
                stream.start()
            except Exception as e:
                try:
                    stream.close()
                except Exception:
                    pass
                raise AudioDeviceError(f"Failed to start microphone stream: {e}") from e

            self._active_stream = stream
            self._active_stream_queue = queue

        last_level_debug_time = 0.0
        try:
            while getattr(stream, "active", False):
                raw_pcm = await queue.get()
                if not raw_pcm or not getattr(stream, "active", False):
                    break

                now_mono = time.monotonic()
                if now_mono - last_level_debug_time >= 5.0:
                    last_level_debug_time = now_mono
                    rms = self._compute_pcm_rms(raw_pcm)
                    self._logger.debug(
                        "microphone_signal_level",
                        rms=round(rms, 2),
                        sample_rate=self.sample_rate,
                        chunk_bytes=len(raw_pcm),
                    )

                yield AudioData.from_pcm(
                    pcm_bytes=raw_pcm,
                    sample_rate=self.sample_rate,
                    channels=self.channels,
                    sample_width=2,
                )
        finally:
            if self._active_stream is stream:
                self._stop_active_stream_unlocked()

