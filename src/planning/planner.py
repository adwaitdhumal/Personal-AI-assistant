"""Planner coordinating plan generation, validation, execution, and synthesis (M9)."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from src.config.logging import get_logger
from src.llm.interfaces.exceptions import LLMError
from src.llm.interfaces.models import Message, MessageRole
from src.llm.interfaces.provider import LLMProvider
from src.planning.exceptions import PlanExecutionError, PlanValidationError
from src.planning.executor import PlanExecutor
from src.planning.models import Plan, PlanResult, PlanStatus, PlanStep, StepStatus
from src.planning.validator import PlanValidator
from src.tools.executor.executor import ToolExecutor
from src.tools.registry.registry import ToolRegistry


def _extract_plan_json(content: str) -> dict[str, Any] | None:
    """Extract a JSON plan object from LLM response text."""
    content_str = content.strip()
    if not content_str:
        return None

    # Handle markdown code fences
    if "```json" in content_str:
        start = content_str.find("```json") + 7
        end = content_str.find("```", start)
        if end != -1:
            content_str = content_str[start:end].strip()
    elif "```" in content_str:
        start = content_str.find("```") + 3
        end = content_str.find("```", start)
        if end != -1:
            content_str = content_str[start:end].strip()

    # Find outermost JSON object
    if "{" in content_str and "}" in content_str:
        s_idx = content_str.find("{")
        e_idx = content_str.rfind("}") + 1
        content_str = content_str[s_idx:e_idx]

    try:
        data = json.loads(content_str)
        if isinstance(data, dict):
            return data
    except Exception:
        return None

    return None


class Planner:
    """Decomposes user objectives into multi-step plans and coordinates execution."""

    def __init__(
        self,
        tool_executor: ToolExecutor,
        provider: LLMProvider | None = None,
        validator: PlanValidator | None = None,
        executor: PlanExecutor | None = None,
        max_steps: int = 10,
        max_tool_calls: int = 15,
        max_retries: int = 1,
        max_replans: int = 2,
        timeout_seconds: float = 120.0,
    ) -> None:
        """Initialize the planner.

        Args:
            tool_executor: ToolExecutor for executing tools and enforcing permissions.
            provider: Optional LLMProvider for automated plan generation and synthesis.
            validator: Optional PlanValidator instance.
            executor: Optional PlanExecutor instance.
            max_steps: Maximum steps allowed per plan.
            max_tool_calls: Maximum cumulative tool calls allowed per execution.
            max_retries: Maximum retries per retryable step.
            max_replans: Maximum replanning attempts after recoverable failure.
            timeout_seconds: Maximum wall-clock execution time.
        """
        self._tool_executor = tool_executor
        self._provider = provider
        self._validator = validator or PlanValidator(
            registry=tool_executor.registry,
            permission_manager=tool_executor.permission_manager,
            max_steps=max_steps,
        )
        self._executor = executor or PlanExecutor(
            tool_executor=tool_executor,
            max_tool_calls=max_tool_calls,
            max_retries=max_retries,
            timeout_seconds=timeout_seconds,
        )
        self._max_steps = max_steps
        self._max_replans = max_replans
        self._logger = get_logger("planning.planner")

    @property
    def tool_executor(self) -> ToolExecutor:
        """The underlying tool executor."""
        return self._tool_executor

    @property
    def validator(self) -> PlanValidator:
        """The plan validator."""
        return self._validator

    @property
    def executor(self) -> PlanExecutor:
        """The plan executor."""
        return self._executor

    @property
    def registry(self) -> ToolRegistry:
        """The tool registry."""
        return self._tool_executor.registry

    async def create_plan(self, objective: str) -> Plan:
        """Decompose a natural language objective into a structured Plan.

        Args:
            objective: User's task or multi-step command.

        Returns:
            Constructed Plan (in CREATED state).

        Raises:
            PlanValidationError: If the plan cannot be generated or JSON is malformed.
        """
        if not objective or not objective.strip():
            raise PlanValidationError("Plan objective cannot be empty or whitespace.")

        clean_obj = objective.strip()
        self._logger.info("plan_creation_requested", objective=clean_obj[:50])

        if not self._provider:
            # When offline without LLM, return single-step or empty placeholder
            raise PlanValidationError("Cannot generate plan: LLMProvider is not configured.")

        # Build prompt with tool schemas
        tool_schemas = self.registry.get_definitions()
        tools_doc = "\n".join(
            f"- {d.name}: {d.description} (Parameters: {json.dumps(d.parameters_schema)})"
            for d in tool_schemas
        )

        prompt = (
            "You are an AI planner for a desktop assistant on Windows.\n"
            "Decompose the following user objective into a structured, dependency-ordered plan of tool steps.\n\n"
            f"Objective: {clean_obj}\n\n"
            "Available tools:\n"
            f"{tools_doc}\n\n"
            "Rules:\n"
            "1. Output ONLY a valid JSON object adhering strictly to this schema:\n"
            "{\n"
            '  "objective": "<objective>",\n'
            '  "steps": [\n'
            "    {\n"
            '      "step_id": "step_1",\n'
            '      "description": "<what this step does>",\n'
            '      "tool_name": "<tool_name>",\n'
            '      "arguments": {<valid tool arguments>},\n'
            '      "dependencies": []\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "2. If step B needs output from step A, put step A's id in step B's 'dependencies'.\n"
            "   You can reference the result in arguments using '$step_A.result' or '$step_A.output'.\n"
            "3. Do not invent non-existent tools. Every tool_name must exactly match an available tool.\n"
            f"4. Maximum {self._max_steps} steps. Keep the plan as minimal and direct as possible.\n"
            "5. Do NOT include markdown text outside the JSON block."
        )

        try:
            response = await self._provider.complete(
                [Message(role=MessageRole.USER, content=prompt)],
                temperature=0.0,
            )
        except LLMError as exc:
            self._logger.error("plan_generation_llm_failed", error=str(exc))
            raise PlanValidationError(f"LLM plan generation failed: {exc}") from exc

        data = _extract_plan_json(response.content)
        if not data or "steps" not in data or not isinstance(data["steps"], list):
            self._logger.error("plan_generation_invalid_json", raw_response=response.content[:200])
            raise PlanValidationError("LLM response did not contain a valid JSON plan structure.")

        steps: list[PlanStep] = []
        for idx, s_data in enumerate(data["steps"]):
            if not isinstance(s_data, dict):
                continue
            step_id = s_data.get("step_id") or f"step_{idx + 1}"
            tool_name = s_data.get("tool_name") or s_data.get("tool") or ""
            description = s_data.get("description") or f"Execute {tool_name}"
            arguments = s_data.get("arguments") or {}
            dependencies = s_data.get("dependencies") or []

            steps.append(
                PlanStep(
                    step_id=str(step_id),
                    description=str(description),
                    tool_name=str(tool_name),
                    arguments=arguments if isinstance(arguments, dict) else {},
                    dependencies=list(dependencies) if isinstance(dependencies, list) else [],
                )
            )

        plan = Plan(
            objective=clean_obj,
            steps=steps,
        )
        self._logger.info("plan_created", plan_id=plan.plan_id, step_count=len(plan.steps))
        return plan

    async def execute_plan(
        self,
        plan: Plan,
        on_confirmation: Callable[[PlanStep], Awaitable[bool]] | None = None,
    ) -> PlanResult:
        """Validate and execute a Plan, then synthesize the final answer.

        Args:
            plan: The Plan to execute.
            on_confirmation: Optional async confirmation callback.

        Returns:
            PlanResult with status, metrics, and synthesized final response.
        """
        # Validate plan
        validation = self._validator.validate(plan)
        if not validation.is_valid:
            error_summary = "; ".join(validation.errors)
            return PlanResult(
                plan_id=plan.plan_id,
                objective=plan.objective,
                status=PlanStatus.FAILED,
                error=f"Plan validation failed: {error_summary}",
            )

        # Execute plan
        result = await self._executor.execute(plan, on_confirmation=on_confirmation)

        # Synthesize final response if successful
        if result.status == PlanStatus.COMPLETED:
            final_resp = await self._synthesize_response(plan, result)
            result.final_response = final_resp
        else:
            result.final_response = (
                f"I was unable to complete the plan for: '{plan.objective}'. "
                f"Reason: {result.error}"
            )

        return result

    async def execute_objective(
        self,
        objective: str,
        on_confirmation: Callable[[PlanStep], Awaitable[bool]] | None = None,
    ) -> PlanResult:
        """End-to-end execution: create plan, validate, execute, and synthesize.

        Args:
            objective: Natural language task to plan and accomplish.
            on_confirmation: Optional async confirmation callback.

        Returns:
            PlanResult with execution metrics and synthesized final response.
        """
        plan = await self.create_plan(objective)
        return await self.execute_plan(plan, on_confirmation=on_confirmation)

    async def _synthesize_response(self, plan: Plan, result: PlanResult) -> str:
        """Synthesize a natural language summary of completed step outputs."""
        # Gather outputs
        step_summaries: list[str] = []
        for step in plan.steps:
            if step.result and step.result.success:
                res_val = step.result.result_data
                res_str = str(res_val) if res_val is not None else "success"
                step_summaries.append(f"- {step.description}: {res_str}")

        if not step_summaries:
            return "Plan completed successfully."


        # If LLM provider is present, request synthesis
        if self._provider:
            synthesis_prompt = (
                f"The user requested: '{plan.objective}'.\n"
                "The following actions were executed successfully:\n"
                f"{chr(10).join(step_summaries)}\n\n"
                "Provide a concise, helpful natural language response addressing the user's objective."
            )
            try:
                llm_res = await self._provider.complete(
                    [Message(role=MessageRole.USER, content=synthesis_prompt)],
                    temperature=0.3,
                )
                if llm_res.content and llm_res.content.strip():
                    return llm_res.content.strip()
            except Exception as synth_err:
                self._logger.warn("synthesis_llm_failed", error=str(synth_err))

        # Default fallback synthesis
        return (
            f"Completed '{plan.objective}':\n"
            + "\n".join(step_summaries)
        )
