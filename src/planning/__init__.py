"""Planning and multi-step execution package (M9).

Provides structured plan decomposition, validation, dependency execution,
and permission enforcement.
"""

from __future__ import annotations

from src.planning.exceptions import (
    ConfirmationDeniedError,
    DependencyCycleError,
    InvalidPlanStateTransitionError,
    LoopProtectionError,
    PlanCancelledError,
    PlanExecutionError,
    PlanningError,
    PlanLimitExceededError,
    PlanTimeoutError,
    PlanValidationError,
    UnknownToolError,
)
from src.planning.executor import PlanExecutor
from src.planning.models import (
    Plan,
    PlanResult,
    PlanStatus,
    PlanStep,
    StepStatus,
    ValidationResult,
)
from src.planning.planner import Planner
from src.planning.protocols import (
    PlanExecutorProtocol,
    PlannerProtocol,
    PlanValidatorProtocol,
)
from src.planning.validator import PlanValidator

__all__ = [
    # Models
    "Plan",
    "PlanStep",
    "PlanStatus",
    "StepStatus",
    "ValidationResult",
    "PlanResult",
    # Protocols
    "PlanValidatorProtocol",
    "PlanExecutorProtocol",
    "PlannerProtocol",
    # Implementation components
    "PlanValidator",
    "PlanExecutor",
    "Planner",
    # Exceptions
    "PlanningError",
    "PlanValidationError",
    "DependencyCycleError",
    "UnknownToolError",
    "PlanExecutionError",
    "InvalidPlanStateTransitionError",
    "PlanLimitExceededError",
    "LoopProtectionError",
    "PlanCancelledError",
    "PlanTimeoutError",
    "ConfirmationDeniedError",
]
