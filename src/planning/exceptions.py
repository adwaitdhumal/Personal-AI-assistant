"""Exceptions for the planning and multi-step execution subsystem (M9)."""

from __future__ import annotations


class PlanningError(Exception):
    """Base exception for all planning errors."""


class PlanValidationError(PlanningError):
    """Raised when a plan fails validation."""


class DependencyCycleError(PlanValidationError):
    """Raised when a plan contains circular dependencies."""


class UnknownToolError(PlanValidationError):
    """Raised when a plan references a tool not in the registry."""


class PlanExecutionError(PlanningError):
    """Raised when plan execution encounters an unrecoverable failure."""


class InvalidPlanStateTransitionError(PlanningError):
    """Raised when an illegal plan state transition is attempted."""

    def __init__(self, current_state: str, target_state: str) -> None:
        super().__init__(
            f"Invalid plan state transition from '{current_state}' to '{target_state}'."
        )
        self.current_state = current_state
        self.target_state = target_state


class PlanLimitExceededError(PlanningError):
    """Raised when a plan exceeds maximum allowed steps, tool calls, or duration."""


class LoopProtectionError(PlanningError):
    """Raised when execution limits protect against runaway loops."""


class PlanCancelledError(PlanningError):
    """Raised when a plan is cancelled by user or system."""


class PlanTimeoutError(PlanningError):
    """Raised when plan execution times out."""


class ConfirmationDeniedError(PlanExecutionError):
    """Raised when a confirmation-required step is denied by the user."""
