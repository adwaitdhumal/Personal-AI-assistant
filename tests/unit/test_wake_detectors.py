"""Unit tests for wake word detector implementations and factory."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.config.settings import WakeWordSettings
from src.voice.interfaces.models import AudioData
from src.voice.wake.detectors.factory import create_wake_word_detector
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.exceptions import (
    WakeWordConfigError,
    WakeWordEngineUnavailableError,
    WakeWordError,
)
from src.voice.wake.interfaces.models import WakeWordConfig, WakeWordState


class TestMockWakeWordDetector:
    """Tests for MockWakeWordDetector."""

    def test_satisfies_protocol(self) -> None:
        """Verify MockWakeWordDetector conforms to WakeWordDetector protocol."""
        detector = MockWakeWordDetector()
        assert isinstance(detector, WakeWordDetector)

    async def test_initial_state_and_lifecycle(self) -> None:
        """Verify state transitions across start, cancel, and stop."""
        detector = MockWakeWordDetector(phrase="Hey Addy")
        assert detector.state == WakeWordState.IDLE
        assert detector.phrase == "Hey Addy"
        assert detector.is_available is True

        await detector.start()
        assert detector.state == WakeWordState.LISTENING

        await detector.cancel()
        assert detector.state == WakeWordState.IDLE

        await detector.stop()
        assert detector.state == WakeWordState.STOPPED

    async def test_detection_after_n_chunks(self) -> None:
        """Verify detector fires only after receiving N chunks."""
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=3)
        await detector.start()

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Chunk 1: Not detected
        res1 = await detector.detect(chunk)
        assert res1.detected is False
        assert detector.state == WakeWordState.LISTENING

        # Chunk 2: Not detected
        res2 = await detector.detect(chunk)
        assert res2.detected is False
        assert detector.state == WakeWordState.LISTENING

        # Chunk 3: Detected!
        res3 = await detector.detect(chunk)
        assert res3.detected is True
        assert res3.phrase == "Hey Addy"
        assert res3.confidence == 0.95
        assert detector.state == WakeWordState.DETECTED
        assert detector.detect_calls == 3
        assert detector.detections_count == 1
        assert len(detector.recorded_chunks) == 3

    async def test_one_shot_remaining_audio_passthrough(self) -> None:
        """Verify simulated trailing audio is delivered in WakeDetectionResult."""
        trailing_audio = AudioData.from_pcm(b"\x01\x00" * 8000)
        detector = MockWakeWordDetector(
            phrase="Hey Addy",
            detect_after_n_chunks=1,
            simulated_remaining_audio=trailing_audio,
        )
        await detector.start()

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)
        res = await detector.detect(chunk)
        assert res.detected is True
        assert res.remaining_audio is not None
        assert res.remaining_audio == trailing_audio

    async def test_error_injection(self) -> None:
        """Verify injected exception raises on start or detect."""
        detector = MockWakeWordDetector(
            simulate_error=WakeWordError("Injected hardware glitch")
        )
        with pytest.raises(WakeWordError, match="Injected hardware glitch"):
            await detector.start()
        assert detector.state == WakeWordState.ERROR

    def test_reset(self) -> None:
        """Verify reset clears counters and chunks."""
        detector = MockWakeWordDetector()
        detector._recorded_chunks.append(AudioData.from_pcm(b"\x00\x00" * 100))
        detector._detect_calls = 5
        detector._detections_count = 2
        detector._state = WakeWordState.DETECTED

        detector.reset()
        assert detector.detect_calls == 0
        assert detector.detections_count == 0
        assert len(detector.recorded_chunks) == 0
        assert detector.state == WakeWordState.IDLE


class TestOpenWakeWordDetector:
    """Tests for OpenWakeWordDetector integration point."""

    def test_satisfies_protocol(self) -> None:
        """Verify OpenWakeWordDetector conforms to WakeWordDetector protocol."""
        detector = OpenWakeWordDetector()
        assert isinstance(detector, WakeWordDetector)

    async def test_raises_when_openwakeword_missing(self) -> None:
        """Verify WakeWordEngineUnavailableError is raised if library not importable."""
        with patch("src.voice.wake.detectors.openwakeword_detector._HAS_OPENWAKEWORD", False):
            detector = OpenWakeWordDetector()
            assert detector.is_available is False
            with pytest.raises(WakeWordEngineUnavailableError, match="openWakeWord is not installed"):
                await detector.start()
            assert detector.state == WakeWordState.ERROR

    async def test_raises_when_custom_hey_addy_lacks_model_path(self) -> None:
        """Verify error is raised when custom 'Hey Addy' has no trained ONNX model."""
        with patch("src.voice.wake.detectors.openwakeword_detector._HAS_OPENWAKEWORD", True):
            detector = OpenWakeWordDetector(
                config=WakeWordConfig(phrase="Hey Addy", model_path=None)
            )
            assert detector.is_available is True
            with pytest.raises(WakeWordConfigError, match="does not ship with pre-trained weights for custom phrase 'Hey Addy'"):
                await detector.start()
            assert detector.state == WakeWordState.ERROR

    async def test_raises_when_custom_model_file_does_not_exist(self) -> None:
        """Verify error is raised when model file path is non-existent."""
        with patch("src.voice.wake.detectors.openwakeword_detector._HAS_OPENWAKEWORD", True):
            detector = OpenWakeWordDetector(
                config=WakeWordConfig(phrase="Hey Addy"),
                model_path="non_existent/path/to/hey_addy.onnx",
            )
            with pytest.raises(WakeWordConfigError, match="model file does not exist"):
                await detector.start()
            assert detector.state == WakeWordState.ERROR

    async def test_detect_triggers_when_score_meets_sensitivity(self) -> None:
        """Verify detect triggers when model prediction meets or exceeds sensitivity."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, temporal_verification_frames=1)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.85}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)
        res = await detector.detect(chunk)

        assert res.detected is True
        assert res.confidence == 0.85
        assert detector.state == WakeWordState.DETECTED

    async def test_detect_does_not_trigger_when_score_below_sensitivity(self) -> None:
        """Verify detect does not trigger when score is below sensitivity threshold."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.7)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.45}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)
        res = await detector.detect(chunk)

        assert res.detected is False
        assert res.confidence == 0.45
        assert detector.state == WakeWordState.LISTENING

    async def test_stop_releases_model_and_updates_state(self) -> None:
        """Verify stop cleans up model and transitions to STOPPED."""
        detector = OpenWakeWordDetector(config=WakeWordConfig(phrase="hey jarvis"))
        detector._state = WakeWordState.LISTENING
        detector._model = MagicMock()

        await detector.stop()
        assert detector.state == WakeWordState.STOPPED
        assert detector._model is None

    async def test_temporal_verification_requires_consecutive_frames(self) -> None:
        """Verify 2 consecutive frames are required when temporal_verification_frames=2."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(
                phrase="hey jarvis",
                sensitivity=0.5,
                temporal_verification_frames=2,
            )
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.85}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Frame 1: score exceeds sensitivity, but 1 < 2 frames
        res1 = await detector.detect(chunk)
        assert res1.detected is False
        assert detector.state == WakeWordState.LISTENING

        # Frame 2: consecutive hit reached
        res2 = await detector.detect(chunk)
        assert res2.detected is True
        assert res2.confidence == 0.85
        assert detector.state == WakeWordState.DETECTED

    async def test_temporal_verification_resets_on_drop(self) -> None:
        """Verify consecutive counter resets if a frame falls below sensitivity."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(
                phrase="hey jarvis",
                sensitivity=0.5,
                temporal_verification_frames=2,
            )
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Frame 1: high score
        mock_model.predict.return_value = {"hey_jarvis": 0.85}
        res1 = await detector.detect(chunk)
        assert res1.detected is False

        # Frame 2: drops below threshold -> counter resets
        mock_model.predict.return_value = {"hey_jarvis": 0.30}
        res2 = await detector.detect(chunk)
        assert res2.detected is False
        assert detector._consecutive_hits == 0

        # Frame 3: high score again -> counter is 1, not 2
        mock_model.predict.return_value = {"hey_jarvis": 0.85}
        res3 = await detector.detect(chunk)
        assert res3.detected is False
        assert detector._consecutive_hits == 1

    async def test_warm_model_reuse_across_sessions(self) -> None:
        """Verify start() reuses warm model, resets prediction buffers, and preserves active cooldown."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5)
        )
        mock_model = MagicMock()
        detector._model = mock_model
        detector._state = WakeWordState.IDLE
        detector._consecutive_hits = 3
        detector._cooldown_remaining_frames = 5

        await detector.start()

        # Model instance is preserved (warm), buffers reset, cooldown preserved, state is LISTENING
        assert detector._model is mock_model
        mock_model.reset.assert_called_once()
        assert detector._consecutive_hits == 0
        assert detector._cooldown_remaining_frames == 5
        assert detector.state == WakeWordState.LISTENING

    def test_reset_preserves_warm_model_and_clears_cooldown(self) -> None:
        """Verify reset() clears cooldown and hits without destroying model instance."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5)
        )
        mock_model = MagicMock()
        detector._model = mock_model
        detector._consecutive_hits = 2
        detector._cooldown_remaining_frames = 10
        detector._state = WakeWordState.DETECTED

        detector.reset()

        assert detector._model is mock_model
        assert detector._consecutive_hits == 0
        assert detector._cooldown_remaining_frames == 0
        assert detector.state == WakeWordState.LISTENING

    async def test_cooldown_suppresses_duplicate_triggers_within_turn(self) -> None:
        """Verify cooldown frames suppress duplicate triggers within the same turn."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, cooldown_frames=2, temporal_verification_frames=1)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.90}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Trigger 1
        res1 = await detector.detect(chunk)
        assert res1.detected is True
        assert detector._cooldown_remaining_frames == 2

        # In cooldown: frame 1 suppressed
        detector._state = WakeWordState.LISTENING
        res2 = await detector.detect(chunk)
        assert res2.detected is False
        assert detector._cooldown_remaining_frames == 1

        # In cooldown: frame 2 suppressed
        res3 = await detector.detect(chunk)
        assert res3.detected is False
        assert detector._cooldown_remaining_frames == 0

        # Cooldown expired: can trigger again
        res4 = await detector.detect(chunk)
        assert res4.detected is True

    async def test_warm_start_clears_stale_prediction_buffer(self) -> None:
        """Verify warm start invokes model.reset() to purge stale audio features from previous turns."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5)
        )
        mock_model = MagicMock()
        detector._model = mock_model
        detector._state = WakeWordState.IDLE

        await detector.start()

        mock_model.reset.assert_called_once()
        assert detector.state == WakeWordState.LISTENING

    async def test_repeated_start_detect_cycles_preserve_cooldown(self) -> None:
        """Verify warm start does not wipe out active cooldown from a preceding wake trigger."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, cooldown_frames=5, temporal_verification_frames=1)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.95}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Trigger turn 1
        res1 = await detector.detect(chunk)
        assert res1.detected is True
        assert detector._cooldown_remaining_frames == 5

        # Turn finishes and new listening cycle begins via start()
        await detector.start()

        # Cooldown must be preserved at 5, not wiped to 0
        assert detector._cooldown_remaining_frames == 5
        mock_model.reset.assert_called_once()

        # Next chunk arriving in cooldown must be suppressed
        res2 = await detector.detect(chunk)
        assert res2.detected is False
        assert detector._cooldown_remaining_frames == 4

    async def test_cancel_resets_model_buffer_without_destroying_warm_instance(self) -> None:
        """Verify cancel() resets model buffers and transitions to IDLE without deallocating model."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5)
        )
        mock_model = MagicMock()
        detector._model = mock_model
        detector._state = WakeWordState.LISTENING

        await detector.cancel()

        mock_model.reset.assert_called_once()
        assert detector._model is mock_model
        assert detector.state == WakeWordState.IDLE



class TestWakeWordFactory:
    """Tests for create_wake_word_detector factory."""

    def test_create_mock_detector_default(self) -> None:
        """Verify factory returns MockWakeWordDetector when mock is requested."""
        detector = create_wake_word_detector(detector="mock")
        assert isinstance(detector, MockWakeWordDetector)
        assert detector.phrase == "Hey Addy"

    def test_create_mock_detector_with_overrides(self) -> None:
        """Verify kwargs override settings in mock detector creation."""
        detector = create_wake_word_detector(
            detector="mock",
            phrase="Jarvis",
            detect_after_n_chunks=2,
            simulated_confidence=0.88,
        )
        assert isinstance(detector, MockWakeWordDetector)
        assert detector.phrase == "Jarvis"
        assert detector._detect_after_n_chunks == 2
        assert detector._simulated_confidence == 0.88

    def test_create_openwakeword_detector(self) -> None:
        """Verify factory creates OpenWakeWordDetector when configured."""
        settings = WakeWordSettings(detector="openwakeword", phrase="Hey Addy")
        detector = create_wake_word_detector(settings=settings)
        assert isinstance(detector, OpenWakeWordDetector)
        assert detector.phrase == "Hey Addy"

    def test_create_openwakeword_detector_by_provider_kwarg(self) -> None:
        """Verify factory selects openwakeword when provider='openwakeword' is passed."""
        detector = create_wake_word_detector(provider="openwakeword")
        assert isinstance(detector, OpenWakeWordDetector)
        assert detector.phrase == "Hey Addy"

    def test_create_openwakeword_detector_by_provider_setting(self) -> None:
        """Verify factory selects openwakeword when settings.provider is 'openwakeword'."""
        settings = WakeWordSettings(provider="openwakeword")
        detector = create_wake_word_detector(settings=settings)
        assert isinstance(detector, OpenWakeWordDetector)
        assert detector.phrase == "Hey Addy"

    def test_create_openwakeword_detector_omitted_settings_uses_configured(self) -> None:
        """Verify create_wake_word_detector() defaults to OpenWakeWordDetector when configured."""
        with patch("src.voice.wake.detectors.factory.get_settings") as mock_gs:
            mock_gs.return_value.wake_word = WakeWordSettings(detector="openwakeword", phrase="Hey Addy")
            detector = create_wake_word_detector()
            assert isinstance(detector, OpenWakeWordDetector)
            assert detector.phrase == "Hey Addy"

    def test_correct_model_path_resolution(self) -> None:
        """Verify model-path resolution handles candidate, baseline, and simulated frozen paths."""
        from src.utils.paths import resolve_model_path
        import sys
        import tempfile
        from pathlib import Path

        # 1. Candidate model exists in development tree
        cand = resolve_model_path("models/hey_addy_phase1c3_candidate.onnx")
        assert cand is not None
        assert cand.is_file()
        assert cand.name == "hey_addy_phase1c3_candidate.onnx"

        # 2. Production baseline model exists
        base = resolve_model_path("models/hey_addy.onnx")
        assert base is not None
        assert base.is_file()
        assert base.name == "hey_addy.onnx"

        # 3. Simulated frozen bundle resolution
        with tempfile.TemporaryDirectory() as td:
            dummy_models = Path(td) / "models"
            dummy_models.mkdir()
            dummy_file = dummy_models / "hey_addy_phase1c3_candidate.onnx"
            dummy_file.write_bytes(b"ONNX_BYTES")

            with patch("src.utils.paths.is_frozen", return_value=True), \
                 patch.object(sys, "_MEIPASS", td, create=True):
                frozen_resolved = resolve_model_path("models/hey_addy_phase1c3_candidate.onnx")
                assert frozen_resolved is not None
                assert frozen_resolved.is_file()
                assert frozen_resolved == dummy_file

    def test_unsupported_detector_raises_value_error(self) -> None:
        """Verify unsupported detector name raises ValueError."""
        with pytest.raises(ValueError, match="Unsupported wake word detector: 'porcupine_cloud'"):
            create_wake_word_detector(detector="porcupine_cloud")

    def test_phase2_settings_defaults(self) -> None:
        """Verify Phase 3.4A validated defaults in WakeWordSettings."""
        settings = WakeWordSettings()
        assert settings.phrase == "Hey Addy"
        assert settings.sensitivity == 0.55
        assert settings.effective_threshold == 0.55
        assert settings.temporal_verification_frames == 4
        assert settings.cooldown_frames == 12
        assert settings.cooldown_seconds == 1.0
        assert settings.model_path == "models/hey_addy_phase1c3_candidate.onnx"

    def test_wakeword_config_calibrated_defaults(self) -> None:
        """Verify calibrated defaults in WakeWordConfig."""
        config = WakeWordConfig()
        assert config.phrase == "Hey Addy"
        assert config.sensitivity == 0.55
        assert config.effective_threshold == 0.55
        assert config.temporal_verification_frames == 4
        assert config.cooldown_frames == 12

    def test_factory_creates_calibrated_openwakeword_detector(self) -> None:
        """Verify create_wake_word_detector produces calibrated T=4 and threshold=0.55 by default."""
        from src.voice.wake.detectors.factory import create_wake_word_detector
        detector = create_wake_word_detector()
        assert detector._config.temporal_verification_frames == 4
        assert detector._config.effective_threshold == 0.55

    async def test_temporal_verification_two_frames_default(self) -> None:
        """Verify T=2 requires exactly 2 consecutive hits above threshold."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(
                phrase="Hey Addy",
                sensitivity=0.55,
                temporal_verification_frames=2,
                cooldown_frames=12,
            )
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_addy": 0.65}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Frame 1: score meets threshold, but 1 < 2 consecutive hits
        res1 = await detector.detect(chunk)
        assert res1.detected is False
        assert res1.confidence == 0.65
        assert res1.metadata["peak_confidence"] == 0.65
        assert res1.metadata["consecutive_hits"] == 1
        assert detector._consecutive_hits == 1

        # Frame 2: 2nd consecutive hit, triggers detection
        res2 = await detector.detect(chunk)
        assert res2.detected is True
        assert res2.confidence == 0.65
        assert res2.metadata["peak_confidence"] == 0.65
        assert res2.metadata["consecutive_hits"] == 2
        assert detector.state == WakeWordState.DETECTED
        assert detector._consecutive_hits == 0
        assert detector._cooldown_remaining_frames == 12

    async def test_telemetry_emitted_on_non_trigger_and_consecutive_reset(self) -> None:
        """Verify debug telemetry on non-trigger scores >= 0.2 and consecutive drop resets."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(
                phrase="Hey Addy",
                sensitivity=0.55,
                temporal_verification_frames=2,
                cooldown_frames=12,
            )
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Hit 1: score = 0.60 (meets threshold, consecutive = 1)
        mock_model.predict.return_value = {"hey_addy": 0.60}
        res1 = await detector.detect(chunk)
        assert res1.detected is False
        assert detector._consecutive_hits == 1

        # Hit 2: score = 0.25 (below threshold 0.55, triggers consecutive reset, emits frame score >= 0.2)
        mock_model.predict.return_value = {"hey_addy": 0.25}
        res2 = await detector.detect(chunk)
        assert res2.detected is False
        assert detector._consecutive_hits == 0
        assert res2.metadata["peak_confidence"] == 0.25

    async def test_phase2_temporal_verification_four_frames(self) -> None:
        """Verify T=4 requires exactly 4 consecutive hits above 0.55."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(
                phrase="Hey Addy",
                sensitivity=0.55,
                temporal_verification_frames=4,
                cooldown_frames=12,
            )
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_addy": 0.65}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Frames 1-3: below T=4 requirement
        for i in range(1, 4):
            res = await detector.detect(chunk)
            assert res.detected is False
            assert detector._consecutive_hits == i

        # Frame 4: hits T=4 threshold
        res4 = await detector.detect(chunk)
        assert res4.detected is True
        assert res4.confidence == 0.65
        assert detector.state == WakeWordState.DETECTED
        assert detector._consecutive_hits == 0
        assert detector._cooldown_remaining_frames == 12

    async def test_phase2_cooldown_frame_suppression(self) -> None:
        """Verify 12 frames of cooldown suppress wake detection following a trigger."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(
                phrase="Hey Addy",
                sensitivity=0.55,
                temporal_verification_frames=1,
                cooldown_frames=12,
            )
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_addy": 0.80}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        # Trigger detection
        res = await detector.detect(chunk)
        assert res.detected is True
        assert detector._cooldown_remaining_frames == 12

        # Reset state to LISTENING for next loop
        detector._state = WakeWordState.LISTENING

        # Next 12 frames must be suppressed
        for frame in range(12):
            res = await detector.detect(chunk)
            assert res.detected is False
            assert detector._cooldown_remaining_frames == 11 - frame

        # Frame 13: cooldown is now 0, detection fires again
        res = await detector.detect(chunk)
        assert res.detected is True

    def test_model_provenance_and_rollback_preservation(self) -> None:
        """Verify champion model and baseline rollback model hashes match frozen specs."""
        import hashlib
        import os

        # 1. Candidate champion model
        candidate_path = "models/hey_addy_phase1c3_candidate.onnx"
        assert os.path.isfile(candidate_path)
        with open(candidate_path, "rb") as f:
            candidate_sha256 = hashlib.sha256(f.read()).hexdigest()
        assert candidate_sha256 == "882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d"

        # 2. Production baseline (frozen rollback)
        baseline_path = "models/hey_addy.onnx"
        assert os.path.isfile(baseline_path)
        with open(baseline_path, "rb") as f:
            baseline_sha256 = hashlib.sha256(f.read()).hexdigest()
        assert baseline_sha256 == "a795017ec395ce76faaf043afef94b4adece3a4d927b5dca3ecb91897e874f17"

    async def test_diagnostic_telemetry_threshold_crossing_logged_at_info(self) -> None:
        """Verify first qualifying hit below T=2 logs threshold crossing at INFO level."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, temporal_verification_frames=2)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.65}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        with patch.object(detector._logger, "info") as mock_info:
            res = await detector.detect(chunk)
            assert res.detected is False
            assert detector._consecutive_hits == 1
            mock_info.assert_called_once_with(
                "openwakeword_threshold_crossing",
                confidence=0.65,
                threshold=0.5,
                consecutive_hits=1,
                required_consecutive=2,
            )

    async def test_diagnostic_telemetry_consecutive_reset_logged_at_info(self) -> None:
        """Verify dropped consecutive hit logs consecutive reset at INFO level."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, temporal_verification_frames=2)
        )
        detector._state = WakeWordState.LISTENING
        detector._consecutive_hits = 1
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.35}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        with patch.object(detector._logger, "info") as mock_info:
            res = await detector.detect(chunk)
            assert res.detected is False
            assert detector._consecutive_hits == 0
            mock_info.assert_called_once_with(
                "openwakeword_consecutive_reset",
                confidence=0.35,
                threshold=0.5,
                consecutive_hits=0,
                required_consecutive=2,
                previous_consecutive=1,
                cooldown_remaining=0,
            )

    async def test_diagnostic_telemetry_near_threshold_activity_logged_at_info(self) -> None:
        """Verify sub-threshold but noticeable confidence (>=0.25) logs activity at INFO level."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, temporal_verification_frames=2)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.42}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        with patch.object(detector._logger, "info") as mock_info:
            res = await detector.detect(chunk)
            assert res.detected is False
            assert detector._consecutive_hits == 0
            mock_info.assert_called_once_with(
                "openwakeword_confidence_activity",
                confidence=0.42,
                threshold=0.5,
                consecutive_hits=0,
                required_consecutive=2,
            )

    async def test_diagnostic_telemetry_rate_limiting_enforced(self) -> None:
        """Verify telemetry does not spam more than once per 2 seconds per event category."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey jarvis", sensitivity=0.5, temporal_verification_frames=2)
        )
        detector._state = WakeWordState.LISTENING
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_jarvis": 0.40}
        detector._model = mock_model

        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)

        with patch.object(detector._logger, "info") as mock_info:
            # Call 1: Emits confidence_activity
            await detector.detect(chunk)
            assert mock_info.call_count == 1

            # Call 2 (immediate, monotonic time barely changed): Suppressed by rate limit
            await detector.detect(chunk)
            assert mock_info.call_count == 1

            # Call 3 (simulate 2.5 seconds later): Emits again
            with patch("time.monotonic", return_value=detector._last_confidence_log_time + 2.5):
                await detector.detect(chunk)
                assert mock_info.call_count == 2
