"""Unit tests for VoiceAssistant adapter."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.voice.interfaces.exceptions import (
    AudioDeviceError,
    EmptyAudioError,
    TTSProviderError,
)
from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse
from src.voice.service.voice_assistant import VoiceAssistant, VoiceTurnResult
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider


class TestVoiceAssistant:
    """Tests for the VoiceAssistant adapter."""

    async def test_process_empty_audio_raises_error(self) -> None:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)

        with pytest.raises(EmptyAudioError):
            await assistant.process_audio(AudioData(content=b"", format="wav"))

    async def test_process_audio_empty_transcription_returns_empty_result(self) -> None:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider(transcription="")
        tts = MockTTSProvider()
        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)

        audio = AudioData.from_pcm(b"\x00\x00" * 100)
        result = await assistant.process_audio(audio)

        assert result.transcription == ""
        assert result.response_text == ""
        assert result.audio_output is None
        mock_orch.handle_message.assert_not_called()

    async def test_process_audio_full_pipeline_success(self) -> None:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Paris is the capital.")

        stt = MockSTTProvider(transcription="What is the capital of France?")
        tts = MockTTSProvider()

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        assert result.transcription == "What is the capital of France?"
        assert result.response_text == "Paris is the capital."
        assert result.audio_output is not None
        assert result.success is True

        mock_orch.handle_message.assert_awaited_once_with("What is the capital of France?")
        assert tts.last_text == "Paris is the capital."

    async def test_tts_failure_degrades_gracefully_returning_text(self) -> None:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Answer despite TTS failure")

        stt = MockSTTProvider(transcription="Test prompt")
        failing_tts = MagicMock()
        failing_tts.provider_name = "failing-tts"
        failing_tts.synthesize = AsyncMock(side_effect=TTSProviderError("Speech engine crashed"))

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=failing_tts)
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        assert result.transcription == "Test prompt"
        assert result.response_text == "Answer despite TTS failure"
        assert result.audio_output is None
        assert result.success is False
        assert "TTS synthesis failed" in str(result.error_message)

    async def test_listen_and_respond_without_recorder_raises_error(self) -> None:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts, recorder=None)

        with pytest.raises(AudioDeviceError):
            await assistant.listen_and_respond()

    async def test_listen_and_respond_success_with_recorder_and_player(self) -> None:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Assistant reply")

        stt = MockSTTProvider(transcription="User speech")
        tts = MockTTSProvider()

        mock_recorder = MagicMock()
        mock_recorder.record = AsyncMock(return_value=AudioData.from_pcm(b"\x00\x00" * 500))

        mock_player = MagicMock()
        mock_player.play = AsyncMock()

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
            player=mock_player,
        )

        result = await assistant.listen_and_respond(duration=2.0)

        assert result.transcription == "User speech"
        assert result.response_text == "Assistant reply"
        assert result.audio_output is not None

        mock_recorder.record.assert_awaited_once_with(duration=2.0)
        mock_player.play.assert_awaited_once_with(result.audio_output)
