"""Factory for constructing wake-word detectors."""

from __future__ import annotations

from typing import Any

from src.config.logging import get_logger
from src.config.settings import WakeWordSettings, get_settings
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
from src.voice.wake.interfaces.detector import WakeWordDetector
from src.voice.wake.interfaces.models import WakeWordConfig

logger = get_logger("voice.wake.factory")


def create_wake_word_detector(
    settings: WakeWordSettings | str | None = None,
    **kwargs: Any,
) -> WakeWordDetector:
    """Create a WakeWordDetector instance based on configuration.

    Args:
        settings: Optional WakeWordSettings instance or detector name string. If omitted, loaded from get_settings().
        **kwargs: Overrides for detector parameters (e.g. phrase, detect_after_n_chunks, model_path).

    Returns:
        Configured WakeWordDetector instance.

    Raises:
        ValueError: If an unsupported detector name is specified.
    """
    raw_detector = kwargs.get("detector") or kwargs.get("provider")
    if isinstance(settings, str):
        detector_type = settings.lower().strip()
        settings = get_settings().wake_word
    elif settings is None:
        settings = get_settings().wake_word
        detector_val = raw_detector or getattr(settings, "provider", None) or settings.detector
        detector_type = str(detector_val).lower().strip()
    else:
        detector_val = raw_detector or getattr(settings, "provider", None) or settings.detector
        detector_type = str(detector_val).lower().strip()
    phrase = kwargs.get("phrase", settings.phrase)
    sensitivity = kwargs.get(
        "sensitivity",
        kwargs.get("threshold", getattr(settings, "effective_threshold", settings.sensitivity)),
    )
    cooldown = kwargs.get("cooldown_seconds", settings.cooldown_seconds)
    cooldown_frames = kwargs.get(
        "cooldown_frames", getattr(settings, "cooldown_frames", 12)
    )
    model_path = kwargs.get("model_path", settings.model_path)
    temporal_verification = kwargs.get(
        "temporal_verification_frames",
        getattr(settings, "temporal_verification_frames", 4),
    )

    config = WakeWordConfig(
        phrase=phrase,
        sensitivity=sensitivity,
        cooldown_seconds=cooldown,
        cooldown_frames=cooldown_frames,
        model_path=model_path,
        enabled=settings.enabled,
        temporal_verification_frames=temporal_verification,
    )

    logger.info(
        "wake_word_detector_created",
        detector=detector_type,
        phrase=phrase,
        effective_threshold=config.effective_threshold,
        effective_temporal_frames=config.temporal_verification_frames,
        cooldown_frames=config.cooldown_frames,
    )

    forbid_mock = kwargs.get("forbid_mock", False)
    if not forbid_mock:
        try:
            app_settings = get_settings()
            if app_settings.is_production and not kwargs.get("allow_mock", False):
                forbid_mock = True
        except Exception:
            pass

    if detector_type == "mock":
        if forbid_mock:
            from src.voice.wake.interfaces.exceptions import WakeWordConfigError
            raise WakeWordConfigError(
                "Mock wake-word detector is not permitted in production environments."
            )

        detect_after_n_chunks = kwargs.get("detect_after_n_chunks", 1)
        simulated_confidence = kwargs.get("simulated_confidence", 0.95)
        simulated_remaining_audio = kwargs.get("simulated_remaining_audio", None)
        simulate_error = kwargs.get("simulate_error", None)

        return MockWakeWordDetector(
            phrase=phrase,
            detect_after_n_chunks=detect_after_n_chunks,
            simulated_confidence=simulated_confidence,
            simulated_remaining_audio=simulated_remaining_audio,
            simulate_error=simulate_error,
            config=config,
        )

    if detector_type in ("openwakeword", "oww"):
        return OpenWakeWordDetector(
            config=config,
            model_path=model_path,
        )

    raise ValueError(
        f"Unsupported wake word detector: '{detector_type}'. "
        "Supported detectors are: 'mock', 'openwakeword'."
    )

