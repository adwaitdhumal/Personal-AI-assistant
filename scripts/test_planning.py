"""Manual verification script for Milestone 9: Advanced Agent & Multi-Step Planning.

Performs 10 comprehensive tests validating:
1. Simple plan (one safe tool)
2. Multi-step dependent plan (topological execution & argument resolution)
3. Confirmation handling (user approved)
4. Confirmation handling (user denied)
5. Failure handling (dependent steps skipped)
6. Cancellation handling (future steps aborted)
7. Bounded retry policy (temporary timeout recovery)
8. Loop protection (cumulative tool call bound enforcement)
9. Invalid plan rejection (cycle detection & unknown tool blocking)
10. Real AgentOrchestrator planning integration
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from typing import Any

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.models import LLMResponse, Message
from src.llm.interfaces.provider import LLMProvider
from src.memory.repository import SQLiteMemoryRepository
from src.memory.service import MemoryService
from src.planning.exceptions import PlanValidationError
from src.planning.executor import PlanExecutor
from src.planning.models import Plan, PlanResult, PlanStatus, PlanStep, StepStatus
from src.planning.planner import Planner
from src.planning.validator import PlanValidator
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.permissions.manager import PermissionManager
from src.tools.registry.registry import ToolRegistry
from src.tools.windows import create_default_windows_registry


class ScriptMockLLM(LLMProvider):
    """Deterministic mock LLM for script verification."""

    provider_name = "script_mock_llm"

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)

    async def complete(
        self,
        messages: list[Message],
        **kwargs: Any,
    ) -> LLMResponse:
        text = self.responses.pop(0) if self.responses else "Execution completed."
        return LLMResponse(
            content=text,
            model="mock-gpt-4o",
            finish_reason="stop",
        )

    async def complete_stream(self, messages: list[Message], **kwargs: Any):
        yield "Streaming mock"


# Simple custom tools for script verification
class ScriptUpperTool(BaseTool):
    name = "script_upper"
    description = "Converts input text to uppercase."
    parameters_schema = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }
    permission_tier = "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        text = arguments.get("text", "")
        return ToolResult(success=True, tool_name=self.name, result_data=text.upper())


class ScriptWrapTool(BaseTool):
    name = "script_wrap"
    description = "Wraps text in asterisks."
    parameters_schema = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }
    permission_tier = "safe"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        text = arguments.get("text", "")
        return ToolResult(success=True, tool_name=self.name, result_data=f"***{text}***")


class ScriptPrivilegedTool(BaseTool):
    name = "script_privileged"
    description = "Privileged action requiring confirmation."
    parameters_schema = {
        "type": "object",
        "properties": {"action": {"type": "string"}},
        "required": ["action"],
    }
    permission_tier = "confirmation_required"

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        action = arguments.get("action", "")
        return ToolResult(success=True, tool_name=self.name, result_data=f"EXECUTED: {action}")


class ScriptFailingTool(BaseTool):
    name = "script_failing"
    description = "Fails with specified error."
    parameters_schema = {
        "type": "object",
        "properties": {"recover": {"type": "boolean"}},
        "required": ["recover"],
    }
    permission_tier = "safe"

    def __init__(self) -> None:
        self.attempts = 0

    async def execute(self, arguments: dict[str, Any]) -> ToolResult:
        self.attempts += 1
        recover = arguments.get("recover", False)
        if recover and self.attempts > 1:
            return ToolResult(success=True, tool_name=self.name, result_data="RECOVERED")
        return ToolResult(success=False, tool_name=self.name, error="Temporary network timeout")


async def main() -> None:
    print("=" * 60)
    print("M9 MANUAL VERIFICATION SCRIPT — ADVANCED AGENT / PLANNING")
    print("=" * 60)

    registry = ToolRegistry()
    registry.register_tool(ScriptUpperTool())
    registry.register_tool(ScriptWrapTool())
    registry.register_tool(ScriptPrivilegedTool())
    failing_tool = ScriptFailingTool()
    registry.register_tool(failing_tool)

    executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())
    validator = PlanValidator(registry=registry)
    plan_executor = PlanExecutor(tool_executor=executor, max_tool_calls=5, max_retries=1)

    # -------------------------------------------------------------------------
    # Test 1: Simple Plan (One Safe Tool)
    # -------------------------------------------------------------------------
    print("\n[TEST 1] Simple Plan (One Safe Tool)...")
    p1 = Plan(
        objective="Uppercase text",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Uppercase hello",
                tool_name="script_upper",
                arguments={"text": "hello"},
            )
        ],
    )
    val1 = validator.validate(p1)
    assert val1.is_valid, f"Validation failed: {val1.errors}"
    res1 = await plan_executor.execute(p1)
    assert res1.status == PlanStatus.COMPLETED
    assert res1.step_results["step_1"].result_data == "HELLO"
    print("  -> PASS: Simple plan executed with output 'HELLO'")

    # -------------------------------------------------------------------------
    # Test 2: Multi-Step Dependent Plan
    # -------------------------------------------------------------------------
    print("\n[TEST 2] Multi-Step Dependent Plan...")
    p2 = Plan(
        objective="Uppercase and wrap text",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Uppercase world",
                tool_name="script_upper",
                arguments={"text": "world"},
            ),
            PlanStep(
                step_id="step_2",
                description="Wrap output of step 1",
                tool_name="script_wrap",
                arguments={"text": "$step_1.result"},
                dependencies=["step_1"],
            ),
        ],
    )
    validator.validate(p2)
    res2 = await plan_executor.execute(p2)
    assert res2.status == PlanStatus.COMPLETED
    assert res2.step_results["step_2"].result_data == "***WORLD***"
    print("  -> PASS: Multi-step dependent plan executed with output '***WORLD***'")

    # -------------------------------------------------------------------------
    # Test 3: Confirmation (Approved)
    # -------------------------------------------------------------------------
    print("\n[TEST 3] Confirmation (User Approved)...")
    p3 = Plan(
        objective="Run privileged action approved",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Privileged command",
                tool_name="script_privileged",
                arguments={"action": "clean_cache"},
            )
        ],
    )
    validator.validate(p3)
    res3 = await plan_executor.execute(p3, on_confirmation=lambda step: asyncio.sleep(0, result=True))
    assert res3.status == PlanStatus.COMPLETED
    assert res3.step_results["step_1"].result_data == "EXECUTED: clean_cache"
    print("  -> PASS: Privileged action approved and executed successfully")

    # -------------------------------------------------------------------------
    # Test 4: Denial (User Denied)
    # -------------------------------------------------------------------------
    print("\n[TEST 4] Denial (User Denied)...")
    p4 = Plan(
        objective="Run privileged action denied",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Privileged command",
                tool_name="script_privileged",
                arguments={"action": "delete_all"},
            )
        ],
    )
    validator.validate(p4)
    res4 = await plan_executor.execute(p4, on_confirmation=lambda step: asyncio.sleep(0, result=False))
    assert res4.status == PlanStatus.FAILED
    assert "denied by user" in (res4.error or "").lower()
    print("  -> PASS: Privileged action denied and execution safely aborted")

    # -------------------------------------------------------------------------
    # Test 5: Failure Handling (Dependent Steps Skipped)
    # -------------------------------------------------------------------------
    print("\n[TEST 5] Failure Handling (Dependent Steps Skipped)...")
    failing_tool.attempts = 0
    p5 = Plan(
        objective="Failure propagation test",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Step that fails",
                tool_name="script_failing",
                arguments={"recover": False},
            ),
            PlanStep(
                step_id="step_2",
                description="Dependent step",
                tool_name="script_wrap",
                arguments={"text": "$step_1.result"},
                dependencies=["step_1"],
            ),
        ],
    )
    validator.validate(p5)
    res5 = await plan_executor.execute(p5)
    assert res5.status == PlanStatus.FAILED
    assert p5.get_step("step_1").status == StepStatus.FAILED
    assert p5.get_step("step_2").status == StepStatus.SKIPPED
    print("  -> PASS: Failed step caused dependent step to be SKIPPED")

    # -------------------------------------------------------------------------
    # Test 6: Cancellation Handling
    # -------------------------------------------------------------------------
    print("\n[TEST 6] Cancellation Handling...")
    cancel_event = asyncio.Event()
    cancel_event.set()
    p6 = Plan(
        objective="Cancelled plan",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Upper test",
                tool_name="script_upper",
                arguments={"text": "cancelled"},
            )
        ],
    )
    validator.validate(p6)
    res6 = await plan_executor.execute(p6, cancel_event=cancel_event)
    assert res6.status == PlanStatus.CANCELLED
    print("  -> PASS: Plan marked CANCELLED and future steps aborted")

    # -------------------------------------------------------------------------
    # Test 7: Bounded Retry Policy
    # -------------------------------------------------------------------------
    print("\n[TEST 7] Bounded Retry Policy...")
    failing_tool.attempts = 0
    p7 = Plan(
        objective="Retry recovery test",
        steps=[
            PlanStep(
                step_id="step_1",
                description="Recoverable failure",
                tool_name="script_failing",
                arguments={"recover": True},
            )
        ],
    )
    validator.validate(p7)
    res7 = await plan_executor.execute(p7)
    assert res7.status == PlanStatus.COMPLETED
    assert p7.get_step("step_1").retry_count == 1
    assert res7.step_results["step_1"].result_data == "RECOVERED"
    print("  -> PASS: Bounded retry recovered from temporary timeout (attempt 2)")

    # -------------------------------------------------------------------------
    # Test 8: Loop Protection
    # -------------------------------------------------------------------------
    print("\n[TEST 8] Loop Protection...")
    bounded_executor = PlanExecutor(tool_executor=executor, max_tool_calls=2)
    p8 = Plan(
        objective="Loop protection test",
        steps=[
            PlanStep(step_id="step_1", description="1", tool_name="script_upper", arguments={"text": "a"}),
            PlanStep(step_id="step_2", description="2", tool_name="script_upper", arguments={"text": "b"}),
            PlanStep(step_id="step_3", description="3", tool_name="script_upper", arguments={"text": "c"}),
        ],
    )
    validator.validate(p8)
    res8 = await bounded_executor.execute(p8)
    assert res8.status == PlanStatus.FAILED
    assert "Loop protection triggered" in (res8.error or "")
    print("  -> PASS: Cumulative call limit blocked runaway execution")

    # -------------------------------------------------------------------------
    # Test 9: Invalid Plan Rejection (Cycle & Unknown Tool)
    # -------------------------------------------------------------------------
    print("\n[TEST 9] Invalid Plan Rejection...")
    p9 = Plan(
        objective="Circular plan",
        steps=[
            PlanStep(step_id="s1", description="1", tool_name="script_upper", arguments={"text": "1"}, dependencies=["s2"]),
            PlanStep(step_id="s2", description="2", tool_name="script_upper", arguments={"text": "2"}, dependencies=["s1"]),
        ],
    )
    val9 = validator.validate(p9)
    assert not val9.is_valid
    assert any("Circular dependency" in err for err in val9.errors)

    p9_unknown = Plan(
        objective="Unknown tool plan",
        steps=[
            PlanStep(step_id="s1", description="1", tool_name="nonexistent_tool_xyz", arguments={})
        ],
    )
    val9_unknown = validator.validate(p9_unknown)
    assert not val9_unknown.is_valid
    assert any("unknown tool" in err for err in val9_unknown.errors)
    print("  -> PASS: Circular dependency and unknown tools safely rejected")

    # -------------------------------------------------------------------------
    # Test 10: Real AgentOrchestrator Planning Integration
    # -------------------------------------------------------------------------
    print("\n[TEST 10] Real AgentOrchestrator Planning Integration...")
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "orch_memory.db")
        mem_repo = SQLiteMemoryRepository(db_path=db_path)
        mem_service = MemoryService(repository=mem_repo)

        orch_registry = create_default_windows_registry(memory_service=mem_service)
        orch_executor = ToolExecutor(registry=orch_registry, permission_manager=PermissionManager())

        plan_json = """
        {
            "objective": "Inspect system info and summarize",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "Inspect system metrics",
                    "tool_name": "get_system_info",
                    "arguments": {},
                    "dependencies": []
                }
            ]
        }
        """
        mock_llm = ScriptMockLLM(
            responses=[
                plan_json,
                "System metrics inspected: CPU and memory are operational.",
            ]
        )
        orch_planner = Planner(tool_executor=orch_executor, provider=mock_llm)
        orchestrator = AgentOrchestrator(
            provider=mock_llm,
            tool_executor=orch_executor,
            memory_service=mem_service,
            planner=orch_planner,
        )

        try:
            orch_result = await orchestrator.plan_and_execute("Inspect system info and summarize")
            assert orch_result.status == PlanStatus.COMPLETED
            assert "operational" in (orch_result.final_response or "")
            print("  -> PASS: AgentOrchestrator coordinated planner end-to-end successfully")
        finally:
            mem_repo.close()

    print("\n" + "=" * 60)
    print("ALL 10 M9 VERIFICATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
