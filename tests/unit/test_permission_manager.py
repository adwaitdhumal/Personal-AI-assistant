"""Unit tests for PermissionPolicy and PermissionManager."""

from __future__ import annotations

from typing import Any

import pytest

from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionDecision, PermissionTier
from src.tools.permissions.policy import PermissionPolicy


class SafeDummyTool(BaseTool):
    @property
    def name(self) -> str:
        return "safe_tool"

    @property
    def description(self) -> str:
        return "A safe tool."

    @property
    def permission_tier(self) -> str:
        return "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(success=True, tool_name=self.name)


class MutatingDummyTool(BaseTool):
    @property
    def name(self) -> str:
        return "mutating_tool"

    @property
    def description(self) -> str:
        return "A tool requiring confirmation."

    @property
    def permission_tier(self) -> str:
        return "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(success=True, tool_name=self.name)


class BlockedDummyTool(BaseTool):
    @property
    def name(self) -> str:
        return "blocked_tool"

    @property
    def description(self) -> str:
        return "A blocked tool."

    @property
    def permission_tier(self) -> str:
        return "blocked"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        return ToolResult(success=False, tool_name=self.name, error="Should not run")


class TestPermissionPolicy:
    """Tests for PermissionPolicy rule checking."""

    def test_default_tier_resolution(self) -> None:
        policy = PermissionPolicy()
        assert policy.get_tier("any_tool", "safe") == PermissionTier.SAFE
        assert policy.get_tier("any_tool", "confirmation_required") == PermissionTier.CONFIRMATION_REQUIRED
        assert policy.get_tier("any_tool", "blocked") == PermissionTier.BLOCKED
        assert policy.get_tier("any_tool", "unknown_tier") == PermissionTier.BLOCKED

    def test_tool_override(self) -> None:
        policy = PermissionPolicy(
            tool_overrides={"special_tool": PermissionTier.CONFIRMATION_REQUIRED}
        )
        assert policy.get_tier("special_tool", "safe") == PermissionTier.CONFIRMATION_REQUIRED

    def test_blocked_tools_set(self) -> None:
        policy = PermissionPolicy(blocked_tools={"danger_tool"})
        assert policy.get_tier("danger_tool", "safe") == PermissionTier.BLOCKED

    def test_shell_injection_detection(self) -> None:
        policy = PermissionPolicy()
        is_safe, reason = policy.check_arguments_safety({"cmd": "echo hello; rm -rf /"})
        assert is_safe is False
        assert "prohibited pattern" in reason

        is_safe, reason = policy.check_arguments_safety({"cmd": "notepad.exe && calc.exe"})
        assert is_safe is False

        is_safe, reason = policy.check_arguments_safety({"cmd": "powershell -enc xyz"})
        assert is_safe is False

    def test_path_traversal_detection(self) -> None:
        policy = PermissionPolicy()
        is_safe, reason = policy.check_arguments_safety({"path": "../../sensitive.txt"})
        assert is_safe is False
        assert "blocked path or traversal" in reason

        is_safe, reason = policy.check_arguments_safety({"path": "C:\\windows\\system32\\config\\sam"})
        assert is_safe is False

        is_safe, reason = policy.check_arguments_safety({"path": "normal/folder/document.txt"})
        assert is_safe is True


class TestPermissionManager:
    """Tests for PermissionManager evaluation."""

    def test_safe_tool_allowed(self) -> None:
        manager = PermissionManager()
        tool = SafeDummyTool()
        decision = manager.evaluate(tool, {"arg": "valid_value"})
        assert decision.allowed is True
        assert decision.tier == PermissionTier.SAFE
        assert decision.requires_confirmation is False

    def test_confirmation_required_tool_unconfirmed(self) -> None:
        manager = PermissionManager()
        tool = MutatingDummyTool()
        decision = manager.evaluate(tool, {}, user_confirmed=False)
        assert decision.allowed is False
        assert decision.tier == PermissionTier.CONFIRMATION_REQUIRED
        assert decision.requires_confirmation is True

    def test_confirmation_required_tool_confirmed(self) -> None:
        manager = PermissionManager()
        tool = MutatingDummyTool()
        decision = manager.evaluate(tool, {}, user_confirmed=True)
        assert decision.allowed is True
        assert decision.tier == PermissionTier.CONFIRMATION_REQUIRED
        assert decision.requires_confirmation is False

    def test_blocked_tool_denied(self) -> None:
        manager = PermissionManager()
        tool = BlockedDummyTool()
        decision = manager.evaluate(tool, {}, user_confirmed=True)
        assert decision.allowed is False
        assert decision.tier == PermissionTier.BLOCKED

    def test_argument_violation_denied_even_for_safe_tool(self) -> None:
        manager = PermissionManager()
        tool = SafeDummyTool()
        decision = manager.evaluate(tool, {"script": "calc | powershell"})
        assert decision.allowed is False
        assert decision.tier == PermissionTier.BLOCKED
        assert "prohibited pattern" in decision.reason
