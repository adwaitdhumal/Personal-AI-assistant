"""Unit tests for the M10 Desktop Application subsystem."""

from __future__ import annotations

import asyncio
import datetime
import os
import sys
import tkinter as tk
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

if sys.platform == "win32":
    for _lib_var in ("TCL_LIBRARY", "TK_LIBRARY"):
        if _lib_var in os.environ:
            os.environ[_lib_var] = os.environ[_lib_var].replace("\\", "/")

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.settings import AppSettings
from src.memory.models import Memory, MemoryCategory, MemorySource
from src.planning.models import Plan, PlanResult, PlanStatus, PlanStep, StepStatus
from src.ui.desktop.app import DesktopApp
from src.ui.desktop.async_bridge import AsyncBridge
from src.ui.desktop.components.activity_bar import ActivityBar
from src.ui.desktop.components.chat_bubble import ChatMessageWidget
from src.ui.desktop.components.planning_view import PlanningProgressWidget
from src.ui.desktop.components.voice_indicator import VoiceIndicatorWidget
from src.ui.desktop.dialogs.memory_dialog import MemoryDialog
from src.ui.desktop.dialogs.permission_dialog import PermissionDialog, format_action_description
from src.ui.desktop.dialogs.settings_dialog import SettingsDialog
from src.ui.desktop.errors import format_user_error
from src.ui.desktop.main_window import MainWindow
from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_MAIN,
    STATUS_ERROR,
    STATUS_IDLE,
    STATUS_LISTENING,
    STATUS_PROCESSING,
    STATUS_SPEAKING,
)
from src.ui.desktop.tray import SystemTrayManager, create_default_tray_image
from src.voice.service.state_machine import VoiceState, VoiceStateMachine
from src.voice.service.voice_assistant import VoiceAssistant


@pytest.fixture
def tk_root():
    """Create a headless Tk root for widget testing."""
    root = tk.Tk()
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass


class TestThemeAndErrors:
    """Tests for visual theme and centralized error translation."""

    def test_theme_constants(self) -> None:
        assert BG_MAIN.startswith("#")
        assert ACCENT_PRIMARY.startswith("#")

    def test_error_formatting(self) -> None:
        assert "permission was denied" in format_user_error(PermissionError("permission denied"))
        assert "sensitive information" in format_user_error("secret detected in input")
        assert "API key in Settings" in format_user_error("Invalid API key provided")
        assert "microphone" in format_user_error("Failed to access audio device")
        assert "transcribe" in format_user_error("speech-to-text failed")
        assert "Screen analysis" in format_user_error("vision provider unavailable")
        assert "circular dependency" in format_user_error("circular dependency detected")
        assert "timed out" in format_user_error(asyncio.TimeoutError())
        assert format_user_error(None) == "An unexpected error occurred. Please try again."


class TestAsyncBridge:
    """Tests for thread-safe asynchronous execution."""

    def test_bridge_lifecycle_and_execution(self) -> None:
        bridge = AsyncBridge()
        assert not bridge.is_running

        bridge.start()
        assert bridge.is_running
        assert bridge.loop is not None

        result_box = []
        done_event = asyncio.Event()

        async def _sample_coro() -> str:
            return "sample_output"

        def _on_success(res: str) -> None:
            result_box.append(res)

        bridge.run_coroutine(_sample_coro(), on_success=_on_success)

        # Allow worker thread to execute
        import time
        time.sleep(0.1)

        assert result_box == ["sample_output"]
        bridge.stop()
        assert not bridge.is_running

    def test_bridge_error_handling(self) -> None:
        bridge = AsyncBridge()
        bridge.start()

        error_box = []

        async def _failing_coro():
            raise ValueError("Intentional async failure")

        def _on_error(exc: BaseException) -> None:
            error_box.append(exc)

        bridge.run_coroutine(_failing_coro(), on_error=_on_error)

        import time
        time.sleep(0.1)

        assert len(error_box) == 1
        assert isinstance(error_box[0], ValueError)
        bridge.stop()


class TestSystemTrayManager:
    """Tests for system tray integration."""

    def test_tray_icon_generation(self) -> None:
        img_idle = create_default_tray_image(size=32, is_listening=False)
        assert img_idle.size == (32, 32)

        img_listening = create_default_tray_image(size=32, is_listening=True)
        assert img_listening.size == (32, 32)

    def test_tray_manager_headless(self) -> None:
        on_open = MagicMock()
        on_toggle = MagicMock()
        on_settings = MagicMock()
        on_quit = MagicMock()

        tray = SystemTrayManager(
            on_open=on_open,
            on_toggle_voice=on_toggle,
            on_settings=on_settings,
            on_quit=on_quit,
            headless=True,
        )

        tray.start()
        tray.set_listening_state(True)
        tray.set_listening_state(False)

        # Direct callback triggers
        tray._handle_open()
        on_open.assert_called_once()

        tray._handle_toggle_voice()
        on_toggle.assert_called_once()

        tray._handle_settings()
        on_settings.assert_called_once()

        tray._handle_quit()
        on_quit.assert_called_once()

        tray.stop()
        assert not tray.is_running


class TestWidgets:
    """Tests for reusable visual components."""

    def test_voice_indicator_widget(self, tk_root) -> None:
        indicator = VoiceIndicatorWidget(tk_root)
        assert indicator.current_state == VoiceState.IDLE

        indicator.set_state(VoiceState.LISTENING_FOR_COMMAND)
        assert indicator.current_state == VoiceState.LISTENING_FOR_COMMAND

        indicator.set_state(VoiceState.PROCESSING)
        assert indicator.current_state == VoiceState.PROCESSING

        indicator.set_state(VoiceState.ERROR)
        assert indicator.current_state == VoiceState.ERROR

    def test_activity_bar_widget(self, tk_root) -> None:
        bar = ActivityBar(tk_root)
        assert not bar.is_active

        bar.show_activity("Searching the web…")
        assert bar.is_active

        bar.clear()
        assert not bar.is_active

    def test_chat_bubble_widget(self, tk_root) -> None:
        bubble = ChatMessageWidget(tk_root, sender="user", initial_text="Hello")
        assert bubble.content == "Hello"

        bubble_asst = ChatMessageWidget(tk_root, sender="assistant", initial_text="Hi")
        bubble_asst.append_text(" there!")
        assert bubble_asst.content == "Hi there!"

        bubble_err = ChatMessageWidget(tk_root, sender="error", initial_text="Error message")
        assert bubble_err.content == "Error message"

    def test_planning_progress_widget(self, tk_root) -> None:
        on_cancel = MagicMock()
        widget = PlanningProgressWidget(tk_root, on_cancel=on_cancel)

        plan = Plan(
            objective="Multi-step test",
            steps=[
                PlanStep(step_id="s1", description="Step 1", tool_name="tool_1"),
                PlanStep(step_id="s2", description="Step 2", tool_name="tool_2", dependencies=["s1"]),
            ],
        )

        widget.show_plan(plan)
        widget.update_step_status("s1", StepStatus.RUNNING)
        widget.update_step_status("s1", StepStatus.COMPLETED)

        widget._handle_cancel()
        on_cancel.assert_called_once()

        widget.dismiss()


class TestDialogs:
    """Tests for dialog windows."""

    def test_format_action_description(self) -> None:
        assert "40%" in format_action_description("manage_volume", {"action": "set", "level": 40})
        assert "Remember note" in format_action_description("remember", {"key": "pref", "content": "text"})
        assert "CLEAR ALL" in format_action_description("clear_memory", {})
        assert "screen display" in format_action_description("screen_vision", {"instruction": "find button"})

    def test_permission_dialog_approval(self, tk_root) -> None:
        on_decision = MagicMock()
        dialog = PermissionDialog(
            parent=tk_root,
            tool_name="manage_volume",
            arguments={"action": "set", "level": 40},
            on_decision=on_decision,
        )

        dialog._handle_allow()
        on_decision.assert_called_once_with(True)

    def test_permission_dialog_denial(self, tk_root) -> None:
        on_decision = MagicMock()
        dialog = PermissionDialog(
            parent=tk_root,
            tool_name="clear_memory",
            arguments={},
            on_decision=on_decision,
        )

        dialog._handle_cancel()
        on_decision.assert_called_once_with(False)

    def test_memory_dialog(self, tk_root) -> None:
        mem = Memory(
            id="mem_1",
            category=MemoryCategory.PREFERENCE,
            key="test_key",
            content="Concise responses preferred",
            source=MemorySource.USER_EXPLICIT,
        )

        mock_service = MagicMock()
        mock_service.list_memories = AsyncMock(return_value=[mem])
        mock_service.search_memories = AsyncMock(return_value=[])
        mock_service.delete_memory = AsyncMock(return_value=True)

        dialog = MemoryDialog(
            parent=tk_root,
            memory_service=mock_service,
        )
        assert dialog is not None
        dialog.destroy()

    def test_settings_dialog_validation(self, tk_root) -> None:
        settings = AppSettings()
        mock_on_saved = MagicMock()
        dialog = SettingsDialog(parent=tk_root, settings=settings, on_saved=mock_on_saved)

        # Valid setting
        dialog._vars["planning_max_steps"].set("5")
        dialog._vars["planning_timeout_seconds"].set("60")
        dialog._vars["wake_word_sensitivity"].set("0.5")

        with patch("tkinter.messagebox.showinfo"):
            dialog._handle_save()

        mock_on_saved.assert_called_once()


class TestMainWindowAndApp:
    """Tests for MainWindow and DesktopApp coordination."""

    def test_main_window_headless(self) -> None:
        on_send = MagicMock()
        window = MainWindow(on_send_message=on_send, headless=True)

        window.entry.insert(0, "Test prompt")
        window._handle_send()
        on_send.assert_called_once_with("Test prompt")

        window.set_voice_state(VoiceState.LISTENING_FOR_COMMAND)
        assert window._is_voice_listening

        window.add_message("assistant", "Response text")
        window.start_streaming_message()
        window.stream_token("Chunk 1")
        window.finish_streaming()

        window.destroy()

    def test_desktop_app_lifecycle(self) -> None:
        settings = AppSettings()
        mock_orchestrator = MagicMock(spec=AgentOrchestrator)
        mock_sm = VoiceStateMachine()
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.state_machine = mock_sm
        mock_voice.state = VoiceState.IDLE
        mock_voice.wake_detector = None

        app = DesktopApp(
            settings=settings,
            orchestrator=mock_orchestrator,
            voice_assistant=mock_voice,
            headless=True,
        )

        app.start()
        assert app.is_running
        assert app.window is not None

        # Voice state propagation
        mock_sm.transition_to(VoiceState.LISTENING_FOR_COMMAND, reason="test")

        # Window visibility
        app.hide_window()
        app.show_window()

        # Shutdown
        app.shutdown()
        assert not app.is_running

    def test_desktop_app_tray_first_startup_withdraws_window(self) -> None:
        """Verify that start_minimized=True withdraws MainWindow on launch."""
        settings = AppSettings(start_minimized=True)
        app = DesktopApp(
            settings=settings,
            headless=True,
        )
        app.start()
        assert app.is_running
        assert app.window is not None
        assert app.window.state() == "withdrawn"
        assert app.window.winfo_exists()

        app.shutdown()
        assert not app.is_running

    def test_desktop_app_visible_startup(self) -> None:
        """Verify that start_minimized=False leaves MainWindow in normal visible state."""
        settings = AppSettings(start_minimized=False)
        app = DesktopApp(
            settings=settings,
            headless=True,
        )
        app.start()
        assert app.is_running
        assert app.window is not None
        assert app.window.state() == "normal"

        app.shutdown()

    def test_desktop_app_auto_starts_hands_free_when_configured(self) -> None:
        """Verify hands-free listening automatically starts in tray-first mode."""
        settings = AppSettings(start_minimized=True)
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = MagicMock()
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        # Mock run_hands_free as an async generator that waits on stop_event and exits cleanly
        async def _mock_run_hands_free(stop_event=None, **kwargs):
            try:
                if stop_event:
                    await stop_event.wait()
            except asyncio.CancelledError:
                pass
            if False:
                yield

        mock_voice.run_hands_free = _mock_run_hands_free

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        assert app.is_running
        assert app.is_hands_free_running
        assert app._hands_free_task is not None

        # Duplicate start does not replace or spawn second task
        initial_task = app._hands_free_task
        app.start_hands_free_listening()
        assert app._hands_free_task is initial_task

        import time
        time.sleep(0.05)
        app.shutdown()
        assert not app.is_hands_free_running

    def test_desktop_app_auto_starts_hands_free_with_visible_window(self) -> None:
        """Verify hands-free listening automatically starts when start_minimized=False (--show)."""
        settings = AppSettings(start_minimized=False, wake_word={"enabled": True})
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = MagicMock()
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        async def _mock_run_hands_free(stop_event=None, **kwargs):
            try:
                if stop_event:
                    await stop_event.wait()
            except asyncio.CancelledError:
                pass
            if False:
                yield

        mock_voice.run_hands_free = _mock_run_hands_free

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        assert app.is_running
        assert app.window.state() == "normal"
        assert app.is_hands_free_running
        assert app._hands_free_task is not None

        import time
        time.sleep(0.05)
        app.shutdown()
        assert not app.is_hands_free_running

    def test_desktop_app_auto_starts_hands_free_with_minimized_window(self) -> None:
        """Verify hands-free listening automatically starts when start_minimized=True."""
        settings = AppSettings(start_minimized=True, wake_word={"enabled": True})
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = MagicMock()
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        async def _mock_run_hands_free(stop_event=None, **kwargs):
            try:
                if stop_event:
                    await stop_event.wait()
            except asyncio.CancelledError:
                pass
            if False:
                yield

        mock_voice.run_hands_free = _mock_run_hands_free

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        assert app.is_running
        assert app.window.state() == "withdrawn"
        assert app.is_hands_free_running
        assert app._hands_free_task is not None

        import time
        time.sleep(0.05)
        app.shutdown()
        assert not app.is_hands_free_running

    def test_desktop_app_disabled_wake_word_prevents_auto_start(self) -> None:
        """Verify disabled wake-word configuration prevents hands-free listening from starting."""
        settings = AppSettings(start_minimized=False, wake_word={"enabled": False})
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = MagicMock()
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        assert app.is_running
        assert not app.is_hands_free_running
        assert app._hands_free_task is None

        app.shutdown()

    def test_desktop_app_startup_failure_handling_and_duplicate_prevention(self) -> None:
        """Verify detector unreadiness or task exceptions do not crash startup, and duplicate starts are prevented."""
        settings = AppSettings(start_minimized=False, wake_word={"enabled": True})
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_detector = MagicMock()
        mock_detector.is_available = False  # Unavailable engine
        mock_voice.wake_detector = mock_detector
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        assert app.is_running
        assert not app.is_hands_free_running

        # Now test when start_hands_free_listening throws exception during task creation
        mock_detector.is_available = True
        with patch.object(app, "start_hands_free_listening", side_effect=RuntimeError("AsyncBridge loop stopped")):
            # Should catch and log warning without raising
            app._safe_auto_start_hands_free()
            assert not app.is_hands_free_running

        app.shutdown()

    def test_desktop_app_graceful_startup_when_detector_missing_or_fails(self) -> None:
        """Verify app starts cleanly in tray without crash when wake detector is absent or fails."""
        settings = AppSettings(start_minimized=True)
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = None  # No detector available
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        assert app.is_running
        assert not app.is_hands_free_running
        assert app.window.state() == "withdrawn"

        app.shutdown()

    def test_desktop_app_tray_status_synchronization(self) -> None:
        """Verify tray status reflects actual listening state."""
        settings = AppSettings(start_minimized=True)
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_sm = VoiceStateMachine()
        mock_voice.state_machine = mock_sm
        mock_voice.wake_detector = None

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()

        # Initially idle: not listening
        assert app.tray_manager is not None
        assert not app.tray_manager._is_listening

        # Passive wake-word listening -> tray is listening
        mock_sm.transition_to(VoiceState.LISTENING_FOR_WAKE_WORD, reason="passive_start")
        assert app.tray_manager._is_listening

        # Wake detected -> tray is listening
        mock_sm.transition_to(VoiceState.WAKE_DETECTED, reason="wake_detected")
        assert app.tray_manager._is_listening

        # Listening for command -> tray is listening
        mock_sm.transition_to(VoiceState.LISTENING_FOR_COMMAND, reason="record_cmd")
        assert app.tray_manager._is_listening

        # Processing -> not listening for audio
        mock_sm.transition_to(VoiceState.PROCESSING, reason="llm_thinking")
        assert not app.tray_manager._is_listening

        # Speaking -> not listening
        mock_sm.transition_to(VoiceState.SPEAKING, reason="tts_speaking")
        assert not app.tray_manager._is_listening

        # Return to idle -> not listening
        mock_sm.transition_to(VoiceState.IDLE, reason="completed")
        assert not app.tray_manager._is_listening

        app.shutdown()

    def test_desktop_app_tray_toggle_controls_hands_free(self) -> None:
        """Verify tray voice toggle stops and resumes background listening cleanly."""
        settings = AppSettings(start_minimized=True)
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = MagicMock()
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        async def _mock_run(stop_event=None, **kwargs):
            try:
                if stop_event:
                    await stop_event.wait()
            except asyncio.CancelledError:
                pass
            if False:
                yield

        mock_voice.run_hands_free = _mock_run

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        import time
        time.sleep(0.05)
        assert app.is_hands_free_running

        # 1. User toggles voice from tray -> stops hands-free
        app.handle_tray_voice_toggle()
        assert not app.is_hands_free_running
        assert app._hands_free_user_disabled is True

        # 2. User toggles voice from tray again -> resumes hands-free
        app.handle_tray_voice_toggle()
        assert app.is_hands_free_running
        assert app._hands_free_user_disabled is False

        import time
        time.sleep(0.05)
        app.shutdown()

    def test_desktop_app_permission_dialog_restores_window(self) -> None:
        """Verify prompt_permission restores the window so permission dialogs are visible."""
        settings = AppSettings(start_minimized=True)
        app = DesktopApp(
            settings=settings,
            headless=True,
        )
        app.start()
        assert app.window.state() == "withdrawn"

        with patch.object(app, "_show_window_tk", wraps=app._show_window_tk) as mock_show:
            with patch("src.ui.desktop.app.PermissionDialog") as mock_dialog:
                def _fake_dialog(*args, **kwargs):
                    future = kwargs.get("future")
                    if future and not future.done():
                        future.set_result(True)

                mock_dialog.side_effect = _fake_dialog

                async def _run():
                    return await app.prompt_permission("test_tool", {"arg": "val"})

                fut = app.async_bridge.run_coroutine(_run())
                import time
                for _ in range(20):
                    time.sleep(0.05)
                    app.async_bridge.drain_ui_queue()
                    if mock_show.called:
                        break

                assert mock_show.called
                assert app.window.state() == "normal"
                if fut:
                    fut.result(timeout=2.0)
                app.async_bridge.drain_ui_queue()

        app.shutdown()

    def test_desktop_app_open_settings_dialog_dispatches_to_ui(self) -> None:
        """Verify open_settings_dialog routes dialog creation through AsyncBridge.call_on_ui."""
        settings = AppSettings()
        app = DesktopApp(
            settings=settings,
            headless=True,
        )
        app.start()

        with patch.object(app.async_bridge, "call_on_ui") as mock_call_on_ui:
            # 1. Trigger via app method (also invoked by tray on_settings callback)
            app.open_settings_dialog()
            mock_call_on_ui.assert_called_once_with(app._open_settings_dialog_tk)

        # 2. Verify _open_settings_dialog_tk instantiates SettingsDialog on the UI thread
        with patch("src.ui.desktop.app.SettingsDialog") as mock_dialog:
            app._open_settings_dialog_tk()
            mock_dialog.assert_called_once_with(
                parent=app.window,
                settings=app.settings,
                on_saved=app.apply_updated_settings,
            )

        app.shutdown()

    def test_desktop_app_voice_unconfigured_stt_displays_clear_diagnostic(self) -> None:
        """Verify unconfigured STT provider records clear diagnostic surfaced to user on mic toggle."""
        settings = AppSettings(stt={"provider": ""})
        mock_orchestrator = MagicMock(spec=AgentOrchestrator)

        app = DesktopApp(
            settings=settings,
            orchestrator=mock_orchestrator,
            voice_assistant=None,
            headless=True,
        )
        app.initialize_services()
        app.start()

        assert app.voice_assistant is None
        assert app._voice_init_error is not None
        assert "STT" in app._voice_init_error

        # Toggle mic shows actionable message instead of generic "not configured"
        with patch.object(app.window, "show_error") as mock_error:
            app.handle_mic_toggle()
            mock_error.assert_called_once()
            call_arg = mock_error.call_args[0][0]
            assert "Voice assistant unavailable" in call_arg
            assert "STT" in call_arg

        app.shutdown()

    def test_desktop_app_preserves_text_chat_when_voice_fails(self) -> None:
        """Verify text-only chat continues functioning when voice initialization fails."""
        settings = AppSettings(stt={"provider": ""})
        mock_orchestrator = MagicMock(spec=AgentOrchestrator)
        mock_orchestrator.handle_message_stream.return_value = (c for c in ["Echo", " ", "response"])

        app = DesktopApp(
            settings=settings,
            orchestrator=mock_orchestrator,
            voice_assistant=None,
            headless=True,
        )
        app.initialize_services()
        app.start()

        assert app.voice_assistant is None
        assert app.orchestrator is not None

        # User message executes streaming conversation without error
        app.handle_user_message("Hello Addy")
        assert app.window is not None

        app.shutdown()


class TestDesktopAppVoiceHandsFreeResume:
    """Regression tests for restoring hands-free listening after manual mic turns."""

    def _create_mock_voice_assistant(self):
        mock_voice = MagicMock(spec=VoiceAssistant)
        mock_voice.wake_detector = MagicMock()
        mock_voice.state_machine = VoiceStateMachine()
        mock_voice.state = VoiceState.IDLE

        async def _mock_run(stop_event=None, **kwargs):
            try:
                if stop_event:
                    await stop_event.wait()
            except asyncio.CancelledError:
                pass
            if False:
                yield

        mock_voice.run_hands_free = _mock_run
        mock_voice.listen_and_respond = AsyncMock()
        return mock_voice

    def test_successful_manual_turn_resumes_hands_free(self) -> None:
        """Verify successful manual PTT turn automatically restores hands-free listening."""
        import time

        settings = AppSettings(start_minimized=True)
        mock_voice = self._create_mock_voice_assistant()

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        time.sleep(0.05)
        assert app.is_hands_free_running

        # 1. User presses mic button to start manual turn
        app.handle_mic_toggle()
        # Hands-free is paused and flag is set
        assert app._hands_free_paused_for_manual_turn is True
        assert not app.is_hands_free_running

        # 2. Allow async manual turn to complete
        time.sleep(0.1)
        app.async_bridge.drain_ui_queue()

        # 3. Verify hands-free listening has resumed
        assert app.is_hands_free_running
        assert app._hands_free_paused_for_manual_turn is False
        mock_voice.listen_and_respond.assert_awaited_once()

        app.shutdown()

    def test_failed_manual_turn_resumes_hands_free(self) -> None:
        """Verify hands-free listening is restored even if manual turn encounters an error."""
        import time

        settings = AppSettings(start_minimized=True)
        mock_voice = self._create_mock_voice_assistant()
        mock_voice.listen_and_respond = AsyncMock(side_effect=RuntimeError("Microphone read error"))

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        time.sleep(0.05)
        assert app.is_hands_free_running

        # Trigger manual turn which will fail
        app.handle_mic_toggle()
        time.sleep(0.1)
        app.async_bridge.drain_ui_queue()

        # Verify hands-free restored despite error
        assert app.is_hands_free_running
        assert app._hands_free_paused_for_manual_turn is False

        app.shutdown()

    def test_explicitly_disabled_hands_free_remains_disabled(self) -> None:
        """Verify explicitly disabled hands-free mode is not resumed after manual turn."""
        import time

        settings = AppSettings(start_minimized=True)
        mock_voice = self._create_mock_voice_assistant()

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        time.sleep(0.05)
        assert app.is_hands_free_running

        # User explicitly toggles voice off via tray
        app.handle_tray_voice_toggle()
        assert not app.is_hands_free_running
        assert app._hands_free_user_disabled is True

        # Now user clicks manual mic button
        app.handle_mic_toggle()
        assert app._hands_free_paused_for_manual_turn is False  # wasn't running
        time.sleep(0.1)
        app.async_bridge.drain_ui_queue()

        # Must remain disabled
        assert not app.is_hands_free_running
        assert app._hands_free_user_disabled is True

        app.shutdown()

    def test_repeated_callbacks_do_not_start_duplicate_listeners(self) -> None:
        """Verify repeated invocations of _on_manual_turn_finished do not duplicate listeners."""
        import time

        settings = AppSettings(start_minimized=True)
        mock_voice = self._create_mock_voice_assistant()

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        time.sleep(0.05)

        # Simulate paused turn
        app.stop_hands_free_listening()
        app._hands_free_paused_for_manual_turn = True

        # First call resumes
        app._on_manual_turn_finished()
        assert app.is_hands_free_running
        first_task = app._hands_free_task

        # Second call is ignored (already resumed, flag was cleared)
        app._on_manual_turn_finished()
        assert app.is_hands_free_running
        assert app._hands_free_task is first_task

        app.shutdown()

    def test_application_shutdown_does_not_restart_listener(self) -> None:
        """Verify shutdown prevents any pending completion callback from restarting hands-free."""
        import time

        settings = AppSettings(start_minimized=True)
        mock_voice = self._create_mock_voice_assistant()

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        time.sleep(0.05)

        app._hands_free_paused_for_manual_turn = True
        app.shutdown()
        assert not app.is_running
        assert not app.is_hands_free_running

        # Delayed callback arrives after shutdown
        app._on_manual_turn_finished()
        assert not app.is_hands_free_running

    def test_existing_manual_push_to_talk_behavior_functional_when_wake_word_disabled(self) -> None:
        """Verify standard push-to-talk continues functioning normally when wake word is disabled."""
        import time

        settings = AppSettings(start_minimized=True, wake_word={"enabled": False})
        mock_voice = self._create_mock_voice_assistant()
        mock_voice.wake_detector = None  # No detector

        app = DesktopApp(
            settings=settings,
            voice_assistant=mock_voice,
            headless=True,
        )
        app.start()
        time.sleep(0.05)
        assert not app.is_hands_free_running

        app.handle_mic_toggle()
        time.sleep(0.1)
        app.async_bridge.drain_ui_queue()

        mock_voice.listen_and_respond.assert_awaited_once()
        assert not app.is_hands_free_running
        assert app._hands_free_paused_for_manual_turn is False

        app.shutdown()
