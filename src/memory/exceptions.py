"""Exception hierarchy for the Persistent Memory subsystem (M8)."""

from __future__ import annotations


class MemoryError(Exception):
    """Base exception for all memory subsystem errors."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class MemoryNotFoundError(MemoryError):
    """Raised when a requested memory ID does not exist."""

    def __init__(self, message: str, memory_id: str | None = None) -> None:
        super().__init__(message)
        self.memory_id = memory_id


class MemoryValidationError(MemoryError):
    """Raised when memory content or fields fail validation."""


class SecretDetectedError(MemoryError):
    """Raised when input text contains obvious secrets, credentials, or keys."""

    def __init__(self, message: str, secret_type: str = "credential") -> None:
        super().__init__(message)
        self.secret_type = secret_type


class MemoryStorageError(MemoryError):
    """Raised when SQLite or persistence storage operations fail."""


class MemoryLimitExceededError(MemoryError):
    """Raised when resource limits (max content length, max records) are exceeded."""
