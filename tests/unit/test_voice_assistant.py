"""Unit tests for VoiceAssistant adapter."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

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

        mock_orch.handle_message.assert_awaited_once_with("What is the capital of France?", on_confirmation=None)
        assert tts.last_text == "Paris is the capital."

    async def test_process_audio_normalizes_tts_while_preserving_response_text(self) -> None:
        raw_markdown = "I've launched **Spotify** for you.\nEnjoy your [tunes](https://spotify.com)!"
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value=raw_markdown)

        stt = MockSTTProvider(transcription="Open Spotify")
        tts = MockTTSProvider()

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        # Original Markdown response is preserved for UI and conversation history
        assert result.response_text == raw_markdown
        assert result.transcription == "Open Spotify"
        assert result.success is True

        # Spoken text delivered to TTS is normalized (markdown stripped, link text extracted)
        assert tts.last_text == "I've launched Spotify for you. Enjoy your tunes!"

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

    async def test_application_command_transcription_reaches_orchestrator(self) -> None:
        """Verify mocked transcription of an application command reaches orchestrator intent routing."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Opening Spotify.")

        stt = MockSTTProvider(transcription="open spotify")
        tts = MockTTSProvider()

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        assert result.transcription == "open spotify"
        assert result.response_text == "Opening Spotify."
        mock_orch.handle_message.assert_awaited_once_with("open spotify", on_confirmation=None)

    async def test_process_audio_forwards_on_confirmation_callback(self) -> None:
        """Verify on_confirmation callback is passed through to orchestrator.handle_message."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Confirmed and executed.")

        stt = MockSTTProvider(transcription="set volume to 100")
        tts = MockTTSProvider()
        callback = MagicMock(return_value=True)

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            on_confirmation=callback,
        )
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        assert result.success is True
        assert result.response_text == "Confirmed and executed."
        mock_orch.handle_message.assert_awaited_once_with(
            "set volume to 100",
            on_confirmation=callback,
        )

    @pytest.mark.parametrize(
        "noise_text",
        [
            ".",
            "...",
            "???",
            "---",
            "[music]",
            "[applause]",
            "[blank_audio]",
            "(laughter)",
            "*music*",
            "♪",
            "Thank you.",
            "Thanks for watching!",
            "Please subscribe.",
            "you.",
            "x",
            "subtitles by Amara.org",
        ],
    )
    async def test_noise_and_hallucination_transcriptions_rejected_cleanly(
        self,
        noise_text: str,
    ) -> None:
        """Verify silence/noise hallucinations are rejected before calling orchestrator or TTS."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider(transcription=noise_text)
        tts = MockTTSProvider()

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        assert result.transcription == ""
        assert result.response_text == ""
        assert result.audio_output is None
        assert result.success is True
        mock_orch.handle_message.assert_not_called()
        assert tts.call_count == 0

    async def test_wake_detected_followed_by_noise_does_not_speak_or_call_orchestrator(self) -> None:
        """When wake word triggers but recorded command is noise, Addy remains silent and returns to IDLE."""
        from src.voice.service.state_machine import VoiceState, VoiceStateMachine
        from src.voice.wake.detectors.mock_detector import MockWakeWordDetector

        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider(transcription="...")  # Noise hallucination
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=1)
        sm = VoiceStateMachine()

        mock_recorder = MagicMock()
        mock_recorder.record = AsyncMock(return_value=AudioData.from_pcm(b"\x00\x00" * 4000))
        mock_player = MagicMock()
        mock_player.play = AsyncMock()

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
            player=mock_player,
            wake_detector=detector,
            state_machine=sm,
            activation_cooldown=0.01,
            prompt_on_activation=False,
        )

        async def _stream():
            yield AudioData.from_pcm(b"\x00\x00" * 1280)

        result = await assistant.listen_for_wake_word_and_respond(
            audio_stream=_stream(),
            command_duration=1.0,
        )

        assert result.wake_detection is not None
        assert result.wake_detection.detected is True
        assert result.transcription == ""
        assert result.response_text == ""
        assert result.audio_output is None
        mock_orch.handle_message.assert_not_called()
        mock_player.play.assert_not_called()
        assert sm.current_state == VoiceState.IDLE

    @pytest.mark.parametrize(
        "valid_text",
        [
            "bye",
            "goodbye",
            "1",
            "open notepad",
            "what time is it?",
        ],
    )
    async def test_legitimate_short_and_exit_commands_not_rejected_as_noise(
        self,
        valid_text: str,
    ) -> None:
        """Verify exit commands and short choices like digits are processed and not rejected as noise."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Farewell.")
        stt = MockSTTProvider(transcription=valid_text)
        tts = MockTTSProvider()

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)
        audio = AudioData.from_pcm(b"\x00\x00" * 100)

        result = await assistant.process_audio(audio)

        assert result.transcription == valid_text
        assert result.response_text == "Farewell."
        mock_orch.handle_message.assert_awaited_once_with(valid_text, on_confirmation=None)

    async def test_noise_rejection_logs_privacy_safe_diagnostics(self) -> None:
        """Verify rejected noise logging does not leak raw user speech."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider(transcription="thanks for watching")
        tts = MockTTSProvider()

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts)
        with patch.object(assistant._logger, "info") as mock_log_info:
            audio = AudioData.from_pcm(b"\x00\x00" * 100)
            await assistant.process_audio(audio)

            called_events = [call[0][0] for call in mock_log_info.call_args_list]
            assert "transcription_rejected_as_noise" in called_events
            for call in mock_log_info.call_args_list:
                if call[0][0] == "transcription_rejected_as_noise":
                    kwargs = call[1]
                    assert "raw_text" not in kwargs
                    assert "char_length" in kwargs
                    assert "has_alnum" in kwargs

    @pytest.mark.parametrize(
        "pcm_sample,expected_rejected",
        [
            (b"\x00\x00" * 16000, True),   # Digital silence: RMS = 0.0 < 15.0
            (b"\x05\x00" * 16000, True),   # Low-energy noise: RMS = 5.0 < 15.0
            (b"\x00\x04" * 16000, False),  # Valid non-silent audio: RMS = 1024.0 >= 15.0
        ],
        ids=["silence_rms_0", "low_energy_rms_5", "valid_audio_rms_1024"],
    )
    async def test_audio_energy_silence_protection(
        self,
        pcm_sample: bytes,
        expected_rejected: bool,
    ) -> None:
        """Verify digital silence (RMS=0) and low-energy audio (RMS<15) are rejected before STT,

        while valid non-silent audio (RMS>=15) continues through full processing.
        """
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Command executed.")
        stt = MockSTTProvider(transcription="open notepad")
        tts = MockTTSProvider()
        mock_recorder = MagicMock()

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
        )

        audio = AudioData.from_pcm(pcm_sample)
        result = await assistant.process_audio(audio)

        if expected_rejected:
            assert result.transcription == ""
            assert result.response_text == ""
            mock_orch.handle_message.assert_not_called()
        else:
            assert result.transcription == "open notepad"
            assert result.response_text == "Command executed."
            mock_orch.handle_message.assert_awaited_once_with("open notepad", on_confirmation=None)
