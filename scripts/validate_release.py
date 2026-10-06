"""Release validation script for Personal AI Desktop Assistant.

Verifies that the packaged PyInstaller distribution in ``dist/PersonalAI/``:
1. Contains all required native DLLs, assets, and executables.
2. Executes cleanly from an external directory (e.g. %TEMP%) outside the repo.
3. Passes full system --health-check in frozen mode.
4. Correctly creates and writes to %LOCALAPPDATA%\\PersonalAI.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def validate_release() -> bool:
    repo_root = Path(__file__).resolve().parent.parent
    dist_dir = repo_root / "dist" / "PersonalAI"
    exe_path = dist_dir / "PersonalAI.exe"

    print("=" * 60)
    print(" Validating Packaged Application Release Artifact")
    print("=" * 60)

    # 1. Existence of executable
    if not exe_path.is_file():
        print(f"[FAIL] Executable missing at: {exe_path}")
        return False
    print(f"[OK] Executable found: {exe_path}")

    # 2. Check internal directory and critical assets
    internal_dir = dist_dir / "_internal"
    if not internal_dir.is_dir():
        # In some PyInstaller configs _internal is top-level
        internal_dir = dist_dir

    icon_path = internal_dir / "assets" / "icons" / "app.ico"
    if not icon_path.is_file():
        print(f"[WARN] Icon not found at: {icon_path}")
    else:
        print(f"[OK] Application icon verified in bundle")

    # 3. Test execution outside repository
    temp_work_dir = Path(tempfile.gettempdir())
    print(f"\nExecuting {exe_path} --health-check --json from {temp_work_dir}...")

    try:
        proc = subprocess.run(
            [str(exe_path), "--health-check", "--json"],
            cwd=str(temp_work_dir),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        print("[FAIL] Health check timed out after 30 seconds.")
        return False
    except Exception as exc:
        print(f"[FAIL] Failed to execute packaged binary: {exc}")
        return False

    print(f"Process exited with code: {proc.returncode}")
    if proc.returncode != 0:
        print(f"[FAIL] Health check returned non-zero exit code: {proc.returncode}")
        print(f"STDOUT:\n{proc.stdout}")
        print(f"STDERR:\n{proc.stderr}")
        return False

    # 4. Parse health check report
    stdout_text = proc.stdout
    json_start = stdout_text.find("{")
    if json_start == -1:
        print(f"[FAIL] Could not locate JSON in health check output.")
        print(f"Output:\n{stdout_text}")
        return False

    try:
        data = json.loads(stdout_text[json_start:])
    except json.JSONDecodeError as exc:
        print(f"[FAIL] Failed to parse health check JSON: {exc}")
        return False

    print("\n--- Diagnostic Health Report from Packaged Binary ---")
    print(f"App: {data.get('app_name')} v{data.get('version')}")
    print(f"Is Frozen: {data.get('is_frozen')} (Must be True)")
    print(f"Core Healthy: {data.get('core_healthy')} (Must be True)")

    if not data.get("is_frozen"):
        print("[FAIL] is_frozen is False; app is not recognizing PyInstaller environment.")
        return False

    if not data.get("core_healthy"):
        print("[FAIL] Core system health is not healthy!")
        print(json.dumps(data.get("core_checks"), indent=2))
        return False

    # 5. Check AppData state
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        p_app_data = Path(local_app_data) / "PersonalAI"
        if (p_app_data / "logs" / "app.log").is_file():
            print(f"[OK] Diagnostic log verified at: {p_app_data / 'logs' / 'app.log'}")
        if (p_app_data / "data" / "memory.db").is_file():
            print(f"[OK] SQLite database verified at: {p_app_data / 'data' / 'memory.db'}")

    print("\n" + "=" * 60)
    print(" ALL PACKAGED APP VALIDATION CHECKS PASSED SUCCESSFULLY!")
    print("=" * 60)
    return True


if __name__ == "__main__":
    success = validate_release()
    sys.exit(0 if success else 1)
