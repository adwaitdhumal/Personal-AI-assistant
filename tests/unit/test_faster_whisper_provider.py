"""Unit tests for FasterWhisperSTTProvider."""

from __future__ import annotations

import asyncio
import io
from unittest.mock import MagicMock

import numpy as np
import pytest

from src.voice.interfaces.exceptions import (
    EmptyAudioError,
    STTProviderError,
    STTTimeoutError,
)
from src.voice.interfaces.models import AudioData, STTResponse
from src.voice.interfaces.stt import STTProvider
from src.voice.stt.faster_whisper_provider import FasterWhisperSTTProvider


class DummySegment:
    def __init__(self, text: str) -> None:
        self.text = text


class DummyInfo:
    def __init__(self, language: str = "en", duration: float = 2.5) -> None:
        self.language = language
        self.duration = duration


class TestFasterWhisperProvider:
    """Test suite for local FasterWhisperSTTProvider."""

    def test_satisfies_stt_provider_protocol(self) -> None:
        provider = FasterWhisperSTTProvider(model="base")
        assert isinstance(provider, STTProvider)
        assert provider.provider_name == "faster-whisper"
        assert provider.model_name == "base"
        assert not provider.is_model_loaded

    async def test_transcribe_empty_audio_raises_empty_audio_error(self) -> None:
        provider = FasterWhisperSTTProvider()
        empty_audio = AudioData(content=b"")
        with pytest.raises(EmptyAudioError, match="Cannot transcribe empty audio"):
            await provider.transcribe(empty_audio)

    async def test_transcribe_success_with_mocked_model(self) -> None:
        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [DummySegment("Hello"), DummySegment("world")],
            DummyInfo(language="en", duration=1.2),
        )

        provider = FasterWhisperSTTProvider(model="base", model_instance=mock_model)
        assert provider.is_model_loaded

        audio = AudioData.from_pcm(b"\x00\x00" * 8000, sample_rate=16000)
        res = await provider.transcribe(audio)

        assert isinstance(res, STTResponse)
        assert res.text == "Hello world"
        assert res.language == "en"
        assert res.duration == 1.2
        mock_model.transcribe.assert_called_once()

    async def test_transcribe_engine_error_translated_to_stt_provider_error(self) -> None:
        mock_model = MagicMock()
        mock_model.transcribe.side_effect = RuntimeError("Inference kernel crashed")

        provider = FasterWhisperSTTProvider(model="base", model_instance=mock_model)
        audio = AudioData.from_pcm(b"\x00\x00" * 8000)

        with pytest.raises(STTProviderError, match="Inference kernel crashed"):
            await provider.transcribe(audio)

    async def test_transcribe_timeout_translated_to_stt_timeout_error(self) -> None:
        mock_model = MagicMock()

        def _slow_transcribe(*args, **kwargs):
            import time
            time.sleep(0.3)
            return ([], DummyInfo())

        mock_model.transcribe.side_effect = _slow_transcribe

        provider = FasterWhisperSTTProvider(
            model="base",
            timeout=0.05,
            model_instance=mock_model,
        )
        audio = AudioData.from_pcm(b"\x00\x00" * 8000)

        with pytest.raises(STTTimeoutError, match="timed out"):
            await provider.transcribe(audio)

    def test_lazy_loading_failure_raises_stt_provider_error(self) -> None:
        provider = FasterWhisperSTTProvider(model="nonexistent-invalid-model-name")
        with pytest.raises(STTProviderError, match="Failed to load Faster-Whisper model"):
            provider._get_or_load_model()

    def test_prepare_audio_valid_wav(self) -> None:
        audio = AudioData.from_pcm(b"\x00\x00" * 1600, sample_rate=16000)
        prepared = FasterWhisperSTTProvider.prepare_audio_input(audio)
        assert isinstance(prepared, io.BytesIO)
        assert prepared.getvalue() == audio.content
        assert prepared.getvalue().startswith(b"RIFF")

    def test_prepare_audio_valid_raw_pcm_16bit(self) -> None:
        # 16-bit PCM: 0x0000 -> 0.0, 0x4000 (16384) -> 0.5, 0xC000 (-16384) -> -0.5
        pcm_bytes = (
            (0).to_bytes(2, "little", signed=True)
            + (16384).to_bytes(2, "little", signed=True)
            + (-16384).to_bytes(2, "little", signed=True)
        )
        audio = AudioData(
            content=pcm_bytes,
            format="raw",
            sample_rate=16000,
            channels=1,
            sample_width=2,
        )
        prepared = FasterWhisperSTTProvider.prepare_audio_input(audio)
        assert isinstance(prepared, np.ndarray)
        assert prepared.dtype == np.float32
        assert len(prepared) == 3
        assert np.isclose(prepared[0], 0.0, atol=1e-5)
        assert np.isclose(prepared[1], 0.5, atol=1e-4)
        assert np.isclose(prepared[2], -0.5, atol=1e-4)

    def test_prepare_audio_valid_raw_pcm_8bit(self) -> None:
        # 8-bit unsigned PCM: 128 -> 0.0, 255 -> ~0.992, 0 -> -1.0
        audio = AudioData(
            content=bytes([128, 255, 0]),
            format="pcm",
            sample_rate=16000,
            channels=1,
            sample_width=1,
        )
        prepared = FasterWhisperSTTProvider.prepare_audio_input(audio)
        assert isinstance(prepared, np.ndarray)
        assert prepared.dtype == np.float32
        assert len(prepared) == 3
        assert np.isclose(prepared[0], 0.0, atol=1e-2)
        assert np.isclose(prepared[1], (255 - 128) / 128.0, atol=1e-3)
        assert np.isclose(prepared[2], -1.0, atol=1e-3)

    def test_prepare_audio_valid_raw_pcm_32bit(self) -> None:
        # 32-bit signed PCM: 1073741824 -> 0.5
        pcm_bytes = (1073741824).to_bytes(4, "little", signed=True)
        audio = AudioData(
            content=pcm_bytes,
            format="linear-pcm",
            sample_rate=16000,
            channels=1,
            sample_width=4,
        )
        prepared = FasterWhisperSTTProvider.prepare_audio_input(audio)
        assert isinstance(prepared, np.ndarray)
        assert prepared.dtype == np.float32
        assert len(prepared) == 1
        assert np.isclose(prepared[0], 0.5, atol=1e-4)

    def test_prepare_audio_raw_pcm_stereo_downmix(self) -> None:
        # Stereo 2-channel: ch1 = 0.5 (16384), ch2 = -0.5 (-16384) -> mean = 0.0
        sample1 = (16384).to_bytes(2, "little", signed=True) + (-16384).to_bytes(2, "little", signed=True)
        # ch1 = 0.5 (16384), ch2 = 0.5 (16384) -> mean = 0.5
        sample2 = (16384).to_bytes(2, "little", signed=True) + (16384).to_bytes(2, "little", signed=True)
        audio = AudioData(
            content=sample1 + sample2,
            format="raw",
            sample_rate=16000,
            channels=2,
            sample_width=2,
        )
        prepared = FasterWhisperSTTProvider.prepare_audio_input(audio)
        assert isinstance(prepared, np.ndarray)
        assert prepared.dtype == np.float32
        assert len(prepared) == 2
        assert np.isclose(prepared[0], 0.0, atol=1e-4)
        assert np.isclose(prepared[1], 0.5, atol=1e-4)

    def test_prepare_audio_raw_pcm_resampling(self) -> None:
        # 8000 Hz input resampled to 16000 Hz
        num_samples_8k = 800
        pcm_bytes = (1000).to_bytes(2, "little", signed=True) * num_samples_8k
        audio = AudioData(
            content=pcm_bytes,
            format="raw",
            sample_rate=8000,
            channels=1,
            sample_width=2,
        )
        prepared = FasterWhisperSTTProvider.prepare_audio_input(audio)
        assert isinstance(prepared, np.ndarray)
        assert prepared.dtype == np.float32
        # Target length is 1600 samples (0.1s at 16000Hz)
        assert len(prepared) == 1600

    def test_prepare_audio_malformed_wav_missing_riff(self) -> None:
        audio = AudioData(
            content=b"THIS_IS_NOT_A_RIFF_CONTAINER_AT_ALL_FOR_SURE",
            format="wav",
        )
        with pytest.raises(STTProviderError, match="missing RIFF header"):
            FasterWhisperSTTProvider.prepare_audio_input(audio)

    def test_prepare_audio_malformed_wav_truncated_header(self) -> None:
        audio = AudioData(
            content=b"RIFF" + b"\x00" * 10,
            format="wav",
        )
        with pytest.raises(STTProviderError, match="invalid RIFF/WAVE chunk"):
            FasterWhisperSTTProvider.prepare_audio_input(audio)

    def test_prepare_audio_malformed_raw_pcm_frame_size(self) -> None:
        # 16-bit mono expects even number of bytes, pass 3 bytes
        audio = AudioData(
            content=b"\x00\x01\x02",
            format="raw",
            sample_rate=16000,
            channels=1,
            sample_width=2,
        )
        with pytest.raises(STTProviderError, match="not a multiple of frame size"):
            FasterWhisperSTTProvider.prepare_audio_input(audio)

    def test_prepare_audio_unsupported_sample_width(self) -> None:
        # 24-bit PCM is not supported directly
        audio = AudioData(
            content=b"\x00\x00\x00" * 4,
            format="raw",
            sample_rate=16000,
            channels=1,
            sample_width=3,
        )
        with pytest.raises(STTProviderError, match="Unsupported sample width"):
            FasterWhisperSTTProvider.prepare_audio_input(audio)

    def test_prepare_audio_invalid_metadata(self) -> None:
        audio_bad_sr = AudioData(
            content=b"\x00\x00" * 4,
            format="raw",
            sample_rate=0,
            channels=1,
            sample_width=2,
        )
        with pytest.raises(STTProviderError, match="Invalid sample rate"):
            FasterWhisperSTTProvider.prepare_audio_input(audio_bad_sr)

        audio_bad_ch = AudioData(
            content=b"\x00\x00" * 4,
            format="raw",
            sample_rate=16000,
            channels=0,
            sample_width=2,
        )
        with pytest.raises(STTProviderError, match="Invalid channel count"):
            FasterWhisperSTTProvider.prepare_audio_input(audio_bad_ch)

    def test_prepare_audio_unsupported_format(self) -> None:
        audio = AudioData(
            content=b"\x00" * 20,
            format="aac",
        )
        with pytest.raises(STTProviderError, match="Unsupported audio format"):
            FasterWhisperSTTProvider.prepare_audio_input(audio)

    async def test_transcribe_raw_pcm_end_to_end_with_mock(self) -> None:
        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [DummySegment("Testing raw PCM transcription")],
            DummyInfo(language="en", duration=0.8),
        )

        provider = FasterWhisperSTTProvider(model="base", model_instance=mock_model)
        audio = AudioData(
            content=b"\x00\x00" * 8000,
            format="raw",
            sample_rate=16000,
            channels=1,
            sample_width=2,
        )

        res = await provider.transcribe(audio)
        assert isinstance(res, STTResponse)
        assert res.text == "Testing raw PCM transcription"
        assert res.language == "en"

        # Verify that model.transcribe received a 1D float32 numpy array
        args, _ = mock_model.transcribe.call_args
        passed_audio = args[0]
        assert isinstance(passed_audio, np.ndarray)
        assert passed_audio.dtype == np.float32
        assert len(passed_audio) == 8000

    async def test_transcribe_language_default_is_en(self) -> None:
        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [DummySegment("English text")],
            DummyInfo(language="en", duration=1.0),
        )

        provider = FasterWhisperSTTProvider(model="base", language=None, model_instance=mock_model)
        assert provider._language == "en"

        audio = AudioData.from_pcm(b"\x00\x00" * 8000)
        await provider.transcribe(audio)

        _, kwargs = mock_model.transcribe.call_args
        assert kwargs["language"] == "en"

    async def test_transcribe_with_auto_language_passes_none_to_whisper(self) -> None:
        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [DummySegment("Auto detected text")],
            DummyInfo(language="fr", duration=1.0),
        )

        provider = FasterWhisperSTTProvider(model="base", language="auto", model_instance=mock_model)
        audio = AudioData.from_pcm(b"\x00\x00" * 8000)
        res = await provider.transcribe(audio)

        _, kwargs = mock_model.transcribe.call_args
        assert kwargs["language"] is None
        assert res.language == "fr"

    async def test_transcribe_with_explicit_language_preserves_language(self) -> None:
        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [DummySegment("Texto en espanol")],
            DummyInfo(language="es", duration=1.0),
        )

        provider = FasterWhisperSTTProvider(model="base", language="es", model_instance=mock_model)
        audio = AudioData.from_pcm(b"\x00\x00" * 8000)
        res = await provider.transcribe(audio)

        _, kwargs = mock_model.transcribe.call_args
        assert kwargs["language"] == "es"
        assert res.language == "es"


