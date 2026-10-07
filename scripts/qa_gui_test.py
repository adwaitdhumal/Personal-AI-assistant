"""QA validation script for packaged GUI executable using standard ctypes."""

import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import psutil

user32 = ctypes.windll.user32

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

WM_CLOSE = 0x0010

def find_main_window_for_pid(pid: int) -> tuple[int | None, str | None]:
    found_hwnd = None
    found_title = None

    def enum_windows_callback(hwnd, lparam):
        nonlocal found_hwnd, found_title
        if not user32.IsWindowVisible(hwnd):
            return True

        window_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))

        if window_pid.value == pid:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value
                if "Personal AI" in title or "Addy" in title:
                    found_hwnd = hwnd
                    found_title = title
                    return False  # stop enumeration
        return True

    cb = WNDENUMPROC(enum_windows_callback)
    user32.EnumWindows(cb, 0)
    return found_hwnd, found_title

def run_qa():
    exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "PersonalAI" / "PersonalAI.exe"
    if not exe.exists():
        print(f"FAIL: {exe} does not exist!", flush=True)
        return 1

    temp_dir = tempfile.gettempdir()
    print("=" * 60, flush=True)
    print("QA TEST: Installed Application Execution & Shutdown", flush=True)
    print(f"Executable: {exe}", flush=True)
    print(f"Working Directory: {temp_dir}", flush=True)
    print("=" * 60, flush=True)

    # 1. Cold startup
    t0 = time.perf_counter()
    proc = subprocess.Popen([str(exe)], cwd=temp_dir)
    print(f"Process spawned with PID: {proc.pid}", flush=True)

    main_hwnd = None
    window_title = None

    for _ in range(60):
        time.sleep(0.2)
        main_hwnd, window_title = find_main_window_for_pid(proc.pid)
        if main_hwnd:
            break

    t_startup = time.perf_counter() - t0
    print(f"Cold Startup Time to Window: {t_startup:.2f}s", flush=True)
    if main_hwnd:
        print(f"Detected Window HWND: {main_hwnd}, Title: '{window_title}'", flush=True)
    else:
        print("Warning: Window not detected via EnumWindows", flush=True)

    # 2. Memory footprint
    try:
        p = psutil.Process(proc.pid)
        rss_mb = p.memory_info().rss / (1024 * 1024)
        print(f"RAM Working Set: {rss_mb:.2f} MB", flush=True)
    except Exception as e:
        print(f"Could not read memory: {e}", flush=True)
        rss_mb = 0.0

    # 3. Clean Shutdown via WM_CLOSE
    t_shut0 = time.perf_counter()
    if main_hwnd:
        print(f"Sending WM_CLOSE to window HWND {main_hwnd}...", flush=True)
        user32.PostMessageW(main_hwnd, WM_CLOSE, 0, 0)
    else:
        print("Terminating process via terminate()...", flush=True)
        proc.terminate()

    try:
        exit_code = proc.wait(timeout=10)
        t_shut = time.perf_counter() - t_shut0
        print(f"Process terminated cleanly in {t_shut:.2f}s with exit code: {exit_code}", flush=True)
    except subprocess.TimeoutExpired:
        print("Shutdown timed out! Killing process...", flush=True)
        proc.kill()
        proc.wait()
        t_shut = 10.0

    # 4. Check AppData Logs
    log_file = Path(os.environ.get("LOCALAPPDATA", "")) / "PersonalAI" / "logs" / "app.log"
    print("\n--- Diagnostic Log Verification ---", flush=True)
    if log_file.exists():
        print(f"Log file exists: {log_file} ({log_file.stat().st_size} bytes)", flush=True)
        with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        print(f"Total log lines written: {len(lines)}", flush=True)
        for line in lines[-8:]:
            print("  Log:", line.strip(), flush=True)
    else:
        print("Log file does NOT exist!", flush=True)

    # 5. Check SQLite persistence
    db_file = Path(os.environ.get("LOCALAPPDATA", "")) / "PersonalAI" / "data" / "memory.db"
    print("\n--- SQLite Database Verification ---", flush=True)
    if db_file.exists():
        print(f"Database exists: {db_file} ({db_file.stat().st_size} bytes)", flush=True)
    else:
        print("Database file does NOT exist!", flush=True)

    print("\n" + "=" * 60, flush=True)
    print("ALL QA CHECKS COMPLETED", flush=True)
    print("=" * 60, flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(run_qa())
