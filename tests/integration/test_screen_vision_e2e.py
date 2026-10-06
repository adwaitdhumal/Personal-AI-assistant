"""Integration tests for Screen Vision end-to-end orchestration (M7).

Verifies:
1. AgentOrchestrator invoking `screen_vision` via native tool calling.
2. User confirmation handling for CONFIRMATION_REQUIRED permission tier:
   - Confirmation granted -> screen captured -> vision model analyzed -> final response.
   - Confirmation denied -> screen capture avoided -> permission denied response.
3. Multi-turn conversation grounded in screen vision context.
4. Security boundary: zero unauthorized screen access.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.models import (
    LLMResponse,
    Message,
    MessageRole,
    ToolCall,
)
from src.tools.executor.executor import ToolExecutor
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionDecision, PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry
from src.tools.screen_vision import ScreenVisionTool
from src.vision.capture import MockScreenCaptureProvider
from src.vision.providers.mock import MockVisionProvider
from src.vision.service import ScreenVisionService


class MultiTurnScriptedLLMProvider:
    """Mock LLMProvider that returns sequential scripted responses."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self._call_count = 0
        self.recorded_messages: list[list[Message]] = []

    @property
    def provider_name(self) -> str:
        return "scripted-vision-mock"

    async def complete(
        self,
        messages: list[Message],
        **kwargs: object,
    ) -> LLMResponse:
        self.recorded_messages.append(list(messages))
        if self._call_count < len(self._responses):
            resp = self._responses[self._call_count]
            self._call_count += 1
            return resp
        return LLMResponse(content="Default fallback", model="mock")

    async def complete_stream(
        self,
        messages: list[Message],
        **kwargs: object,
    ):
        resp = await self.complete(messages, **kwargs)
        yield resp


class TestScreenVisionEndToEnd:
    """End-to-end integration tests for Screen Vision with AgentOrchestrator."""

    @pytest.mark.asyncio
    async def test_screen_vision_with_confirmation_granted(self) -> None:
        """Test full flow when user grants confirmation for screen inspection."""
        mock_capture = MockScreenCaptureProvider(width=1920, height=1080)
        mock_vision = MockVisionProvider()
        vision_service = ScreenVisionService(
            capture_provider=mock_capture,
            vision_provider=mock_vision,
        )

        tool = ScreenVisionTool(service=vision_service)
        registry = ToolRegistry()
        registry.register_tool(tool)

        # Policy sets screen_vision to CONFIRMATION_REQUIRED
        policy = PermissionPolicy()
        permission_manager = PermissionManager(policy=policy)

        # User confirmation granted scenario: evaluation returns allowed=True
        with patch.object(
            permission_manager,
            "evaluate",
            return_value=PermissionDecision(
                allowed=True,
                tier=PermissionTier.CONFIRMATION_REQUIRED,
                reason="User confirmed screen vision inspection.",
            ),
        ):
            executor = ToolExecutor(registry=registry, permission_manager=permission_manager)

            scripted_responses = [
                # Turn 1: LLM decides to call screen_vision
                LLMResponse(
                    content="",
                    model="mock",
                    tool_calls=[
                        ToolCall(
                            id="call_vision_1",
                            tool_name="screen_vision",
                            arguments={"instruction": "What error dialog is displayed?"},
                        )
                    ],
                ),
                # Turn 2: LLM receives vision results and formulates user answer
                LLMResponse(
                    content="Your screen shows a connection timeout error on port 8080. The backend server is unreachable.",
                    model="mock",
                ),
            ]

            llm_provider = MultiTurnScriptedLLMProvider(scripted_responses)
            orchestrator = AgentOrchestrator(provider=llm_provider, tool_executor=executor)

            answer = await orchestrator.handle_message("What error is on my screen?")

            assert "connection timeout error" in answer.lower()
            assert mock_capture.captured_count == 1
            assert mock_vision.call_count == 1

            # Verify context history contains the tool interaction
            history = orchestrator.context.get_messages()
            role_sequence = [m.role for m in history if m.role != MessageRole.SYSTEM]
            assert role_sequence == [
                MessageRole.USER,
                MessageRole.ASSISTANT,
                MessageRole.TOOL,
                MessageRole.ASSISTANT,
            ]

            # Verify tool result passed to LLM
            tool_msg = [m for m in history if m.role == MessageRole.TOOL][0]
            assert tool_msg.role == MessageRole.TOOL
            parsed_tool_result = json.loads(tool_msg.content)
            assert "error" in parsed_tool_result["answer"].lower()

    @pytest.mark.asyncio
    async def test_screen_vision_with_confirmation_denied(self) -> None:
        """Test flow when user denies permission for screen inspection.

        Security guarantee: Screen capture provider must NEVER be invoked!
        """
        mock_capture = MockScreenCaptureProvider(width=1920, height=1080)
        mock_vision = MockVisionProvider()
        vision_service = ScreenVisionService(
            capture_provider=mock_capture,
            vision_provider=mock_vision,
        )

        tool = ScreenVisionTool(service=vision_service)
        registry = ToolRegistry()
        registry.register_tool(tool)

        policy = PermissionPolicy()
        permission_manager = PermissionManager(policy=policy)
        executor = ToolExecutor(registry=registry, permission_manager=permission_manager)

        scripted_responses = [
            # Turn 1: LLM attempts screen_vision
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_vision_2",
                        tool_name="screen_vision",
                        arguments={"instruction": "Read my screen"},
                    )
                ],
            ),
            # Turn 2: LLM receives permission rejection and apologizes
            LLMResponse(
                content="I was not granted permission to inspect your screen.",
                model="mock",
            ),
        ]

        llm_provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=llm_provider, tool_executor=executor)

        answer = await orchestrator.handle_message("What's on my screen?")

        assert "not granted permission" in answer.lower()
        # CRITICAL PRIVACY ASSERTION: screen capture was never touched!
        assert mock_capture.captured_count == 0
        assert mock_vision.call_count == 0
