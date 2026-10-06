"""Plan executor for executing multi-step plans with dependencies and security controls (M9)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from src.config.logging import get_logger
from src.planning.exceptions import (
    ConfirmationDeniedError,
    LoopProtectionError,
    PlanCancelledError,
    PlanExecutionError,
    PlanTimeoutError,
)
from src.planning.models import Plan, PlanResult, PlanStatus, PlanStep, StepStatus
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolResult

# Substrings indicating retryable failures
RETRYABLE_ERROR_INDICATORS = (
    "timeout",
    "timed out",
    "rate limit",
    "429",
    "temporary",
    "connection error",
    "connection refused",
    "temporarily unavailable",
    "network error",
)

# Substrings indicating non-retryable failures
NON_RETRYABLE_INDICATORS = (
    "permission",
    "blocked",
    "denied",
    "missing required",
    "not registered",
    "invalid parameter",
    "must be a",
    "not found",
    "does not exist",
    "whitelist",
)


def _is_retryable_error(error: str | None) -> bool:
    """Determine if a tool execution failure is eligible for bounded retry."""
    if not error:
        return False
    lower_err = error.lower()

    # Never retry explicitly blocked, permission-denied, or invalid-argument errors
    if any(ind in lower_err for ind in NON_RETRYABLE_INDICATORS):
        return False

    return any(ind in lower_err for ind in RETRYABLE_ERROR_INDICATORS)


def _resolve_arguments(
    step: PlanStep,
    completed_steps: dict[str, PlanStep],
) -> dict[str, Any]:
    """Resolve dynamic argument templates from completed dependency results."""
    resolved = dict(step.arguments)
    for key, val in resolved.items():
        if isinstance(val, str) and "$" in val:
            new_val = val
            for dep_id, dep_step in completed_steps.items():
                if f"${dep_id}" in new_val and dep_step.result:
                    res_data = dep_step.result.result_data
                    if isinstance(res_data, str):
                        output_text = res_data
                    elif isinstance(res_data, dict) and "output" in res_data:
                        output_text = str(res_data["output"])
                    elif res_data is not None:
                        output_text = str(res_data)
                    else:
                        output_text = ""

                    # Check for result_data field access (e.g. $step_1.result_data.url)
                    if f"${dep_id}.result_data" in new_val and isinstance(res_data, dict):
                        for f_key, f_val in res_data.items():
                            token = f"${dep_id}.result_data.{f_key}"
                            if token in new_val:
                                new_val = new_val.replace(token, str(f_val))

                    if f"${dep_id}.result" in new_val:
                        new_val = new_val.replace(f"${dep_id}.result", str(output_text))
                    elif f"${dep_id}.output" in new_val:
                        new_val = new_val.replace(f"${dep_id}.output", str(output_text))
                    elif new_val == f"${dep_id}":
                        new_val = output_text
                    else:
                        new_val = new_val.replace(f"${dep_id}", str(output_text))
            resolved[key] = new_val
    return resolved



class PlanExecutor:
    """Executes validated multi-step plans with dependency management and loop protections."""

    def __init__(
        self,
        tool_executor: ToolExecutor,
        max_tool_calls: int = 15,
        max_retries: int = 1,
        timeout_seconds: float = 120.0,
    ) -> None:
        """Initialize the plan executor.

        Args:
            tool_executor: ToolExecutor enforcing registry, validation, and permissions.
            max_tool_calls: Maximum cumulative tool calls allowed per plan execution.
            max_retries: Maximum retries allowed per failed retryable step.
            timeout_seconds: Maximum wall-clock seconds before plan times out.
        """
        self._tool_executor = tool_executor
        self._max_tool_calls = max_tool_calls
        self._max_retries = max_retries
        self._timeout_seconds = timeout_seconds
        self._cancel_flag = False
        self._logger = get_logger("planning.executor")

    @property
    def tool_executor(self) -> ToolExecutor:
        """The underlying tool executor."""
        return self._tool_executor

    @property
    def max_tool_calls(self) -> int:
        """Maximum cumulative tool calls allowed."""
        return self._max_tool_calls

    @property
    def max_retries(self) -> int:
        """Maximum retries per retryable step."""
        return self._max_retries

    @property
    def timeout_seconds(self) -> float:
        """Execution timeout in seconds."""
        return self._timeout_seconds

    def cancel(self) -> None:
        """Signal cancellation for currently running execution."""
        self._cancel_flag = True

    async def execute(
        self,
        plan: Plan,
        on_confirmation: Callable[[PlanStep], Awaitable[bool]] | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> PlanResult:
        """Execute a validated plan.

        Args:
            plan: The Plan to execute (must be in READY state).
            on_confirmation: Optional callback invoked when a step requires confirmation.
            cancel_event: Optional asyncio Event signalling cancellation.

        Returns:
            PlanResult detailing execution status, step results, and metrics.
        """
        start_time = time.perf_counter()
        self._cancel_flag = False
        total_tool_calls = 0
        step_results: dict[str, ToolResult] = {}
        completed_steps: dict[str, PlanStep] = {}

        # Verify plan state
        if plan.status != PlanStatus.READY:
            if not plan.is_terminal():
                plan.transition_to(PlanStatus.FAILED)
            return PlanResult(
                plan_id=plan.plan_id,
                objective=plan.objective,
                status=plan.status,
                error=f"Cannot execute plan in '{plan.status.value}' state. Must be 'ready'.",
                execution_time_seconds=0.0,
            )


        plan.transition_to(PlanStatus.EXECUTING)
        self._logger.info(
            "plan_started",
            plan_id=plan.plan_id,
            objective=plan.objective[:50],
            step_count=len(plan.steps),
        )

        def check_cancelled() -> bool:
            return self._cancel_flag or (cancel_event is not None and cancel_event.is_set())

        # Main execution loop
        while True:
            # Check 1: Cancellation
            if check_cancelled():
                self._logger.warn("plan_cancelled", plan_id=plan.plan_id)
                self._mark_remaining_steps(plan, StepStatus.CANCELLED)
                plan.transition_to(PlanStatus.CANCELLED)
                elapsed = round(time.perf_counter() - start_time, 2)
                return PlanResult(
                    plan_id=plan.plan_id,
                    objective=plan.objective,
                    status=PlanStatus.CANCELLED,
                    step_results=step_results,
                    total_tool_calls=total_tool_calls,
                    execution_time_seconds=elapsed,
                    error="Plan execution was cancelled by user.",
                )

            # Check 2: Timeout
            elapsed = time.perf_counter() - start_time
            if elapsed > self._timeout_seconds:
                self._logger.error("plan_timed_out", plan_id=plan.plan_id, elapsed=elapsed)
                self._mark_remaining_steps(plan, StepStatus.SKIPPED)
                plan.transition_to(PlanStatus.FAILED)
                return PlanResult(
                    plan_id=plan.plan_id,
                    objective=plan.objective,
                    status=PlanStatus.FAILED,
                    step_results=step_results,
                    total_tool_calls=total_tool_calls,
                    execution_time_seconds=round(elapsed, 2),
                    error=f"Plan timed out after {self._timeout_seconds}s.",
                )

            # Check 3: Total tool call bounds (Loop protection)
            if total_tool_calls >= self._max_tool_calls:
                self._logger.error(
                    "plan_tool_calls_exceeded",
                    plan_id=plan.plan_id,
                    calls=total_tool_calls,
                    max=self._max_tool_calls,
                )
                self._mark_remaining_steps(plan, StepStatus.SKIPPED)
                plan.transition_to(PlanStatus.FAILED)
                return PlanResult(
                    plan_id=plan.plan_id,
                    objective=plan.objective,
                    status=PlanStatus.FAILED,
                    step_results=step_results,
                    total_tool_calls=total_tool_calls,
                    execution_time_seconds=round(time.perf_counter() - start_time, 2),
                    error=f"Loop protection triggered: exceeded {self._max_tool_calls} total tool calls.",
                )

            # Find next ready step whose dependencies are all COMPLETED
            next_step = self._get_next_ready_step(plan)

            if next_step is None:
                # No ready step. Either all finished or remaining are blocked by failures
                pending = [s for s in plan.steps if s.status == StepStatus.PENDING]
                if pending:
                    # Some steps could not run because dependencies failed or were skipped
                    for p in pending:
                        p.status = StepStatus.SKIPPED
                        p.error = "Skipped due to dependency failure"
                        self._logger.info("plan_step_skipped", step_id=p.step_id)
                    plan.transition_to(PlanStatus.FAILED)
                    return PlanResult(
                        plan_id=plan.plan_id,
                        objective=plan.objective,
                        status=PlanStatus.FAILED,
                        step_results=step_results,
                        total_tool_calls=total_tool_calls,
                        execution_time_seconds=round(time.perf_counter() - start_time, 2),
                        error="Plan failed: one or more dependent steps failed.",
                    )
                # All steps processed!
                break

            # Execute the step
            next_step.status = StepStatus.RUNNING
            self._logger.info("plan_step_started", step_id=next_step.step_id, tool=next_step.tool_name)

            # Check confirmation requirements
            is_confirmed = False
            requires_conf = next_step.requires_confirmation
            if not requires_conf:
                tool = self._tool_executor.registry.get_tool(next_step.tool_name)
                if tool:
                    eval_res = self._tool_executor.permission_manager.evaluate(tool, next_step.arguments)
                    requires_conf = eval_res.requires_confirmation

            if requires_conf:
                self._logger.info("plan_confirmation_required", step_id=next_step.step_id)
                next_step.status = StepStatus.CONFIRMATION_REQUIRED
                if on_confirmation:
                    try:
                        is_confirmed = await on_confirmation(next_step)
                    except Exception as conf_err:
                        self._logger.error("confirmation_callback_error", error=str(conf_err))
                        is_confirmed = False
                else:
                    is_confirmed = False

                if not is_confirmed:
                    # User denied confirmation
                    next_step.status = StepStatus.FAILED
                    next_step.error = "Confirmation denied by user"
                    self._logger.warn("plan_confirmation_denied", step_id=next_step.step_id)
                    self._skip_dependents_of(plan, next_step.step_id)
                    plan.transition_to(PlanStatus.FAILED)
                    return PlanResult(
                        plan_id=plan.plan_id,
                        objective=plan.objective,
                        status=PlanStatus.FAILED,
                        step_results=step_results,
                        total_tool_calls=total_tool_calls,
                        execution_time_seconds=round(time.perf_counter() - start_time, 2),
                        error=f"Step '{next_step.step_id}' confirmation was denied by user.",
                    )
                next_step.status = StepStatus.RUNNING

            # Resolve argument templates
            resolved_args = _resolve_arguments(next_step, completed_steps)

            # Step execution with bounded retry
            step_succeeded = False
            while True:
                total_tool_calls += 1
                try:
                    result: ToolResult = await self._tool_executor.execute(
                        tool_name=next_step.tool_name,
                        arguments=resolved_args,
                        user_confirmed=is_confirmed,
                    )
                except Exception as exc:
                    result = ToolResult(
                        success=False,
                        tool_name=next_step.tool_name,
                        error=str(exc),
                    )

                step_results[next_step.step_id] = result
                next_step.result = result

                if result.success:
                    next_step.status = StepStatus.COMPLETED
                    completed_steps[next_step.step_id] = next_step
                    step_succeeded = True
                    self._logger.info(
                        "plan_step_completed",
                        step_id=next_step.step_id,
                        tool=next_step.tool_name,
                    )
                    break
                else:
                    # Check retry eligibility
                    if (
                        _is_retryable_error(result.error)
                        and next_step.retry_count < self._max_retries
                        and not check_cancelled()
                        and total_tool_calls < self._max_tool_calls
                    ):
                        next_step.retry_count += 1
                        self._logger.warn(
                            "plan_step_retrying",
                            step_id=next_step.step_id,
                            retry=next_step.retry_count,
                            error=result.error,
                        )
                        continue
                    else:
                        next_step.status = StepStatus.FAILED
                        next_step.error = result.error
                        self._logger.error(
                            "plan_step_failed",
                            step_id=next_step.step_id,
                            tool=next_step.tool_name,
                            error=result.error,
                        )
                        break

            if not step_succeeded:
                # Step failed, skip dependents and terminate plan
                self._skip_dependents_of(plan, next_step.step_id)
                plan.transition_to(PlanStatus.FAILED)
                return PlanResult(
                    plan_id=plan.plan_id,
                    objective=plan.objective,
                    status=PlanStatus.FAILED,
                    step_results=step_results,
                    total_tool_calls=total_tool_calls,
                    execution_time_seconds=round(time.perf_counter() - start_time, 2),
                    error=f"Step '{next_step.step_id}' failed: {next_step.error}",
                )

        # Plan successfully completed all steps
        plan.transition_to(PlanStatus.COMPLETED)
        elapsed = round(time.perf_counter() - start_time, 2)
        self._logger.info(
            "plan_completed",
            plan_id=plan.plan_id,
            duration_s=elapsed,
            total_tool_calls=total_tool_calls,
        )

        return PlanResult(
            plan_id=plan.plan_id,
            objective=plan.objective,
            status=PlanStatus.COMPLETED,
            step_results=step_results,
            total_tool_calls=total_tool_calls,
            execution_time_seconds=elapsed,
        )

    def _get_next_ready_step(self, plan: Plan) -> PlanStep | None:
        """Find the next pending step whose dependencies have all completed."""
        completed_ids = {s.step_id for s in plan.steps if s.status == StepStatus.COMPLETED}
        for step in plan.steps:
            if step.status == StepStatus.PENDING:
                # Check if all dependencies are satisfied
                if all(dep in completed_ids for dep in step.dependencies):
                    return step
        return None

    def _mark_remaining_steps(self, plan: Plan, status: StepStatus) -> None:
        """Mark all remaining pending or running steps with given status."""
        for step in plan.steps:
            if step.status in (StepStatus.PENDING, StepStatus.RUNNING, StepStatus.READY):
                step.status = status

    def _skip_dependents_of(self, plan: Plan, failed_step_id: str) -> None:
        """Transitively mark all steps depending on failed_step_id as SKIPPED."""
        failed_or_skipped = {failed_step_id}
        changed = True
        while changed:
            changed = False
            for step in plan.steps:
                if step.status == StepStatus.PENDING and step.step_id not in failed_or_skipped:
                    if any(dep in failed_or_skipped for dep in step.dependencies):
                        step.status = StepStatus.SKIPPED
                        step.error = f"Skipped due to failure of dependency '{failed_step_id}'"
                        failed_or_skipped.add(step.step_id)
                        changed = True
                        self._logger.info("plan_step_skipped", step_id=step.step_id)
