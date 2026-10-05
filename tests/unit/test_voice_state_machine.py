"""Unit tests for VoiceStateMachine and VoiceState lifecycle transitions."""

from __future__ import annotations

import pytest

from src.voice.service.state_machine import (
    InvalidStateTransitionError,
    VoiceState,
    VoiceStateMachine,
)


class TestVoiceStateMachine:
    """Tests for VoiceStateMachine."""

    def test_initial_state_defaults_to_idle(self) -> None:
        """Verify state machine starts in IDLE by default."""
        sm = VoiceStateMachine()
        assert sm.current_state == VoiceState.IDLE
        assert sm.is_state(VoiceState.IDLE)
        assert len(sm.history) == 0

    def test_custom_initial_state(self) -> None:
        """Verify custom initial state."""
        sm = VoiceStateMachine(initial_state=VoiceState.LISTENING_FOR_WAKE_WORD)
        assert sm.current_state == VoiceState.LISTENING_FOR_WAKE_WORD

    def test_standard_hands_free_lifecycle_transitions(self) -> None:
        """Verify the full hands-free lifecycle sequence:

        IDLE -> LISTENING_FOR_WAKE_WORD -> WAKE_DETECTED -> LISTENING_FOR_COMMAND
        -> PROCESSING -> SPEAKING -> LISTENING_FOR_WAKE_WORD -> IDLE
        """
        sm = VoiceStateMachine()

        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD, reason="start_listening")
        assert sm.current_state == VoiceState.LISTENING_FOR_WAKE_WORD

        sm.transition_to(VoiceState.WAKE_DETECTED, reason="wake_detected")
        assert sm.current_state == VoiceState.WAKE_DETECTED

        sm.transition_to(VoiceState.LISTENING_FOR_COMMAND, reason="listen_command")
        assert sm.current_state == VoiceState.LISTENING_FOR_COMMAND

        sm.transition_to(VoiceState.PROCESSING, reason="transcribing")
        assert sm.current_state == VoiceState.PROCESSING

        sm.transition_to(VoiceState.SPEAKING, reason="tts_playback")
        assert sm.current_state == VoiceState.SPEAKING

        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD, reason="resume_listening")
        assert sm.current_state == VoiceState.LISTENING_FOR_WAKE_WORD

        sm.transition_to(VoiceState.IDLE, reason="cancelled")
        assert sm.current_state == VoiceState.IDLE

        assert len(sm.history) == 7

    def test_one_shot_transition_path(self) -> None:
        """Verify one-shot transition: WAKE_DETECTED transitions directly to PROCESSING."""
        sm = VoiceStateMachine()
        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD)
        sm.transition_to(VoiceState.WAKE_DETECTED)
        sm.transition_to(VoiceState.PROCESSING, reason="one_shot_command_available")
        assert sm.current_state == VoiceState.PROCESSING

    def test_push_to_talk_transition_path(self) -> None:
        """Verify push-to-talk path: IDLE transitions directly to LISTENING_FOR_COMMAND."""
        sm = VoiceStateMachine()
        sm.transition_to(VoiceState.LISTENING_FOR_COMMAND, reason="ptt_button_pressed")
        sm.transition_to(VoiceState.PROCESSING)
        sm.transition_to(VoiceState.SPEAKING)
        sm.transition_to(VoiceState.IDLE)
        assert sm.current_state == VoiceState.IDLE

    def test_prohibited_transition_raises_error(self) -> None:
        """Verify illegal transitions raise InvalidStateTransitionError."""
        sm = VoiceStateMachine()

        # Cannot jump from IDLE directly to SPEAKING
        with pytest.raises(InvalidStateTransitionError, match="Invalid voice state transition: 'idle' -> 'speaking'"):
            sm.transition_to(VoiceState.SPEAKING)

        # Transition to LISTENING_FOR_WAKE_WORD
        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD)

        # Cannot jump from LISTENING_FOR_WAKE_WORD directly to SPEAKING
        with pytest.raises(InvalidStateTransitionError):
            sm.transition_to(VoiceState.SPEAKING)

        # Cannot jump from LISTENING_FOR_WAKE_WORD to PROCESSING
        with pytest.raises(InvalidStateTransitionError):
            sm.transition_to(VoiceState.PROCESSING)

    def test_transition_to_self_is_noop(self) -> None:
        """Verify transitioning to the same state does not modify history or error."""
        sm = VoiceStateMachine()
        sm.transition_to(VoiceState.IDLE)
        assert len(sm.history) == 0

    def test_listeners_notified(self) -> None:
        """Verify registered callbacks receive state changes."""
        sm = VoiceStateMachine()
        events: list[tuple[VoiceState, VoiceState, str]] = []

        sm.add_listener(lambda prev, target, reason: events.append((prev, target, reason)))

        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD, reason="wake_start")
        sm.transition_to(VoiceState.WAKE_DETECTED, reason="wake_heard")

        assert len(events) == 2
        assert events[0] == (VoiceState.IDLE, VoiceState.LISTENING_FOR_WAKE_WORD, "wake_start")
        assert events[1] == (VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.WAKE_DETECTED, "wake_heard")

    def test_force_state_overrides_prohibitions(self) -> None:
        """Verify force_state can recover to any state regardless of transition rules."""
        sm = VoiceStateMachine()
        sm.force_state(VoiceState.SPEAKING, reason="emergency_override")
        assert sm.current_state == VoiceState.SPEAKING
        assert "[FORCED]" in sm.history[0].reason

    def test_reset(self) -> None:
        """Verify reset returns state machine to clean IDLE state."""
        sm = VoiceStateMachine()
        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD)
        sm.transition_to(VoiceState.WAKE_DETECTED)
        sm.reset()
        assert sm.current_state == VoiceState.IDLE
        assert len(sm.history) == 0
