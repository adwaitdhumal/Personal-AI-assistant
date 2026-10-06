"""Protocol abstractions for the Persistent Memory subsystem (M8)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.memory.models import Memory, MemoryCategory, MemorySearchResult


@runtime_checkable
class MemoryRepository(Protocol):
    """Abstract interface for storing and querying persistent user memories."""

    def save(self, memory: Memory) -> Memory:
        """Persist a new memory record."""
        ...

    def get_by_id(self, memory_id: str) -> Memory | None:
        """Retrieve a memory record by its unique ID."""
        ...

    def search(
        self,
        query: str,
        limit: int = 5,
        category: MemoryCategory | None = None,
    ) -> list[MemorySearchResult]:
        """Search memories using deterministic token and keyword matching."""
        ...

    def list_all(
        self,
        limit: int = 50,
        offset: int = 0,
        category: MemoryCategory | None = None,
    ) -> list[Memory]:
        """List stored memories ordered by creation time descending."""
        ...

    def update(self, memory: Memory) -> Memory:
        """Update an existing memory record."""
        ...

    def delete(self, memory_id: str) -> bool:
        """Delete a memory record by ID. Returns True if deleted, False if not found."""
        ...

    def clear(self) -> int:
        """Delete all stored memories. Returns count of deleted records."""
        ...

    def count(self, category: MemoryCategory | None = None) -> int:
        """Return total count of stored memories, optionally filtered by category."""
        ...

    def close(self) -> None:
        """Close the storage connection."""
        ...
