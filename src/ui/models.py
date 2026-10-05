"""Data models and visual state definitions for the Addy ambient activation UI."""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class OverlayVisualState(str, Enum):
    """Visual animation states for the ambient overlay."""

    HIDDEN = "hidden"
    ACTIVATING = "activating"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    DEACTIVATING = "deactivating"
    ERROR = "error"


class OverlayConfig(BaseModel):
    """Configuration for the ambient activation UI overlay."""

    max_edge_width: int = Field(default=22, ge=4, le=60)
    min_edge_width: int = Field(default=8, ge=2, le=30)
    target_fps: int = Field(default=30, ge=15, le=60)
    fade_duration_ms: int = Field(default=250, ge=50, le=1000)

    # Ambient theme colors (Hex)
    color_primary: str = "#00d2ff"      # Neon Cyan / Electric Blue (Listening / Resting)
    color_secondary: str = "#9b51e0"    # Electric Purple (Activation / Speaking)
    color_processing: str = "#00f0ff"   # Shimmering bright cyan wave (Thinking)
    color_speaking: str = "#7928ca"     # Vibrant violet pulse (Speaking)
    color_error: str = "#ff3b30"        # Warning red/amber pulse (Error)

    # Windows transparency key
    transparency_key: str = "#010101"

    # Siri-style light field parameters
    origin_x: Optional[int] = None
    origin_y: Optional[int] = None
    glow_depth: int = Field(default=180, ge=30, le=400)

    # Headless mode for testing environments without GUI display
    headless: bool = False
