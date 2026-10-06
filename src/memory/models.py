"""Domain models for Persistent User Memory (M8).

Contains typed data models for memories, search results, categories, and sources.
All models are strictly typed and avoid leaking full raw private contents into structured logs.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class MemoryCategory(str, Enum):
    """Semantic category for stored memories."""

    PREFERENCE = "preference"
    PERSONAL = "personal"
    WORK = "work"
    PROJECT = "project"
    TECHNICAL = "technical"
    INSTRUCTION = "instruction"
    OTHER = "other"


class MemorySource(str, Enum):
    """Origin of the memory record."""

    USER_EXPLICIT = "user_explicit"
    TOOL = "tool"


class Memory(BaseModel):
    """A single persistent unit of user-approved knowledge.

    Privacy & Security Guarantees:
    - Never automatically scraped from background conversations.
    - Stored only upon explicit user request.
    - Content is bounded in length (max 1000 characters by default).
    - __repr__ and __str__ truncate content to prevent sensitive personal
      details from leaking into application logs or telemetry.
    """

    model_config = ConfigDict(frozen=True)

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    content: str = Field(min_length=1, max_length=1000)
    category: MemoryCategory = Field(default=MemoryCategory.PREFERENCE)
    importance: int = Field(default=1, ge=1, le=5)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source: MemorySource = Field(default=MemorySource.USER_EXPLICIT)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def __repr__(self) -> str:
        snippet = (
            self.content[:30] + "..." if len(self.content) > 30 else self.content
        )
        return (
            f"Memory(id={self.id!r}, category={self.category.value!r}, "
            f"importance={self.importance}, length={len(self.content)}, "
            f"preview={snippet!r}, created_at={self.created_at.isoformat()!r})"
        )

    def __str__(self) -> str:
        return self.__repr__()


class MemorySearchResult(BaseModel):
    """Result of a deterministic search over stored memories."""

    model_config = ConfigDict(frozen=True)

    memory: Memory
    score: float = Field(ge=0.0)
