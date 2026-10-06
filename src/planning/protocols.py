"""Protocol interfaces for the planning subsystem (M9)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol, runtime_checkable

from src.planning.models import Plan, PlanResult, PlanStep, ValidationResult


@runtime_checkable
class PlanValidatorProtocol(Protocol):
    """Protocol for static plan validation."""

    def validate(self, plan: Plan) -> ValidationResult:
        """Validate a plan for structural, dependency, and permission correctness.

        Args:
            plan: The Plan to validate.

        Returns:
            ValidationResult with validation status and error messages.
        """
        ...


@runtime_checkable
class PlanExecutorProtocol(Protocol):
    """Protocol for executing a validated multi-step plan."""

    async def execute(
        self,
        plan: Plan,
        on_confirmation: Callable[[PlanStep], Awaitable[bool]] | None = None,
    ) -> PlanResult:
        """Execute all steps in a plan according to dependencies and permissions.

        Args:
            plan: The Plan to execute (must be in READY state).
            on_confirmation: Optional async callback when a step requires confirmation.

        Returns:
            PlanResult with status, step results, and metrics.
        """
        ...


@runtime_checkable
class PlannerProtocol(Protocol):
    """Protocol for decomposing objectives into plans and executing them."""

    async def create_plan(self, objective: str) -> Plan:
        """Decompose a natural language objective into a structured Plan.

        Args:
            objective: User's high-level task or instruction.

        Returns:
            Constructed Plan (in CREATED state).
        """
        ...

    async def execute_plan(
        self,
        plan: Plan,
        on_confirmation: Callable[[PlanStep], Awaitable[bool]] | None = None,
    ) -> PlanResult:
        """Validate and execute a Plan, synthesizing a final response.

        Args:
            plan: The Plan to execute.
            on_confirmation: Optional async confirmation callback.

        Returns:
            PlanResult with terminal status and final response.
        """
        ...

    async def execute_objective(
        self,
        objective: str,
        on_confirmation: Callable[[PlanStep], Awaitable[bool]] | None = None,
    ) -> PlanResult:
        """End-to-end convenience: create plan, validate, execute, and synthesize.

        Args:
            objective: High-level task to plan and accomplish.
            on_confirmation: Optional async confirmation callback.

        Returns:
            PlanResult with terminal status and final response.
        """
        ...
