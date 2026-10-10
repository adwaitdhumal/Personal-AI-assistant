"""Unit tests for M13 Phase 2.2 Audio Recovery and Bounded Backoff.

Verifies:
1. Classification of audio capture errors vs. non-recoverable errors.
2. Bounded exponential backoff progression and maximum delay capping.
3. Interruptible/cancellable wait using stop_event without hanging.
4. Consecutive-failure counter reset only upon genuine capture recovery.
5. Degraded mode activation at failure threshold and polling at max delay.
6. Non-recoverable errors (EmptyAudioError, STTError, arbitrary exceptions) raise immediately without retry.
7. Prevention of duplicate audio listeners.
8. System tray and window status synchronization in degraded and restored states.
9. Clean shutdown during active recovery backoff without hanging.
"""

from __future__ import annotations

import asyncio
import threading
import time
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.settings import AppSettings, AudioSettings
from src.ui.desktop.app import DesktopApp
from src.ui.desktop.tray import SystemTrayManager, create_default_tray_image
from src.voice.interfaces.exceptions import (
    AudioDeviceError,
    EmptyAudioError,
    STTError,
    TTSError,
)
from src.voice.interfaces.models import AudioData
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import (
    VoiceAssistant,
    VoiceTurnResult,
    calculate_backoff_delay,
    is_audio_capture_error,
)
from src.voice.stt.mock_provider import MockSTTProvider
from src.voice.tts.mock_provider import MockTTSProvider
from src.voice.wake.detectors.mock_detector import MockWakeWordDetector
from src.voice.wake.interfaces.exceptions import WakeWordError


# =========================================================================
# 1. Error Classification & Delay Math Tests
# =========================================================================

class TestAudioErrorClassificationAndMath:
    """Tests for audio capture error identification and exponential backoff calculations."""

    def test_is_audio_capture_error_direct(self) -> None:
        assert is_audio_capture_error(AudioDeviceError("Mic unplugged")) is True

    def test_is_audio_capture_error_chained_cause(self) -> None:
        inner = AudioDeviceError("PortAudio device error")
        outer = WakeWordError("Detector stream failure")
        outer.__cause__ = inner
        assert is_audio_capture_error(outer) is True

    def test_is_audio_capture_error_non_audio_returns_false(self) -> None:
        assert is_audio_capture_error(EmptyAudioError("0 bytes recorded")) is False
        assert is_audio_capture_error(STTError("Transcription failed")) is False
        assert is_audio_capture_error(TTSError("Playback failed")) is False
        assert is_audio_capture_error(ValueError("Invalid duration")) is False
        assert is_audio_capture_error(RuntimeError("Arbitrary failure")) is False
        assert is_audio_capture_error(Exception("Generic error")) is False

    def test_calculate_backoff_delay_progression(self) -> None:
        # Initial 1.0, multiplier 2.0, max 30.0
        assert calculate_backoff_delay(0) == 0.0
        assert calculate_backoff_delay(1) == 1.0
        assert calculate_backoff_delay(2) == 2.0
        assert calculate_backoff_delay(3) == 4.0
        assert calculate_backoff_delay(4) == 8.0
        assert calculate_backoff_delay(5) == 16.0
        assert calculate_backoff_delay(6) == 30.0  # min(32.0, 30.0) -> capped
        assert calculate_backoff_delay(7) == 30.0
        assert calculate_backoff_delay(100) == 30.0

    def test_calculate_backoff_delay_custom_parameters(self) -> None:
        assert calculate_backoff_delay(1, initial_delay=0.5, multiplier=3.0, max_delay=10.0) == 0.5
        assert calculate_backoff_delay(2, initial_delay=0.5, multiplier=3.0, max_delay=10.0) == 1.5
        assert calculate_backoff_delay(3, initial_delay=0.5, multiplier=3.0, max_delay=10.0) == 4.5
        assert calculate_backoff_delay(4, initial_delay=0.5, multiplier=3.0, max_delay=10.0) == 10.0


# =========================================================================
# 2. VoiceAssistant Hands-Free Recovery Tests
# =========================================================================

class TestVoiceAssistantAudioRecovery:
    """Tests for VoiceAssistant.run_hands_free backoff, recovery, and degradation."""

    @pytest.fixture
    def assistant(self) -> VoiceAssistant:
        mock_orch = MagicMock(spec=AgentOrchestrator)
        stt = MockSTTProvider()
        tts = MockTTSProvider()
        sm = VoiceStateMachine()
        return VoiceAssistant(
            orchestrator=mock_orch,
            stt=stt,
            tts=tts,
            state_machine=sm,
            recovery_initial_delay=0.01,
            recovery_multiplier=2.0,
            recovery_max_delay=0.08,
            recovery_max_consecutive_failures=3,
        )

    async def test_non_recoverable_error_raises_immediately_without_retry(
        self, assistant: VoiceAssistant
    ) -> None:
        assistant.listen_for_wake_word_and_respond = AsyncMock(
            side_effect=ValueError("Non-recoverable input validation crash")
        )

        with pytest.raises(ValueError, match="Non-recoverable"):
            async for _ in assistant.run_hands_free():
                pass

        assistant.listen_for_wake_word_and_respond.assert_awaited_once()
        assert assistant.state_machine.current_state == VoiceState.IDLE

    async def test_empty_audio_does_not_trigger_audio_retry(
        self, assistant: VoiceAssistant
    ) -> None:
        assistant.listen_for_wake_word_and_respond = AsyncMock(
            side_effect=EmptyAudioError("Recording produced 0 bytes")
        )

        with pytest.raises(EmptyAudioError):
            async for _ in assistant.run_hands_free():
                pass

        assistant.listen_for_wake_word_and_respond.assert_awaited_once()
        assert assistant.consecutive_capture_failures == 0

    async def test_retry_progression_and_successful_recovery_resets_counter(
        self, assistant: VoiceAssistant
    ) -> None:
        status_updates: list[tuple[bool, str]] = []
        assistant._on_audio_status_change = lambda deg, msg: status_updates.append((deg, msg))

        # 2 failures followed by 1 successful turn
        good_result = VoiceTurnResult(
            transcription="Hello Addy",
            response_text="Hello! How can I assist?",
            success=True,
        )
        assistant.listen_for_wake_word_and_respond = AsyncMock(
            side_effect=[
                AudioDeviceError("Device busy attempt 1"),
                AudioDeviceError("Device busy attempt 2"),
                good_result,
            ]
        )

        results = []
        async for r in assistant.run_hands_free(max_turns=1):
            results.append(r)

        assert len(results) == 1
        assert results[0].transcription == "Hello Addy"
        assert assistant.consecutive_capture_failures == 0
        assert assistant.is_audio_degraded is False
        # Confirms recovery status update was triggered
        assert (False, "Audio capture recovered") in status_updates

    async def test_degraded_mode_at_threshold_and_max_delay_polling(
        self, assistant: VoiceAssistant
    ) -> None:
        status_updates: list[tuple[bool, str]] = []
        assistant._on_audio_status_change = lambda deg, msg: status_updates.append((deg, msg))

        # Fails 4 times (threshold is 3)
        stop_event = asyncio.Event()
        fail_count = 0

        async def _failing_turn(**kwargs):
            nonlocal fail_count
            fail_count += 1
            if fail_count >= 4:
                stop_event.set()
            raise AudioDeviceError(f"Persistent mic failure {fail_count}")

        assistant.listen_for_wake_word_and_respond = AsyncMock(side_effect=_failing_turn)

        async for _ in assistant.run_hands_free(stop_event=stop_event):
            pass

        assert fail_count >= 4
        assert assistant.consecutive_capture_failures >= 3
        # Degraded status was activated
        assert any(deg is True for deg, _ in status_updates)

    async def test_cancellation_during_backoff_terminates_immediately(
        self, assistant: VoiceAssistant
    ) -> None:
        # Set a long 10-second initial delay
        assistant._recovery_initial_delay = 10.0
        assistant.listen_for_wake_word_and_respond = AsyncMock(
            side_effect=AudioDeviceError("Audio device temporarily unavailable")
        )

        stop_event = asyncio.Event()

        async def _run():
            async for _ in assistant.run_hands_free(stop_event=stop_event):
                pass

        task = asyncio.create_task(_run())
        # Let loop run and enter backoff wait
        await asyncio.sleep(0.05)

        # Trigger stop_event while assistant is waiting in backoff
        t0 = time.monotonic()
        stop_event.set()
        await asyncio.wait_for(task, timeout=0.5)
        elapsed = time.monotonic() - t0

        # Must exit almost instantaneously, well below 10 seconds
        assert elapsed < 0.4
        assert task.done()

    async def test_real_voice_state_recovery_lifecycle_after_stream_error(self) -> None:
        """Verify real state machine transitions: ERROR -> LISTENING_FOR_WAKE_WORD -> WAKE_DETECTED -> ... -> IDLE.

        Exercises the complete listen_for_wake_word_and_respond() and run_hands_free() lifecycle
        without mocking any state machine transitions or assistant turn logic.
        """
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Everything is working normally.")

        stt = MockSTTProvider(transcription="What time is it?")
        tts = MockTTSProvider()
        sm = VoiceStateMachine()  # Real state machine!
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=1)

        # Set up a mock recorder whose stream fails on attempt 1 with AudioDeviceError,
        # but recovers on attempt 2 and yields valid chunks.
        call_count = 0

        async def _mock_stream_chunks(chunk_duration: float = 0.1):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # Attempt 1: Microphone stream abruptly fails
                raise AudioDeviceError("Microphone input stream disconnected")
            else:
                # Attempt 2: Microphone restored, stream succeeds
                for _ in range(2):
                    yield AudioData.from_pcm(b"\x00\x00" * 1280)

        mock_recorder = MagicMock()
        mock_recorder.stream_chunks = _mock_stream_chunks
        mock_recorder.record = AsyncMock(
            return_value=AudioData.from_pcm(b"\x00\x00" * 3200)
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
            activation_cooldown=0.001,
            recovery_initial_delay=0.01,
            recovery_multiplier=2.0,
            recovery_max_delay=0.05,
            prompt_on_activation=False,
        )

        results: list[VoiceTurnResult] = []
        async for result in assistant.run_hands_free(max_turns=1):
            results.append(result)

        # 1. Turn succeeded after recovery
        assert len(results) == 1
        assert results[0].success is True
        assert results[0].transcription == "What time is it?"
        assert results[0].response_text == "Everything is working normally."
        assert results[0].wake_detection is not None
        assert results[0].wake_detection.detected is True

        # 2. Assistant recovery counters reset
        assert assistant.consecutive_capture_failures == 0
        assert assistant.is_audio_degraded is False

        # 3. Assert the complete, real state-transition history
        transitions = [(t.from_state, t.to_state) for t in sm.history]
        assert transitions == [
            # Attempt 1: Start listening, then hit AudioDeviceError
            (VoiceState.IDLE, VoiceState.LISTENING_FOR_WAKE_WORD),
            (VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.ERROR),
            # Attempt 2: Recovery transition from ERROR back to LISTENING_FOR_WAKE_WORD
            (VoiceState.ERROR, VoiceState.LISTENING_FOR_WAKE_WORD),
            # Attempt 2 execution: Wake detected -> command -> processing -> speaking -> idle
            (VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.WAKE_DETECTED),
            (VoiceState.WAKE_DETECTED, VoiceState.LISTENING_FOR_COMMAND),
            (VoiceState.LISTENING_FOR_COMMAND, VoiceState.PROCESSING),
            (VoiceState.PROCESSING, VoiceState.SPEAKING),
            (VoiceState.SPEAKING, VoiceState.IDLE),
        ]
        assert sm.current_state == VoiceState.IDLE

    async def test_real_voice_state_recovery_after_command_recording_error(self) -> None:
        """Verify recovery when AudioDeviceError occurs during command recording:
        LISTENING_FOR_COMMAND -> ERROR -> LISTENING_FOR_WAKE_WORD -> ... -> IDLE.
        """
        mock_orch = MagicMock(spec=AgentOrchestrator)
        mock_orch.handle_message = AsyncMock(return_value="Recovered from command error.")

        stt = MockSTTProvider(transcription="Test command")
        tts = MockTTSProvider()
        sm = VoiceStateMachine()
        detector = MockWakeWordDetector(phrase="Hey Addy", detect_after_n_chunks=1)

        record_call_count = 0

        async def _mock_stream_chunks(chunk_duration: float = 0.1):
            for _ in range(2):
                yield AudioData.from_pcm(b"\x00\x00" * 1280)

        async def _mock_record(duration: float = 5.0) -> AudioData:
            nonlocal record_call_count
            record_call_count += 1
            if record_call_count == 1:
                raise AudioDeviceError("Microphone input failed while recording command")
            return AudioData.from_pcm(b"\x00\x00" * 3200)

        mock_recorder = MagicMock()
        mock_recorder.stream_chunks = _mock_stream_chunks
        mock_recorder.record = _mock_record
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
            activation_cooldown=0.001,
            recovery_initial_delay=0.01,
            recovery_multiplier=2.0,
            recovery_max_delay=0.05,
            prompt_on_activation=False,
        )

        results: list[VoiceTurnResult] = []
        async for result in assistant.run_hands_free(max_turns=1):
            results.append(result)

        assert len(results) == 1
        assert results[0].success is True
        assert results[0].transcription == "Test command"

        transitions = [(t.from_state, t.to_state) for t in sm.history]
        assert transitions == [
            # Attempt 1: Wake detected, listening for command, record fails -> forced ERROR
            (VoiceState.IDLE, VoiceState.LISTENING_FOR_WAKE_WORD),
            (VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.WAKE_DETECTED),
            (VoiceState.WAKE_DETECTED, VoiceState.LISTENING_FOR_COMMAND),
            (VoiceState.LISTENING_FOR_COMMAND, VoiceState.ERROR),
            # Attempt 2: Recovers from ERROR back to LISTENING_FOR_WAKE_WORD
            (VoiceState.ERROR, VoiceState.LISTENING_FOR_WAKE_WORD),
            (VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.WAKE_DETECTED),
            (VoiceState.WAKE_DETECTED, VoiceState.LISTENING_FOR_COMMAND),
            (VoiceState.LISTENING_FOR_COMMAND, VoiceState.PROCESSING),
            (VoiceState.PROCESSING, VoiceState.SPEAKING),
            (VoiceState.SPEAKING, VoiceState.IDLE),
        ]
        assert sm.current_state == VoiceState.IDLE


# =========================================================================
# 3. System Tray Status Synchronization Tests
# =========================================================================

class TestSystemTrayStatusSynchronization:
    """Tests for SystemTrayManager visual and tooltip status updates during degraded audio."""

    def test_create_default_tray_image_modes(self) -> None:
        img_idle = create_default_tray_image(is_listening=False, is_error=False)
        img_listening = create_default_tray_image(is_listening=True, is_error=False)
        img_error = create_default_tray_image(is_listening=False, is_error=True)

        assert img_idle.size == (64, 64)
        assert img_listening.size == (64, 64)
        assert img_error.size == (64, 64)

    def test_tray_manager_set_audio_degraded(self) -> None:
        tray = SystemTrayManager(headless=True)
        assert not tray.is_audio_degraded

        tray.set_audio_degraded(True, "Mic disconnected")
        assert tray.is_audio_degraded

        tray.set_audio_degraded(False, "Mic recovered")
        assert not tray.is_audio_degraded


# =========================================================================
# 4. DesktopApp Integration & Shutdown Tests
# =========================================================================

class TestDesktopAppAudioRecoveryLifecycle:
    """Tests for DesktopApp hands-free lifecycle, duplicate prevention, and shutdown."""

    def test_desktop_app_audio_degraded_property(self) -> None:
        app = DesktopApp(headless=True)
        assert app.is_audio_degraded is False

        app._on_audio_status_changed(True, "Microphone missing")
        assert app.is_audio_degraded is True

        app._on_audio_status_changed(False, "Restored")
        assert app.is_audio_degraded is False

    def test_prevent_duplicate_audio_listeners(self) -> None:
        mock_assistant = MagicMock(spec=VoiceAssistant)
        mock_assistant.wake_detector = MagicMock()
        mock_assistant.wake_detector.is_available = True

        worker_started = threading.Event()

        async def _mock_stream(stop_event=None, **kwargs):
            worker_started.set()
            if stop_event:
                await stop_event.wait()
            else:
                await asyncio.sleep(5.0)
            yield VoiceTurnResult(transcription="test", response_text="test")

        mock_assistant.run_hands_free = _mock_stream

        app = DesktopApp(voice_assistant=mock_assistant, headless=True)
        app.async_bridge.start()

        try:
            # First call starts listening
            app.start_hands_free_listening()
            assert worker_started.wait(timeout=2.0) is True
            first_task = app._hands_free_task
            assert first_task is not None
            assert not first_task.done()

            # Second concurrent call while running must not spawn a new task
            app.start_hands_free_listening()
            assert app._hands_free_task is first_task

            app.stop_hands_free_listening()
        finally:
            app.async_bridge.stop()

    def test_shutdown_does_not_hang_during_recovery(self) -> None:
        mock_assistant = MagicMock(spec=VoiceAssistant)
        mock_assistant.wake_detector = MagicMock()
        mock_assistant.wake_detector.is_available = True

        recovery_entered = threading.Event()

        async def _mock_recovering_stream(stop_event=None, **kwargs):
            # Explicit signal that worker has started and entered recovery backoff wait
            recovery_entered.set()
            if stop_event:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=30.0)
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(30.0)
            yield VoiceTurnResult(transcription="", response_text="")

        mock_assistant.run_hands_free = _mock_recovering_stream

        app = DesktopApp(voice_assistant=mock_assistant, headless=True)
        app.start()

        # Start hands-free and await deterministic confirmation that worker entered recovery wait
        app.start_hands_free_listening()
        assert recovery_entered.wait(timeout=2.0) is True

        t0 = time.monotonic()
        app.shutdown()
        elapsed = time.monotonic() - t0

        assert not app.is_running
        assert not app.is_hands_free_running
        assert elapsed < 1.0


# =========================================================================
# 5. Configuration Settings Tests
# =========================================================================

class TestAudioSettingsConfiguration:
    """Tests for AudioSettings recovery defaults and environment variable overrides."""

    def test_audio_recovery_defaults(self) -> None:
        settings = AudioSettings()
        assert settings.recovery_initial_delay == 1.0
        assert settings.recovery_multiplier == 2.0
        assert settings.recovery_max_delay == 30.0
        assert settings.recovery_max_consecutive_failures == 5

    def test_audio_recovery_env_overrides(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("AUDIO_RECOVERY_INITIAL_DELAY", "2.5")
        monkeypatch.setenv("AUDIO_RECOVERY_MULTIPLIER", "3.0")
        monkeypatch.setenv("AUDIO_RECOVERY_MAX_DELAY", "45.0")
        monkeypatch.setenv("AUDIO_RECOVERY_MAX_CONSECUTIVE_FAILURES", "7")

        settings = AudioSettings()
        assert settings.recovery_initial_delay == 2.5
        assert settings.recovery_multiplier == 3.0
        assert settings.recovery_max_delay == 45.0
        assert settings.recovery_max_consecutive_failures == 7
