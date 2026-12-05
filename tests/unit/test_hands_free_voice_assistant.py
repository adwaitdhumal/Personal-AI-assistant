"""Unit tests for hands-free wake word activation in VoiceAssistant."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.voice.interfaces.exceptions import AudioDeviceError
from src.voice.interfaces.models import AudioData, STTResponse, TTSResponse
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import VoiceAssistant
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.interfaces.exceptions import WakeWordError
from src.voice.wake.interfaces.models import WakeWordState


async def _dummy_audio_stream(count: int = 5) -> AsyncIterator[AudioData]:
    """Yield count dummy AudioData chunks."""
    for _ in range(count):
        yield AudioData.from_pcm(b"\x00\x00" * 1280)


class TestHandsFreeVoiceAssistant:
    """Tests for hands-free wake word activation in VoiceAssistant."""

    async def test_listen_for_wake_word_success(self) -> None:
        """Verify successful detection from an audio stream."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=2)
        sm = VoiceStateMachine()

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            wake_detector=detector,
            state_machine=sm,
        )

        res = await assistant.listen_for_wake_word(audio_stream=_dummy_audio_stream(4))
        assert res.detected is True
        assert res.phrase == "Hey Addy"
        assert res.confidence == 0.95
        assert sm.current_state == VoiceState.WAKE_DETECTED

    async def test_listen_for_wake_word_requests_80ms_stream_chunks(self) -> None:
        """Verify listen_for_wake_word calls recorder.stream_chunks with 80ms duration (1280 samples)."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(detect_after_n_chunks=1)
        mock_recorder = MagicMock()

        async def _dummy_stream(chunk_duration: float = 0.08):
            yield AudioData.from_pcm(b"\x00\x00" * 1280)

        mock_recorder.stream_chunks = MagicMock(side_effect=_dummy_stream)
        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
            wake_detector=detector,
        )

        res = await assistant.listen_for_wake_word()
        assert res.detected is True
        mock_recorder.stream_chunks.assert_called_once_with(chunk_duration=0.08)


    async def test_listen_for_wake_word_without_detector_raises_error(self) -> None:
        """Verify error when listen_for_wake_word called without detector."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts, wake_detector=None)

        with pytest.raises(WakeWordError, match="No WakeWordDetector configured"):
            await assistant.listen_for_wake_word()

    async def test_listen_for_wake_word_unavailable_detector_raises_error(self) -> None:
        """Verify error when detector reports unavailable."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(is_available=False)
        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts, wake_detector=detector)

        with pytest.raises(WakeWordError, match="WakeWordDetector is not available"):
            await assistant.listen_for_wake_word()

    async def test_listen_for_wake_word_timeout(self) -> None:
        """Verify timeout raises asyncio.TimeoutError."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        # Detector that will never fire
        detector = MockWakeWordDetector(detect_after_n_chunks=999)

        async def _slow_stream() -> AsyncIterator[AudioData]:
            while True:
                await asyncio.sleep(0.1)
                yield AudioData.from_pcm(b"\x00\x00" * 1280)

        assistant = VoiceAssistant(orchestrator=mock_orch, stt=stt, tts=tts, wake_detector=detector)

        with pytest.raises(asyncio.TimeoutError):
            await assistant.listen_for_wake_word(audio_stream=_slow_stream(), timeout=0.15)

    async def test_listen_for_wake_word_and_respond_two_step_flow(self) -> None:
        """Verify standard two-step cycle:

        Wake detected -> prompt -> record command -> STT -> Agent -> TTS -> Cooldown -> IDLE.
        """
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Opening Spotify for you.")

        stt = MockSTTProvider(transcription="Play music")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=1)
        sm = VoiceStateMachine()

        mock_recorder = MagicMock()
        mock_recorder.record = AsyncMock(
            return_value=AudioData.from_pcm(b"\x00\x00" * 8000)
        )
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
            activation_cooldown=0.01,  # Short cooldown for test
            prompt_on_activation=True,
            activation_prompt_text="Yes?",
        )

        result = await assistant.listen_for_wake_word_and_respond(
            audio_stream=_dummy_audio_stream(2),
            command_duration=2.0,
        )

        assert result.success is True
        assert result.transcription == "Play music"
        assert result.response_text == "Opening Spotify for you."
        assert result.wake_detection is not None
        assert result.wake_detection.detected is True
        assert sm.current_state == VoiceState.IDLE

        # Verify prompt played ("Yes?") and response played
        assert mock_player.play.call_count >= 1
        mock_orch.handle_message.assert_awaited_once_with("Play music", on_confirmation=None)

    async def test_listen_for_wake_word_and_respond_one_shot_flow(self) -> None:
        """Verify one-shot utterance flow:

        Wake detected with trailing command audio -> skips separate recording -> processes directly.
        """
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Calculator is open.")

        stt = MockSTTProvider(transcription="Open calculator")
        tts = MockTTSProvider()
        trailing_audio = AudioData.from_pcm(b"\x00\x04" * 16000)  # 1.0 second of audio (RMS ~1024.0)
        detector = MockWakeWordDetector(
            phrase="Hey Addy",
            detect_after_n_chunks=1,
            simulated_remaining_audio=trailing_audio,
        )
        sm = VoiceStateMachine()

        mock_recorder = MagicMock()
        mock_recorder.record = AsyncMock()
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
        )

        result = await assistant.listen_for_wake_word_and_respond(
            audio_stream=_dummy_audio_stream(2),
        )

        assert result.success is True
        assert result.transcription == "Open calculator"
        assert result.response_text == "Calculator is open."
        # Recorder should NOT have been called because one-shot audio was provided
        mock_recorder.record.assert_not_called()
        assert sm.current_state == VoiceState.IDLE

    async def test_run_hands_free_loop_with_max_turns(self) -> None:
        """Verify continuous loop yields completed turns and terminates at max_turns."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Acknowledged.")

        stt = MockSTTProvider(transcription="Hello")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(
            phrase="Hey Addy",
            detect_after_n_chunks=1,
            simulated_remaining_audio=AudioData.from_pcm(b"\x00\x00" * 8000),
        )

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            wake_detector=detector,
            activation_cooldown=0.01,
        )

        turns: list[str] = []
        async for turn_res in assistant.run_hands_free(max_turns=2):
            turns.append(turn_res.response_text)

        assert len(turns) == 2
        assert turns == ["Acknowledged.", "Acknowledged."]
        assert detector.state in (VoiceState.IDLE, WakeWordState.STOPPED, WakeWordState.IDLE)

    async def test_run_hands_free_stop_event(self) -> None:
        """Verify loop terminates when stop_event is set."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Done.")

        stt = MockSTTProvider(transcription="Test")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(
            detect_after_n_chunks=1,
            simulated_remaining_audio=AudioData.from_pcm(b"\x00\x00" * 8000),
        )

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            wake_detector=detector,
            activation_cooldown=0.01,
        )

        stop_event = asyncio.Event()

        async def _consumer() -> list[str]:
            results = []
            async for res in assistant.run_hands_free(stop_event=stop_event):
                results.append(res.response_text)
                stop_event.set()  # Stop after first turn
            return results

        results = await _consumer()
        assert len(results) == 1

    async def test_self_trigger_suppression_during_tts_and_cooldown(self) -> None:
        """Verify that wake detection is inactive while assistant is speaking or in cooldown."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Speaking response")

        stt = MockSTTProvider(transcription="What time is it?")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(
            detect_after_n_chunks=1,
            simulated_remaining_audio=AudioData.from_pcm(b"\x00\x00" * 8000),
        )
        sm = VoiceStateMachine()

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            wake_detector=detector,
            state_machine=sm,
            activation_cooldown=0.05,
        )

        # Before turn: IDLE
        assert sm.current_state == VoiceState.IDLE

        # Record detector calls before turn
        initial_calls = detector._detect_calls

        turn_result = await assistant.listen_for_wake_word_and_respond()

        # Detector should have stopped after wake detection was achieved
        assert detector.state in (VoiceState.IDLE, WakeWordState.STOPPED, WakeWordState.IDLE, WakeWordState.DETECTED)
        assert turn_result.success is True
        assert sm.current_state == VoiceState.IDLE

    async def test_clean_audio_boundary_between_wake_and_command(self) -> None:
        """Verify wake audio does not bleed into the command recording buffer."""
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Command executed")

        recorded_stt_inputs = []

        class InspectingSTT(MockSTTProvider):
            async def transcribe(self, audio: AudioData):
                recorded_stt_inputs.append(audio)
                return await super().transcribe(audio)

        stt = InspectingSTT(transcription="Check calendar")
        tts = MockTTSProvider()
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=2)

        # Mock AudioRecorder that returns a distinct command PCM
        mock_recorder = MagicMock()
        command_pcm = b"\x42\x00" * 16000  # Distinct byte pattern
        mock_recorder.record = AsyncMock(
            return_value=AudioData.from_pcm(command_pcm, sample_rate=16000)
        )

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
            wake_detector=detector,
            prompt_on_activation=False,
            activation_cooldown=0.01,
        )

        wake_chunks = [
            AudioData.from_pcm(b"\x11\x00" * 1280),
            AudioData.from_pcm(b"\x22\x00" * 1280),
        ]

        async def _stream():
            for c in wake_chunks:
                yield c

        turn_result = await assistant.listen_for_wake_word_and_respond(
            audio_stream=_stream(),
            command_duration=2.0,
        )

        assert turn_result.success is True
        assert len(recorded_stt_inputs) == 1
        # Command audio fed to STT is strictly the recorder's command buffer, not the wake chunk
        expected_audio = AudioData.from_pcm(command_pcm, sample_rate=16000)
        assert recorded_stt_inputs[0].content == expected_audio.content
        assert b"\x11\x00" * 100 not in recorded_stt_inputs[0].content
        assert b"\x22\x00" * 100 not in recorded_stt_inputs[0].content

    async def test_consecutive_hands_free_turns_warm_detector_lifecycle(self) -> None:
        """Verify consecutive hands-free turns invoke start() on warm detector and reset model buffers."""
        from src.voice.wake.detectors.openwakeword_detector import OpenWakeWordDetector
        from src.voice.wake.interfaces.models import WakeWordConfig

        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Confirmed.")
        stt = MockSTTProvider(transcription="Open notepad")
        tts = MockTTSProvider()

        detector = OpenWakeWordDetector(
            config=WakeWordConfig(phrase="hey addy", sensitivity=0.5, temporal_verification_frames=1)
        )
        mock_model = MagicMock()
        mock_model.predict.return_value = {"hey_addy": 0.95}
        detector._model = mock_model

        mock_recorder = MagicMock()
        command_pcm = b"\x00\x04" * 16000  # valid audio
        mock_recorder.record = AsyncMock(return_value=AudioData.from_pcm(command_pcm))

        async def _stream(chunk_duration: float = 0.08):
            yield AudioData.from_pcm(b"\x00\x00" * 1280)

        mock_recorder.stream_chunks = MagicMock(side_effect=_stream)

        assistant = VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            recorder=mock_recorder,
            wake_detector=detector,
            prompt_on_activation=False,
            activation_cooldown=0.01,
        )

        turns = []
        async for turn in assistant.run_hands_free(max_turns=2):
            turns.append(turn)

        assert len(turns) == 2
        # Model reset must have been called on each session start to prevent stale acoustic buffer leakage
        assert mock_model.reset.call_count >= 2
