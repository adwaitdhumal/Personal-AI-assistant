"""Windows-specific safe tools."""

from __future__ import annotations

from typing import Any

from src.search.interfaces.provider import WebSearchProvider

from src.tools.registry.registry import ToolRegistry
from src.tools.screen_vision import ScreenVisionTool
from src.tools.web.search import WebSearchTool
from src.tools.windows.active_window import ActiveWindowTool
from src.tools.windows.app_launcher import AppLauncherTool
from src.tools.windows.app_status import AppStatusTool
from src.tools.windows.file_metadata import FileMetadataTool
from src.tools.windows.file_read import FileReadTool
from src.tools.windows.file_search import FileSearchTool
from src.tools.windows.media_control import MediaControlTool
from src.tools.windows.open_folder import OpenFolderTool
from src.tools.windows.open_url import OpenUrlTool
from src.tools.windows.screenshot import ScreenshotTool
from src.tools.windows.system_info import SystemInfoTool
from src.tools.windows.volume_control import VolumeControlTool


def create_default_windows_registry(
    search_provider: WebSearchProvider | None = None,
    memory_service: Any | None = None,
) -> ToolRegistry:
    """Create and return a ToolRegistry pre-populated with default safe Windows tools, web search, and screen vision."""
    registry = ToolRegistry()
    # M3 Tools
    registry.register_tool(SystemInfoTool())
    registry.register_tool(AppLauncherTool())
    registry.register_tool(AppStatusTool())
    registry.register_tool(FileSearchTool())
    registry.register_tool(FileMetadataTool())
    registry.register_tool(FileReadTool())

    # M4 Tools
    registry.register_tool(OpenUrlTool())
    registry.register_tool(OpenFolderTool())
    registry.register_tool(MediaControlTool())
    registry.register_tool(VolumeControlTool())
    registry.register_tool(ScreenshotTool())
    registry.register_tool(ActiveWindowTool())

    # M5 Tools
    registry.register_tool(WebSearchTool(provider=search_provider))

    # M7 Tools
    registry.register_tool(ScreenVisionTool())

    # M8 Memory Tools
    from src.tools.memory import (
        ClearMemoryTool,
        DeleteMemoryTool,
        ListMemoriesTool,
        RememberTool,
        SearchMemoryTool,
    )

    registry.register_tool(RememberTool(service=memory_service))
    registry.register_tool(SearchMemoryTool(service=memory_service))
    registry.register_tool(ListMemoriesTool(service=memory_service))
    registry.register_tool(DeleteMemoryTool(service=memory_service))
    registry.register_tool(ClearMemoryTool(service=memory_service))

    return registry



__all__ = [
    "ActiveWindowTool",
    "AppLauncherTool",
    "AppStatusTool",
    "FileMetadataTool",
    "FileReadTool",
    "FileSearchTool",
    "MediaControlTool",
    "OpenFolderTool",
    "OpenUrlTool",
    "ScreenVisionTool",
    "ScreenshotTool",
    "SystemInfoTool",
    "VolumeControlTool",
    "WebSearchTool",
    "create_default_windows_registry",
]
