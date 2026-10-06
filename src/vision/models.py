"""Domain models for Screen Vision and Understanding (M7).

Contains typed data models for captured screenshots, vision requests,
and structured vision responses.
All models are strictly typed and avoid leaking raw image bytes in logs/repr.
"""

from __future__ import annotations

import base64
import io
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from PIL import Image


class Screenshot(BaseModel):
    """In-memory representation of a captured screen buffer.

    Privacy & Security Guarantees:
    - Never stores images on disk unless explicitly demanded.
    - Image bytes are held in memory only.
    - __repr__ and __str__ explicitly suppress raw image bytes to prevent
      sensitive binary data or pixel structures from leaking into logs.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    image_bytes: bytes
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    monitor: int | None = 1
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    format: str = "PNG"

    @property
    def size_bytes(self) -> int:
        """Size of the image buffer in bytes."""
        return len(self.image_bytes)

    def to_base64(self) -> str:
        """Encode image bytes as base64 string."""
        return base64.b64encode(self.image_bytes).decode("ascii")

    def to_data_url(self) -> str:
        """Return base64 data URL formatted for vision APIs."""
        mime_type = "image/png" if self.format.upper() == "PNG" else "image/jpeg"
        return f"data:{mime_type};base64,{self.to_base64()}"

    def to_pil_image(self) -> Image.Image:
        """Convert in-memory bytes to PIL Image object."""
        return Image.open(io.BytesIO(self.image_bytes))

    def __repr__(self) -> str:
        return (
            f"Screenshot(width={self.width}, height={self.height}, "
            f"monitor={self.monitor}, format='{self.format}', "
            f"size_bytes={self.size_bytes}, timestamp='{self.timestamp.isoformat()}')"
        )

    def __str__(self) -> str:
        return self.__repr__()


class VisionRequest(BaseModel):
    """Encapsulates a user instruction or query targeted at the screen."""

    model_config = ConfigDict(frozen=True)

    instruction: str = Field(min_length=1, max_length=1000)
    monitor: int | None = None
    detail: str = Field(default="auto", pattern=r"^(auto|low|high)$")
    max_tokens: int = Field(default=1024, ge=64, le=4096)


class VisionResponse(BaseModel):
    """Structured understanding returned by a VisionProvider."""

    model_config = ConfigDict(frozen=True)

    answer: str = Field(description="Natural language analysis answering the prompt.")
    detected_text: list[str] = Field(default_factory=list, description="Key text lines extracted from screen.")
    objects: list[str] = Field(default_factory=list, description="Visual UI elements or objects observed.")
    applications: list[str] = Field(default_factory=list, description="Identified open or active applications.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Estimated confidence score.")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Provider and performance metadata.")

    def summary_text(self) -> str:
        """User-friendly summary of the vision response."""
        parts = [self.answer]
        if self.applications:
            parts.append(f"Applications: {', '.join(self.applications)}")
        return "\n\n".join(parts)

