"""Security and permission policies for tool execution."""

from __future__ import annotations

import re
from typing import Any

from src.tools.permissions.models import PermissionTier


class PermissionPolicy:
    """Security policy rules for evaluating tool executions.

    Enforces that:
    1. Every tool has an explicit permission tier.
    2. Prohibited shell injection sequences are rejected.
    3. Path traversal patterns attempting directory escape or accessing
       system-critical locations are rejected.
    """

    # Prohibited shell execution strings or shell injection patterns
    SHELL_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"[;&|`$><]", re.IGNORECASE),  # Chaining, redirection, subshell
        re.compile(r"\b(cmd\.exe|powershell(\.exe)?|pwsh(\.exe)?|bash|sh)\b", re.IGNORECASE),
        re.compile(r"\b(format|del|rmdir|rd|reg|regedit|vssadmin|diskpart)\b", re.IGNORECASE),
    )

    # Sensitive paths that can never be accessed or targeted
    BLOCKED_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"\.\.[\\/]", re.IGNORECASE),  # Path traversal parent directory
        re.compile(r"^[\\/]\.\.", re.IGNORECASE),
        re.compile(r"windows[\\/]system32[\\/]config", re.IGNORECASE),  # SAM / Registry hives
        re.compile(r"\.ssh([\\/]|$)", re.IGNORECASE),  # SSH keys
        re.compile(r"\.aws([\\/]|$)", re.IGNORECASE),  # Cloud credentials
    )

    def __init__(
        self,
        default_tier: PermissionTier = PermissionTier.SAFE,
        tool_overrides: dict[str, PermissionTier] | None = None,
        blocked_tools: set[str] | None = None,
    ) -> None:
        self.default_tier = default_tier
        self._tool_overrides: dict[str, PermissionTier] = tool_overrides or {}
        self._blocked_tools: set[str] = blocked_tools or set()

    def get_tier(
        self,
        tool_name: str,
        reported_tier: str | None = None,
        arguments: dict[str, Any] | None = None,
    ) -> PermissionTier:
        """Resolve the effective permission tier for a given tool name."""
        if tool_name in self._blocked_tools:
            return PermissionTier.BLOCKED

        if tool_name in self._tool_overrides:
            return self._tool_overrides[tool_name]

        # Action-specific security policy: setting system volume requires confirmation
        if tool_name == "manage_volume" and arguments and arguments.get("action") == "set":
            return PermissionTier.CONFIRMATION_REQUIRED

        # Screen vision always requires explicit user confirmation
        if tool_name == "screen_vision":
            return PermissionTier.CONFIRMATION_REQUIRED

        # Memory write and deletion operations require explicit user confirmation (M8)
        if tool_name in ("remember", "delete_memory", "clear_memory"):
            return PermissionTier.CONFIRMATION_REQUIRED

        # Memory search and listing operations are safe (M8)
        if tool_name in ("search_memory", "list_memories"):
            return PermissionTier.SAFE

        if reported_tier:
            try:
                return PermissionTier(reported_tier)
            except ValueError:
                return PermissionTier.BLOCKED

        return self.default_tier

    def check_arguments_safety(
        self,
        arguments: dict[str, Any],
        tool_name: str | None = None,
    ) -> tuple[bool, str]:
        """Check all argument values for prohibited injection or unsafe traversal.

        Returns:
            (is_safe, failure_reason)
        """
        # Natural-language queries, prompts, and memory contents are not shell commands.
        skip_shell_patterns = tool_name in (
            "web_search",
            "screen_vision",
            "remember",
            "search_memory",
            "list_memories",
            "delete_memory",
            "clear_memory",
        )

        for key, val in arguments.items():
            if isinstance(val, str):
                # Check for prohibited shell injection patterns unless exempted
                if not skip_shell_patterns:
                    for pattern in self.SHELL_INJECTION_PATTERNS:
                        if pattern.search(val):
                            return (
                                False,
                                f"Argument '{key}' contains prohibited pattern: {pattern.pattern}",
                            )

                # Check for blocked paths or traversal
                for pattern in self.BLOCKED_PATH_PATTERNS:
                    if pattern.search(val):
                        return (
                            False,
                            f"Argument '{key}' contains blocked path or traversal: {val}",
                        )

            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, str):
                        for pattern in self.SHELL_INJECTION_PATTERNS:
                            if pattern.search(item):
                                return False, f"List item in '{key}' contains prohibited pattern."
            elif isinstance(val, dict):
                is_safe, reason = self.check_arguments_safety(val, tool_name=tool_name)
                if not is_safe:
                    return False, reason

        return True, ""
