"""Unit tests for 'Hey Addy' custom ONNX wake-word model and detector integration.

Covers:
- Model existence and size verification
- ONNX Runtime session initialization
- Input and output tensor shape and type contracts ([1, 16, 96] -> [1, 1])
- Deterministic inference and probability range [0, 1]
- Invalid model handling and missing model handling
- OpenWakeWordDetector integration with real ONNX weights
- Sensitivity threshold configuration
- Offline evaluation metrics helper functions
- Production resource path resolution
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest
import numpy as np

import onnxruntime as ort

from src.utils.paths import get_resource_path
from src.voice.interfaces.models import AudioData
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
from src.voice.wake.interfaces.exceptions import WakeWordConfigError, WakeWordError
from src.voice.wake.interfaces.models import WakeWordConfig, WakeWordState
from scripts.evaluate_hey_addy import measure_model_load_time, measure_inference_latency

MODEL_PATH = Path("models/hey_addy.onnx")


class TestHeyAddyModel:
    """Tests verifying models/hey_addy.onnx contracts and behavior."""

    def test_model_file_exists_and_non_empty(self) -> None:
        """Verify the trained ONNX model exists and has expected size (>50 KB)."""
        assert MODEL_PATH.is_file(), f"Model file missing at {MODEL_PATH.resolve()}"
        size_kb = MODEL_PATH.stat().st_size / 1024
        assert size_kb > 50, f"Model file too small: {size_kb:.1f} KB"
        assert size_kb < 5000, f"Model file unexpectedly large: {size_kb:.1f} KB"

    def test_model_loading_onnxruntime(self) -> None:
        """Verify ONNX Runtime successfully initializes session on CPU."""
        sess = ort.InferenceSession(str(MODEL_PATH), providers=["CPUExecutionProvider"])
        assert sess is not None

    def test_onnx_tensor_contract(self) -> None:
        """Verify input tensor [1, 16, 96] and output tensor [1, 1] float contracts."""
        sess = ort.InferenceSession(str(MODEL_PATH), providers=["CPUExecutionProvider"])
        inputs = sess.get_inputs()
        outputs = sess.get_outputs()

        assert len(inputs) == 1
        assert inputs[0].type == "tensor(float)"
        assert inputs[0].shape == [1, 16, 96]

        assert len(outputs) == 1
        assert outputs[0].type == "tensor(float)"
        assert outputs[0].shape == [1, 1]

    def test_deterministic_inference_and_bounds(self) -> None:
        """Verify inference is deterministic and returns probabilities in [0.0, 1.0]."""
        sess = ort.InferenceSession(str(MODEL_PATH), providers=["CPUExecutionProvider"])
        input_name = sess.get_inputs()[0].name

        rng = np.random.RandomState(42)
        dummy_input = rng.randn(1, 16, 96).astype(np.float32)

        out1 = sess.run(None, {input_name: dummy_input})[0]
        out2 = sess.run(None, {input_name: dummy_input})[0]

        np.testing.assert_allclose(out1, out2, rtol=1e-5, atol=1e-5)
        score = float(out1[0, 0])
        assert 0.0 <= score <= 1.0

    def test_missing_model_raises_config_error(self) -> None:
        """Verify detector raises WakeWordConfigError when custom model path is missing."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="Hey Addy"),
            model_path="models/non_existent_wake_word.onnx",
        )
        with pytest.raises(WakeWordConfigError, match="model file does not exist"):
            import asyncio
            asyncio.run(detector.start())
        assert detector.state == WakeWordState.ERROR

    def test_invalid_corrupted_model_raises_error(self, tmp_path: Path) -> None:
        """Verify detector raises WakeWordError when ONNX model file is corrupted."""
        bad_file = tmp_path / "corrupted.onnx"
        bad_file.write_bytes(b"NOT_A_VALID_ONNX_FILE_GARBAGE")

        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="Hey Addy"),
            model_path=str(bad_file),
        )
        with pytest.raises(WakeWordError, match="Failed to load openWakeWord model"):
            import asyncio
            asyncio.run(detector.start())
        assert detector.state == WakeWordState.ERROR

    async def test_openwakeword_detector_integration_with_real_model(self) -> None:
        """Verify OpenWakeWordDetector loads models/hey_addy.onnx and processes chunks."""
        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="Hey Addy", sensitivity=0.55),
            model_path=str(MODEL_PATH),
        )
        await detector.start()
        assert detector.state == WakeWordState.LISTENING

        # Feed silence chunk
        chunk = AudioData.from_pcm(b"\x00\x00" * 1280)
        res = await detector.detect(chunk)

        assert res.detected is False
        assert 0.0 <= res.confidence <= 1.0
        assert res.phrase == "Hey Addy"
        assert res.metadata.get("engine") == "openwakeword"

        await detector.stop()
        assert detector.state == WakeWordState.STOPPED

    async def test_threshold_sensitivity_configuration(self) -> None:
        """Verify detector respects sensitivity threshold."""
        detector_high = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="Hey Addy", sensitivity=0.99),
            model_path=str(MODEL_PATH),
        )
        detector_low = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="Hey Addy", sensitivity=0.00),
            model_path=str(MODEL_PATH),
        )
        assert detector_high._config.sensitivity == 0.99
        assert detector_low._config.sensitivity == 0.00

    def test_evaluation_benchmark_helpers(self) -> None:
        """Verify evaluation benchmark measurement functions run successfully."""
        load_time_ms, sess = measure_model_load_time(MODEL_PATH, runs=2)
        assert load_time_ms > 0.0
        assert sess is not None

        latency_stats = measure_inference_latency(sess, runs=10)
        assert latency_stats["avg_ms"] > 0.0
        assert latency_stats["min_ms"] <= latency_stats["max_ms"]

    def test_production_resource_path_resolution(self) -> None:
        """Verify get_resource_path resolves models/hey_addy.onnx."""
        res_path = get_resource_path("models/hey_addy.onnx")
        assert res_path.is_file()
