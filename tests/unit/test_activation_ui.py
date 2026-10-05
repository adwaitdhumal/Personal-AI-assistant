"""Unit tests for the M6.2 Addy Ambient Activation UI components."""

from __future__ import annotations

from unittest.mock import MagicMock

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

    def set_state(self, state: OverlayVisualState) -> None:
        self.state = state
        self.state_history.append(state)


class TestOverlayModels:
    """Tests for UI models and configuration."""

    def test_visual_state_enum_values(self) -> None:
        assert OverlayVisualState.HIDDEN.value == "hidden"
        assert OverlayVisualState.ACTIVATING.value == "activating"
        assert OverlayVisualState.LISTENING.value == "listening"
        assert OverlayVisualState.PROCESSING.value == "processing"
        assert OverlayVisualState.SPEAKING.value == "speaking"
        assert OverlayVisualState.ERROR.value == "error"

    def test_default_config_values(self) -> None:
        cfg = OverlayConfig()
        assert cfg.max_edge_width == 22
        assert cfg.min_edge_width == 8
        assert cfg.target_fps == 30
        assert cfg.color_primary == "#00d2ff"
        assert cfg.color_secondary == "#9b51e0"
        assert cfg.transparency_key == "#010101"
        assert cfg.headless is False

    def test_custom_config_values(self) -> None:
        cfg = OverlayConfig(max_edge_width=30, target_fps=60, headless=True)
        assert cfg.max_edge_width == 30
        assert cfg.target_fps == 60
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

    def test_integration_with_voice_state_machine(self) -> None:
        """Verify VoiceStateMachine listener seamlessly drives ActivationUIController."""
        mock_renderer = MockOverlayRenderer()
        controller = ActivationUIController(overlay=mock_renderer)
        sm = VoiceStateMachine()
        sm.add_listener(controller.on_voice_state_changed)

        # Simulate voice lifecycle transitions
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

        overlay.activate(origin_x=100, origin_y=200)
        assert overlay.current_state == OverlayVisualState.ACTIVATING
        assert overlay.is_visible is True
        assert overlay._origin_x == 100
        assert overlay._origin_y == 200

        overlay.deactivate()
        assert overlay.current_state == OverlayVisualState.DEACTIVATING

        overlay.stop()

    def test_track_geometry_calculation(self) -> None:
        """Verify smooth rounded perimeter track geometry and tangent coordinates."""
        overlay = AmbientActivationOverlay(config=OverlayConfig(headless=True))
        overlay._calc_w = 512
        overlay._calc_h = 288
        overlay._init_track_geometry()

        assert overlay._total_track > 0
        assert overlay._len_top > 0
        assert overlay._len_right > 0

        # Point on top straight
        x, y, tx, ty = overlay._get_track_point_and_tangent(10.0)
        assert y == overlay._d_inward
        assert tx == 1.0 and ty == 0.0

        # Point on right straight
        s_right = overlay._len_top + overlay._len_corner + 10.0
        x_r, y_r, tx_r, ty_r = overlay._get_track_point_and_tangent(s_right)
        assert x_r == overlay._calc_w - overlay._d_inward
        assert tx_r == 0.0 and ty_r == 1.0


class TestActivationUIControllerExtended:
    """Extended controller tests for origin and manual trigger methods."""

    def test_controller_origin_handling(self) -> None:
        mock_renderer = MagicMock()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.set_origin(500, 600)
        mock_renderer.set_origin.assert_called_once_with(500, 600)

    def test_controller_activate_deactivate(self) -> None:
        mock_renderer = MagicMock()
        controller = ActivationUIController(overlay=mock_renderer)

        controller.activate(origin_x=300, origin_y=400)
        mock_renderer.activate.assert_called_once_with(300, 400)
        assert controller.current_visual_state == OverlayVisualState.ACTIVATING

        controller.deactivate()
        mock_renderer.deactivate.assert_called_once()
        assert controller.current_visual_state == OverlayVisualState.HIDDEN

