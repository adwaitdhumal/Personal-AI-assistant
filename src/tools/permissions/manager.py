"""Permission manager enforcing application-level security policies."""

from __future__ import annotations

from typing import Any

from src.config.logging import get_logger
from src.tools.interfaces.tool import Tool
from src.tools.permissions.models import PermissionDecision, PermissionTier
from src.tools.permissions.policy import PermissionPolicy


class PermissionManager:
    """Evaluates and enforces permission rules for tool invocations.

    Guarantees that policy enforcement happens independently of model directives.
    """

    def __init__(self, policy: PermissionPolicy | None = None) -> None:
        self.policy = policy or PermissionPolicy()
        self._logger = get_logger("tools.permissions")

    def evaluate(
        self,
        tool: Tool,
        arguments: dict[str, Any],
        user_confirmed: bool = False,
    ) -> PermissionDecision:
        """Evaluate whether a tool can be executed with the specified arguments.

        Args:
            tool: The tool instance to be executed.
            arguments: The arguments provided for execution.
            user_confirmed: True if the user has explicitly confirmed this execution.

        Returns:
            PermissionDecision specifying whether execution is allowed.
        """
        # Step 1: Check arguments for prohibited patterns (injection, traversal)
        is_safe, failure_reason = self.policy.check_arguments_safety(arguments, tool_name=tool.name)
        if not is_safe:
            self._logger.warn(
                "permission_denied_argument_violation",
                tool=tool.name,
                reason=failure_reason,
            )
            return PermissionDecision(
                allowed=False,
                tier=PermissionTier.BLOCKED,
                reason=failure_reason,
                requires_confirmation=False,
            )

        # Step 2: Determine tool permission tier (incorporating argument-specific rules)
        tier = self.policy.get_tier(
            tool.name,
            getattr(tool, "permission_tier", None),
            arguments=arguments,
        )

        # Step 3: Handle BLOCKED tier
        if tier == PermissionTier.BLOCKED:
            self._logger.warn(
                "permission_denied_blocked_tool",
                tool=tool.name,
            )
            return PermissionDecision(
                allowed=False,
                tier=PermissionTier.BLOCKED,
                reason=f"Tool '{tool.name}' is blocked and prohibited by security policy.",
                requires_confirmation=False,
            )

        # Step 4: Handle CONFIRMATION_REQUIRED tier
        if tier == PermissionTier.CONFIRMATION_REQUIRED:
            if user_confirmed:
                self._logger.info(
                    "permission_granted_user_confirmed",
                    tool=tool.name,
                )
                return PermissionDecision(
                    allowed=True,
                    tier=tier,
                    reason=f"Execution of '{tool.name}' approved via user confirmation.",
                    requires_confirmation=False,
                )
            else:
                self._logger.info(
                    "permission_requires_confirmation",
                    tool=tool.name,
                )
                return PermissionDecision(
                    allowed=False,
                    tier=tier,
                    reason=f"Tool '{tool.name}' requires explicit user confirmation.",
                    requires_confirmation=True,
                )

        # Step 5: Handle SAFE tier
        self._logger.debug(
            "permission_granted_safe",
            tool=tool.name,
        )
        return PermissionDecision(
            allowed=True,
            tier=PermissionTier.SAFE,
            reason="Tool verified as safe for immediate execution.",
            requires_confirmation=False,
        )
