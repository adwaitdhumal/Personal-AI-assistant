"""SQLite repository implementation for Persistent Memory (M8).

Provides durable, file-based (or in-memory) SQLite storage for user memories.
Includes deterministic token-based search, WAL mode support, and thread-safe locking.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

from src.config.logging import get_logger
from src.memory.exceptions import MemoryNotFoundError, MemoryStorageError
from src.memory.models import Memory, MemoryCategory, MemorySearchResult, MemorySource

logger = get_logger("memory.repository")


class SQLiteMemoryRepository:
    """Thread-safe SQLite storage implementation for Memory objects."""

    def __init__(self, db_path: str | Path | None = "data/memory.db") -> None:
        if db_path is None:
            from src.utils.paths import get_default_database_path
            self.db_path = str(get_default_database_path())
        elif str(db_path) == ":memory:":
            self.db_path = ":memory:"
        else:
            from src.utils.paths import resolve_database_path
            self.db_path = str(resolve_database_path(db_path))

        self._lock = threading.Lock()
        self._is_memory_db = self.db_path == ":memory:"

        if not self._is_memory_db:
            db_file = Path(self.db_path)
            db_file.parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(
            self.db_path,
            check_same_thread=False,
            isolation_level=None,  # autocommit mode managed manually
        )
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema, indexes, and performance pragmas."""
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("PRAGMA foreign_keys = ON;")
                cur.execute("PRAGMA busy_timeout = 5000;")
                if not self._is_memory_db:
                    cur.execute("PRAGMA journal_mode = WAL;")
                    cur.execute("PRAGMA synchronous = NORMAL;")

                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS memories (
                        id TEXT PRIMARY KEY,
                        content TEXT NOT NULL,
                        category TEXT NOT NULL,
                        importance INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        source TEXT NOT NULL,
                        metadata_json TEXT NOT NULL DEFAULT '{}'
                    );
                    """
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_memories_created_at ON memories(created_at);"
                )
            except sqlite3.Error as exc:
                raise MemoryStorageError(f"Failed to initialize SQLite database: {exc}") from exc
            finally:
                cur.close()

    def _row_to_memory(self, row: sqlite3.Row) -> Memory:
        """Convert a database row into a validated Memory domain model."""
        try:
            metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else {}
        except Exception:
            metadata = {}

        return Memory(
            id=row["id"],
            content=row["content"],
            category=MemoryCategory(row["category"]),
            importance=row["importance"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            source=MemorySource(row["source"]),
            metadata=metadata,
        )

    def save(self, memory: Memory) -> Memory:
        """Persist a new memory record into SQLite."""
        sql = """
        INSERT INTO memories (id, content, category, importance, created_at, updated_at, source, metadata_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """
        metadata_str = json.dumps(memory.metadata)
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("BEGIN IMMEDIATE;")
                cur.execute(
                    sql,
                    (
                        memory.id,
                        memory.content,
                        memory.category.value,
                        memory.importance,
                        memory.created_at.isoformat(),
                        memory.updated_at.isoformat(),
                        memory.source.value,
                        metadata_str,
                    ),
                )
                cur.execute("COMMIT;")
                logger.debug("memory_persisted", memory_id=memory.id, category=memory.category.value)
                return memory
            except sqlite3.Error as exc:
                cur.execute("ROLLBACK;")
                raise MemoryStorageError(f"Failed to persist memory {memory.id}: {exc}") from exc
            finally:
                cur.close()

    def get_by_id(self, memory_id: str) -> Memory | None:
        """Retrieve a single memory by its unique ID."""
        sql = "SELECT * FROM memories WHERE id = ?;"
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(sql, (memory_id,))
                row = cur.fetchone()
                return self._row_to_memory(row) if row else None
            except sqlite3.Error as exc:
                raise MemoryStorageError(f"Failed to read memory {memory_id}: {exc}") from exc
            finally:
                cur.close()

    def list_all(
        self,
        limit: int = 50,
        offset: int = 0,
        category: MemoryCategory | None = None,
    ) -> list[Memory]:
        """List stored memories ordered by creation time descending."""
        bounded_limit = max(1, min(limit, 100))
        bounded_offset = max(0, offset)

        if category is not None:
            sql = "SELECT * FROM memories WHERE category = ? ORDER BY created_at DESC LIMIT ? OFFSET ?;"
            params: tuple[Any, ...] = (category.value, bounded_limit, bounded_offset)
        else:
            sql = "SELECT * FROM memories ORDER BY created_at DESC LIMIT ? OFFSET ?;"
            params = (bounded_limit, bounded_offset)

        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(sql, params)
                rows = cur.fetchall()
                return [self._row_to_memory(r) for r in rows]
            except sqlite3.Error as exc:
                raise MemoryStorageError(f"Failed to list memories: {exc}") from exc
            finally:
                cur.close()

    def update(self, memory: Memory) -> Memory:
        """Update an existing memory record."""
        sql = """
        UPDATE memories
        SET content = ?, category = ?, importance = ?, updated_at = ?, source = ?, metadata_json = ?
        WHERE id = ?;
        """
        now_utc = datetime.now(timezone.utc)
        updated_memory = memory.model_copy(update={"updated_at": now_utc})
        metadata_str = json.dumps(updated_memory.metadata)

        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("BEGIN IMMEDIATE;")
                cur.execute(
                    sql,
                    (
                        updated_memory.content,
                        updated_memory.category.value,
                        updated_memory.importance,
                        updated_memory.updated_at.isoformat(),
                        updated_memory.source.value,
                        metadata_str,
                        updated_memory.id,
                    ),
                )
                if cur.rowcount == 0:
                    cur.execute("ROLLBACK;")
                    raise MemoryNotFoundError(f"Memory {memory.id} not found for update.", memory_id=memory.id)
                cur.execute("COMMIT;")
                logger.debug("memory_updated", memory_id=updated_memory.id)
                return updated_memory
            except sqlite3.Error as exc:
                cur.execute("ROLLBACK;")
                raise MemoryStorageError(f"Failed to update memory {memory.id}: {exc}") from exc
            finally:
                cur.close()

    def delete(self, memory_id: str) -> bool:
        """Delete a memory record by ID. Returns True if deleted, False if not found."""
        sql = "DELETE FROM memories WHERE id = ?;"
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("BEGIN IMMEDIATE;")
                cur.execute(sql, (memory_id,))
                deleted = cur.rowcount > 0
                cur.execute("COMMIT;")
                if deleted:
                    logger.debug("memory_deleted", memory_id=memory_id)
                return deleted
            except sqlite3.Error as exc:
                cur.execute("ROLLBACK;")
                raise MemoryStorageError(f"Failed to delete memory {memory_id}: {exc}") from exc
            finally:
                cur.close()

    def clear(self) -> int:
        """Delete all stored memories from the database. Returns deleted count."""
        sql = "DELETE FROM memories;"
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("BEGIN IMMEDIATE;")
                cur.execute(sql)
                count = cur.rowcount
                cur.execute("COMMIT;")
                logger.info("all_memories_cleared", count=count)
                return count
            except sqlite3.Error as exc:
                cur.execute("ROLLBACK;")
                raise MemoryStorageError(f"Failed to clear memories: {exc}") from exc
            finally:
                cur.close()

    def count(self, category: MemoryCategory | None = None) -> int:
        """Return count of stored memories."""
        if category is not None:
            sql = "SELECT COUNT(*) FROM memories WHERE category = ?;"
            params = (category.value,)
        else:
            sql = "SELECT COUNT(*) FROM memories;"
            params = ()

        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(sql, params)
                return int(cur.fetchone()[0])
            except sqlite3.Error as exc:
                raise MemoryStorageError(f"Failed to count memories: {exc}") from exc
            finally:
                cur.close()

    def search(
        self,
        query: str,
        limit: int = 5,
        category: MemoryCategory | None = None,
    ) -> list[MemorySearchResult]:
        """Deterministic keyword and token-based search.

        Scores candidates based on:
        - Exact query substring match in content (+5.0)
        - Individual token matches in content (+2.0 per token)
        - Token matches in category name (+1.0 per token)
        - Scaled by memory importance (1.0 - 1.4x)
        """
        clean_query = query.strip()
        if not clean_query:
            return []

        # Extract search tokens
        tokens = [t.lower() for t in re.findall(r"\w+", clean_query) if len(t) >= 2]
        if not tokens:
            return []

        bounded_limit = max(1, min(limit, 20))

        # Retrieve candidate rows
        with self._lock:
            cur = self._conn.cursor()
            try:
                if category is not None:
                    cur.execute("SELECT * FROM memories WHERE category = ?;", (category.value,))
                else:
                    cur.execute("SELECT * FROM memories;")
                rows = cur.fetchall()
            except sqlite3.Error as exc:
                raise MemoryStorageError(f"Failed to search memories: {exc}") from exc
            finally:
                cur.close()

        scored_results: list[MemorySearchResult] = []
        lower_query = clean_query.lower()

        for row in rows:
            memory = self._row_to_memory(row)
            content_lower = memory.content.lower()
            category_lower = memory.category.value.lower()

            score = 0.0

            # 1. Exact query match bonus
            if lower_query in content_lower:
                score += 5.0

            # 2. Token matches in content and category
            for token in tokens:
                if token in content_lower:
                    score += 2.0
                if token in category_lower or (len(category_lower) >= 3 and category_lower in token):
                    score += 1.0

            # 3. Scale by importance (importance 1 = 1.0x, importance 5 = 1.4x)
            if score > 0.0:
                importance_factor = 1.0 + (memory.importance - 1) * 0.1
                final_score = round(score * importance_factor, 2)
                scored_results.append(MemorySearchResult(memory=memory, score=final_score))

        # Sort descending by score, then by creation date
        scored_results.sort(
            key=lambda r: (r.score, r.memory.created_at.timestamp()),
            reverse=True,
        )

        return scored_results[:bounded_limit]

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
