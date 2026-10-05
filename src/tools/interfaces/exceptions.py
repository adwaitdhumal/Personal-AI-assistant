"""Domain exceptions for tool operations."""

from __future__ import annotations


class ToolError(Exception):
    """Base exception for all tool-related errors."""

    def __init__(self, message: str, tool_name: str | None = None) -> None:
        super().__init__(message)
        self.tool_name = tool_name


class ToolNotFoundError(ToolError):
    """Raised when a requested tool does not exist in the registry."""


class ToolValidationError(ToolError):
    """Raised when provided arguments fail schema validation."""


class ToolExecutionError(ToolError):
    """Raised when a tool encounters an error during execution."""


class PermissionDeniedError(ToolError):
    """Raised when execution of a tool is blocked by policy."""


class ConfirmationRequiredError(ToolError):
    """Raised when execution of a tool requires explicit user confirmation."""
