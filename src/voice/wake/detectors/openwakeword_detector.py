"""openWakeWord integration detector for local neural wake-word detection."""

from __future__ import annotations

import io
import os
import time
import wave
from typing import Any

from src.config.logging import get_logger
from src.utils.paths import resolve_model_path
from src.voice.interfaces.models import AudioData
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.exceptions import (
    WakeWordConfigError,
    WakeWordEngineUnavailableError,
    WakeWordError,
)
from src.voice.wake.interfaces.models import (
    WakeDetectionResult,
    WakeWordConfig,
    WakeWordState,
)

logger = get_logger("voice.wake.openwakeword")

try:
    import openwakeword
    from openwakeword.model import Model as OWWModel

    _HAS_OPENWAKEWORD = True
except ImportError:
    _HAS_OPENWAKEWORD = False
    OWWModel = None  # type: ignore[assignment, misc]


# Standard out-of-the-box pre-trained models shipped with openWakeWord
BUILTIN_PRETRAINED_MODELS = {
    "alexa",
    "hey_jarvis",
    "hey jarvis",
    "hey_mycroft",
    "hey mycroft",
    "timer",
    "weather",
}


class OpenWakeWordDetector:
    """Production integration point for openWakeWord local neural models.

    Uses ONNX runtime for low-latency, privacy-first local wake word detection.
    Pre-trained weights are available for 'alexa', 'hey_jarvis', 'hey_mycroft', etc.
    Custom phrases like 'Hey Addy' require a trained custom ONNX model specified
    via `model_path`.
    """

    def __init__(
        self,
        config: WakeWordConfig | None = None,
        model_path: str | None = None,
    ) -> None:
        self._config = config or WakeWordConfig()
        self._model_path = model_path or self._config.model_path
        self._phrase = self._config.phrase
        self._state = WakeWordState.UNINITIALIZED
        self._model: Any = None
        self._consecutive_hits: int = 0
        self._cooldown_remaining_frames: int = 0
        self._logger = get_logger("voice.wake.openwakeword")
        self._last_reset_log_time: float = 0.0
        self._last_crossing_log_time: float = 0.0
        self._last_confidence_log_time: float = 0.0

    @property
    def is_available(self) -> bool:
        """True if openwakeword package is installed and can be imported."""
        return _HAS_OPENWAKEWORD

    @property
    def state(self) -> WakeWordState:
        """Current lifecycle state."""
        return self._state

    @property
    def phrase(self) -> str:
        """Target wake phrase."""
        return self._phrase

    @property
    def model_path(self) -> str | None:
        """Path to custom ONNX model, if configured."""
        return self._model_path

    async def start(self) -> None:
        """Initialize the openWakeWord model or reuse warm instance."""
        if self._model is not None:
            self._consecutive_hits = 0
            # Reset openWakeWord model prediction and preprocessor buffers so
            # past speech or transient features do not leak into this session
            if hasattr(self._model, "reset"):
                try:
                    self._model.reset()
                except Exception as e:
                    self._logger.debug("openwakeword_model_reset_failed", error=str(e))
            # Preserve self._cooldown_remaining_frames if active; do not blindly set to zero
            self._state = WakeWordState.LISTENING
            return

        if not _HAS_OPENWAKEWORD:
            self._state = WakeWordState.ERROR
            raise WakeWordEngineUnavailableError(
                "openWakeWord is not installed. To use local neural wake word detection, "
                "install with 'pip install -e \".[wake]\"' or 'pip install openwakeword'."
            )

        norm_phrase = self._phrase.lower().strip()

        # Check if custom model file is needed
        if norm_phrase not in BUILTIN_PRETRAINED_MODELS and not self._model_path:
            self._state = WakeWordState.ERROR
            raise WakeWordConfigError(
                f"openWakeWord does not ship with pre-trained weights for custom phrase '{self._phrase}'. "
                "To detect this phrase, train a custom ONNX model and configure its file path via "
                "WAKE_WORD_MODEL_PATH or model_path. Pre-trained phrases available out-of-the-box are: "
                f"{sorted(BUILTIN_PRETRAINED_MODELS)}."
            )

        resolved_path = resolve_model_path(self._model_path) if self._model_path else None
        target_model_file = str(resolved_path) if resolved_path else None

        if target_model_file and not os.path.isfile(target_model_file):
            self._state = WakeWordState.ERROR
            raise WakeWordConfigError(
                f"Configured wake word model file does not exist: {self._model_path}"
            )

        try:
            target_model = target_model_file if target_model_file else norm_phrase.replace(" ", "_")

            # Verify and log model SHA-256 for provenance
            if target_model_file and os.path.isfile(target_model_file):
                import hashlib
                with open(target_model_file, "rb") as mf:
                    model_sha256 = hashlib.sha256(mf.read()).hexdigest()
                is_champion = (model_sha256 == "882902a0ff4a0fd80e913fe43b60c3b438da95c0199c882415b83fdb0ebecd6d")
                self._logger.info(
                    "openwakeword_model_verified",
                    phrase=self._phrase,
                    model_path=target_model_file,
                    sha256=model_sha256,
                    champion_verified=is_champion,
                )

            self._model = OWWModel(
                wakeword_models=[target_model],
                inference_framework="onnx",
            )
            self._state = WakeWordState.LISTENING
            self._logger.info(
                "openwakeword_initialized",
                phrase=self._phrase,
                model=target_model,
                temporal_frames=getattr(self._config, "temporal_verification_frames", 4),
                threshold=getattr(self._config, "effective_threshold", self._config.sensitivity),
                cooldown_frames=getattr(self._config, "cooldown_frames", 12),
            )
        except Exception as e:
            self._state = WakeWordState.ERROR
            raise WakeWordError(f"Failed to load openWakeWord model: {e}") from e

    async def stop(self) -> None:
        """Stop detection and release model resources."""
        self._model = None
        self._consecutive_hits = 0
        self._cooldown_remaining_frames = 0
        self._state = WakeWordState.STOPPED

    def close(self) -> None:
        """Synchronously release model resources."""
        self._model = None
        self._consecutive_hits = 0
        self._cooldown_remaining_frames = 0
        self._state = WakeWordState.STOPPED

    async def cancel(self) -> None:
        """Cancel listening."""
        self._consecutive_hits = 0
        if self._model is not None and hasattr(self._model, "reset"):
            try:
                self._model.reset()
            except Exception:
                pass
        self._state = WakeWordState.IDLE

    def reset(self) -> None:
        """Reset internal consecutive frame counts, cooldown, and model prediction buffer."""
        self._consecutive_hits = 0
        self._cooldown_remaining_frames = 0
        if self._model is not None:
            self._state = WakeWordState.LISTENING
            if hasattr(self._model, "reset"):
                self._model.reset()

    async def detect(self, audio: AudioData) -> WakeDetectionResult:
        """Process an audio chunk through openWakeWord."""
        if self._state != WakeWordState.LISTENING or self._model is None:
            return WakeDetectionResult(
                detected=False,
                phrase=self._phrase,
                confidence=0.0,
                timestamp=time.time(),
            )

        # Extract raw 16-bit PCM samples
        pcm_bytes = self._extract_pcm(audio)
        if len(pcm_bytes) == 0:
            return WakeDetectionResult(
                detected=False,
                phrase=self._phrase,
                confidence=0.0,
                timestamp=time.time(),
            )

        try:
            import numpy as np

            # openWakeWord expects 16-bit integer numpy array
            samples = np.frombuffer(pcm_bytes, dtype=np.int16)
            predictions = self._model.predict(samples)

            effective_threshold = getattr(
                self._config, "effective_threshold", self._config.sensitivity
            )

            # Evaluate confidence against sensitivity threshold
            max_conf = 0.0
            score_meets_threshold = False
            for model_name, score in predictions.items():
                if float(score) > max_conf:
                    max_conf = float(score)
                if float(score) >= effective_threshold:
                    score_meets_threshold = True

            min_consecutive = getattr(self._config, "temporal_verification_frames", 2)
            cooldown_target_frames = getattr(self._config, "cooldown_frames", 12)

            prev_consecutive = self._consecutive_hits

            # Enforce cooldown frame suppression
            if self._cooldown_remaining_frames > 0:
                self._cooldown_remaining_frames -= 1
                score_meets_threshold = False
                self._consecutive_hits = 0

            if score_meets_threshold:
                self._consecutive_hits += 1
            else:
                self._consecutive_hits = 0

            reset_logged = False
            if prev_consecutive > 0 and self._consecutive_hits == 0:
                reset_logged = True
                now_mono = time.monotonic()
                if now_mono - self._last_reset_log_time >= 2.0:
                    self._last_reset_log_time = now_mono
                    self._logger.info(
                        "openwakeword_consecutive_reset",
                        confidence=round(max_conf, 4),
                        threshold=round(effective_threshold, 4),
                        consecutive_hits=0,
                        required_consecutive=min_consecutive,
                        previous_consecutive=prev_consecutive,
                        cooldown_remaining=self._cooldown_remaining_frames,
                    )
                else:
                    self._logger.debug(
                        "openwakeword_consecutive_reset",
                        previous_consecutive=prev_consecutive,
                        max_conf=max_conf,
                        effective_threshold=effective_threshold,
                        cooldown_remaining=self._cooldown_remaining_frames,
                    )

            detected = self._consecutive_hits >= min_consecutive

            if detected:
                self._state = WakeWordState.DETECTED
                self._consecutive_hits = 0
                self._cooldown_remaining_frames = cooldown_target_frames
                self._logger.info(
                    "openwakeword_triggered",
                    phrase=self._phrase,
                    confidence=max_conf,
                    temporal_verified_frames=min_consecutive,
                    cooldown_frames=cooldown_target_frames,
                )
                return WakeDetectionResult(
                    detected=True,
                    phrase=self._phrase,
                    confidence=max_conf,
                    timestamp=time.time(),
                    metadata={
                        "engine": "openwakeword",
                        "predictions": predictions,
                        "temporal_verified_frames": min_consecutive,
                        "cooldown_frames": cooldown_target_frames,
                        "peak_confidence": max_conf,
                        "consecutive_hits": min_consecutive,
                    },
                )

            # Rate-limited INFO diagnostics for threshold crossing and near-threshold confidence
            now_mono = time.monotonic()
            if score_meets_threshold and not detected:
                if now_mono - self._last_crossing_log_time >= 2.0:
                    self._last_crossing_log_time = now_mono
                    self._logger.info(
                        "openwakeword_threshold_crossing",
                        confidence=round(max_conf, 4),
                        threshold=round(effective_threshold, 4),
                        consecutive_hits=self._consecutive_hits,
                        required_consecutive=min_consecutive,
                    )
            elif max_conf >= 0.25 and not detected and not reset_logged:
                if now_mono - self._last_confidence_log_time >= 2.0:
                    self._last_confidence_log_time = now_mono
                    self._logger.info(
                        "openwakeword_confidence_activity",
                        confidence=round(max_conf, 4),
                        threshold=round(effective_threshold, 4),
                        consecutive_hits=self._consecutive_hits,
                        required_consecutive=min_consecutive,
                    )

            if max_conf >= 0.2 or self._consecutive_hits > 0:
                self._logger.debug(
                    "openwakeword_frame_score",
                    max_conf=max_conf,
                    consecutive_hits=self._consecutive_hits,
                    min_consecutive=min_consecutive,
                    effective_threshold=effective_threshold,
                    cooldown_remaining=self._cooldown_remaining_frames,
                )

            return WakeDetectionResult(
                detected=False,
                phrase=self._phrase,
                confidence=max_conf,
                timestamp=time.time(),
                metadata={
                    "engine": "openwakeword",
                    "consecutive_hits": self._consecutive_hits,
                    "cooldown_remaining": self._cooldown_remaining_frames,
                    "peak_confidence": max_conf,
                },
            )
        except Exception as e:
            self._logger.warning("openwakeword_prediction_failed", error=str(e))
            return WakeDetectionResult(
                detected=False,
                phrase=self._phrase,
                confidence=0.0,
                timestamp=time.time(),
                metadata={"error": str(e)},
            )

    def _extract_pcm(self, audio: AudioData) -> bytes:
        """Extract raw PCM bytes from AudioData."""
        if audio.format.lower() == "wav" and len(audio.content) > 44:
            try:
                with wave.open(io.BytesIO(audio.content), "rb") as wf:
                    return wf.readframes(wf.getnframes())
            except Exception:
                return audio.content[44:]
        return audio.content

