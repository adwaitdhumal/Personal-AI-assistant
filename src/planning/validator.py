"""Plan validator for verifying structural, dependency, and security constraints (M9)."""

from __future__ import annotations

from typing import Any

from src.config.logging import get_logger
from src.planning.exceptions import PlanValidationError
from src.planning.models import Plan, PlanStatus, StepStatus, ValidationResult
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.registry.registry import ToolRegistry


class PlanValidator:
    """Validates multi-step plans prior to execution."""

    def __init__(
        self,
        registry: ToolRegistry,
        permission_manager: PermissionManager | None = None,
        max_steps: int = 10,
    ) -> None:
        """Initialize the plan validator.

        Args:
            registry: The tool registry containing approved tools.
            permission_manager: Optional permission manager for policy evaluation.
            max_steps: Maximum allowable steps in a plan.
        """
        self._registry = registry
        self._permission_manager = permission_manager or PermissionManager()
        self._max_steps = max_steps
        self._logger = get_logger("planning.validator")

    @property
    def registry(self) -> ToolRegistry:
        """The tool registry."""
        return self._registry

    @property
    def permission_manager(self) -> PermissionManager:
        """The permission manager."""
        return self._permission_manager

    @property
    def max_steps(self) -> int:
        """Maximum allowable steps."""
        return self._max_steps

    def validate(self, plan: Plan) -> ValidationResult:
        """Validate a plan for structural, dependency, and permission correctness.

        Args:
            plan: The Plan to validate.

        Returns:
            ValidationResult with boolean is_valid and list of error messages.
        """
        errors: list[str] = []
        warnings: list[str] = []

        # Step 0: State machine transition check
        if plan.status == PlanStatus.CREATED:
            plan.transition_to(PlanStatus.VALIDATING)
        elif plan.status != PlanStatus.VALIDATING:
            errors.append(f"Cannot validate plan in '{plan.status.value}' state.")
            return ValidationResult(is_valid=False, errors=errors)

        # 1. Step count bounds
        if not plan.steps:
            errors.append("Plan must contain at least one step.")
        elif len(plan.steps) > self._max_steps:
            errors.append(
                f"Plan contains {len(plan.steps)} steps, which exceeds maximum limit of {self._max_steps}."
            )

        # 2. Step ID uniqueness and non-emptiness
        seen_ids: set[str] = set()
        step_map: dict[str, Any] = {}
        for idx, step in enumerate(plan.steps):
            if not step.step_id or not step.step_id.strip():
                errors.append(f"Step at index {idx} has an empty step_id.")
                continue

            clean_id = step.step_id.strip()
            if clean_id in seen_ids:
                errors.append(f"Duplicate step_id '{clean_id}' detected in plan.")
            seen_ids.add(clean_id)
            step_map[clean_id] = step

        # 3. Dependencies validation
        for step in plan.steps:
            for dep in step.dependencies:
                if dep == step.step_id:
                    errors.append(f"Step '{step.step_id}' cannot depend on itself.")
                elif dep not in seen_ids:
                    errors.append(
                        f"Step '{step.step_id}' references non-existent dependency '{dep}'."
                    )

        # 4. Dependency cycle detection (DFS with 3-color states)
        cycle_error = self._detect_cycles(plan.steps, seen_ids)
        if cycle_error:
            errors.append(cycle_error)

        # 5. Tool existence, schema, and permission inspection
        for step in plan.steps:
            tool = self._registry.get_tool(step.tool_name)
            if not tool:
                errors.append(
                    f"Step '{step.step_id}' references unknown tool '{step.tool_name}'."
                )
                continue

            # Create clean arguments copy for permission tier evaluation without template tokens
            clean_args = {}
            for k, v in step.arguments.items():
                if isinstance(v, str) and (v.startswith("$") or "{$" in v):
                    clean_args[k] = "dependency_placeholder"
                else:
                    clean_args[k] = v

            # Check permission tier
            decision = self._permission_manager.evaluate(tool, clean_args)
            if decision.tier == PermissionTier.BLOCKED:
                errors.append(
                    f"Step '{step.step_id}' references tool '{step.tool_name}' which is BLOCKED by policy."
                )
            elif decision.requires_confirmation or getattr(tool, "permission_tier", None) == "confirmation_required":
                step.requires_confirmation = True


            # Validate arguments against tool schema (skipping dynamic template placeholders)
            schema_err = self._validate_step_arguments(step, tool)
            if schema_err:
                errors.append(schema_err)

        is_valid = len(errors) == 0
        if is_valid:
            plan.transition_to(PlanStatus.READY)
            self._logger.info(
                "plan_validated",
                plan_id=plan.plan_id,
                step_count=len(plan.steps),
                status=plan.status.value,
            )
        else:
            plan.transition_to(PlanStatus.FAILED)
            self._logger.warn(
                "plan_validation_failed",
                plan_id=plan.plan_id,
                error_count=len(errors),
                errors=errors,
            )

        return ValidationResult(is_valid=is_valid, errors=errors, warnings=warnings)

    def _detect_cycles(self, steps: list[Any], valid_ids: set[str]) -> str | None:
        """Detect circular dependencies using DFS graph coloring.

        Returns error message if cycle found, None otherwise.
        """
        # Graph: step_id -> list of dependencies (edges from step to dep)
        adj: dict[str, list[str]] = {
            s.step_id: [d for d in s.dependencies if d in valid_ids]
            for s in steps
            if s.step_id in valid_ids
        }

        # States: 0 = unvisited, 1 = visiting, 2 = visited
        state: dict[str, int] = {k: 0 for k in adj}
        path: list[str] = []

        def dfs(u: str) -> str | None:
            state[u] = 1
            path.append(u)

            for v in adj.get(u, []):
                if state.get(v, 0) == 1:
                    # Found cycle
                    cycle_start = path.index(v)
                    cycle_path = " -> ".join(path[cycle_start:] + [v])
                    return f"Circular dependency detected: {cycle_path}"
                elif state.get(v, 0) == 0:
                    err = dfs(v)
                    if err:
                        return err

            path.pop()
            state[u] = 2
            return None

        for node in adj:
            if state[node] == 0:
                err = dfs(node)
                if err:
                    return err

        return None

    def _validate_step_arguments(self, step: Any, tool: Any) -> str | None:
        """Validate step arguments against tool parameter schema.

        Allows dynamic dependency references (e.g. '$step_1.result' or '$step_1').
        """
        schema = tool.parameters_schema
        required_fields = schema.get("required", [])

        # Check required fields
        for field in required_fields:
            if field not in step.arguments:
                return (
                    f"Step '{step.step_id}' missing required parameter '{field}' "
                    f"for tool '{tool.name}'."
                )

        # Check types for non-templated arguments
        properties = schema.get("properties", {})
        for key, val in step.arguments.items():
            # If the value is a string referencing a dependency (e.g. "$step_1"), skip static type check
            if isinstance(val, str) and (val.startswith("$") or "{$" in val):
                # Verify that referenced step exists in dependencies
                ref_step_id = val.lstrip("$").split(".")[0].strip()
                if ref_step_id and ref_step_id not in step.dependencies:
                    return (
                        f"Step '{step.step_id}' references '${ref_step_id}' in argument '{key}' "
                        f"but does not declare '{ref_step_id}' in its dependencies."
                    )
                continue

            if key in properties:
                prop_type = properties[key].get("type")
                if prop_type == "string" and not isinstance(val, str):
                    return (
                        f"Step '{step.step_id}' parameter '{key}' must be string, "
                        f"got {type(val).__name__}."
                    )
                elif prop_type == "integer" and not isinstance(val, int):
                    return (
                        f"Step '{step.step_id}' parameter '{key}' must be integer, "
                        f"got {type(val).__name__}."
                    )
                elif prop_type == "number" and not isinstance(val, (int, float)):
                    return (
                        f"Step '{step.step_id}' parameter '{key}' must be number, "
                        f"got {type(val).__name__}."
                    )
                elif prop_type == "boolean" and not isinstance(val, bool):
                    return (
                        f"Step '{step.step_id}' parameter '{key}' must be boolean, "
                        f"got {type(val).__name__}."
                    )
                elif prop_type == "array" and not isinstance(val, list):
                    return (
                        f"Step '{step.step_id}' parameter '{key}' must be array/list, "
                        f"got {type(val).__name__}."
                    )
                elif prop_type == "object" and not isinstance(val, dict):
                    return (
                        f"Step '{step.step_id}' parameter '{key}' must be object/dict, "
                        f"got {type(val).__name__}."
                    )

        return None
