"""End-to-end integration tests for the M10 Desktop Application."""

from __future__ import annotations

import asyncio
import time
import tkinter as tk
from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.settings import AppSettings
from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    MessageRole,
    TokenUsage,
)
from src.llm.interfaces.provider import LLMProvider
from src.memory.models import Memory, MemoryCategory, MemorySource
from src.memory.service import MemoryService
from src.planning.models import Plan, PlanResult, PlanStatus, PlanStep, StepStatus
from src.planning.planner import Planner
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolCall, ToolResult
from src.tools.interfaces.tool import BaseTool
from src.tools.permissions.manager import PermissionManager
from src.tools.registry.registry import ToolRegistry
from src.ui.activation_overlay import AmbientActivationOverlay
from src.ui.controller import ActivationUIController
from src.ui.desktop.app import DesktopApp
from src.ui.models import OverlayConfig, OverlayVisualState
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import VoiceAssistant


class E2EMockStreamingLLM:
    """Mock LLM capable of streaming token chunks and returning structured responses."""

    def __init__(self, stream_chunks: list[str] | None = None, response_text: str = "") -> None:
        self.stream_chunks = stream_chunks or ["Hello", " world", "!"]
        self.response_text = response_text or "".join(self.stream_chunks)
        self.provider_name = "e2e_mock"

    async def complete(self, messages: list[Message], **kwargs: object) -> LLMResponse:
        return LLMResponse(
            content=self.response_text,
            model="mock-model",
            usage=TokenUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
        )

    async def complete_stream(self, messages: list[Message], **kwargs: object) -> AsyncIterator[LLMResponseChunk]:
        for chunk in self.stream_chunks:
            yield LLMResponseChunk(content=chunk)


class PrivilegedMockTool(BaseTool):
    """Mock privileged tool requiring confirmation."""

    name: str = "privileged_mock_action"
    description: str = "A mock privileged action requiring user confirmation."
    parameters_schema: dict = {
        "type": "object",
        "properties": {"target": {"type": "string"}},
        "required": ["target"],
    }
    permission_tier: str = "confirmation_required"

    async def execute(self, arguments: dict) -> ToolResult:
        return ToolResult(
            success=True,
            tool_name=self.name,
            result_data={"executed": True, "target": arguments.get("target")},
        )


@pytest.fixture
def clean_desktop_app():
    """Create a fully-wired headless DesktopApp for end-to-end integration tests."""
    settings = AppSettings()

    # Registry & Executor
    registry = ToolRegistry()
    priv_tool = PrivilegedMockTool()
    registry.register_tool(priv_tool)

    executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

    # Mock Provider & Orchestrator
    llm = E2EMockStreamingLLM()
    planner = Planner(tool_executor=executor, provider=llm)

    orchestrator = AgentOrchestrator(
        provider=llm,
        tool_executor=executor,
        planner=planner,
    )

    # State Machine & Voice Assistant
    sm = VoiceStateMachine()
    mock_voice = MagicMock(spec=VoiceAssistant)
    mock_voice.state_machine = sm
    mock_voice.state = VoiceState.IDLE
    mock_voice.wake_detector = None

    # Ambient overlay in headless mode
    overlay = AmbientActivationOverlay(config=OverlayConfig(headless=True))
    controller = ActivationUIController(overlay=overlay)

    app = DesktopApp(
        settings=settings,
        orchestrator=orchestrator,
        voice_assistant=mock_voice,
        planner=planner,
        activation_controller=controller,
        headless=True,
    )
    app.start()

    yield app

    app.shutdown()


class TestDesktopAppE2E:
    """End-to-end integration tests for DesktopApp."""

    def test_e2e_desktop_conversation_streaming(self, clean_desktop_app) -> None:
        app = clean_desktop_app
        assert app.is_running
        assert app.window is not None

        # User submits text message
        app.handle_user_message("What can you do?")

        # Allow async streaming worker thread to push chunks to Tk window
        messages = []
        for _ in range(120):
            time.sleep(0.05)
            app.async_bridge.drain_ui_queue()
            app.window.update()
            messages = [
                child._content
                for child in app.window._messages_frame.winfo_children()
                if hasattr(child, "_content")
            ]
            if "Hello world!" in messages and not app.window.activity_bar.is_active:
                break

        # Verify conversation contains user message and assistant response
        assert "What can you do?" in messages
        assert "Hello world!" in messages
        assert not app.window.activity_bar.is_active

    def test_e2e_desktop_privileged_tool_confirmation_flow(self, clean_desktop_app) -> None:
        app = clean_desktop_app
        assert app.window is not None

        # Simulate privileged tool execution requiring prompt
        prompt_received = []

        async def _run_prompt():
            res = await app.prompt_permission("privileged_mock_action", {"target": "system_resource"})
            prompt_received.append(res)

        # Submit to background
        app.async_bridge.run_coroutine(_run_prompt())
        toplevels = []
        for _ in range(60):
            time.sleep(0.05)
            app.async_bridge.drain_ui_queue()
            app.window.update()
            toplevels = [w for w in app.window.winfo_children() if isinstance(w, tk.Toplevel)]
            if toplevels:
                break

        assert len(toplevels) == 1
        dialog = toplevels[0]

        # Simulate user clicking Allow
        dialog._handle_allow()
        for _ in range(60):
            time.sleep(0.05)
            app.async_bridge.drain_ui_queue()
            app.window.update()
            if prompt_received:
                break

        assert prompt_received == [True]

    def test_e2e_desktop_privileged_tool_denial_flow(self, clean_desktop_app) -> None:
        app = clean_desktop_app
        assert app.window is not None

        prompt_received = []

        async def _run_prompt():
            res = await app.prompt_permission("privileged_mock_action", {"target": "system_resource"})
            prompt_received.append(res)

        app.async_bridge.run_coroutine(_run_prompt())
        toplevels = []
        for _ in range(60):
            time.sleep(0.05)
            app.async_bridge.drain_ui_queue()
            app.window.update()
            toplevels = [w for w in app.window.winfo_children() if isinstance(w, tk.Toplevel)]
            if toplevels:
                break

        assert len(toplevels) == 1
        dialog = toplevels[0]

        # Simulate user clicking Cancel
        dialog._handle_cancel()
        for _ in range(60):
            time.sleep(0.05)
            app.async_bridge.drain_ui_queue()
            app.window.update()
            if prompt_received:
                break

        assert prompt_received == [False]

    def test_e2e_desktop_voice_state_and_overlay_propagation(self, clean_desktop_app) -> None:
        app = clean_desktop_app
        sm = app.voice_assistant.state_machine

        # 1. Listening for Wake Word
        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD, reason="start_listening")
        app.window.update()

        # 2. Trigger Wake Word Detected
        sm.transition_to(VoiceState.WAKE_DETECTED, reason="wake_word_triggered")
        app.window.update()

        assert app.window.voice_indicator.current_state == VoiceState.WAKE_DETECTED
        assert app.activation_controller.current_visual_state == OverlayVisualState.ACTIVATING

        # 3. Trigger Listening For Command
        sm.transition_to(VoiceState.LISTENING_FOR_COMMAND, reason="speech_recording")
        app.window.update()

        assert app.window.voice_indicator.current_state == VoiceState.LISTENING_FOR_COMMAND
        assert app.activation_controller.current_visual_state == OverlayVisualState.LISTENING

        # 4. Trigger Processing
        sm.transition_to(VoiceState.PROCESSING, reason="thinking")
        app.window.update()

        assert app.window.voice_indicator.current_state == VoiceState.PROCESSING
        assert app.activation_controller.current_visual_state == OverlayVisualState.PROCESSING

        # 5. Trigger Speaking
        sm.transition_to(VoiceState.SPEAKING, reason="tts_playback")
        app.window.update()

        assert app.window.voice_indicator.current_state == VoiceState.SPEAKING
        assert app.activation_controller.current_visual_state == OverlayVisualState.SPEAKING

        # 6. Return to Idle
        sm.transition_to(VoiceState.IDLE, reason="completed")
        app.window.update()

        assert app.window.voice_indicator.current_state == VoiceState.IDLE
        assert app.activation_controller.current_visual_state == OverlayVisualState.HIDDEN
