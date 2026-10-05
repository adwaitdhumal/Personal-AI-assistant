"""Windows-specific safe tools."""

from src.tools.registry.registry import ToolRegistry
from src.tools.windows.app_launcher import AppLauncherTool
from src.tools.windows.app_status import AppStatusTool
from src.tools.windows.file_metadata import FileMetadataTool
from src.tools.windows.file_read import FileReadTool
from src.tools.windows.file_search import FileSearchTool
from src.tools.windows.system_info import SystemInfoTool


def create_default_windows_registry() -> ToolRegistry:
    """Create and return a ToolRegistry pre-populated with default safe Windows tools."""
    registry = ToolRegistry()
    registry.register_tool(SystemInfoTool())
    registry.register_tool(AppLauncherTool())
    registry.register_tool(AppStatusTool())
    registry.register_tool(FileSearchTool())
    registry.register_tool(FileMetadataTool())
    registry.register_tool(FileReadTool())
    return registry


__all__ = [
    "AppLauncherTool",
    "AppStatusTool",
    "FileMetadataTool",
    "FileReadTool",
    "FileSearchTool",
    "SystemInfoTool",
    "create_default_windows_registry",
]
