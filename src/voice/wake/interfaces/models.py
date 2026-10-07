"""Data models for wake word detection."""

from __future__ import annotations

import time
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from src.voice.interfaces.models import AudioData


class WakeWordState(str, Enum):
    """Lifecycle state of a wake-word detector."""

    UNINITIALIZED = "uninitialized"
    IDLE = "idle"
    LISTENING = "listening"
    DETECTED = "detected"
    STOPPED = "stopped"
    ERROR = "error"


class WakeWordConfig(BaseModel):
    """Configuration model for wake word detection."""

    phrase: str = "Hey Addy"
    sensitivity: float = Field(default=0.5, ge=0.0, le=1.0)
    cooldown_seconds: float = Field(default=2.0, ge=0.0, le=30.0)
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    chunk_size: int = Field(default=1280, ge=160, le=8000)  # ~80ms at 16kHz
    model_path: str | None = None
    enabled: bool = True
    temporal_verification_frames: int = Field(default=1, ge=1, le=10)


class WakeDetectionResult(BaseModel):
    """Structured result returned by a wake word detector."""

    detected: bool
    phrase: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    timestamp: float = Field(default_factory=time.time)
    audio_offset_ms: float = 0.0
    remaining_audio: AudioData | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

