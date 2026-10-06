"""Tool execution and permission subsystem."""

from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.exceptions import (
    ConfirmationRequiredError,
    PermissionDeniedError,
    ToolError,
    ToolExecutionError,
    ToolNotFoundError,
    ToolValidationError,
)
from src.tools.interfaces.models import ToolCall, ToolDefinition, ToolResult
from src.tools.interfaces.tool import BaseTool, Tool
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionDecision, PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry
from src.tools.screen_vision import ScreenVisionTool
from src.tools.web.search import WebSearchTool
from src.tools.windows import create_default_windows_registry

__all__ = [
    "BaseTool",
    "ConfirmationRequiredError",
    "PermissionDecision",
    "PermissionDeniedError",
    "PermissionManager",
    "PermissionPolicy",
    "PermissionTier",
    "ScreenVisionTool",
    "Tool",
    "ToolCall",
    "ToolDefinition",
    "ToolError",
    "ToolExecutionError",
    "ToolExecutor",
    "ToolNotFoundError",
    "ToolRegistry",
    "ToolResult",
    "ToolValidationError",
    "WebSearchTool",
    "create_default_windows_registry",
]
