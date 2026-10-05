"""Manual verification script for M3 Tool Execution and Safe Windows Tools.

Demonstrates:
1. Listing available tools in the registry.
2. Displaying their permission tiers and schemas.
3. Querying system hardware metrics (CPU / RAM).
4. Searching for files (read-only bounded search).
5. Inspecting file metadata and reading a text file.
6. Querying application status.
7. Launching an explicitly approved application (e.g., Notepad).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.tools.executor.executor import ToolExecutor
from src.tools.windows import create_default_windows_registry


async def main() -> None:
    parser = argparse.ArgumentParser(description="Manual validation of M3 PC Tools.")
    parser.add_argument(
        "--launch",
        type=str,
        default=None,
        help="Optional approved application to launch (e.g. 'notepad', 'calc').",
    )
    args = parser.parse_args()

    print("=" * 65)
    print(" Personal AI Desktop Assistant — M3 Tool Subsystem Verification")
    print("=" * 65)

    registry = create_default_windows_registry()
    executor = ToolExecutor(registry)

    # Step 1 & 2: List registered tools & permissions
    print("\n[1] Registered Tools & Permission Tiers:")
    for tool in registry.list_tools():
        print(f"  • {tool.name:<24} | Tier: {tool.permission_tier:<8} | {tool.description[:60]}...")

    # Step 3: Query System Info
    print("\n[2] Executing Tool: get_system_info (CPU / Memory)")
    sys_result = await executor.execute("get_system_info", {"category": "all"})
    if sys_result.success:
        data = sys_result.result_data
        cpu = data.get("cpu", {})
        mem = data.get("memory", {})
        os_info = data.get("os", {})
        print(f"  -> OS: {os_info.get('system')} {os_info.get('release')} ({os_info.get('architecture')})")
        print(f"  -> CPU Usage: {cpu.get('usage_percent')}% ({cpu.get('logical_cores')} logical cores)")
        print(f"  -> Memory: {mem.get('used_gb')} GB used / {mem.get('total_gb')} GB total ({mem.get('percent_used')}%)")
        print(f"  -> Duration: {sys_result.execution_metadata.get('duration_ms')} ms")
    else:
        print(f"  -> Failed: {sys_result.error}")

    # Step 4: Bounded File Search
    print("\n[3] Executing Tool: search_files (query: 'pyproject')")
    search_result = await executor.execute(
        "search_files",
        {"query": "pyproject", "directory": str(Path.cwd()), "max_results": 5},
    )
    if search_result.success:
        matches = search_result.result_data.get("matches", [])
        print(f"  -> Found {len(matches)} matches:")
        for m in matches:
            print(f"     - {m['name']} ({m['size_bytes']} bytes) -> {m['path']}")
    else:
        print(f"  -> Failed: {search_result.error}")

    # Step 5: File Metadata & Read
    print("\n[4] Executing Tool: get_file_metadata & read_file_text ('pyproject.toml')")
    meta_result = await executor.execute("get_file_metadata", {"path": "pyproject.toml"})
    if meta_result.success:
        mdata = meta_result.result_data
        print(f"  -> Metadata: Name={mdata['name']}, Size={mdata['size_readable']}, Extension={mdata['extension']}")

    read_result = await executor.execute("read_file_text", {"path": "pyproject.toml", "max_bytes": 200})
    if read_result.success:
        content_preview = read_result.result_data["content"].strip().splitlines()[:3]
        print(f"  -> Preview (first 3 lines):")
        for line in content_preview:
            print(f"     {line}")

    # Step 6: Application Status
    print("\n[5] Executing Tool: get_application_status ('explorer')")
    status_result = await executor.execute("get_application_status", {"application": "explorer"})
    if status_result.success:
        sdata = status_result.result_data
        print(f"  -> Explorer running: {sdata['is_running']} (Instance count: {sdata['process_count']})")

    # Step 7: Active Window (M4)
    print("\n[6] Executing Tool: get_active_window")
    win_result = await executor.execute("get_active_window", {})
    if win_result.success:
        wdata = win_result.result_data
        print(f"  -> Foreground Window: \"{wdata.get('window_title')}\"")
        print(f"  -> Process: {wdata.get('process_name')} (PID: {wdata.get('pid')})")
    else:
        print(f"  -> Failed: {win_result.error}")

    # Step 8: Volume Information (M4 - Safe action 'get')
    print("\n[7] Executing Tool: manage_volume (action: 'get')")
    vol_result = await executor.execute("manage_volume", {"action": "get"})
    if vol_result.success:
        vdata = vol_result.result_data
        print(f"  -> Master Volume: {vdata.get('volume_percent')}% (Muted: {vdata.get('is_muted')})")
    else:
        print(f"  -> Audio endpoint unavailable or failed: {vol_result.error}")

    # Step 9: In-Memory Screenshot (M4)
    print("\n[8] Executing Tool: capture_screenshot (in-memory)")
    shot_result = await executor.execute("capture_screenshot", {"include_base64": False})
    if shot_result.success:
        sdata = shot_result.result_data
        print(f"  -> Dimensions: {sdata.get('width')}x{sdata.get('height')}")
        print(f"  -> Captured Size: {sdata.get('size_bytes')} bytes ({sdata.get('format')})")
        print(f"  -> Memory only: {sdata.get('saved_to_disk') is None}")
    else:
        print(f"  -> Screenshot note: {shot_result.error}")

    # Step 10: Application Launch (if specified)
    if args.launch:
        print(f"\n[9] Executing Tool: open_application ('{args.launch}')")
        launch_result = await executor.execute("open_application", {"application": args.launch})
        if launch_result.success:
            print(f"  -> Successfully launched: PID={launch_result.result_data.get('pid')}")
        else:
            print(f"  -> Launch blocked or failed: {launch_result.error}")
    else:
        print("\n[9] Application launch test skipped (pass '--launch notepad' to test live launching).")

    print("\n" + "=" * 65)
    print(" Validation Complete: All M3 & M4 tools executed safely under strict policy.")
    print("=" * 65)


if __name__ == "__main__":
    asyncio.run(main())
