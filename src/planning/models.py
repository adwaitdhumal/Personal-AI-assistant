"""Domain models for the planning and multi-step execution subsystem (M9)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.planning.exceptions import InvalidPlanStateTransitionError
from src.tools.interfaces.models import ToolResult


class PlanStatus(str, Enum):
    """Lifecycle states for a multi-step execution plan."""

    CREATED = "created"
    VALIDATING = "validating"
    READY = "ready"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Valid state machine transitions
ALLOWED_PLAN_TRANSITIONS: dict[PlanStatus, set[PlanStatus]] = {
    PlanStatus.CREATED: {PlanStatus.VALIDATING, PlanStatus.CANCELLED},
    PlanStatus.VALIDATING: {PlanStatus.READY, PlanStatus.FAILED, PlanStatus.CANCELLED},
    PlanStatus.READY: {PlanStatus.EXECUTING, PlanStatus.CANCELLED},
    PlanStatus.EXECUTING: {PlanStatus.COMPLETED, PlanStatus.FAILED, PlanStatus.CANCELLED},
    PlanStatus.COMPLETED: set(),  # Terminal
    PlanStatus.FAILED: set(),     # Terminal
    PlanStatus.CANCELLED: set(),  # Terminal
}


class StepStatus(str, Enum):
    """Lifecycle states for an individual plan step."""

    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
    CONFIRMATION_REQUIRED = "confirmation_required"


class PlanStep(BaseModel):
    """A discrete executable step in a multi-step plan."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    step_id: str = Field(description="Unique identifier for this step within the plan")
    description: str = Field(description="Human-readable explanation of this step's purpose")
    tool_name: str = Field(description="Name of the tool in the ToolRegistry to execute")
    arguments: dict[str, Any] = Field(
        default_factory=dict,
        description="Dictionary of arguments to pass to the tool",
    )
    dependencies: list[str] = Field(
        default_factory=list,
        description="List of step_ids that must succeed before this step can execute",
    )
    status: StepStatus = Field(
        default=StepStatus.PENDING,
        description="Current execution status of this step",
    )
    result: ToolResult | None = Field(
        default=None,
        description="Tool execution result after completion or failure",
    )
    error: str | None = Field(
        default=None,
        description="Error message if step failed",
    )
    retry_count: int = Field(
        default=0,
        ge=0,
        description="Number of retries attempted for this step",
    )
    requires_confirmation: bool = Field(
        default=False,
        description="Whether this step requires explicit user confirmation before executing",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional step metadata",
    )

    def __repr__(self) -> str:
        return (
            f"<PlanStep id={self.step_id!r} tool={self.tool_name!r} "
            f"status={self.status.value!r} deps={self.dependencies}>"
        )

    def __str__(self) -> str:
        return self.__repr__()


class Plan(BaseModel):
    """A strongly typed, validated multi-step execution plan."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    plan_id: str = Field(
        default_factory=lambda: f"plan_{uuid.uuid4().hex[:8]}",
        description="Unique identifier for the plan",
    )
    objective: str = Field(description="The overarching objective this plan satisfies")
    steps: list[PlanStep] = Field(
        default_factory=list,
        description="Ordered or DAG list of execution steps",
    )
    status: PlanStatus = Field(
        default=PlanStatus.CREATED,
        description="Current lifecycle state of the plan",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp when the plan was created",
    )
    completed_at: datetime | None = Field(
        default=None,
        description="UTC timestamp when the plan completed, failed, or was cancelled",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Arbitrary plan-level metadata",
    )

    def transition_to(self, new_status: PlanStatus) -> None:
        """Advance the plan to a new lifecycle state enforcing transition policy.

        Args:
            new_status: The target PlanStatus.

        Raises:
            InvalidPlanStateTransitionError: If the transition is not allowed.
        """
        allowed = ALLOWED_PLAN_TRANSITIONS.get(self.status, set())
        if new_status not in allowed:
            raise InvalidPlanStateTransitionError(self.status.value, new_status.value)

        self.status = new_status
        if new_status in (PlanStatus.COMPLETED, PlanStatus.FAILED, PlanStatus.CANCELLED):
            self.completed_at = datetime.now(timezone.utc)

    def get_step(self, step_id: str) -> PlanStep | None:
        """Find a step by its unique step_id."""
        for step in self.steps:
            if step.step_id == step_id:
                return step
        return None

    def get_completed_steps(self) -> list[PlanStep]:
        """Return all steps that have successfully completed."""
        return [s for s in self.steps if s.status == StepStatus.COMPLETED]

    def is_terminal(self) -> bool:
        """Check whether the plan is in a terminal state."""
        return self.status in (PlanStatus.COMPLETED, PlanStatus.FAILED, PlanStatus.CANCELLED)

    def __repr__(self) -> str:
        return (
            f"<Plan id={self.plan_id!r} objective={self.objective[:40]!r} "
            f"steps={len(self.steps)} status={self.status.value!r}>"
        )

    def __str__(self) -> str:
        return self.__repr__()


class ValidationResult(BaseModel):
    """Result of static plan validation."""

    is_valid: bool = Field(description="True if the plan passed all validation checks")
    errors: list[str] = Field(
        default_factory=list,
        description="Validation error messages if invalid",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal warnings or advisories",
    )


class PlanResult(BaseModel):
    """Final result of executing a plan."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    plan_id: str = Field(description="Identifier of the executed plan")
    objective: str = Field(description="The objective that was planned")
    status: PlanStatus = Field(description="Terminal status of the plan")
    step_results: dict[str, ToolResult] = Field(
        default_factory=dict,
        description="Mapping of step_id to ToolResult for all attempted steps",
    )
    final_response: str | None = Field(
        default=None,
        description="Synthesized natural language response answering the user request",
    )
    total_tool_calls: int = Field(
        default=0,
        ge=0,
        description="Total tool executions attempted including retries",
    )
    execution_time_seconds: float = Field(
        default=0.0,
        ge=0.0,
        description="Elapsed wall-clock execution time in seconds",
    )
    error: str | None = Field(
        default=None,
        description="Overall error description if the plan failed",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Execution statistics and telemetry",
    )
