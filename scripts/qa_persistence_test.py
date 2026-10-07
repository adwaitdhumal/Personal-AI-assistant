import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from src.memory.repository import SQLiteMemoryRepository
from src.memory.models import Memory, MemoryCategory, MemorySource

def test_persistence():
    appdata_db = Path(os.environ.get("LOCALAPPDATA", "")) / "PersonalAI" / "data" / "memory.db"
    print(f"Target AppData DB: {appdata_db}")
    
    # Write memory to production AppData database
    repo = SQLiteMemoryRepository(db_path=appdata_db)
    m = Memory(
        content="User prefers concise answers and dark mode.",
        category=MemoryCategory.PREFERENCE,
        source=MemorySource.USER_EXPLICIT
    )
    saved = repo.save(m)
    print(f"Saved memory {saved.id} into AppData DB.")

    # Call installed frozen binary from outside repo to check its database health read
    exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "PersonalAI" / "PersonalAI.exe"
    temp_dir = tempfile.gettempdir()
    res = subprocess.run([str(exe), "--health-check", "--json"], cwd=temp_dir, capture_output=True, text=True)
    assert res.returncode == 0, f"Health check failed with code {res.returncode}: {res.stderr}"
    data = json.loads(res.stdout)
    mem_check = data["core_checks"]["sqlite_memory_database"]
    print("Installed Binary Output - Memory Check:", mem_check)
    assert mem_check["status"] == "OK"
    assert mem_check["existing_memories"] >= 1, f"Expected at least 1 memory, found {mem_check['existing_memories']}"
    print(f"SUCCESS: Installed frozen binary confirmed {mem_check['existing_memories']} existing memories in AppData DB!")
    return 0

if __name__ == "__main__":
    sys.exit(test_persistence())
