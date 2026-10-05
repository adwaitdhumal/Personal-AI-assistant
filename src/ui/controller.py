
"""Activation UI Controller.

Subscribes to VoiceStateMachine state transitions and drives
the ambient activation overlay through corresponding visual states.
"""

from __future__ import annotations

from typing import Optional

from src.config.logging import get_logger
from src.ui.activation_overlay import OverlayRendererProtocol
from src.ui.models import OverlayVisualState
from src.voice.service.state_machine import VoiceState

logger = get_logger("ui.controller")


class ActivationUIController:
    """Controller linking VoiceStateMachine events to Ambient Overlay animations.

    Keeps the voice logic and the UI rendering completely decoupled.
    """

    def __init__(
        self,
        overlay: OverlayRendererProtocol | None = None,
        enabled: bool = True,
    ) -> None:
        self._overlay = overlay
        self._enabled = enabled
        self._current_visual_state = OverlayVisualState.HIDDEN

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        if not value and self._overlay:
            self._overlay.set_state(OverlayVisualState.HIDDEN)

    @property
    def current_visual_state(self) -> OverlayVisualState:
        return self._current_visual_state

    @property
    def overlay(self) -> OverlayRendererProtocol | None:
        return self._overlay

    def set_origin(self, x: int, y: int) -> None:
        """Set screen origin coordinates (e.g. Addy button location)."""
        if self._overlay and hasattr(self._overlay, "set_origin"):
            self._overlay.set_origin(x, y)

    def activate(self, origin_x: Optional[int] = None, origin_y: Optional[int] = None) -> None:
        """Trigger activation sequence originating from a specified location."""
        if not self._enabled or not self._overlay:
            return
        if hasattr(self._overlay, "activate"):
            self._overlay.activate(origin_x, origin_y)
        else:
            self._overlay.set_state(OverlayVisualState.ACTIVATING)
        self._current_visual_state = OverlayVisualState.ACTIVATING

    def deactivate(self) -> None:
        """Trigger smooth deactivation contraction."""
        if not self._enabled or not self._overlay:
            return
        if hasattr(self._overlay, "deactivate"):
            self._overlay.deactivate()
        else:
            self._overlay.set_state(OverlayVisualState.HIDDEN)
        self._current_visual_state = OverlayVisualState.HIDDEN

    def start(self) -> None:
        """Start the overlay renderer."""
        if self._overlay:
            self._overlay.start()
            logger.info("activation_ui_controller_started")

    def stop(self) -> None:
        """Stop the overlay renderer."""
        if self._overlay:
            self._overlay.set_state(OverlayVisualState.HIDDEN)
            self._overlay.stop()
            logger.info("activation_ui_controller_stopped")

    def on_voice_state_changed(
        self,
        old_state: VoiceState,
        new_state: VoiceState,
        reason: str = "",
    ) -> None:
        """Listener callback invoked by VoiceStateMachine on state transitions.

        Maps the canonical voice assistant lifecycle state into the appropriate
        visual animation state for the ambient overlay.
        """
        if not self._enabled or not self._overlay:
            return

        target_visual_state = self._map_voice_state_to_visual(new_state)
        if target_visual_state != self._current_visual_state:
            self._current_visual_state = target_visual_state
            self._overlay.set_state(target_visual_state)
            logger.debug(
                "ui_visual_state_updated",
                voice_state=new_state.name,
                visual_state=target_visual_state.value,
                reason=reason,
            )

    @staticmethod
    def _map_voice_state_to_visual(voice_state: VoiceState) -> OverlayVisualState:
        """Map VoiceState to OverlayVisualState."""
        if voice_state in (
            VoiceState.IDLE,
            VoiceState.LISTENING_FOR_WAKE_WORD,
            VoiceState.STOPPING,
        ):
            return OverlayVisualState.HIDDEN
        elif voice_state == VoiceState.WAKE_DETECTED:
            return OverlayVisualState.ACTIVATING
        elif voice_state == VoiceState.LISTENING_FOR_COMMAND:
            return OverlayVisualState.LISTENING
        elif voice_state == VoiceState.PROCESSING:
            return OverlayVisualState.PROCESSING
        elif voice_state == VoiceState.SPEAKING:
            return OverlayVisualState.SPEAKING
        elif voice_state == VoiceState.ERROR:
            return OverlayVisualState.ERROR
        return OverlayVisualState.HIDDEN
