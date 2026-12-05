"""Faster-Whisper local Speech-to-Text provider.

Transcribes in-memory AudioData locally using faster-whisper (CTranslate2).
Operates strictly in-memory without persistent disk writes, performs CPU int8
inference by default, and loads model weights lazily so application startup
and GUI rendering are never blocked.
"""

from __future__ import annotations

import asyncio
import io
from typing import Any

import numpy as np

from src.config.logging import get_logger
from src.voice.interfaces.exceptions import (
    EmptyAudioError,
    STTError,
    STTProviderError,
    STTTimeoutError,
)
from src.voice.interfaces.models import AudioData, STTResponse

logger = get_logger("voice.stt.faster_whisper")

try:
    from faster_whisper import WhisperModel

    _HAS_FASTER_WHISPER = True
except ImportError:
    WhisperModel = None  # type: ignore[assignment, misc]
    _HAS_FASTER_WHISPER = False


class FasterWhisperSTTProvider:
    """STTProvider implementing local Faster-Whisper (CTranslate2) transcription."""

    def __init__(
        self,
        model: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str | None = "en",
        timeout: float = 30.0,
        model_instance: Any | None = None,
    ) -> None:
        self._model_name = model or "base"
        self._device = device or "cpu"
        self._compute_type = compute_type or "int8"
        self._language = language if language not in (None, "") else "en"
        self._timeout = timeout
        self._model: Any | None = model_instance
        self._lock = asyncio.Lock()

    @property
    def provider_name(self) -> str:
        """Identifier for this STT provider."""
        return "faster-whisper"

    @property
    def model_name(self) -> str:
        """Configured model name or size."""
        return self._model_name

    @property
    def is_model_loaded(self) -> bool:
        """Return True if the underlying model is already loaded in memory."""
        return self._model is not None

    def _get_or_load_model(self) -> Any:
        """Synchronously return or lazily load the WhisperModel."""
        if self._model is not None:
            return self._model

        if not _HAS_FASTER_WHISPER or WhisperModel is None:
            raise STTProviderError(
                "faster-whisper is not installed in the current environment.",
                provider=self.provider_name,
            )

        logger.info(
            "loading_faster_whisper_model",
            model=self._model_name,
            device=self._device,
            compute_type=self._compute_type,
        )
        try:
            self._model = WhisperModel(
                self._model_name,
                device=self._device,
                compute_type=self._compute_type,
            )
            return self._model
        except Exception as exc:
            logger.error("faster_whisper_load_failed", error=str(exc))
            raise STTProviderError(
                f"Failed to load Faster-Whisper model '{self._model_name}': {exc}",
                provider=self.provider_name,
            ) from exc

    async def transcribe(
        self,
        audio: AudioData,
        **kwargs: object,
    ) -> STTResponse:
        """Transcribe in-memory AudioData into text locally."""
        if audio.is_empty:
            raise EmptyAudioError("Cannot transcribe empty audio buffer.")

        language = kwargs.pop("language", self._language)
        beam_size = kwargs.pop("beam_size", 1)
        vad_filter = kwargs.pop("vad_filter", True)

        async with self._lock:
            loop = asyncio.get_running_loop()
            try:
                response = await asyncio.wait_for(
                    loop.run_in_executor(
                        None,
                        self._transcribe_sync,
                        audio,
                        language,
                        beam_size,
                        vad_filter,
                        kwargs,
                    ),
                    timeout=self._timeout,
                )
                return response
            except asyncio.TimeoutError as exc:
                raise STTTimeoutError(
                    f"Faster-Whisper transcription timed out after {self._timeout}s.",
                    provider=self.provider_name,
                ) from exc
            except STTError:
                raise
            except Exception as exc:
                logger.error("faster_whisper_transcription_failed", error=str(exc))
                raise STTProviderError(
                    f"Faster-Whisper transcription failed: {exc}",
                    provider=self.provider_name,
                ) from exc

    @classmethod
    def prepare_audio_input(cls, audio: AudioData) -> io.BytesIO | np.ndarray:
        """Validate and convert in-memory AudioData for Faster-Whisper.

        Handles:
        - Container formats (WAV, MP3, OGG, FLAC) validated with headers and
          passed as in-memory file streams (io.BytesIO).
        - Raw PCM ('raw', 'pcm', 'linear-pcm') interpreted using audio metadata,
          converted to normalized 1D float32 waveform, downmixed to mono, and
          resampled to 16,000 Hz if needed.

        Raises:
            EmptyAudioError: If audio content is empty.
            STTProviderError: If audio format is unsupported or malformed.
        """
        if audio.is_empty or len(audio.content) == 0:
            raise EmptyAudioError("Cannot process empty audio buffer.")

        fmt = (audio.format or "").lower().strip()

        # 1. Container formats
        if fmt in ("wav", "wave", "riff"):
            if not audio.content.startswith((b"RIFF", b"RIFX")):
                raise STTProviderError(
                    f"Malformed WAV audio: missing RIFF header in '{audio.format}' format.",
                    provider="faster-whisper",
                )
            if len(audio.content) < 44 or audio.content[8:12] not in (b"WAVE", b"XWAV"):
                raise STTProviderError(
                    "Malformed WAV container header: invalid RIFF/WAVE chunk.",
                    provider="faster-whisper",
                )
            return io.BytesIO(audio.content)

        if fmt == "mp3":
            if not audio.content.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
                raise STTProviderError(
                    "Malformed MP3 audio: missing ID3 tag or sync word.",
                    provider="faster-whisper",
                )
            return io.BytesIO(audio.content)

        if fmt == "ogg":
            if not audio.content.startswith(b"OggS"):
                raise STTProviderError(
                    "Malformed OGG audio: missing OggS signature.",
                    provider="faster-whisper",
                )
            return io.BytesIO(audio.content)

        if fmt == "flac":
            if not audio.content.startswith(b"fLaC"):
                raise STTProviderError(
                    "Malformed FLAC audio: missing fLaC signature.",
                    provider="faster-whisper",
                )
            return io.BytesIO(audio.content)

        # 2. Raw PCM formats
        if fmt in ("raw", "pcm", "linear-pcm"):
            if audio.sample_rate <= 0:
                raise STTProviderError(
                    f"Invalid sample rate for raw PCM: {audio.sample_rate} Hz.",
                    provider="faster-whisper",
                )
            if audio.channels <= 0:
                raise STTProviderError(
                    f"Invalid channel count for raw PCM: {audio.channels}.",
                    provider="faster-whisper",
                )
            if audio.sample_width not in (1, 2, 4):
                raise STTProviderError(
                    f"Unsupported sample width for raw PCM: {audio.sample_width} bytes. Supported widths: 1 (8-bit), 2 (16-bit), 4 (32-bit).",
                    provider="faster-whisper",
                )

            frame_size = audio.sample_width * audio.channels
            if len(audio.content) % frame_size != 0:
                raise STTProviderError(
                    f"Malformed PCM audio data: buffer size ({len(audio.content)} bytes) is not a multiple of frame size ({frame_size} bytes).",
                    provider="faster-whisper",
                )

            if audio.sample_width == 1:
                # 8-bit unsigned PCM
                raw = np.frombuffer(audio.content, dtype=np.uint8)
                waveform = (raw.astype(np.float32) - 128.0) / 128.0
            elif audio.sample_width == 2:
                # 16-bit signed PCM
                raw = np.frombuffer(audio.content, dtype=np.int16)
                waveform = raw.astype(np.float32) / 32768.0
            elif audio.sample_width == 4:
                # 32-bit signed PCM
                raw = np.frombuffer(audio.content, dtype=np.int32)
                waveform = raw.astype(np.float32) / 2147483648.0
            else:
                raise STTProviderError(
                    f"Unsupported sample width: {audio.sample_width}",
                    provider="faster-whisper",
                )

            # Downmix multi-channel to mono
            if audio.channels > 1:
                waveform = waveform.reshape(-1, audio.channels).mean(axis=1).astype(np.float32)

            # Resample to 16,000 Hz if sample rate differs from Whisper's native rate
            target_sr = 16000
            if audio.sample_rate != target_sr:
                duration = len(waveform) / audio.sample_rate
                target_length = int(round(duration * target_sr))
                if target_length > 0 and len(waveform) > 0:
                    orig_times = np.linspace(0.0, duration, num=len(waveform), endpoint=False)
                    target_times = np.linspace(0.0, duration, num=target_length, endpoint=False)
                    waveform = np.interp(target_times, orig_times, waveform).astype(np.float32)
                else:
                    waveform = np.empty(0, dtype=np.float32)

            return waveform

        # 3. Unsupported audio format
        raise STTProviderError(
            f"Unsupported audio format: '{audio.format}'.",
            provider="faster-whisper",
        )

    def _transcribe_sync(
        self,
        audio: AudioData,
        language: Any,
        beam_size: Any,
        vad_filter: bool,
        kwargs: dict[str, Any],
    ) -> STTResponse:
        """Perform synchronous transcription in a background thread."""
        model = self._get_or_load_model()

        audio_input = self.prepare_audio_input(audio)
        effective_lang = self._language if language in (None, "") else language
        whisper_lang = None if effective_lang == "auto" else effective_lang

        segments, info = model.transcribe(
            audio_input,
            language=whisper_lang,
            beam_size=beam_size,
            vad_filter=vad_filter,
            **kwargs,
        )

        segment_texts = [s.text for s in segments]
        text = " ".join(t.strip() for t in segment_texts if t.strip())

        detected_lang = getattr(info, "language", effective_lang or "en")
        duration = getattr(info, "duration", audio.duration_seconds)

        return STTResponse(
            text=text,
            language=detected_lang,
            duration=duration,
        )

