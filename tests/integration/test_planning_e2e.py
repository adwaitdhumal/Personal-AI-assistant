"""End-to-end integration tests for the M9 planning subsystem."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.agent.context.conversation import ConversationContext
from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.models import LLMResponse, Message
from src.llm.interfaces.provider import LLMProvider
from src.memory.repository import SQLiteMemoryRepository
from src.memory.service import MemoryService
from src.planning.models import Plan, PlanResult, PlanStatus, PlanStep, StepStatus
from src.planning.planner import Planner
from src.tools.executor.executor import ToolExecutor
from src.tools.permissions.manager import PermissionManager
from src.tools.windows import create_default_windows_registry


class MockPlanningLLM(LLMProvider):
    """Deterministic LLM mock supplying plan and synthesis responses."""

    provider_name = "mock_planner_llm"

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.recorded_prompts: list[str] = []

    async def complete(
        self,
        messages: list[Message],
        **kwargs: Any,
    ) -> LLMResponse:
        content = messages[-1].content
        self.recorded_prompts.append(content)
        text = self.responses.pop(0) if self.responses else "Task completed successfully."
        return LLMResponse(
            content=text,
            model="mock-gpt-4o",
            finish_reason="stop",
        )

    async def complete_stream(self, messages: list[Message], **kwargs: Any):
        res = await self.complete(messages, **kwargs)
        yield res.content


@pytest.fixture
def memory_service(tmp_path: Any) -> MemoryService:
    db_path = str(tmp_path / "integration_memory.db")
    repo = SQLiteMemoryRepository(db_path=db_path)
    return MemoryService(repository=repo)


@pytest.fixture
def default_tools(memory_service: MemoryService) -> tuple[ToolExecutor, PermissionManager]:
    registry = create_default_windows_registry(memory_service=memory_service)
    perm_mgr = PermissionManager()
    executor = ToolExecutor(registry=registry, permission_manager=perm_mgr)
    return executor, perm_mgr


# -----------------------------------------------------------------------------
# Integration Tests
# -----------------------------------------------------------------------------

class TestPlanningE2E:
    """End-to-end integration tests for multi-step planning."""

    @pytest.mark.asyncio
    async def test_multi_step_system_info_plan_e2e(
        self,
        default_tools: tuple[ToolExecutor, PermissionManager],
    ) -> None:
        executor, _ = default_tools
        plan_json = """
        {
            "objective": "Inspect system info",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "Get real-time CPU and RAM metrics",
                    "tool_name": "get_system_info",
                    "arguments": {},
                    "dependencies": []
                }
            ]
        }
        """
        llm = MockPlanningLLM(
            responses=[
                plan_json,
                "System is running smoothly with CPU and RAM within normal thresholds.",
            ]
        )
        planner = Planner(tool_executor=executor, provider=llm)

        result = await planner.execute_objective("Inspect system info")
        assert result.status == PlanStatus.COMPLETED
        assert result.total_tool_calls == 1
        assert "step_1" in result.step_results
        assert result.step_results["step_1"].success is True
        assert "cpu" in result.step_results["step_1"].result_data
        assert "System is running smoothly" in (result.final_response or "")

    @pytest.mark.asyncio
    async def test_plan_with_confirmation_required_tool_approved(
        self,
        default_tools: tuple[ToolExecutor, PermissionManager],
        memory_service: MemoryService,
    ) -> None:
        executor, _ = default_tools
        # Step 1: get_system_info (safe)
        # Step 2: remember (confirmation_required)
        plan_json = """
        {
            "objective": "Check system and remember developer preference",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "Inspect system info",
                    "tool_name": "get_system_info",
                    "arguments": {},
                    "dependencies": []
                },
                {
                    "step_id": "step_2",
                    "description": "Remember developer preferred name",
                    "tool_name": "remember",
                    "arguments": {
                        "key": "developer_name",
                        "content": "Adwait",
                        "category": "user_profile"
                    },
                    "dependencies": ["step_1"]
                }
            ]
        }
        """
        llm = MockPlanningLLM(
            responses=[
                plan_json,
                "Checked system and successfully remembered developer name as Adwait.",
            ]
        )
        planner = Planner(tool_executor=executor, provider=llm)

        async def confirm_callback(step: PlanStep) -> bool:
            return True  # User approves remember operation

        result = await planner.execute_objective(
            "Check system and remember developer preference",
            on_confirmation=confirm_callback,
        )

        assert result.status == PlanStatus.COMPLETED
        assert result.total_tool_calls == 2
        assert result.step_results["step_2"].success is True

        # Verify memory actually exists in persistent database
        search_res = await memory_service.search("Adwait")
        assert len(search_res) > 0
        assert search_res[0].memory.content == "Adwait"


    @pytest.mark.asyncio
    async def test_plan_with_confirmation_required_tool_denied(
        self,
        default_tools: tuple[ToolExecutor, PermissionManager],
        memory_service: MemoryService,
    ) -> None:
        executor, _ = default_tools
        plan_json = """
        {
            "objective": "Attempt to store memory with denial",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "Remember secret project name",
                    "tool_name": "remember",
                    "arguments": {
                        "key": "secret_project",
                        "content": "Project Apollo",
                        "category": "fact"
                    },
                    "dependencies": []
                }
            ]
        }
        """
        llm = MockPlanningLLM(responses=[plan_json])
        planner = Planner(tool_executor=executor, provider=llm)

        async def deny_callback(step: PlanStep) -> bool:
            return False  # User denies confirmation

        result = await planner.execute_objective(
            "Attempt to store memory with denial",
            on_confirmation=deny_callback,
        )

        assert result.status == PlanStatus.FAILED
        assert "denied by user" in (result.error or "").lower()

        # Verify memory was NOT persisted
        search_res = await memory_service.search("Project Apollo")
        assert len(search_res) == 0


    @pytest.mark.asyncio
    async def test_agent_orchestrator_planning_integration(
        self,
        default_tools: tuple[ToolExecutor, PermissionManager],
        memory_service: MemoryService,
    ) -> None:
        executor, _ = default_tools
        plan_json = """
        {
            "objective": "Search memory and check status",
            "steps": [
                {
                    "step_id": "step_1",
                    "description": "List existing user memories",
                    "tool_name": "list_memories",
                    "arguments": {"limit": 5},
                    "dependencies": []
                }
            ]
        }
        """
        llm = MockPlanningLLM(
            responses=[
                plan_json,
                "Retrieved user memories list successfully.",
            ]
        )
        planner = Planner(tool_executor=executor, provider=llm)
        orchestrator = AgentOrchestrator(
            provider=llm,
            tool_executor=executor,
            memory_service=memory_service,
            planner=planner,
        )

        plan_res = await orchestrator.plan_and_execute("Search memory and check status")
        assert plan_res.status == PlanStatus.COMPLETED
        assert plan_res.final_response == "Retrieved user memories list successfully."

        # Verify conversation context was updated
        messages = list(orchestrator.context.get_messages())
        assert any("Search memory and check status" in m.content for m in messages)
        assert any("Retrieved user memories list successfully." in m.content for m in messages)
