"""Unit tests for wake word data models and domain exceptions."""

from __future__ import annotations

import pytest

from src.voice.interfaces.exceptions import VoiceError
from src.voice.interfaces.models import AudioData
from src.voice.wake.interfaces.exceptions import (
    WakeWordConfigError,
    WakeWordEngineUnavailableError,
    WakeWordError,
    WakeWordTimeoutError,
)
from src.voice.wake.interfaces.models import (
    WakeDetectionResult,
    WakeWordConfig,
    WakeWordState,
)


class TestWakeWordExceptions:
    """Tests for wake word exception hierarchy."""

    def test_exception_inheritance(self) -> None:
        """Verify wake exceptions properly inherit from VoiceError."""
        err = WakeWordError("Generic wake error")
        assert isinstance(err, VoiceError)
        assert isinstance(err, Exception)

        cfg_err = WakeWordConfigError("Invalid wake config")
        assert isinstance(cfg_err, WakeWordError)

        timeout_err = WakeWordTimeoutError("Wake detection timed out")
        assert isinstance(timeout_err, WakeWordError)

        unavail_err = WakeWordEngineUnavailableError("Engine missing")
        assert isinstance(unavail_err, WakeWordError)


class TestWakeWordModels:
    """Tests for wake word data models."""

    def test_state_enum_values(self) -> None:
        """Verify all lifecycle states exist."""
        assert WakeWordState.UNINITIALIZED == "uninitialized"
        assert WakeWordState.IDLE == "idle"
        assert WakeWordState.LISTENING == "listening"
        assert WakeWordState.DETECTED == "detected"
        assert WakeWordState.STOPPED == "stopped"
        assert WakeWordState.ERROR == "error"

    def test_config_defaults(self) -> None:
        """Verify default configuration parameters."""
        cfg = WakeWordConfig()
        assert cfg.phrase == "Hey Addy"
        assert cfg.sensitivity == 0.5
        assert cfg.cooldown_seconds == 2.0
        assert cfg.sample_rate == 16000
        assert cfg.chunk_size == 1280
        assert cfg.model_path is None
        assert cfg.enabled is True

    def test_config_validation(self) -> None:
        """Verify boundary validation on sensitivity and cooldown."""
        with pytest.raises(ValueError):
            WakeWordConfig(sensitivity=-0.1)

        with pytest.raises(ValueError):
            WakeWordConfig(sensitivity=1.5)

        with pytest.raises(ValueError):
            WakeWordConfig(cooldown_seconds=-1.0)

    def test_detection_result_defaults(self) -> None:
        """Verify default fields in WakeDetectionResult."""
        res = WakeDetectionResult(detected=False)
        assert res.detected is False
        assert res.phrase == ""
        assert res.confidence == 0.0
        assert res.audio_offset_ms == 0.0
        assert res.remaining_audio is None
        assert res.metadata == {}

    def test_detection_result_with_one_shot_audio(self) -> None:
        """Verify WakeDetectionResult carrying trailing audio for one-shot utterances."""
        dummy_audio = AudioData.from_pcm(b"\x00\x00" * 8000, sample_rate=16000)
        res = WakeDetectionResult(
            detected=True,
            phrase="Hey Addy",
            confidence=0.98,
            audio_offset_ms=800.0,
            remaining_audio=dummy_audio,
            metadata={"source": "test"},
        )
        assert res.detected is True
        assert res.phrase == "Hey Addy"
        assert res.confidence == 0.98
        assert res.remaining_audio is not None
        assert res.remaining_audio.duration_seconds == pytest.approx(0.5, rel=1e-2)
