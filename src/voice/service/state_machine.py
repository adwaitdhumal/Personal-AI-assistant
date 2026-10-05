"""Explicit voice state machine for hands-free and push-to-talk voice interactions."""

from __future__ import annotations

import time
from enum import Enum
from typing import Callable

from pydantic import BaseModel, Field

from src.config.logging import get_logger
from src.voice.interfaces.exceptions import InvalidStateTransitionError, VoiceError

logger = get_logger("voice.state_machine")


class VoiceState(str, Enum):
    """Lifecycle states of the voice interface."""

    IDLE = "idle"
    LISTENING_FOR_WAKE_WORD = "listening_for_wake_word"
    WAKE_DETECTED = "wake_detected"
    LISTENING_FOR_COMMAND = "listening_for_command"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    STOPPING = "stopping"
    ERROR = "error"


class StateTransition(BaseModel):
    """Record of a state machine transition."""

    from_state: VoiceState
    to_state: VoiceState
    reason: str = ""
    timestamp: float = Field(default_factory=time.time)


ALLOWED_TRANSITIONS: dict[VoiceState, set[VoiceState]] = {
    VoiceState.IDLE: {
        VoiceState.LISTENING_FOR_WAKE_WORD,
        VoiceState.LISTENING_FOR_COMMAND,
        VoiceState.PROCESSING,
        VoiceState.STOPPING,
        VoiceState.ERROR,
    },
    VoiceState.LISTENING_FOR_WAKE_WORD: {
        VoiceState.WAKE_DETECTED,
        VoiceState.IDLE,
        VoiceState.STOPPING,
        VoiceState.ERROR,
    },
    VoiceState.WAKE_DETECTED: {
        VoiceState.LISTENING_FOR_COMMAND,
        VoiceState.PROCESSING,  # Supported for one-shot utterances
        VoiceState.IDLE,
        VoiceState.STOPPING,
        VoiceState.ERROR,
    },
    VoiceState.LISTENING_FOR_COMMAND: {
        VoiceState.PROCESSING,
        VoiceState.LISTENING_FOR_WAKE_WORD,
        VoiceState.IDLE,
        VoiceState.STOPPING,
        VoiceState.ERROR,
    },
    VoiceState.PROCESSING: {
        VoiceState.SPEAKING,
        VoiceState.LISTENING_FOR_WAKE_WORD,
        VoiceState.IDLE,
        VoiceState.STOPPING,
        VoiceState.ERROR,
    },
    VoiceState.SPEAKING: {
        VoiceState.LISTENING_FOR_WAKE_WORD,
        VoiceState.IDLE,
        VoiceState.STOPPING,
        VoiceState.ERROR,
    },
    VoiceState.STOPPING: {
        VoiceState.IDLE,
        VoiceState.ERROR,
    },
    VoiceState.ERROR: {
        VoiceState.IDLE,
        VoiceState.LISTENING_FOR_WAKE_WORD,
        VoiceState.STOPPING,
    },
}


class VoiceStateMachine:
    """Manages explicit, deterministic state transitions for the voice assistant.

    Provides transition validation, observability history, and callback hooks to prevent
    race conditions between microphone capture, STT, agent execution, and TTS playback.
    """

    def __init__(self, initial_state: VoiceState = VoiceState.IDLE) -> None:
        self._current_state = initial_state
        self._history: list[StateTransition] = []
        self._listeners: list[Callable[[VoiceState, VoiceState, str], None]] = []
        self._logger = get_logger("voice.state_machine")

    @property
    def current_state(self) -> VoiceState:
        """Current state of the machine."""
        return self._current_state

    @property
    def history(self) -> list[StateTransition]:
        """Chronological list of all recorded transitions."""
        return list(self._history)

    def is_state(self, *states: VoiceState) -> bool:
        """Check if current state matches any of the given states."""
        return self._current_state in states

    def add_listener(
        self,
        callback: Callable[[VoiceState, VoiceState, str], None],
    ) -> None:
        """Register a callback for state changes (from_state, to_state, reason)."""
        self._listeners.append(callback)

    def transition_to(self, target: VoiceState, reason: str = "") -> None:
        """Transition from current state to target state.

        Args:
            target: The destination VoiceState.
            reason: Optional explanation or trigger for the transition.

        Raises:
            InvalidStateTransitionError: If the transition is prohibited by policy.
        """
        if target == self._current_state:
            return

        allowed = ALLOWED_TRANSITIONS.get(self._current_state, set())
        if target not in allowed:
            err_msg = (
                f"Invalid voice state transition: '{self._current_state.value}' -> '{target.value}'. "
                f"Allowed target states: {[s.value for s in allowed]}."
            )
            self._logger.error("invalid_state_transition", error=err_msg, reason=reason)
            raise InvalidStateTransitionError(err_msg)

        prev = self._current_state
        self._current_state = target

        transition_record = StateTransition(
            from_state=prev,
            to_state=target,
            reason=reason,
            timestamp=time.time(),
        )
        self._history.append(transition_record)

        self._logger.debug(
            "state_transition",
            from_state=prev.value,
            to_state=target.value,
            reason=reason,
        )

        for listener in self._listeners:
            try:
                listener(prev, target, reason)
            except Exception as e:
                self._logger.warning("state_listener_failed", error=str(e))

    def force_state(self, target: VoiceState, reason: str = "") -> None:
        """Forcefully update the state (for emergency cleanup or error recovery)."""
        prev = self._current_state
        self._current_state = target
        transition_record = StateTransition(
            from_state=prev,
            to_state=target,
            reason=f"[FORCED] {reason}",
            timestamp=time.time(),
        )
        self._history.append(transition_record)
        self._logger.warning(
            "forced_state_transition",
            from_state=prev.value,
            to_state=target.value,
            reason=reason,
        )
        for listener in self._listeners:
            try:
                listener(prev, target, reason)
            except Exception:
                pass

    def reset(self) -> None:
        """Reset state machine to IDLE and clear history."""
        self._current_state = VoiceState.IDLE
        self._history.clear()


__all__ = [
    "ALLOWED_TRANSITIONS",
    "InvalidStateTransitionError",
    "StateTransition",
    "VoiceState",
    "VoiceStateMachine",
]

