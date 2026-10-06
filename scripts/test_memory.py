"""Manual verification script for Persistent User Memory (M8).

Demonstrates and verifies:
1. Initialize memory database
2. Store explicit memory
3. Retrieve memory
4. Search memory
5. Update memory
6. Delete memory
7. Verify deletion
8. Restart/reopen persistence test
9. Permission denial test
10. Secret rejection test
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config.settings import MemorySettings
from src.memory.exceptions import SecretDetectedError
from src.memory.models import MemoryCategory
from src.memory.repository import SQLiteMemoryRepository
from src.memory.service import MemoryService
from src.tools.executor.executor import ToolExecutor
from src.tools.memory import RememberTool
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry


def print_step(title: str) -> None:
    print(f"\n------------------------------------------------------------------------")
    print(f"[TEST] {title}")
    print(f"------------------------------------------------------------------------")


async def main() -> None:
    print("========================================================================")
    print(" Personal AI Desktop Assistant — M8 Persistent Memory Verification")
    print("========================================================================")

    results: list[tuple[str, bool, str]] = []

    # 1. Initialize memory database in temporary file
    temp_dir = tempfile.TemporaryDirectory()
    db_path = Path(temp_dir.name) / "manual_test_memory.db"
    print_step("1. Initialize Memory Database")
    try:
        repo = SQLiteMemoryRepository(db_path=db_path)
        service = MemoryService(
            repository=repo,
            settings=MemorySettings(database_path=str(db_path)),
        )
        print(f"  • SQLite Database initialized at: {db_path}")
        results.append(("Initialize Database", True, "Database initialized successfully"))
    except Exception as exc:
        print(f"  • Initialization failed: {exc}")
        results.append(("Initialize Database", False, str(exc)))
        return

    # 2. Store explicit memory
    print_step("2. Store Explicit Memory")
    created_id = None
    try:
        mem = await service.remember(
            content="User prefers Python for data engineering and machine learning.",
            category=MemoryCategory.PREFERENCE,
            importance=5,
        )
        created_id = mem.id
        print(f"  • Memory Stored: id={mem.id}")
        print(f"  • Category: {mem.category.value}")
        print(f"  • Importance: {mem.importance}")
        print(f"  • Content: {mem.content}")
        results.append(("Store Explicit Memory", True, f"Stored id={mem.id}"))
    except Exception as exc:
        print(f"  • Store failed: {exc}")
        results.append(("Store Explicit Memory", False, str(exc)))

    # 3. Retrieve memory
    print_step("3. Retrieve Memory by ID")
    try:
        assert created_id is not None
        retrieved = await service.get(created_id)
        assert retrieved is not None
        assert retrieved.content == "User prefers Python for data engineering and machine learning."
        print(f"  • Retrieved successfully: {retrieved.content}")
        results.append(("Retrieve Memory", True, "Retrieved exact content"))
    except Exception as exc:
        print(f"  • Retrieval failed: {exc}")
        results.append(("Retrieve Memory", False, str(exc)))

    # 4. Search memory
    print_step("4. Search Memory")
    try:
        search_results = await service.search("machine learning", limit=5)
        assert len(search_results) > 0
        top = search_results[0]
        print(f"  • Query: 'machine learning'")
        print(f"  • Top Match: {top.memory.content}")
        print(f"  • Relevance Score: {top.score}")
        results.append(("Search Memory", True, f"Found {len(search_results)} match(es)"))
    except Exception as exc:
        print(f"  • Search failed: {exc}")
        results.append(("Search Memory", False, str(exc)))

    # 5. Update memory
    print_step("5. Update Memory")
    try:
        assert created_id is not None
        updated = await service.update(
            memory_id=created_id,
            content="User prefers Python and Rust for data engineering and high-performance ML.",
            importance=4,
        )
        assert "Rust" in updated.content
        print(f"  • Updated Content: {updated.content}")
        print(f"  • Updated Importance: {updated.importance}")
        results.append(("Update Memory", True, "Updated content and importance"))
    except Exception as exc:
        print(f"  • Update failed: {exc}")
        results.append(("Update Memory", False, str(exc)))

    # 6. Delete memory
    print_step("6. Delete Memory")
    try:
        # Create a second ephemeral memory to delete
        temp_mem = await service.remember("Temporary note to be deleted immediately.")
        del_result = await service.delete(temp_mem.id)
        assert del_result is True
        print(f"  • Deleted temporary memory: {temp_mem.id}")
        results.append(("Delete Memory", True, "Memory deleted"))
    except Exception as exc:
        print(f"  • Delete failed: {exc}")
        results.append(("Delete Memory", False, str(exc)))

    # 7. Verify deletion
    print_step("7. Verify Deletion")
    try:
        check_deleted = await service.get(temp_mem.id)
        assert check_deleted is None
        print(f"  • Verified memory {temp_mem.id} is absent from database.")
        results.append(("Verify Deletion", True, "Memory confirmed absent"))
    except Exception as exc:
        print(f"  • Verify deletion failed: {exc}")
        results.append(("Verify Deletion", False, str(exc)))

    # 8. Restart / Reopen Persistence Test
    print_step("8. Restart / Reopen Persistence Test")
    try:
        # Close current service & repo
        service.close()
        # Open brand-new repo instance pointing to the exact same file
        repo_reopened = SQLiteMemoryRepository(db_path=db_path)
        service_reopened = MemoryService(repository=repo_reopened)

        assert created_id is not None
        reopened_mem = await service_reopened.get(created_id)
        assert reopened_mem is not None
        assert "Rust" in reopened_mem.content
        print(f"  • Successfully reopened database file.")
        print(f"  • Retrieved memory across process restart: {reopened_mem.content}")
        results.append(("Restart Persistence", True, "Persistent across DB close/reopen"))
        service_reopened.close()
    except Exception as exc:
        print(f"  • Persistence test failed: {exc}")
        results.append(("Restart Persistence", False, str(exc)))

    # 9. Permission denial test
    print_step("9. Permission Denial Test")
    try:
        test_repo = SQLiteMemoryRepository(db_path=":memory:")
        test_service = MemoryService(repository=test_repo)
        tool = RememberTool(service=test_service)

        registry = ToolRegistry()
        registry.register_tool(tool)
        policy = PermissionPolicy()
        pm = PermissionManager(policy=policy)
        executor = ToolExecutor(registry=registry, permission_manager=pm)

        # Call remember tool without user confirmation
        call_res = await executor.execute("remember", {"content": "Secret note without confirmation"})
        assert call_res.success is False
        assert "confirmation" in call_res.error.lower()
        assert test_repo.count() == 0
        print(f"  • Execution without confirmation blocked: {call_res.error}")
        print(f"  • Database memory count: {test_repo.count()} (unmodified)")
        results.append(("Permission Denial", True, "Confirmation-required tier strictly enforced"))
    except Exception as exc:
        print(f"  • Permission test failed: {exc}")
        results.append(("Permission Denial", False, str(exc)))

    # 10. Secret rejection test
    print_step("10. Secret Rejection Test")
    try:
        secret_service = MemoryService(repository=SQLiteMemoryRepository(db_path=":memory:"))
        rejected = False
        try:
            await secret_service.remember("Here is my OpenAI key: sk-abcdefghijklmnopqrstuvwxyz1234567890")
        except SecretDetectedError as sec_err:
            rejected = True
            print(f"  • Correctly rejected secret key: {sec_err}")

        assert rejected is True
        results.append(("Secret Rejection", True, "Sensitive credentials detected and blocked"))
    except Exception as exc:
        print(f"  • Secret rejection test failed: {exc}")
        results.append(("Secret Rejection", False, str(exc)))

    temp_dir.cleanup()

    print("\n========================================================================")
    print(" VERIFICATION SUMMARY")
    print("========================================================================")
    all_passed = True
    for name, passed, detail in results:
        status_str = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"  [{status_str:4s}] {name:30s} : {detail}")

    print("========================================================================")
    if all_passed:
        print(" [+] All M8 Persistent Memory verification steps passed successfully.")
    else:
        print(" [!] Some M8 Persistent Memory verification steps failed.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
