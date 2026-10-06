"""Comprehensive unit tests for the planning and multi-step execution subsystem (M9)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.config.settings import PlanningSettings
from src.llm.interfaces.models import LLMResponse, Message
from src.llm.interfaces.provider import LLMProvider
from src.planning.exceptions import (
    DependencyCycleError,
    InvalidPlanStateTransitionError,
    PlanLimitExceededError,
    PlanValidationError,
    UnknownToolError,
)
from src.planning.executor import PlanExecutor, _is_retryable_error, _resolve_arguments
from src.planning.models import (
    Plan,
    PlanResult,
    PlanStatus,
    PlanStep,
    StepStatus,
    ValidationResult,
)
from src.planning.planner import Planner, _extract_plan_json
from src.planning.validator import PlanValidator
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry


# -----------------------------------------------------------------------------
# Test Fixtures & Dummy Tools
# -----------------------------------------------------------------------------

class DummySafeTool(BaseTool):
    """Simple safe tool returning uppercase text."""

    name = "dummy_safe"
    description = "Converts input text to uppercase."
    parameters_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
        },
        "required": ["text"],
    }
    confirmation_required = False

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        text = arguments.get("text", "")
        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data=f"UPPER: {text.upper()}",
        )


class DummyDependentTool(BaseTool):
    """Tool that consumes output from an earlier step."""

    name = "dummy_dependent"
    description = "Wraps previous text with brackets."
    parameters_schema = {
        "type": "object",
        "properties": {
            "input": {"type": "string"},
        },
        "required": ["input"],
    }
    confirmation_required = False

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        inp = arguments.get("input", "")
        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data=f"[{inp}]",
        )


class DummyConfirmTool(BaseTool):
    """Tool requiring user confirmation."""

    name = "dummy_confirm"
    description = "A privileged action requiring user confirmation."
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
        },
        "required": ["action"],
    }
    permission_tier = "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        action = arguments.get("action", "")
        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data=f"CONFIRMED_ACTION: {action}",
        )


class DummyFailingTool(BaseTool):
    """Tool that can simulate retryable or non-retryable failures."""

    name = "dummy_failing"
    description = "Fails with specified error message."
    parameters_schema = {
        "type": "object",
        "properties": {
            "error_type": {"type": "string"},
        },
        "required": ["error_type"],
    }
    permission_tier = "safe"

    def __init__(self, succeed_after_retries: int = 0) -> None:
        self.call_count = 0
        self.succeed_after = succeed_after_retries

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        self.call_count += 1
        err_type = arguments.get("error_type", "timeout")

        if self.succeed_after > 0 and self.call_count > self.succeed_after:
            return ToolResult(
                success=True,
                tool_name=self.name,
                result_data="RECOVERED_SUCCESS",
            )

        if err_type == "timeout":
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Temporary request timeout occurred",
            )
        else:
            return ToolResult(
                success=False,
                tool_name=self.name,
                error="Invalid parameter: syntax error",
            )


class DummyMockLLM(LLMProvider):
    """Mock LLMProvider returning preconfigured content."""

    provider_name = "mock_llm"

    def __init__(self, response_text: str | list[str] = "") -> None:
        if isinstance(response_text, str):
            self.responses = [response_text] if response_text else []
        else:
            self.responses = list(response_text)
        self.last_prompt = ""

    async def complete(
        self,
        messages: list[Message],
        **kwargs: Any,
    ) -> LLMResponse:
        self.last_prompt = messages[-1].content
        text = self.responses.pop(0) if self.responses else "Mock response"
        return LLMResponse(
            content=text,
            model="mock-model",
            finish_reason="stop",
        )


    async def complete_stream(self, messages: list[Message], **kwargs: Any):
        yield self.response_text


@pytest.fixture
def tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register_tool(DummySafeTool())
    registry.register_tool(DummyDependentTool())
    registry.register_tool(DummyConfirmTool())
    registry.register_tool(DummyFailingTool())
    return registry



@pytest.fixture
def tool_executor(tool_registry: ToolRegistry) -> ToolExecutor:
    return ToolExecutor(registry=tool_registry, permission_manager=PermissionManager())


# -----------------------------------------------------------------------------
# 1. Models and State Machine Tests
# -----------------------------------------------------------------------------

class TestPlanModels:
    """Tests for Plan, PlanStep, and state transitions."""

    def test_plan_step_creation(self) -> None:
        step = PlanStep(
            step_id="step_1",
            description="Run dummy safe tool",
            tool_name="dummy_safe",
            arguments={"text": "hello"},
            dependencies=[],
        )
        assert step.step_id == "step_1"
        assert step.status == StepStatus.PENDING
        assert repr(step).startswith("<PlanStep")
        assert str(step).startswith("<PlanStep")

    def test_plan_creation_defaults(self) -> None:
        plan = Plan(objective="Do something useful")
        assert plan.objective == "Do something useful"
        assert plan.status == PlanStatus.CREATED
        assert plan.plan_id.startswith("plan_")
        assert plan.completed_at is None
        assert not plan.is_terminal()
        assert repr(plan).startswith("<Plan")

    def test_plan_valid_state_transitions(self) -> None:
        plan = Plan(objective="State machine test")
        assert plan.status == PlanStatus.CREATED

        plan.transition_to(PlanStatus.VALIDATING)
        assert plan.status == PlanStatus.VALIDATING

        plan.transition_to(PlanStatus.READY)
        assert plan.status == PlanStatus.READY

        plan.transition_to(PlanStatus.EXECUTING)
        assert plan.status == PlanStatus.EXECUTING

        plan.transition_to(PlanStatus.COMPLETED)
        assert plan.status == PlanStatus.COMPLETED
        assert plan.is_terminal()
        assert plan.completed_at is not None

    def test_plan_invalid_state_transitions(self) -> None:
        plan = Plan(objective="Invalid transitions")

        # Cannot jump from CREATED directly to READY
        with pytest.raises(InvalidPlanStateTransitionError) as exc_info:
            plan.transition_to(PlanStatus.READY)
        assert exc_info.value.current_state == "created"
        assert exc_info.value.target_state == "ready"

        # Cannot transition out of terminal state
        plan.transition_to(PlanStatus.VALIDATING)
        plan.transition_to(PlanStatus.FAILED)
        assert plan.is_terminal()

        with pytest.raises(InvalidPlanStateTransitionError):
            plan.transition_to(PlanStatus.READY)

    def test_plan_helper_methods(self) -> None:
        step1 = PlanStep(step_id="s1", description="1", tool_name="dummy_safe")
        step2 = PlanStep(step_id="s2", description="2", tool_name="dummy_safe")
        plan = Plan(objective="Test helpers", steps=[step1, step2])

        assert plan.get_step("s1") == step1
        assert plan.get_step("non_existent") is None

        assert plan.get_completed_steps() == []
        step1.status = StepStatus.COMPLETED
        assert plan.get_completed_steps() == [step1]


# -----------------------------------------------------------------------------
# 2. PlanValidator Tests
# -----------------------------------------------------------------------------

class TestPlanValidator:
    """Tests for PlanValidator checks: tool existence, arguments, dependencies, cycles, limits."""

    def test_valid_plan(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry, max_steps=5)
        step = PlanStep(
            step_id="step_1",
            description="Run safe tool",
            tool_name="dummy_safe",
            arguments={"text": "hello"},
        )
        plan = Plan(objective="Valid plan", steps=[step])

        result = validator.validate(plan)
        assert result.is_valid is True
        assert len(result.errors) == 0
        assert plan.status == PlanStatus.READY

    def test_empty_steps_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        plan = Plan(objective="Empty steps", steps=[])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("at least one step" in err for err in result.errors)
        assert plan.status == PlanStatus.FAILED

    def test_max_steps_exceeded(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry, max_steps=2)
        steps = [
            PlanStep(step_id=f"step_{i}", description=f"Step {i}", tool_name="dummy_safe", arguments={"text": "a"})
            for i in range(3)
        ]
        plan = Plan(objective="Too many steps", steps=steps)

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("exceeds maximum limit" in err for err in result.errors)

    def test_duplicate_step_id_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        steps = [
            PlanStep(step_id="step_1", description="A", tool_name="dummy_safe", arguments={"text": "a"}),
            PlanStep(step_id="step_1", description="B", tool_name="dummy_safe", arguments={"text": "b"}),
        ]
        plan = Plan(objective="Dup ids", steps=steps)

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("Duplicate step_id" in err for err in result.errors)

    def test_nonexistent_dependency_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        step = PlanStep(
            step_id="step_1",
            description="A",
            tool_name="dummy_safe",
            arguments={"text": "a"},
            dependencies=["step_ghost"],
        )
        plan = Plan(objective="Ghost dep", steps=[step])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("references non-existent dependency" in err for err in result.errors)

    def test_self_dependency_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        step = PlanStep(
            step_id="step_1",
            description="A",
            tool_name="dummy_safe",
            arguments={"text": "a"},
            dependencies=["step_1"],
        )
        plan = Plan(objective="Self dep", steps=[step])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("cannot depend on itself" in err for err in result.errors)

    def test_circular_dependency_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        step1 = PlanStep(
            step_id="step_1",
            description="A",
            tool_name="dummy_safe",
            arguments={"text": "a"},
            dependencies=["step_2"],
        )
        step2 = PlanStep(
            step_id="step_2",
            description="B",
            tool_name="dummy_safe",
            arguments={"text": "b"},
            dependencies=["step_1"],
        )
        plan = Plan(objective="Cycle", steps=[step1, step2])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("Circular dependency detected" in err for err in result.errors)

    def test_unknown_tool_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        step = PlanStep(
            step_id="step_1",
            description="Invoke non-existent tool",
            tool_name="malicious_or_unknown_tool",
            arguments={},
        )
        plan = Plan(objective="Unknown tool", steps=[step])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("references unknown tool" in err for err in result.errors)

    def test_invalid_arguments_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        # Missing required parameter "text"
        step = PlanStep(
            step_id="step_1",
            description="Missing arg",
            tool_name="dummy_safe",
            arguments={},
        )
        plan = Plan(objective="Bad args", steps=[step])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("missing required parameter 'text'" in err for err in result.errors)

    def test_dynamic_dependency_argument_reference(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        step1 = PlanStep(
            step_id="step_1",
            description="First step",
            tool_name="dummy_safe",
            arguments={"text": "start"},
        )
        step2 = PlanStep(
            step_id="step_2",
            description="Second step using step 1 output",
            tool_name="dummy_dependent",
            arguments={"input": "$step_1.result"},
            dependencies=["step_1"],
        )
        plan = Plan(objective="Dynamic arg", steps=[step1, step2])

        result = validator.validate(plan)
        assert result.is_valid is True

    def test_dynamic_arg_reference_without_dependency_rejected(self, tool_registry: ToolRegistry) -> None:
        validator = PlanValidator(registry=tool_registry)
        step1 = PlanStep(
            step_id="step_1",
            description="First step",
            tool_name="dummy_safe",
            arguments={"text": "start"},
        )
        step2 = PlanStep(
            step_id="step_2",
            description="Second step referencing step 1 but not declaring dependency",
            tool_name="dummy_dependent",
            arguments={"input": "$step_1.result"},
            dependencies=[],  # missing dependency declaration!
        )
        plan = Plan(objective="Undeclared dynamic arg", steps=[step1, step2])

        result = validator.validate(plan)
        assert result.is_valid is False
        assert any("does not declare 'step_1' in its dependencies" in err for err in result.errors)


# -----------------------------------------------------------------------------
# 3. PlanExecutor Tests
# -----------------------------------------------------------------------------

class TestPlanExecutor:
    """Tests for PlanExecutor execution flow, dependencies, retries, and cancellation."""

    @pytest.mark.asyncio
    async def test_single_safe_step_execution(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        executor = PlanExecutor(tool_executor=tool_executor)

        step = PlanStep(
            step_id="step_1",
            description="Safe execution",
            tool_name="dummy_safe",
            arguments={"text": "antigravity"},
        )
        plan = Plan(objective="Single step", steps=[step])
        val = validator.validate(plan)
        assert val.is_valid is True

        result = await executor.execute(plan)
        assert result.status == PlanStatus.COMPLETED
        assert result.total_tool_calls == 1
        assert "step_1" in result.step_results
        assert result.step_results["step_1"].result_data == "UPPER: ANTIGRAVITY"

    @pytest.mark.asyncio
    async def test_multi_step_dependent_execution(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        executor = PlanExecutor(tool_executor=tool_executor)

        step1 = PlanStep(
            step_id="step_1",
            description="Step 1 uppercase",
            tool_name="dummy_safe",
            arguments={"text": "data"},
        )
        step2 = PlanStep(
            step_id="step_2",
            description="Step 2 wrap brackets",
            tool_name="dummy_dependent",
            arguments={"input": "$step_1.output"},
            dependencies=["step_1"],
        )
        plan = Plan(objective="Dependent steps", steps=[step1, step2])
        validator.validate(plan)

        result = await executor.execute(plan)
        assert result.status == PlanStatus.COMPLETED
        assert result.total_tool_calls == 2
        assert result.step_results["step_1"].result_data == "UPPER: DATA"
        assert result.step_results["step_2"].result_data == "[UPPER: DATA]"


    @pytest.mark.asyncio
    async def test_step_failure_skips_dependents(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        executor = PlanExecutor(tool_executor=tool_executor)

        step1 = PlanStep(
            step_id="step_1",
            description="Failing step",
            tool_name="dummy_failing",
            arguments={"error_type": "invalid_syntax"},
        )
        step2 = PlanStep(
            step_id="step_2",
            description="Dependent step",
            tool_name="dummy_dependent",
            arguments={"input": "$step_1.output"},
            dependencies=["step_1"],
        )
        plan = Plan(objective="Failure skip test", steps=[step1, step2])
        validator.validate(plan)

        result = await executor.execute(plan)
        assert result.status == PlanStatus.FAILED
        assert step1.status == StepStatus.FAILED
        assert step2.status == StepStatus.SKIPPED
        assert "step_2" not in result.step_results

    @pytest.mark.asyncio
    async def test_confirmation_handling_approved(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        executor = PlanExecutor(tool_executor=tool_executor)

        step = PlanStep(
            step_id="step_1",
            description="Confirm step",
            tool_name="dummy_confirm",
            arguments={"action": "reboot"},
        )
        plan = Plan(objective="Confirmation test", steps=[step])
        validator.validate(plan)

        async def confirm_callback(s: PlanStep) -> bool:
            return True

        result = await executor.execute(plan, on_confirmation=confirm_callback)
        assert result.status == PlanStatus.COMPLETED
        assert result.step_results["step_1"].result_data == "CONFIRMED_ACTION: reboot"

    @pytest.mark.asyncio
    async def test_confirmation_handling_denied(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        executor = PlanExecutor(tool_executor=tool_executor)

        step = PlanStep(
            step_id="step_1",
            description="Confirm step denied",
            tool_name="dummy_confirm",
            arguments={"action": "format_disk"},
        )
        plan = Plan(objective="Confirmation denial", steps=[step])
        validator.validate(plan)

        async def deny_callback(s: PlanStep) -> bool:
            return False

        result = await executor.execute(plan, on_confirmation=deny_callback)
        assert result.status == PlanStatus.FAILED
        assert step.status == StepStatus.FAILED
        assert "denied by user" in (result.error or "").lower()

    @pytest.mark.asyncio
    async def test_cancellation_during_execution(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        executor = PlanExecutor(tool_executor=tool_executor)

        cancel_event = asyncio.Event()
        cancel_event.set()  # Cancelled before start

        step = PlanStep(
            step_id="step_1",
            description="Should be cancelled",
            tool_name="dummy_safe",
            arguments={"text": "hello"},
        )
        plan = Plan(objective="Cancel test", steps=[step])
        validator.validate(plan)

        result = await executor.execute(plan, cancel_event=cancel_event)
        assert result.status == PlanStatus.CANCELLED
        assert step.status == StepStatus.CANCELLED

    @pytest.mark.asyncio
    async def test_bounded_retry_succeeds_on_temporary_timeout(
        self,
        tool_executor: ToolExecutor,
    ) -> None:
        registry = ToolRegistry()
        failing_tool = DummyFailingTool(succeed_after_retries=1)
        registry.register_tool(failing_tool)

        executor = PlanExecutor(tool_executor=ToolExecutor(registry), max_retries=2)
        validator = PlanValidator(registry=registry)

        step = PlanStep(
            step_id="step_1",
            description="Timeout retry test",
            tool_name="dummy_failing",
            arguments={"error_type": "timeout"},
        )
        plan = Plan(objective="Retry test", steps=[step])
        validator.validate(plan)

        result = await executor.execute(plan)
        assert result.status == PlanStatus.COMPLETED
        assert step.status == StepStatus.COMPLETED
        assert step.retry_count == 1
        assert failing_tool.call_count == 2

    @pytest.mark.asyncio
    async def test_loop_protection_max_tool_calls(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        validator = PlanValidator(registry=tool_registry)
        # Configure max_tool_calls = 2
        executor = PlanExecutor(tool_executor=tool_executor, max_tool_calls=2)

        steps = [
            PlanStep(step_id=f"step_{i}", description=f"S{i}", tool_name="dummy_safe", arguments={"text": f"t{i}"})
            for i in range(5)
        ]
        plan = Plan(objective="Loop protection test", steps=steps)
        validator.validate(plan)

        result = await executor.execute(plan)
        assert result.status == PlanStatus.FAILED
        assert "Loop protection triggered" in (result.error or "")
        assert result.total_tool_calls == 2


# -----------------------------------------------------------------------------
# 4. Planner Tests
# -----------------------------------------------------------------------------

class TestPlanner:
    """Tests for Planner plan generation, validation, and execution coordination."""

    @pytest.mark.asyncio
    async def test_create_plan_from_llm(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        llm_json = """
        {
            "objective": "Capitalize text and wrap brackets",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "Capitalize input",
                    "tool_name": "dummy_safe",
                    "arguments": {"text": "deepmind"},
                    "dependencies": []
                },
                {
                    "step_id": "step_2",
                    "description": "Wrap brackets",
                    "tool_name": "dummy_dependent",
                    "arguments": {"input": "$step_1.output"},
                    "dependencies": ["step_1"]
                }
            ]
        }
        """
        mock_llm = DummyMockLLM(response_text=llm_json)
        planner = Planner(tool_executor=tool_executor, provider=mock_llm)

        plan = await planner.create_plan("Capitalize text and wrap brackets")
        assert len(plan.steps) == 2
        assert plan.steps[0].tool_name == "dummy_safe"
        assert plan.steps[1].dependencies == ["step_1"]

    @pytest.mark.asyncio
    async def test_create_plan_malformed_llm_json_rejected(
        self,
        tool_executor: ToolExecutor,
    ) -> None:
        mock_llm = DummyMockLLM(response_text="Sorry, I cannot plan that!")
        planner = Planner(tool_executor=tool_executor, provider=mock_llm)

        with pytest.raises(PlanValidationError) as exc_info:
            await planner.create_plan("Do something")
        assert "valid JSON plan structure" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_execute_objective_end_to_end(
        self,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
    ) -> None:
        llm_json = """
        {
            "objective": "Convert text to uppercase",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "Convert to uppercase",
                    "tool_name": "dummy_safe",
                    "arguments": {"text": "hello world"},
                    "dependencies": []
                }
            ]
        }
        """
        mock_llm = DummyMockLLM(response_text=[llm_json, "Result: UPPER: HELLO WORLD"])
        planner = Planner(tool_executor=tool_executor, provider=mock_llm)

        result = await planner.execute_objective("Convert text to uppercase")
        assert result.status == PlanStatus.COMPLETED
        assert result.final_response is not None
        assert "UPPER: HELLO WORLD" in result.final_response


# -----------------------------------------------------------------------------
# 5. Helpers & Edge Case Tests
# -----------------------------------------------------------------------------

class TestPlanningHelpers:
    """Tests for helper functions like json extraction, retry detection, argument resolution."""

    def test_extract_plan_json(self) -> None:
        text_with_markdown = "Here is the plan:\n```json\n{\"objective\": \"test\", \"steps\": []}\n```\nDone."
        data = _extract_plan_json(text_with_markdown)
        assert data is not None
        assert data["objective"] == "test"

    def test_retryable_error_detector(self) -> None:
        assert _is_retryable_error("HTTP timeout connecting to server") is True
        assert _is_retryable_error("Rate limit exceeded 429") is True
        assert _is_retryable_error("Permission denied by policy") is False
        assert _is_retryable_error("Invalid parameter: missing key") is False
        assert _is_retryable_error("Tool not registered") is False

    def test_resolve_arguments(self) -> None:
        step = PlanStep(
            step_id="step_2",
            description="Test",
            tool_name="dummy_safe",
            arguments={"full": "$step_1", "part": "prefix-$step_1.output-suffix"},
        )
        completed = {
            "step_1": PlanStep(
                step_id="step_1",
                description="Prev",
                tool_name="dummy_safe",
                result=ToolResult(success=True, tool_name="dummy_safe", result_data="RESULT"),
            )
        }
        resolved = _resolve_arguments(step, completed)
        assert resolved["full"] == "RESULT"
        assert resolved["part"] == "prefix-RESULT-suffix"

