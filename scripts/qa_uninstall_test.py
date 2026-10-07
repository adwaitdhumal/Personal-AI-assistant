import os
from pathlib import Path
import subprocess
import sys
import time

def test_uninstall():
    install_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "PersonalAI"
    uninstaller = install_dir / "unins000.exe"
    appdata_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "PersonalAI"
    db_file = appdata_dir / "data" / "memory.db"
    log_file = appdata_dir / "logs" / "app.log"
    start_menu = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Personal AI Desktop Assistant"

    print("=" * 60)
    print("QA TEST: Application Uninstallation")
    print(f"Uninstaller: {uninstaller}")
    print("=" * 60)

    if not uninstaller.exists():
        print(f"FAIL: Uninstaller not found at {uninstaller}")
        return 1

    # Run uninstaller silently
    print("Executing uninstaller silently...")
    res = subprocess.run([str(uninstaller), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], capture_output=True, text=True)
    print(f"Uninstaller returned exit code: {res.returncode}")

    # Allow Windows brief moment to finalize deletion
    time.sleep(2)

    # 1. Verify program binaries removed
    exe_file = install_dir / "PersonalAI.exe"
    exe_exists = exe_file.exists()
    print(f"Binary removed: {not exe_exists} (exe exists: {exe_exists})")

    # 2. Verify start menu shortcut removed
    start_menu_exists = start_menu.exists()
    print(f"Start Menu folder removed: {not start_menu_exists}")

    # 3. Verify user AppData database and logs PRESERVED
    db_preserved = db_file.exists()
    log_preserved = log_file.exists()
    print(f"User AppData database preserved: {db_preserved} ({db_file})")
    print(f"User AppData log file preserved: {log_preserved} ({log_file})")

    assert not exe_exists, "Program binary was not removed by uninstaller!"
    assert db_preserved, "User AppData database was deleted! It MUST be preserved across uninstalls."
    assert log_preserved, "User AppData logs were deleted! They MUST be preserved."

    print("=" * 60)
    print("UNINSTALL TEST PASSED: Binaries removed, user data safely preserved!")
    print("=" * 60)
    return 0

if __name__ == "__main__":
    sys.exit(test_uninstall())
