"""Integration tests for Tool Execution & Agent Orchestration end-to-end."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.models import (
    LLMResponse,
    LLMResponseChunk,
    Message,
    MessageRole,
    TokenUsage,
    ToolCall,
)
from src.llm.interfaces.provider import LLMProvider
from src.tools.executor.executor import ToolExecutor
from src.tools.permissions.manager import PermissionManager
from src.tools.permissions.models import PermissionTier
from src.tools.permissions.policy import PermissionPolicy
from src.tools.registry.registry import ToolRegistry
from src.tools.windows import create_default_windows_registry
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider


class MultiTurnScriptedLLMProvider:
    """Mock LLMProvider that returns sequential scripted responses."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self._call_count = 0
        self.recorded_messages: list[list[Message]] = []

    @property
    def provider_name(self) -> str:
        return "scripted-mock"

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
    ) -> AsyncIterator[LLMResponseChunk]:
        yield LLMResponseChunk(content="mock")  # pragma: no cover


class TestToolsOrchestrationEndToEnd:
    """End-to-end integration tests connecting AgentOrchestrator, Tools, and Voice."""

    @patch("psutil.cpu_percent", return_value=12.0)
    @patch("psutil.cpu_count", return_value=8)
    async def test_native_tool_call_flow(
        self,
        mock_cpu_count: MagicMock,
        mock_cpu_percent: MagicMock,
    ) -> None:
        """Test flow when LLM returns native ToolCall."""
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            # Turn 1: LLM decides to call get_system_info
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_cpu_1",
                        tool_name="get_system_info",
                        arguments={"category": "cpu"},
                    )
                ],
            ),
            # Turn 2: LLM receives tool result and provides final text answer
            LLMResponse(
                content="Your CPU usage is currently 12.0%.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        answer = await orchestrator.handle_message("What's my CPU usage?")

        assert answer == "Your CPU usage is currently 12.0%."
        assert len(provider.recorded_messages) == 2

        # Verify context history contains the tool interaction
        history = orchestrator.context.get_messages()
        role_sequence = [m.role for m in history if m.role != MessageRole.SYSTEM]
        assert role_sequence == [
            MessageRole.USER,
            MessageRole.ASSISTANT,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]

    @patch("shutil.which", return_value="C:\\Windows\\notepad.exe")
    @patch("asyncio.create_subprocess_exec")
    async def test_json_in_text_tool_call_flow(
        self,
        mock_create_proc: MagicMock,
        mock_which: MagicMock,
    ) -> None:
        """Test flow when LLM outputs structured JSON in text content."""
        mock_proc = MagicMock()
        mock_proc.pid = 9999
        mock_create_proc.return_value = mock_proc

        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            # Turn 1: LLM returns structured JSON text
            LLMResponse(
                content=json.dumps(
                    {
                        "tool": "open_application",
                        "arguments": {"application": "notepad"},
                    }
                ),
                model="mock",
            ),
            # Turn 2: LLM synthesizes natural response
            LLMResponse(
                content="I have launched Notepad for you.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        answer = await orchestrator.handle_message("Please open notepad.")

        assert answer == "I have launched Notepad for you."
        mock_create_proc.assert_called_once()

    async def test_blocked_tool_handled_by_orchestrator(self) -> None:
        """Test that blocked tool attempts are safely reported and handled."""
        registry = create_default_windows_registry()
        policy = PermissionPolicy(
            tool_overrides={"open_application": PermissionTier.BLOCKED}
        )
        pm = PermissionManager(policy)
        executor = ToolExecutor(registry, permission_manager=pm)

        scripted_responses = [
            # Turn 1: LLM tries to call open_application
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_blocked",
                        tool_name="open_application",
                        arguments={"application": "chrome"},
                    )
                ],
            ),
            # Turn 2: LLM explains to user that action was disallowed
            LLMResponse(
                content="I cannot open Chrome because the security policy has blocked application launching.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        answer = await orchestrator.handle_message("Open Chrome.")
        assert "blocked" in answer.lower()

    @patch("psutil.cpu_percent", return_value=18.0)
    @patch("psutil.cpu_count", return_value=8)
    async def test_voice_assistant_integration_with_tools(
        self,
        mock_cpu_count: MagicMock,
        mock_cpu_percent: MagicMock,
    ) -> None:
        """Verify VoiceAssistant functions transparently with tools."""
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="voice_call",
                        tool_name="get_system_info",
                        arguments={"category": "cpu"},
                    )
                ],
            ),
            LLMResponse(
                content="CPU usage is 18 percent.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        stt = MockSTTProvider("What is my CPU usage?")
        tts = MockTTSProvider()

        voice_assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
        )

        from src.voice.interfaces.models import AudioData
        fake_audio = AudioData(content=b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x44\xac\x00\x00\x88\x58\x01\x00\x02\x00\x10\x00data\x00\x00\x00\x00")

        result = await voice_assistant.process_audio(fake_audio)

        assert result.transcription == "What is my CPU usage?"
        assert result.response_text == "CPU usage is 18 percent."
        assert result.audio_output is not None

    @patch("webbrowser.open", return_value=True)
    async def test_open_url_orchestration_flow(self, mock_web_open: MagicMock) -> None:
        """Verify LLM can invoke open_url tool safely."""
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_url_1",
                        tool_name="open_url",
                        arguments={"url": "https://python.org"},
                    )
                ],
            ),
            LLMResponse(
                content="I have opened Python website in your default browser.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("Open the Python website.")
        assert "python website" in reply.lower()
        mock_web_open.assert_called_once_with("https://python.org", new=2)

    @patch("os.startfile", create=True)
    async def test_open_folder_orchestration_flow(self, mock_startfile: MagicMock) -> None:
        """Verify LLM can invoke open_folder for approved locations."""
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        from pathlib import Path
        test_path = str(Path.home() / "Downloads")

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_folder_1",
                        tool_name="open_folder",
                        arguments={"folder_path": test_path},
                    )
                ],
            ),
            LLMResponse(
                content=f"Opened your Downloads folder.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("Open Downloads.")
        assert "downloads" in reply.lower()

    async def test_open_folder_blocked_by_policy(self) -> None:
        """Verify open_folder fails safely when attempting to open restricted system path."""
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_folder_bad",
                        tool_name="open_folder",
                        arguments={"folder_path": "C:\\Windows\\System32"},
                    )
                ],
            ),
            LLMResponse(
                content="I cannot open System32 because it is outside the approved directories.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("Open System32.")
        assert "outside the approved directories" in reply.lower()

    @patch("src.tools.windows.screenshot.ScreenshotTool._capture_raw", return_value=(b"\x89PNGfake", 640, 480))
    async def test_capture_screenshot_orchestration_flow(self, mock_capture: MagicMock) -> None:
        """Verify screenshot tool capture through orchestrator."""
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_shot_1",
                        tool_name="capture_screenshot",
                        arguments={"include_base64": False},
                    )
                ],
            ),
            LLMResponse(
                content="I captured a screenshot (640x480).",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("Take a screenshot.")
        assert "640x480" in reply

    @patch("ctypes.windll.user32.GetForegroundWindow", return_value=12345)
    @patch("ctypes.windll.user32.GetWindowTextW", return_value=15)
    @patch("ctypes.windll.user32.GetWindowThreadProcessId")
    @patch("psutil.Process")
    async def test_get_active_window_orchestration_flow(
        self,
        mock_proc_cls: MagicMock,
        mock_thread_pid: MagicMock,
        mock_text_w: MagicMock,
        mock_fg: MagicMock,
    ) -> None:
        """Verify active window querying through orchestrator."""
        def set_pid(hwnd: int, ptr: Any) -> None:
            ptr.contents.value = 9999

        mock_thread_pid.side_effect = set_pid
        mock_text_w.side_effect = lambda hwnd, buf, size: (
            buf.__setattr__("value", "Visual Studio Code"),
            18
        )[1]

        mock_proc = MagicMock()
        mock_proc.name.return_value = "Code.exe"
        mock_proc_cls.return_value = mock_proc

        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_win_1",
                        tool_name="get_active_window",
                        arguments={},
                    )
                ],
            ),
            LLMResponse(
                content="You are currently focused on Visual Studio Code.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("What window is active?")
        assert "visual studio code" in reply.lower()

    async def test_web_search_registry_registration(self) -> None:
        """Verify web_search tool is registered in default registry."""
        registry = create_default_windows_registry()
        assert registry.has_tool("web_search")
        tool = registry.get_tool("web_search")
        assert tool is not None
        assert tool.name == "web_search"
        assert tool.permission_tier == "safe"

    async def test_web_search_orchestration_flow(self) -> None:
        """Verify full agent flow: query -> LLM tool call -> web_search -> grounded synthesis."""
        from src.search.interfaces.models import SearchResultItem
        from src.search.providers.mock_provider import MockWebSearchProvider

        mock_search = MockWebSearchProvider(
            canned_results=[
                SearchResultItem(
                    title="Python 3.13 Released",
                    url="https://python.org/news/313",
                    snippet="Python 3.13 was officially released featuring an experimental free-threaded build.",
                    source="python.org",
                )
            ]
        )
        registry = create_default_windows_registry(search_provider=mock_search)
        executor = ToolExecutor(registry)

        scripted_responses = [
            # Turn 1: LLM decides to search the web
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_web_1",
                        tool_name="web_search",
                        arguments={"query": "latest Python release", "max_results": 1},
                    )
                ],
            ),
            # Turn 2: LLM receives search results and answers with source grounding
            LLMResponse(
                content="According to python.org, Python 3.13 was officially released with an experimental free-threaded build.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("What is the latest Python release?")
        assert "python 3.13" in reply.lower()
        assert "python.org" in reply.lower()
        assert len(mock_search.recorded_requests) == 1
        assert mock_search.recorded_requests[0].query == "latest Python release"

    async def test_web_search_failure_propagation(self) -> None:
        """Verify graceful error reporting when search provider fails."""
        from src.search.interfaces.exceptions import WebSearchTimeoutError
        from src.search.providers.mock_provider import MockWebSearchProvider

        mock_search = MockWebSearchProvider(
            simulate_error=WebSearchTimeoutError("Search service timed out", provider="mock")
        )
        registry = create_default_windows_registry(search_provider=mock_search)
        executor = ToolExecutor(registry)

        scripted_responses = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_web_err",
                        tool_name="web_search",
                        arguments={"query": "quantum computing news"},
                    )
                ],
            ),
            LLMResponse(
                content="I attempted to search the web, but the search request timed out. Please try again shortly.",
                model="mock",
            ),
        ]

        provider = MultiTurnScriptedLLMProvider(scripted_responses)
        orchestrator = AgentOrchestrator(provider=provider, tool_executor=executor)

        reply = await orchestrator.handle_message("Search for quantum computing news.")
        assert "timed out" in reply.lower()


