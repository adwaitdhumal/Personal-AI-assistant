"""Audio player for synthesized voice playback."""

from __future__ import annotations

import asyncio
import io
import wave

from src.voice.interfaces.exceptions import AudioDeviceError
from src.voice.interfaces.models import AudioData


class AudioPlayer:
    """Plays in-memory AudioData through the host system speakers."""

    def __init__(
        self,
        device: int | None = None,
        sample_rate: int = 16000,
        channels: int = 1,
        device_index: int | None = None,
    ) -> None:
        self.device = device if device is not None else device_index
        self.sample_rate = sample_rate
        self.channels = channels

    async def play(self, audio: AudioData) -> None:
        """Play AudioData through the speaker.

        Args:
            audio: In-memory AudioData object.

        Raises:
            AudioDeviceError: If playback fails due to hardware or output error.
        """
        if audio.is_empty:
            return

        loop = asyncio.get_running_loop()

        def _do_play() -> None:
            try:
                import sounddevice as sd

                if audio.format.lower() == "wav":
                    with wave.open(io.BytesIO(audio.content), "rb") as wf:
                        channels = wf.getnchannels()
                        rate = wf.getframerate()
                        frames = wf.readframes(wf.getnframes())

                    # Reconstruct int16 numpy array or raw buffer for playback
                    import numpy as np

                    data = np.frombuffer(frames, dtype=np.int16)
                    if channels > 1:
                        data = data.reshape(-1, channels)

                    sd.play(data, samplerate=rate, device=self.device)
                    sd.wait()
                else:
                    # Fallback for raw PCM or non-wav formats
                    import numpy as np

                    data = np.frombuffer(audio.content, dtype=np.int16)
                    sd.play(data, samplerate=audio.sample_rate, device=self.device)
                    sd.wait()
            except Exception as e:
                raise AudioDeviceError(f"Speaker playback failed: {e}") from e

        await loop.run_in_executor(None, _do_play)
