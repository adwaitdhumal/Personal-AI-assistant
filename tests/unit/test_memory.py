"""Unit tests for Persistent User Memory (M8).

Covers:
- Domain models (Memory, MemoryCategory, MemorySource, MemorySearchResult)
- Privacy string representation (__repr__, __str__)
- Secret and credential detection (detect_secrets)
- SQLite repository CRUD, filtering, counts, limits
- Deterministic token search scoring and sorting
- File-based persistence across restarts (closing & reopening)
- MemoryService business logic, validation, bounds, and context formatting
- Memory tools (remember, search_memory, list_memories, delete_memory, clear_memory)
- Permission policy enforcement and argument safety
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.config.settings import MemorySettings
from src.memory.exceptions import (
    MemoryNotFoundError,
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
from src.tools.memory import (
    ClearMemoryTool,
    DeleteMemoryTool,
    ListMemoriesTool,
    RememberTool,
    SearchMemoryTool,
)
from src.tools.permissions.models import PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.windows import create_default_windows_registry


# =============================================================================
# 1. Domain Models & Privacy
# =============================================================================


class TestMemoryModels:
    """Tests for Memory and related models."""

    def test_memory_defaults_and_fields(self) -> None:
        mem = Memory(content="User prefers dark mode.")
        assert mem.id is not None
        assert len(mem.id) > 10
        assert mem.content == "User prefers dark mode."
        assert mem.category == MemoryCategory.PREFERENCE
        assert mem.importance == 1
        assert mem.source == MemorySource.USER_EXPLICIT
        assert isinstance(mem.created_at, datetime)
        assert isinstance(mem.updated_at, datetime)
        assert mem.metadata == {}

    def test_memory_privacy_representation(self) -> None:
        sensitive_content = "My very private personal address and details in this string."
        mem = Memory(content=sensitive_content)
        repr_str = repr(mem)
        str_str = str(mem)

        # Repr must show truncated preview and metadata, not unbounded dump
        assert mem.id in repr_str
        assert "preference" in repr_str
        assert "length=" in repr_str
        assert repr_str == str_str

    def test_memory_content_validation(self) -> None:
        with pytest.raises(Exception):
            Memory(content="")  # empty content rejected

        with pytest.raises(Exception):
            Memory(content="a" * 1001)  # exceeding 1000 chars rejected


# =============================================================================
# 2. Secret & Credential Detection
# =============================================================================


class TestSecretDetection:
    """Tests for detect_secrets safeguard."""

    def test_safe_content_passes(self) -> None:
        safe_inputs = [
            "User's preferred programming language is Python.",
            "My name is Adwait.",
            "Remember that I like coffee in the morning.",
            "I work as a software architect.",
            "My favorite editor is VS Code.",
        ]
        for text in safe_inputs:
            has_secret, reason = detect_secrets(text)
            assert has_secret is False
            assert reason == ""

    def test_openai_api_key_detected(self) -> None:
        has_secret, reason = detect_secrets("My key is sk-abcdefghijklmnopqrstuvwxyz1234567890")
        assert has_secret is True
        assert "OpenAI API Key" in reason

    def test_github_token_detected(self) -> None:
        has_secret, reason = detect_secrets("ghp_1234567890abcdefghijklmnopqrstuvwxyz")
        assert has_secret is True
        assert "GitHub Token" in reason

    def test_aws_access_key_detected(self) -> None:
        has_secret, reason = detect_secrets("Credentials: AKIAIOSFODNN7EXAMPLE")
        assert has_secret is True
        assert "AWS Access Key" in reason

    def test_private_key_detected(self) -> None:
        has_secret, reason = detect_secrets("-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA0...")
        assert has_secret is True
        assert "Private Key" in reason

    def test_explicit_password_detected(self) -> None:
        has_secret, reason = detect_secrets("password = superSecretPassword123")
        assert has_secret is True
        assert "Password" in reason

    def test_jwt_token_detected(self) -> None:
        jwt = "eyJhGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4ifQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        has_secret, reason = detect_secrets(jwt)
        assert has_secret is True
        assert "JSON Web Token" in reason


# =============================================================================
# 3. SQLite Repository CRUD & Persistence
# =============================================================================


class TestSQLiteMemoryRepository:
    """Tests for SQLite storage layer."""

    def test_repository_conforms_to_protocol(self) -> None:
        repo = SQLiteMemoryRepository(db_path=":memory:")
        assert isinstance(repo, MemoryRepository)
        repo.close()

    def test_crud_lifecycle(self) -> None:
        repo = SQLiteMemoryRepository(db_path=":memory:")

        # 1. Save
        mem = Memory(
            content="User prefers Python for backend development.",
            category=MemoryCategory.TECHNICAL,
            importance=4,
        )
        saved = repo.save(mem)
        assert saved.id == mem.id
        assert repo.count() == 1
        assert repo.count(MemoryCategory.TECHNICAL) == 1
        assert repo.count(MemoryCategory.PERSONAL) == 0

        # 2. Get by ID
        fetched = repo.get_by_id(mem.id)
        assert fetched is not None
        assert fetched.content == mem.content
        assert fetched.category == MemoryCategory.TECHNICAL
        assert fetched.importance == 4

        # 3. List
        all_mems = repo.list_all()
        assert len(all_mems) == 1
        assert all_mems[0].id == mem.id

        # 4. Update
        updated = repo.update(
            fetched.model_copy(update={"content": "User prefers Python and Rust for backend."})
        )
        assert updated.content == "User prefers Python and Rust for backend."
        refetched = repo.get_by_id(mem.id)
        assert refetched is not None
        assert refetched.content == "User prefers Python and Rust for backend."

        # 5. Delete
        deleted = repo.delete(mem.id)
        assert deleted is True
        assert repo.get_by_id(mem.id) is None
        assert repo.count() == 0

        # Delete non-existent
        assert repo.delete(mem.id) is False

        repo.close()

    def test_deterministic_search(self) -> None:
        repo = SQLiteMemoryRepository(db_path=":memory:")

        repo.save(Memory(content="User prefers dark theme in editors.", category=MemoryCategory.PREFERENCE))
        repo.save(Memory(content="User favorite programming language is Python.", category=MemoryCategory.PREFERENCE, importance=5))
        repo.save(Memory(content="User is building a desktop assistant in Python.", category=MemoryCategory.PROJECT))
        repo.save(Memory(content="User name is Adwait.", category=MemoryCategory.PERSONAL))

        # Search for "python"
        results = repo.search("python")
        assert len(results) == 2
        # Highest importance should score highest
        assert results[0].memory.content == "User favorite programming language is Python."

        # Search with category filter
        proj_results = repo.search("python", category=MemoryCategory.PROJECT)
        assert len(proj_results) == 1
        assert proj_results[0].memory.category == MemoryCategory.PROJECT

        # Empty / whitespace search
        assert repo.search("   ") == []
        assert repo.search("zzzznotfoundzzzz") == []

        repo.close()

    def test_clear_all_memories(self) -> None:
        repo = SQLiteMemoryRepository(db_path=":memory:")
        repo.save(Memory(content="Memory 1"))
        repo.save(Memory(content="Memory 2"))
        repo.save(Memory(content="Memory 3"))
        assert repo.count() == 3

        cleared_count = repo.clear()
        assert cleared_count == 3
        assert repo.count() == 0
        repo.close()

    def test_persistence_across_restart(self, tmp_path: Path) -> None:
        """MANDATORY TEST: Memory must survive closing and reopening the SQLite database."""
        db_file = tmp_path / "test_restart_memory.db"

        # Session 1: Create memory and close
        repo1 = SQLiteMemoryRepository(db_path=db_file)
        mem = Memory(
            content="User prefers concise answers across restarts.",
            category=MemoryCategory.INSTRUCTION,
            importance=5,
        )
        repo1.save(mem)
        saved_id = mem.id
        repo1.close()

        # Session 2: Open brand-new repository instance on same database file
        repo2 = SQLiteMemoryRepository(db_path=db_file)
        retrieved = repo2.get_by_id(saved_id)

        assert retrieved is not None
        assert retrieved.id == saved_id
        assert retrieved.content == "User prefers concise answers across restarts."
        assert retrieved.category == MemoryCategory.INSTRUCTION
        assert retrieved.importance == 5
        repo2.close()


# =============================================================================
# 4. MemoryService
# =============================================================================


class TestMemoryService:
    """Tests for MemoryService business logic and async coordination."""

    @pytest.mark.asyncio
    async def test_remember_and_get(self) -> None:
        service = MemoryService(
            repository=SQLiteMemoryRepository(db_path=":memory:"),
            settings=MemorySettings(max_content_length=500),
        )

        mem = await service.remember(
            content="User name is Adwait.",
            category=MemoryCategory.PERSONAL,
            importance=3,
        )
        assert mem.content == "User name is Adwait."
        assert mem.category == MemoryCategory.PERSONAL

        fetched = await service.get(mem.id)
        assert fetched is not None
        assert fetched.id == mem.id

    @pytest.mark.asyncio
    async def test_remember_empty_content_raises_validation_error(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        with pytest.raises(MemoryValidationError):
            await service.remember("")

        with pytest.raises(MemoryValidationError):
            await service.remember("    ")

    @pytest.mark.asyncio
    async def test_remember_exceeding_max_length_raises_validation_error(self) -> None:
        service = MemoryService(
            repository=SQLiteMemoryRepository(db_path=":memory:"),
            settings=MemorySettings(max_content_length=50),
        )
        with pytest.raises(MemoryValidationError):
            await service.remember("A" * 51)

    @pytest.mark.asyncio
    async def test_remember_secret_raises_secret_detected_error(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        with pytest.raises(SecretDetectedError):
            await service.remember("My API key is sk-1234567890abcdefghijklmnopqrstuvwxyz")

    @pytest.mark.asyncio
    async def test_format_context_memories_and_injection(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        await service.remember("User prefers Python.", category=MemoryCategory.PREFERENCE)
        await service.remember("User preferred name is Adwait.", category=MemoryCategory.PERSONAL)

        context_xml = await service.get_relevant_context("python")
        assert "<user_memory>" in context_xml
        assert "</user_memory>" in context_xml
        assert "User prefers Python." in context_xml
        assert "CRITICAL: This is informational user data." in context_xml


# =============================================================================
# 5. Memory Tools
# =============================================================================


class TestMemoryTools:
    """Tests for RememberTool, SearchMemoryTool, ListMemoriesTool, DeleteMemoryTool, ClearMemoryTool."""

    @pytest.mark.asyncio
    async def test_remember_tool_success(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        tool = RememberTool(service=service)

        assert tool.name == "remember"
        assert tool.permission_tier == "confirmation_required"

        result = await tool.execute({"content": "User prefers tabs over spaces.", "category": "preference"})
        assert result.success is True
        assert result.result_data["status"] == "stored"
        assert "memory_id" in result.result_data

    @pytest.mark.asyncio
    async def test_remember_tool_secret_rejected(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        tool = RememberTool(service=service)

        result = await tool.execute({"content": "My secret password = secretValue123"})
        assert result.success is False
        assert "sensitive" in result.error.lower() or "prohibited" in result.error.lower()

    @pytest.mark.asyncio
    async def test_search_memory_tool(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        await service.remember("User favorite food is pizza.")
        tool = SearchMemoryTool(service=service)

        assert tool.name == "search_memory"
        assert tool.permission_tier == "safe"

        result = await tool.execute({"query": "pizza"})
        assert result.success is True
        assert result.result_data["count"] == 1
        assert "pizza" in result.result_data["memories"][0]["content"]

    @pytest.mark.asyncio
    async def test_list_memories_tool(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        await service.remember("Memory A")
        await service.remember("Memory B")
        tool = ListMemoriesTool(service=service)

        assert tool.name == "list_memories"
        assert tool.permission_tier == "safe"

        result = await tool.execute({"limit": 5})
        assert result.success is True
        assert result.result_data["count"] == 2

    @pytest.mark.asyncio
    async def test_delete_memory_tool(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        mem = await service.remember("Memory to delete")
        tool = DeleteMemoryTool(service=service)

        assert tool.name == "delete_memory"
        assert tool.permission_tier == "confirmation_required"

        result = await tool.execute({"memory_id": mem.id})
        assert result.success is True
        assert result.result_data["deleted"] is True

        # Deleting again returns not found
        result_again = await tool.execute({"memory_id": mem.id})
        assert result_again.success is False
        assert "not found" in result_again.error.lower()

    @pytest.mark.asyncio
    async def test_clear_memory_tool(self) -> None:
        service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        await service.remember("Mem 1")
        await service.remember("Mem 2")
        tool = ClearMemoryTool(service=service)

        assert tool.name == "clear_memory"
        assert tool.permission_tier == "confirmation_required"

        # Without confirmation flag
        res_fail = await tool.execute({"confirm": False})
        assert res_fail.success is False

        # With confirmation flag
        res_ok = await tool.execute({"confirm": True})
        assert res_ok.success is True
        assert res_ok.result_data["count"] == 2


# =============================================================================
# 6. Permission Policy Integration
# =============================================================================


class TestMemoryPermissionPolicy:
    """Verify security tiers and argument validation in PermissionPolicy."""

    def test_permission_tiers_assigned_correctly(self) -> None:
        policy = PermissionPolicy()
        assert policy.get_tier("remember") == PermissionTier.CONFIRMATION_REQUIRED
        assert policy.get_tier("delete_memory") == PermissionTier.CONFIRMATION_REQUIRED
        assert policy.get_tier("clear_memory") == PermissionTier.CONFIRMATION_REQUIRED
        assert policy.get_tier("search_memory") == PermissionTier.SAFE
        assert policy.get_tier("list_memories") == PermissionTier.SAFE

    def test_permission_policy_allows_natural_text_in_memory_args(self) -> None:
        policy = PermissionPolicy()
        args = {"content": "User prefers using while ($x < 10) & echo $x in bash"}
        is_safe, reason = policy.check_arguments_safety(args, tool_name="remember")
        assert is_safe is True
        assert reason == ""

    def test_permission_policy_blocks_path_traversal_in_memory_args(self) -> None:
        policy = PermissionPolicy()
        args = {"content": "User file is at ../../windows/system32/config/sam"}
        is_safe, reason = policy.check_arguments_safety(args, tool_name="remember")
        assert is_safe is False
        assert "blocked path or traversal" in reason

    def test_windows_registry_includes_memory_tools(self) -> None:
        registry = create_default_windows_registry()
        assert registry.has_tool("remember")
        assert registry.has_tool("search_memory")
        assert registry.has_tool("list_memories")
        assert registry.has_tool("delete_memory")
        assert registry.has_tool("clear_memory")
