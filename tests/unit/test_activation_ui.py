"""Unit tests for the M6.2 Addy Ambient Activation UI components."""

from __future__ import annotations

import pytest

from src.ui.activation_overlay import (
    AmbientActivationOverlay,
    OverlayRendererProtocol,
)
from src.ui.controller import ActivationUIController
from src.ui.models import OverlayConfig, OverlayVisualState
from src.voice.service.state_machine import VoiceState, VoiceStateMachine


class MockOverlayRenderer:
    """Mock overlay renderer for testing UI controller logic without GUI threads."""

    def __init__(self) -> None:
        self.state = OverlayVisualState.HIDDEN
        self.started = False
        self.stopped = False
        self.state_history: list[OverlayVisualState] = []
        self.last_origin: tuple[int | None, int | None] = (None, None)

    @property
    def current_state(self) -> OverlayVisualState:
        return self.state

    @property
    def is_visible(self) -> bool:
        return self.state != OverlayVisualState.HIDDEN

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def set_state(
        self,
        state: OverlayVisualState,
        origin_x: int | None = None,
        origin_y: int | None = None,
    ) -> None:
        self.state = state
        self.state_history.append(state)
        self.last_origin = (origin_x, origin_y)

    def activate(self, origin_x: int | None = None, origin_y: int | None = None) -> None:
        self.set_state(OverlayVisualState.ACTIVATING, origin_x=origin_x, origin_y=origin_y)

    def deactivate(self) -> None:
        self.set_state(OverlayVisualState.DEACTIVATING)


class TestOverlayModels:
    """Tests for UI models and configuration."""

    def test_visual_state_enum_values(self) -> None:
        assert OverlayVisualState.HIDDEN.value == "hidden"
        assert OverlayVisualState.ACTIVATING.value == "activating"
        assert OverlayVisualState.LISTENING.value == "listening"
        assert OverlayVisualState.PROCESSING.value == "processing"
        assert OverlayVisualState.SPEAKING.value == "speaking"
        assert OverlayVisualState.DEACTIVATING.value == "deactivating"
        assert OverlayVisualState.ERROR.value == "error"

    def test_default_config_values(self) -> None:
        cfg = OverlayConfig()
        assert cfg.glow_depth == 90
        assert cfg.target_fps == 30
        assert cfg.color_violet == "#7B2CBF"
        assert cfg.color_cyan == "#00F5D4"
        assert cfg.headless is False

    def test_custom_config_values(self) -> None:
        cfg = OverlayConfig(
            glow_depth=120,
            target_fps=60,
            origin_x=1200,
            origin_y=750,
            headless=True,
        )
        assert cfg.glow_depth == 120
        assert cfg.target_fps == 60
        assert cfg.origin_x == 1200
        assert cfg.origin_y == 750
        assert cfg.headless is True


class TestActivationUIController:
    """Tests for ActivationUIController mapping VoiceState to overlay visual states."""

    def test_initial_state(self) -> None:
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        assert controller.enabled is True
        assert controller.current_visual_state == OverlayVisualState.HIDDEN
        assert controller.overlay is mock_renderer

    def test_voice_state_mapping(self) -> None:
        """Verify full mapping between VoiceState and OverlayVisualState."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        # 1. IDLE / LISTENING_FOR_WAKE_WORD -> HIDDEN
        controller.on_voice_state_changed(VoiceState.IDLE, VoiceState.IDLE)
        assert controller.current_visual_state == OverlayVisualState.HIDDEN
        assert mock_renderer.state == OverlayVisualState.HIDDEN

        controller.on_voice_state_changed(VoiceState.IDLE, VoiceState.LISTENING_FOR_WAKE_WORD)
        assert controller.current_visual_state == OverlayVisualState.HIDDEN
        assert mock_renderer.state == OverlayVisualState.HIDDEN

        # 2. WAKE_DETECTED -> ACTIVATING
        controller.on_voice_state_changed(VoiceState.LISTENING_FOR_WAKE_WORD, VoiceState.WAKE_DETECTED)
        assert controller.current_visual_state == OverlayVisualState.ACTIVATING
        assert mock_renderer.state == OverlayVisualState.ACTIVATING

        # 3. LISTENING_FOR_COMMAND -> LISTENING
        controller.on_voice_state_changed(VoiceState.WAKE_DETECTED, VoiceState.LISTENING_FOR_COMMAND)
        assert controller.current_visual_state == OverlayVisualState.LISTENING
        assert mock_renderer.state == OverlayVisualState.LISTENING

        # 4. PROCESSING -> PROCESSING
        controller.on_voice_state_changed(VoiceState.LISTENING_FOR_COMMAND, VoiceState.PROCESSING)
        assert controller.current_visual_state == OverlayVisualState.PROCESSING
        assert mock_renderer.state == OverlayVisualState.PROCESSING

        # 5. SPEAKING -> SPEAKING
        controller.on_voice_state_changed(VoiceState.PROCESSING, VoiceState.SPEAKING)
        assert controller.current_visual_state == OverlayVisualState.SPEAKING
        assert mock_renderer.state == OverlayVisualState.SPEAKING

        # 6. Back to IDLE -> HIDDEN
        controller.on_voice_state_changed(VoiceState.SPEAKING, VoiceState.IDLE)
        assert controller.current_visual_state == OverlayVisualState.HIDDEN
        assert mock_renderer.state == OverlayVisualState.HIDDEN

    def test_error_state_mapping(self) -> None:
        """Verify ERROR maps to OverlayVisualState.ERROR."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.on_voice_state_changed(VoiceState.PROCESSING, VoiceState.ERROR)
        assert controller.current_visual_state == OverlayVisualState.ERROR
        assert mock_renderer.state == OverlayVisualState.ERROR

    def test_stopping_maps_to_hidden(self) -> None:
        """Verify STOPPING hides the overlay."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.on_voice_state_changed(VoiceState.IDLE, VoiceState.STOPPING)
        assert controller.current_visual_state == OverlayVisualState.HIDDEN
        assert mock_renderer.state == OverlayVisualState.HIDDEN

    def test_disabled_controller_ignores_state_changes(self) -> None:
        """Verify disabled controller does not emit state changes."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer, enabled=False)

        controller.on_voice_state_changed(VoiceState.IDLE, VoiceState.WAKE_DETECTED)
        assert controller.current_visual_state == OverlayVisualState.HIDDEN
        assert mock_renderer.state == OverlayVisualState.HIDDEN
        assert len(mock_renderer.state_history) == 0

    def test_disabling_hides_visible_overlay(self) -> None:
        """Verify setting enabled=False forces overlay to HIDDEN."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.on_voice_state_changed(VoiceState.IDLE, VoiceState.WAKE_DETECTED)
        assert mock_renderer.state == OverlayVisualState.ACTIVATING

        controller.enabled = False
        assert mock_renderer.state == OverlayVisualState.HIDDEN

    def test_start_and_stop_lifecycle(self) -> None:
        """Verify start and stop propagate to renderer."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.start()
        assert mock_renderer.started is True

        controller.stop()
        assert mock_renderer.stopped is True
        assert mock_renderer.state == OverlayVisualState.HIDDEN

    def test_controller_origin_handling(self) -> None:
        """Verify origin coordinates propagate to overlay on activation."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer, origin_x=800, origin_y=600)

        assert controller.origin == (800, 600)
        controller.on_voice_state_changed(VoiceState.IDLE, VoiceState.WAKE_DETECTED)
        assert mock_renderer.last_origin == (800, 600)

        controller.set_origin(1100, 750)
        assert controller.origin == (1100, 750)

    def test_controller_activate_deactivate(self) -> None:
        """Verify direct activate and deactivate calls."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.activate(origin_x=500, origin_y=400)
        assert controller.current_visual_state == OverlayVisualState.ACTIVATING
        assert mock_renderer.state == OverlayVisualState.ACTIVATING
        assert mock_renderer.last_origin == (500, 400)

        controller.deactivate()
        assert controller.current_visual_state == OverlayVisualState.DEACTIVATING
        assert mock_renderer.state == OverlayVisualState.DEACTIVATING

    def test_integration_with_voice_state_machine(self) -> None:
        """Verify VoiceStateMachine listener seamlessly drives ActivationUIController."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)
        sm = VoiceStateMachine()
        sm.add_listener(controller.on_voice_state_changed)

        sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD)
        assert mock_renderer.state == OverlayVisualState.HIDDEN

        sm.transition_to(VoiceState.WAKE_DETECTED)
        assert mock_renderer.state == OverlayVisualState.ACTIVATING

        sm.transition_to(VoiceState.LISTENING_FOR_COMMAND)
        assert mock_renderer.state == OverlayVisualState.LISTENING

        sm.transition_to(VoiceState.PROCESSING)
        assert mock_renderer.state == OverlayVisualState.PROCESSING

        sm.transition_to(VoiceState.SPEAKING)
        assert mock_renderer.state == OverlayVisualState.SPEAKING

        sm.transition_to(VoiceState.IDLE)
        assert mock_renderer.state == OverlayVisualState.HIDDEN


class TestAmbientActivationOverlayHeadless:
    """Tests for AmbientActivationOverlay in headless mode (CI/unit testing)."""

    def test_conforms_to_protocol(self) -> None:
        overlay = AmbientActivationOverlay(config=OverlayConfig(headless=True))
        assert isinstance(overlay, OverlayRendererProtocol)

    def test_headless_lifecycle_and_state(self) -> None:
        overlay = AmbientActivationOverlay(config=OverlayConfig(headless=True))
        overlay.start()

        assert overlay.current_state == OverlayVisualState.HIDDEN
        assert overlay.is_visible is False

        overlay.set_state(OverlayVisualState.ACTIVATING)
        assert overlay.current_state == OverlayVisualState.ACTIVATING
        assert overlay.is_visible is True

        overlay.set_state(OverlayVisualState.LISTENING)
        assert overlay.current_state == OverlayVisualState.LISTENING
        assert overlay.is_visible is True

        overlay.set_state(OverlayVisualState.DEACTIVATING)
        assert overlay.current_state == OverlayVisualState.DEACTIVATING
        assert overlay.is_visible is True

        overlay.set_state(OverlayVisualState.HIDDEN)
        assert overlay.current_state == OverlayVisualState.HIDDEN
        assert overlay.is_visible is False

        overlay.stop()
        assert overlay.current_state == OverlayVisualState.HIDDEN
        assert overlay.is_visible is False

    def test_headless_activate_and_deactivate(self) -> None:
        overlay = AmbientActivationOverlay(config=OverlayConfig(headless=True))
        overlay.start()

        overlay.activate(origin_x=1200, origin_y=800)
        assert overlay.current_state == OverlayVisualState.ACTIVATING
        assert overlay.origin == (1200, 800)
        assert overlay.is_visible is True

        overlay.deactivate()
        assert overlay.current_state == OverlayVisualState.DEACTIVATING
        assert overlay.is_visible is True

        overlay.stop()
        assert overlay.is_visible is False

    def test_palette_lut_generation(self) -> None:
        """Verify palette LUT builds correct 1024-entry BGR array."""
        hex_colors = ["#7B2CBF", "#9D4EDD", "#3A86FF", "#00F5D4"]
        lut = AmbientActivationOverlay._build_palette_lut(hex_colors, n_samples=512)
        assert lut.shape == (512, 3)
        # All color values within [0, 255]
        assert (lut >= 0.0).all()
        assert (lut <= 255.0).all()
