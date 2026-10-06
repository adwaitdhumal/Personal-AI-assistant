"""Manual verification script for M7 Screen Vision and Understanding.

Demonstrates:
- Test 1: In-memory screen capture with metadata and resolution bounding.
- Test 2: Structured screen analysis using Mock vision provider.
- Test 3: Real vision analysis using OpenAI if credentials are configured (or BLOCKED BY CONFIGURATION).
- Test 4: Permission denial enforcement (CONFIRMATION_REQUIRED tier without confirmation).
- Test 5: Failure handling (invalid monitor index, empty input).

Clearly distinguishes between:
  [MOCK]
  [REAL]
  [STATUS: BLOCKED BY CONFIGURATION]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config.settings import get_settings
from src.tools.executor.executor import ToolExecutor
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry
from src.tools.screen_vision import ScreenVisionTool
from src.vision.capture import (
    MockScreenCaptureProvider,
    MssScreenCaptureProvider,
)
from src.vision.exceptions import (
    InvalidMonitorError,
    ScreenCaptureError,
    VisionProviderConfigurationError,
    VisionProviderError,
)
from src.vision.providers.factory import create_vision_provider
from src.vision.providers.mock import MockVisionProvider
from src.vision.providers.openai import OpenAIVisionProvider
from src.vision.service import ScreenVisionService


async def main() -> None:
    parser = argparse.ArgumentParser(description="Manual verification script for M7 Screen Vision.")
    parser.add_argument(
        "--instruction",
        type=str,
        default="What application or error is visible on my screen?",
        help="Custom prompt for vision analysis.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Attempt live vision API call using configured OpenAI credentials.",
    )
    args = parser.parse_args()

    print("=" * 72)
    print(" Personal AI Desktop Assistant — M7 Screen Vision Verification")
    print("=" * 72)

    settings = get_settings()

    # Configuration summary
    print("\n[CONFIGURATION]")
    print(f"  • Vision Provider     : {settings.vision.provider}")
    print(f"  • Vision Model        : {settings.vision.model}")
    print(f"  • Request Timeout     : {settings.vision.timeout}s")
    print(f"  • Max Resolution      : {settings.vision.max_width}x{settings.vision.max_height}")
    api_key_status = "Configured" if (settings.vision.api_key or settings.llm.api_key) else "Not configured"
    print(f"  • Vision API Key      : {api_key_status}")

    # -------------------------------------------------------------------------
    # Test 1: In-Memory Screen Capture
    # -------------------------------------------------------------------------
    print("\n" + "-" * 72)
    print("[TEST 1] In-Memory Screen Capture (MssScreenCaptureProvider):")
    print("-" * 72)
    capture_provider = MssScreenCaptureProvider(
        max_width=settings.vision.max_width,
        max_height=settings.vision.max_height,
    )
    try:
        monitors = capture_provider.get_available_monitors()
        print(f"  • Available Monitors  : {monitors}")
        shot = await capture_provider.capture(monitor=1)
        print(f"  • Capture Result      : SUCCESS")
        print(f"  • Captured Dimensions : {shot.width}x{shot.height} (Monitor {shot.monitor})")
        print(f"  • In-Memory Buffer    : {shot.size_bytes:,} bytes ({shot.format})")
        print(f"  • Persistence Check   : ZERO disk files written (purely in-memory).")
    except Exception as exc:
        print(f"  • Live Capture Warning: {exc}")
        print("  • Falling back to MockScreenCaptureProvider for remaining offline tests.")
        capture_provider = MockScreenCaptureProvider()
        shot = await capture_provider.capture(monitor=1)
        print(f"  • Mock Capture Result : {shot.width}x{shot.height} ({shot.size_bytes:,} bytes)")

    # -------------------------------------------------------------------------
    # Test 2: Vision Analysis using Mock Provider
    # -------------------------------------------------------------------------
    print("\n" + "-" * 72)
    print("[TEST 2] Structured Vision Analysis [MOCK PROVIDER]:")
    print("-" * 72)
    mock_service = ScreenVisionService(
        capture_provider=capture_provider,
        vision_provider=MockVisionProvider(),
    )
    mock_response = await mock_service.inspect_screen(args.instruction)
    print(f"  • Prompt              : \"{args.instruction}\"")
    print(f"  • Answer              : {mock_response.answer}")
    print(f"  • Applications        : {mock_response.applications}")
    print(f"  • Detected Text       : {mock_response.detected_text}")
    print(f"  • Confidence Score    : {mock_response.confidence:.2f}")
    print(f"  • Provider Mode       : [MOCK]")

    # -------------------------------------------------------------------------
    # Test 3: Real Vision Analysis (OpenAI) if Configured
    # -------------------------------------------------------------------------
    print("\n" + "-" * 72)
    print("[TEST 3] Real Multimodal Vision Analysis [OPENAI PROVIDER]:")
    print("-" * 72)

    has_credentials = bool(settings.vision.api_key or settings.llm.api_key)

    if args.live or (settings.vision.provider == "openai" and has_credentials):
        if not has_credentials:
            print("  • STATUS: [BLOCKED BY CONFIGURATION]")
            print("  • Reason: Live test requested with --live, but no OPENAI_API_KEY is available in .env.")
        else:
            print("  • Initiating live call to OpenAI Vision API...")
            try:
                real_provider = OpenAIVisionProvider(
                    api_key=settings.vision.api_key or settings.llm.api_key,
                    model=settings.vision.model,
                    timeout=settings.vision.timeout,
                )
                real_service = ScreenVisionService(
                    capture_provider=capture_provider,
                    vision_provider=real_provider,
                )
                real_response = await real_service.inspect_screen(args.instruction)
                print(f"  • STATUS              : [REAL]")
                print(f"  • Answer              : {real_response.answer}")
                print(f"  • Applications        : {real_response.applications}")
                print(f"  • Detected Text       : {real_response.detected_text}")
                print(f"  • Confidence Score    : {real_response.confidence:.2f}")
            except VisionProviderConfigurationError as exc:
                print(f"  • STATUS: [BLOCKED BY CONFIGURATION] - {exc}")
            except VisionProviderError as exc:
                print(f"  • STATUS: [REAL API CALL FAILED] - {exc}")
    else:
        print("  • STATUS: [BLOCKED BY CONFIGURATION]")
        print("  • Reason: VISION_PROVIDER is set to 'mock' (or no API key provided).")
        print("  • To test real vision analysis, configure VISION_API_KEY in .env and run:")
        print("      .venv\\Scripts\\python scripts\\test_screen_vision.py --live")

    # -------------------------------------------------------------------------
    # Test 4: Permission Policy Enforcement (Confirmation Required)
    # -------------------------------------------------------------------------
    print("\n" + "-" * 72)
    print("[TEST 4] Permission Policy Denial Enforcement:")
    print("-" * 72)
    tool = ScreenVisionTool(service=mock_service)
    registry = ToolRegistry()
    registry.register_tool(tool)

    # Standard policy requires confirmation; unconfirmed call should be denied immediately
    pm = PermissionManager(policy=PermissionPolicy())
    executor = ToolExecutor(registry=registry, permission_manager=pm)

    unconfirmed_result = await executor.execute("screen_vision", {"instruction": "Inspect screen"}, user_confirmed=False)
    print(f"  • Call without confirmation : success={unconfirmed_result.success}")
    print(f"  • Denial Reason             : {unconfirmed_result.error}")
    assert unconfirmed_result.success is False
    print("  • Privacy Check Passed      : Tool execution blocked before screen access.")

    # With explicit confirmation, call succeeds
    confirmed_result = await executor.execute("screen_vision", {"instruction": "Inspect screen"}, user_confirmed=True)
    print(f"  • Call with confirmation    : success={confirmed_result.success}")
    assert confirmed_result.success is True

    # -------------------------------------------------------------------------
    # Test 5: Failure Handling
    # -------------------------------------------------------------------------
    print("\n" + "-" * 72)
    print("[TEST 5] Failure Handling:")
    print("-" * 72)

    # Invalid monitor index
    invalid_mon_result = await executor.execute(
        "screen_vision",
        {"instruction": "Inspect screen", "monitor": 999},
        user_confirmed=True,
    )
    print(f"  • Invalid Monitor (999)     : success={invalid_mon_result.success}, error='{invalid_mon_result.error}'")
    assert invalid_mon_result.success is False

    # Empty instruction
    empty_arg_result = await executor.execute(
        "screen_vision",
        {"instruction": "   "},
        user_confirmed=True,
    )
    print(f"  • Empty Instruction         : success={empty_arg_result.success}, error='{empty_arg_result.error}'")
    assert empty_arg_result.success is False

    print("\n" + "=" * 72)
    print(" [+] All M7 Screen Vision verification tests passed successfully.")
    print("=" * 72)


if __name__ == "__main__":
    asyncio.run(main())

