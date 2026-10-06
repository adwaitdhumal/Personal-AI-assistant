"""Persistent User Memory subsystem (M8)."""

from src.memory.exceptions import (
    MemoryError,
    MemoryLimitExceededError,
    MemoryNotFoundError,
    MemoryStorageError,
    MemoryValidationError,
    SecretDetectedError,
)
from src.memory.models import (
    Memory,
    MemoryCategory,
    MemorySearchResult,
    MemorySource,
)
from src.memory.protocols import MemoryRepository
from src.memory.repository import SQLiteMemoryRepository
from src.memory.secrets import detect_secrets
from src.memory.service import MemoryService

__all__ = [
    "Memory",
    "MemoryCategory",
    "MemoryError",
    "MemoryLimitExceededError",
    "MemoryNotFoundError",
    "MemoryRepository",
    "MemorySearchResult",
    "MemoryService",
    "MemorySource",
    "MemoryStorageError",
    "MemoryValidationError",
    "SQLiteMemoryRepository",
    "SecretDetectedError",
    "detect_secrets",
]
