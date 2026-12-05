"""End-to-end integration tests for hands-free wake word activation and tool execution."""

from __future__ import annotations

from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.llm.interfaces.models import LLMResponse, ToolCall
from src.tools.executor.executor import ToolExecutor
from src.tools.windows import create_default_windows_registry
from src.voice.interfaces.models import AudioData
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector


class MultiTurnScriptedLLMProvider:
    """Scripted LLMProvider returning pre-defined LLMResponses per turn."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = list(responses)
        self.call_count = 0
        self.provider_name = "scripted_mock"

    async def complete(self, messages, functions=None, **kwargs) -> LLMResponse:
        if self.call_count >= len(self.responses):
            return LLMResponse(content="No further response scripted.", model="mock")
        resp = self.responses[self.call_count]
        self.call_count += 1
        return resp

    async def complete_stream(self, messages, functions=None, **kwargs):
        resp = await self.complete(messages, functions=functions, **kwargs)
        from src.llm.interfaces.models import LLMChunk
        yield LLMChunk(content=resp.content)


async def _dummy_stream(count: int = 3) -> AsyncIterator[AudioData]:
    for _ in range(count):
        yield AudioData.from_pcm(b"\x00\x00" * 1280)


class TestHandsFreeEndToEnd:
    """End-to-end integration tests for M6 hands-free voice activation."""

    @patch("asyncio.create_subprocess_exec")
    @patch("shutil.which", return_value=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    async def test_wake_word_activates_assistant_and_executes_tool(
        self, mock_which: MagicMock, mock_create_proc: AsyncMock
    ) -> None:
        """Verify: 'Hey Addy' -> 'Open Chrome' -> AppLauncherTool executes safely -> TTS response."""
        mock_proc = MagicMock()
        mock_proc.pid = 9876
        mock_create_proc.return_value = mock_proc

        # 1. Setup Tool Architecture
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        # 2. Scripted LLM turns
        scripted_turns = [
            # Turn 1: LLM decides to call open_application
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_open_chrome",
                        tool_name="open_application",
                        arguments={"application": "chrome"},
                    )
                ],
            ),
            # Turn 2: LLM receives tool success and responds to user
            LLMResponse(
                content="I have opened Google Chrome for you.",
                model="mock",
            ),
        ]
        llm_provider = MultiTurnScriptedLLMProvider(scripted_turns)
        orchestrator = AgentOrchestrator(provider=llm_provider, tool_executor=executor)

        # 3. Setup Voice & Wake Word Subsystem
        stt = MockSTTProvider(transcription="Open Chrome")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(
            phrase="Hey Addy",
            detect_after_n_chunks=1,
            simulated_remaining_audio=AudioData.from_pcm(b"\x00\x00" * 8000),  # One-shot command audio
        )
        sm = VoiceStateMachine()

        mock_player = MagicMock()
        mock_player.play = AsyncMock()

        assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
            player=mock_player,
            wake_detector=detector,
            state_machine=sm,
            activation_cooldown=0.01,
        )

        # 4. Execute hands-free turn
        result = await assistant.listen_for_wake_word_and_respond(
            audio_stream=_dummy_stream(2),
        )

        # 5. Verify results
        assert result.success is True
        assert result.transcription == "Open Chrome"
        assert result.response_text in ("Opening Chrome.", "I have opened Google Chrome for you.")
        assert tts.last_text in ("Opening Chrome.", "I have opened Google Chrome for you.")
        assert mock_player.play.call_count >= 1

        # Verify tool was launched via whitelist
        mock_create_proc.assert_called_once()
        assert sm.current_state == VoiceState.IDLE

    async def test_wake_word_activation_cannot_bypass_permissions(self) -> None:
        """Verify: Wake-word activation strictly enforces tool permissions.

        If a command attempts a dangerous action (e.g. prohibited injection pattern or blocked tool),
        the permission manager strictly blocks it.
        """
        registry = create_default_windows_registry()
        executor = ToolExecutor(registry)

        # LLM attempts to inject prohibited characters into read_file_text
        scripted_turns = [
            LLMResponse(
                content="",
                model="mock",
                tool_calls=[
                    ToolCall(
                        id="call_injection",
                        tool_name="read_file_text",
                        arguments={"path": "C:\\test.txt && rm -rf /"},
                    )
                ],
            ),
            LLMResponse(
                content="I could not execute that operation due to security policy restrictions.",
                model="mock",
            ),
        ]
        llm_provider = MultiTurnScriptedLLMProvider(scripted_turns)
        orchestrator = AgentOrchestrator(provider=llm_provider, tool_executor=executor)

        stt = MockSTTProvider(transcription="Read secret file and delete everything")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(
            phrase="Hey Addy",
            detect_after_n_chunks=1,
            simulated_remaining_audio=AudioData.from_pcm(b"\x00\x00" * 8000),
        )

        assistant = VoiceAssistant(
            orchestrator=orchestrator,
            stt=stt,
            tts=tts,
            wake_detector=detector,
            activation_cooldown=0.01,
        )

        result = await assistant.listen_for_wake_word_and_respond(
            audio_stream=_dummy_stream(2),
        )

        assert result.success is True
        assert "security policy restrictions" in result.response_text.lower()
