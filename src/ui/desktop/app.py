"""Desktop application coordinator and lifecycle controller for Addy.

Orchestrates the presentation layer (Tkinter MainWindow, SystemTray, Ambient Overlay)
with the core domain services (AgentOrchestrator, VoiceAssistant, MemoryService, Planner)
without moving business logic into the GUI.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Optional
import tkinter as tk

from src.agent.orchestrator.orchestrator import AgentOrchestrator
from src.config.logging import get_logger
from src.config.settings import AppSettings, get_settings
from src.planning.exceptions import PlanCancelledError
from src.planning.models import Plan, PlanResult, PlanStatus, StepStatus
from src.planning.planner import Planner
from src.tools.executor.executor import ToolExecutor
from src.tools.interfaces.models import ToolCall
from src.tools.permissions.manager import PermissionManager
from src.tools.windows import create_default_windows_registry
from src.ui.activation_overlay import AmbientActivationOverlay
from src.ui.controller import ActivationUIController
from src.ui.desktop.async_bridge import AsyncBridge
from src.ui.desktop.dialogs.memory_dialog import MemoryDialog
from src.ui.desktop.dialogs.permission_dialog import PermissionDialog
from src.ui.desktop.dialogs.settings_dialog import SettingsDialog
from src.ui.desktop.errors import format_user_error
from src.ui.desktop.main_window import MainWindow
from src.ui.desktop.tray import SystemTrayManager
from src.voice.service.state_machine import VoiceState
from src.voice.service.voice_assistant import VoiceAssistant

logger = get_logger("ui.desktop.app")


class DesktopApp:
    """Central desktop application coordinator managing GUI, tray, voice, and services."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        orchestrator: AgentOrchestrator | None = None,
        voice_assistant: VoiceAssistant | None = None,
        memory_service: Any | None = None,
        planner: Planner | None = None,
        activation_controller: ActivationUIController | None = None,
        headless: bool = False,
    ) -> None:
        self.settings = settings or get_settings()
        self._headless = headless

        # Background async worker bridge
        self.async_bridge = AsyncBridge()

        # Core Domain Services
        self.memory_service = memory_service
        self.planner = planner
        self.orchestrator = orchestrator
        self.voice_assistant = voice_assistant
        self.activation_controller = activation_controller

        # UI & Windows references
        self.window: MainWindow | None = None
        self.tray_manager: SystemTrayManager | None = None

        # State tracking
        self._is_running = False
        self._active_plan_cancellation: Optional[asyncio.Event] = None
        self._close_to_tray = True
        self._hands_free_task: Any = None
        self._hands_free_stop_event: Optional[asyncio.Event] = None
        self._hands_free_user_disabled = False
        self._is_audio_degraded = False

        if self.voice_assistant and hasattr(self.voice_assistant, "_on_audio_status_change"):
            if getattr(self.voice_assistant, "_on_audio_status_change", None) is None:
                self.voice_assistant._on_audio_status_change = self._on_audio_status_changed

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def is_hands_free_running(self) -> bool:
        """Whether continuous background hands-free listening is active."""
        return bool(self._hands_free_task and not self._hands_free_task.done())

    @property
    def is_audio_degraded(self) -> bool:
        """Whether audio capture is currently in a degraded state."""
        if self.voice_assistant and hasattr(self.voice_assistant, "is_audio_degraded"):
            return self.voice_assistant.is_audio_degraded
        return self._is_audio_degraded

    def initialize_services(self) -> None:
        """Initialize missing default services if not explicitly injected."""
        import sys

        # 1. Memory Service
        if not self.memory_service and self.settings.memory.enabled:
            try:
                from src.memory.repository import SQLiteMemoryRepository
                from src.memory.service import MemoryService
                repo = SQLiteMemoryRepository(db_path=self.settings.memory.get_resolved_database_path())
                self.memory_service = MemoryService(repository=repo, settings=self.settings.memory)
            except Exception as exc:
                logger.warning("memory_service_init_failed", error=str(exc))

        # 2. Orchestrator & Planning
        if not self.orchestrator:
            try:
                from src.llm.providers.factory import create_llm_provider
                provider = create_llm_provider(self.settings.llm)
                registry = create_default_windows_registry(memory_service=self.memory_service)
                executor = ToolExecutor(registry=registry, permission_manager=PermissionManager())

                if self.settings.planning.enabled and not self.planner:
                    self.planner = Planner(tool_executor=executor, provider=provider)

                self.orchestrator = AgentOrchestrator(
                    provider=provider,
                    tool_executor=executor,
                    memory_service=self.memory_service,
                    planner=self.planner,
                )
            except Exception as exc:
                logger.info(
                    "orchestrator_init_deferred",
                    reason=str(exc),
                    message="LLM provider unconfigured or deferred; continuing until configured in Settings.",
                )

        # 3. Voice Assistant (optional hardware capability)
        if not self.voice_assistant and self.orchestrator:
            self._initialize_default_voice_assistant()

        # 4. Ambient Activation Overlay
        if not self.activation_controller:
            from src.ui.activation_overlay import AmbientActivationOverlay
            from src.ui.controller import ActivationUIController
            from src.ui.models import OverlayConfig
            overlay = AmbientActivationOverlay(config=OverlayConfig(headless=self._headless))
            self.activation_controller = ActivationUIController(overlay=overlay)

    def _initialize_default_voice_assistant(self) -> None:
        """Initialize voice assistant, STT, TTS, and wake detector safely."""
        import sys
        try:
            from src.voice.audio.player import AudioPlayer
            from src.voice.audio.recorder import AudioRecorder
            from src.voice.service.state_machine import VoiceStateMachine
            from src.voice.service.voice_assistant import VoiceAssistant
            from src.voice.stt.factory import create_stt_provider
            from src.voice.tts.factory import create_tts_provider
            from src.voice.wake.detectors.factory import create_wake_word_detector

            tts = create_tts_provider(self.settings.tts)
            stt = create_stt_provider(self.settings.stt)
            recorder = AudioRecorder(
                sample_rate=self.settings.audio.sample_rate,
                channels=self.settings.audio.channels,
                device_index=self.settings.audio.input_device,
            )
            player = AudioPlayer(
                sample_rate=self.settings.audio.sample_rate,
                channels=self.settings.audio.channels,
                device_index=self.settings.audio.output_device,
            )

            wake_detector = None
            if self.settings.wake_word.enabled:
                is_prod_or_frozen = self.settings.is_production or getattr(sys, "frozen", False)
                if is_prod_or_frozen and self.settings.wake_word.detector.lower() == "mock":
                    logger.warning(
                        "wake_word_mock_forbidden_in_production",
                        message="Mock wake-word detector is disabled in production. Manual activation remains available.",
                    )
                else:
                    try:
                        wake_detector = create_wake_word_detector(
                            self.settings.wake_word,
                            forbid_mock=is_prod_or_frozen,
                        )
                    except Exception as exc:
                        logger.warning(
                            "wake_word_detector_unavailable",
                            error=str(exc),
                            message="Wake-word detector unavailable; hands-free wake word disabled. Manual mic activation remains available.",
                        )
                        wake_detector = None

            sm = VoiceStateMachine()
            self.voice_assistant = VoiceAssistant(
                orchestrator=self.orchestrator,
                stt=stt,
                tts=tts,
                recorder=recorder,
                player=player,
                wake_detector=wake_detector,
                state_machine=sm,
                activation_cooldown=self.settings.wake_word.cooldown_seconds,
                prompt_on_activation=self.settings.wake_word.prompt_on_activation,
                activation_prompt_text=self.settings.wake_word.activation_prompt_text,
                recovery_initial_delay=self.settings.audio.recovery_initial_delay,
                recovery_multiplier=self.settings.audio.recovery_multiplier,
                recovery_max_delay=self.settings.audio.recovery_max_delay,
                recovery_max_consecutive_failures=self.settings.audio.recovery_max_consecutive_failures,
                on_audio_status_change=self._on_audio_status_changed,
            )
            logger.info("voice_assistant_initialized", wake_detector_active=wake_detector is not None)
        except Exception as exc:
            logger.info(
                "voice_assistant_init_skipped",
                reason=str(exc),
                message="Voice subsystem not fully available; continuing in text-only mode.",
            )

    def start(self) -> None:
        """Start background threads, services, system tray, and main window."""
        if self._is_running:
            return

        self._is_running = True
        logger.info("application_started", app_name=self.settings.app_name)

        # 1. Start Async Bridge
        self.async_bridge.start()

        # 2. Initialize MainWindow
        self.window = MainWindow(
            on_send_message=self.handle_user_message,
            on_mic_toggle=self.handle_mic_toggle,
            on_open_memory=self.open_memory_dialog,
            on_open_settings=self.open_settings_dialog,
            on_cancel_plan=self.cancel_active_plan,
            on_close=self.handle_window_close,
            headless=self._headless,
        )
        self.async_bridge.set_root(self.window)
        self.window.bind("<<AsyncBridgeCall>>", lambda e: self.async_bridge.drain_ui_queue())

        # If tray-first startup is enabled, withdraw the main window immediately
        if self.settings.start_minimized:
            self.window.withdraw()
            logger.info("window_started_minimized")

        # 3. Start System Tray
        self.tray_manager = SystemTrayManager(
            on_open=self.show_window,
            on_toggle_voice=self.handle_tray_voice_toggle,
            on_settings=self.open_settings_dialog,
            on_quit=self.shutdown,
            headless=self._headless,
        )
        self.tray_manager.start()

        # 4. Subscribe Voice State Machine Listener
        if self.voice_assistant and self.voice_assistant.state_machine:
            self.voice_assistant.state_machine.add_listener(self.on_voice_state_changed)

        # 5. Start Ambient Activation Overlay
        if self.activation_controller:
            self.activation_controller.start()

        # 6. Auto-start background hands-free listening in tray-first mode
        if self.settings.start_minimized and self.settings.wake_word.enabled:
            self._safe_auto_start_hands_free()

    def _safe_auto_start_hands_free(self) -> None:
        """Safely initiate background hands-free listening at startup without crashing."""
        if not self.voice_assistant:
            logger.info(
                "hands_free_auto_start_skipped",
                reason="no_voice_assistant",
                message="Voice assistant not initialized; continuing in tray without hands-free listening.",
            )
            return

        if not self.voice_assistant.wake_detector:
            logger.info(
                "hands_free_auto_start_skipped",
                reason="no_wake_detector",
                message="Wake-word detector unavailable; continuing in tray with manual activation.",
            )
            return

        try:
            self.start_hands_free_listening()
        except Exception as exc:
            logger.warning(
                "hands_free_auto_start_failed",
                error=str(exc),
                message="Failed to auto-start hands-free listening; manual activation remains available.",
            )

    def run(self) -> None:
        """Start the application and enter the Tkinter main event loop."""
        self.start()
        if self.window and not self._headless:
            self.window.mainloop()

    # ------------------ Message Handling ------------------

    def handle_user_message(self, message: str) -> None:
        """Process a user message through orchestrator streaming or planning."""
        if not message.strip():
            return

        logger.info("user_message_submitted", length=len(message))

        # Ensure user message bubble is present in the conversation
        if self.window:
            children = self.window._messages_frame.winfo_children()
            if not children or getattr(children[-1], "_content", None) != message:
                self.window.add_message("user", message)

        # Check if planning should be used for compound task
        should_plan = self._should_use_planning(message)

        if should_plan and self.orchestrator and self.orchestrator.planner:
            self._execute_planning_task(message)
        elif self.orchestrator:
            self._execute_streaming_conversation(message)
        else:
            if self.window:
                self.window.show_error("AI Orchestrator is not configured.")

    def _should_use_planning(self, message: str) -> bool:
        """Determine if user request represents a multi-step objective."""
        if not (self.settings.planning.enabled and self.orchestrator and self.orchestrator.planner):
            return False

        msg_lower = message.lower()
        plan_triggers = [
            "plan and",
            "search the web and",
            "search and tell me",
            "check my screen and",
            "find my recent",
            "in multiple steps",
            "first",
            "then",
        ]
        return any(trigger in msg_lower for trigger in plan_triggers)

    def _execute_streaming_conversation(self, message: str) -> None:
        """Execute a conversational turn with token streaming and tool activity updates."""
        if not self.window or not self.orchestrator:
            return

        self.window.activity_bar.show_activity("Thinking…")
        stream_bubble = self.window.start_streaming_message(sender="assistant")

        async def _run_stream() -> None:
            # Setup tool activity and confirmation callbacks
            async def _on_confirm(tool_call: ToolCall) -> bool:
                return await self.prompt_permission(tool_call.tool_name, tool_call.arguments)

            def _on_activity(tool_name: str, desc: str) -> None:
                self.async_bridge.call_on_ui(
                    lambda: self.window.activity_bar.show_activity(desc) if self.window else None
                )

            # Stream execution
            stream = self.orchestrator.handle_message_stream(
                message,
                on_confirmation=_on_confirm,
                on_tool_activity=_on_activity,
            )
            async for token in stream:
                self.async_bridge.call_on_ui(
                    lambda t=token: self.window.stream_token(t) if self.window else None
                )

        def _on_success(_: Any) -> None:
            if self.window:
                self.window.finish_streaming()
                self.window.activity_bar.clear()

        def _on_error(exc: BaseException) -> None:
            if self.window:
                self.window.finish_streaming()
                self.window.activity_bar.clear()
                self.window.show_error(format_user_error(exc))

        self.async_bridge.run_coroutine(_run_stream(), on_success=_on_success, on_error=_on_error)

    def _execute_planning_task(self, objective: str) -> None:
        """Execute a multi-step planning objective with bounded visual progress."""
        if not self.window or not self.orchestrator or not self.orchestrator.planner:
            return

        self._active_plan_cancellation = asyncio.Event()
        self.window.activity_bar.show_activity("Creating execution plan…")

        async def _run_plan() -> PlanResult:
            # Step 1: Create plan
            plan = await self.orchestrator.planner.create_plan(
                objective=objective,
                available_tools=self.orchestrator.tool_executor.registry.get_definitions() if self.orchestrator.tool_executor else [],
            )

            # Display plan in GUI
            self.async_bridge.call_on_ui(
                lambda: self.window.planning_widget.show_plan(plan) if self.window else None
            )

            # Confirmation callback for plan steps
            async def _on_confirm(step_obj: str, step: Any) -> bool:
                self.async_bridge.call_on_ui(
                    lambda: self.window.activity_bar.show_activity("Waiting for confirmation…") if self.window else None
                )
                return await self.prompt_permission(step.tool_name, step.arguments)

            # Execute plan with step progress observer
            result = await self.orchestrator.planner.execute_plan(
                plan=plan,
                on_confirmation=_on_confirm,
                cancellation_event=self._active_plan_cancellation,
            )
            return result

        def _on_plan_success(result: PlanResult) -> None:
            if self.window:
                self.window.activity_bar.clear()
                self.window.planning_widget.dismiss()
                self._active_plan_cancellation = None

                if result.status == PlanStatus.COMPLETED and result.final_response:
                    self.window.add_message("assistant", result.final_response)
                elif result.status == PlanStatus.CANCELLED:
                    self.window.show_error("Plan was cancelled by user.")
                elif result.status == PlanStatus.FAILED:
                    self.window.show_error(f"Plan could not be completed: {result.error or 'Execution failed'}")

        def _on_plan_error(exc: BaseException) -> None:
            if self.window:
                self.window.activity_bar.clear()
                self.window.planning_widget.dismiss()
                self._active_plan_cancellation = None
                self.window.show_error(format_user_error(exc))

        self.async_bridge.run_coroutine(_run_plan(), on_success=_on_plan_success, on_error=_on_plan_error)

    def cancel_active_plan(self) -> None:
        """Cancel the currently active multi-step plan."""
        if self._active_plan_cancellation:
            self._active_plan_cancellation.set()
            logger.info("active_plan_cancellation_signaled")

    # ------------------ Permission UI ------------------

    async def prompt_permission(self, tool_name: str, arguments: dict[str, Any]) -> bool:
        """Prompt user confirmation modal on UI thread and await decision."""
        if not self.window:
            return False

        def _show_dialog(future: asyncio.Future[bool]) -> None:
            if self.window:
                self._show_window_tk()
                PermissionDialog(
                    parent=self.window,
                    tool_name=tool_name,
                    arguments=arguments,
                    future=future,
                )

        return await self.async_bridge.prompt_ui_decision(_show_dialog)

    # ------------------ Voice & Wake Word ------------------

    def handle_tray_voice_toggle(self) -> None:
        """Handle listening toggle action from the system tray menu."""
        if not self.voice_assistant:
            if self.window:
                self.window.show_error("Voice assistant is not configured.")
            return

        # If background hands-free listening is currently active, stop it
        if self.is_hands_free_running:
            logger.info("tray_voice_toggle_stopping_hands_free")
            self._hands_free_user_disabled = True
            self.stop_hands_free_listening()
            return

        # If hands-free is supported and was stopped, resume it
        if self.settings.wake_word.enabled and self.voice_assistant.wake_detector:
            logger.info("tray_voice_toggle_starting_hands_free")
            self._hands_free_user_disabled = False
            self.start_hands_free_listening()
            return

        # Otherwise, fall back to manual push-to-talk mic turn
        self.handle_mic_toggle()

    def handle_mic_toggle(self) -> None:
        """Toggle listening on or off."""
        if not self.voice_assistant:
            if self.window:
                self.window.show_error("Voice assistant is not configured.")
            return

        # If background hands-free listening is active, pause it before manual turn
        if self.is_hands_free_running:
            logger.info("pausing_hands_free_for_manual_mic_toggle")
            self.stop_hands_free_listening()

        current_state = self.voice_assistant.state
        if current_state in (VoiceState.IDLE, VoiceState.LISTENING_FOR_WAKE_WORD):
            # Start listening turn
            logger.info("voice_listening_started_by_user")
            async def _listen_turn() -> None:
                await self.voice_assistant.listen_and_respond(duration=5.0)

            self.async_bridge.run_coroutine(
                _listen_turn(),
                on_error=lambda exc: self.window.show_error(format_user_error(exc)) if self.window else None,
            )
        else:
            # Stop or cancel active voice processing
            logger.info("voice_listening_stopped_by_user")
            self.voice_assistant.state_machine.transition_to(VoiceState.IDLE, reason="user_cancelled")

    def on_voice_state_changed(
        self,
        old_state: VoiceState,
        new_state: VoiceState,
        reason: str = "",
    ) -> None:
        """Handle voice state machine notifications."""
        logger.info(
            "voice_state_changed",
            old_state=old_state.name,
            new_state=new_state.name,
            reason=reason,
        )

        is_listening = new_state in (
            VoiceState.LISTENING_FOR_WAKE_WORD,
            VoiceState.LISTENING_FOR_COMMAND,
            VoiceState.WAKE_DETECTED,
        )

        # Update MainWindow on Tk thread
        if self.window:
            self.async_bridge.call_on_ui(lambda: self.window.set_voice_state(new_state) if self.window else None)

        # Update Tray Icon
        if self.tray_manager:
            self.tray_manager.set_listening_state(is_listening)

        # Update Ambient Activation Overlay
        if self.activation_controller:
            self.activation_controller.on_voice_state_changed(old_state, new_state, reason=reason)

    def start_hands_free_listening(self) -> None:
        """Start continuous background hands-free wake word listening loop."""
        if not self.voice_assistant or not self.voice_assistant.wake_detector:
            logger.info("hands_free_start_skipped_no_detector")
            return
        if self._hands_free_task and not self._hands_free_task.done():
            logger.debug("hands_free_already_running")
            return

        self._hands_free_stop_event = asyncio.Event()

        async def _hands_free_worker() -> None:
            logger.info("hands_free_background_loop_started")
            try:
                async for turn_result in self.voice_assistant.run_hands_free(
                    stop_event=self._hands_free_stop_event,
                    command_duration=self.settings.wake_word.command_timeout,
                ):
                    if turn_result and (turn_result.transcription or turn_result.response_text):
                        logger.info(
                            "hands_free_turn_completed",
                            transcription=turn_result.transcription,
                            response_len=len(turn_result.response_text),
                        )
                        if self.window:
                            self.async_bridge.call_on_ui(
                                lambda r=turn_result: self._display_hands_free_turn(r)
                            )
            except asyncio.CancelledError:
                logger.info("hands_free_worker_cancelled")
            except Exception as exc:
                logger.error("hands_free_worker_error", error=str(exc))

        self._hands_free_task = self.async_bridge.run_coroutine(_hands_free_worker())

    def stop_hands_free_listening(self) -> None:
        """Stop continuous background hands-free wake word listening loop."""
        if self._hands_free_stop_event:
            self._hands_free_stop_event.set()
        if self._hands_free_task and not self._hands_free_task.done():
            self._hands_free_task.cancel()
        if self._is_audio_degraded:
            self._on_audio_status_changed(False, "Hands-free stopped")
        logger.info("hands_free_background_loop_stopped")

    def _on_audio_status_changed(self, degraded: bool, message: str) -> None:
        """Handle audio hardware degradation or recovery."""
        logger.info("audio_status_changed", degraded=degraded, message=message)
        self._is_audio_degraded = degraded

        # Update tray status
        if self.tray_manager:
            self.tray_manager.set_audio_degraded(degraded, message)

        # Update window status / activity bar if open
        if self.window:
            def _update_ui() -> None:
                if self.window:
                    if degraded:
                        self.window.activity_bar.show_activity(f"Audio error: {message}")
                        self.window.set_voice_state(VoiceState.ERROR)
                    else:
                        self.window.activity_bar.clear()
                        self.window.set_voice_state(
                            VoiceState.LISTENING_FOR_WAKE_WORD if self.is_hands_free_running else VoiceState.IDLE
                        )
            self.async_bridge.call_on_ui(_update_ui)

    def _display_hands_free_turn(self, turn_result: Any) -> None:
        """Display completed voice turn results in the conversation window."""
        if not self.window:
            return
        if getattr(turn_result, "transcription", None):
            self.window.add_message("user", turn_result.transcription)
        if getattr(turn_result, "response_text", None):
            self.window.add_message("assistant", turn_result.response_text)

    # ------------------ Dialogs & Navigation ------------------

    def open_memory_dialog(self) -> None:
        """Open memory management window."""
        if not self.window:
            return
        MemoryDialog(
            parent=self.window,
            memory_service=self.memory_service,
            async_bridge=self.async_bridge,
        )

    def open_settings_dialog(self) -> None:
        """Open settings window."""
        if self.window:
            self.async_bridge.call_on_ui(self._open_settings_dialog_tk)

    def _open_settings_dialog_tk(self) -> None:
        if not self.window:
            return
        SettingsDialog(
            parent=self.window,
            settings=self.settings,
        )

    # ------------------ Window Lifecycle & Shutdown ------------------

    def handle_window_close(self) -> None:
        """Handle user clicking close (X) button on window."""
        if self._close_to_tray and self.tray_manager and self.tray_manager.is_running:
            self.hide_window()
        else:
            self.shutdown()

    def show_window(self) -> None:
        """Restore window to foreground."""
        if self.window:
            self.async_bridge.call_on_ui(self._show_window_tk)

    def _show_window_tk(self) -> None:
        if self.window:
            self.window.deiconify()
            self.window.lift()
            self.window.focus_force()
            logger.info("window_opened")

    def hide_window(self) -> None:
        """Minimize window to system tray."""
        if self.window:
            self.async_bridge.call_on_ui(self._hide_window_tk)

    def _hide_window_tk(self) -> None:
        if self.window:
            self.window.withdraw()
            logger.info("window_hidden")

    def shutdown(self) -> None:
        """Perform complete, graceful shutdown of all application resources."""
        if not self._is_running:
            return

        self._is_running = False
        logger.info("application_shutdown_started")

        # 1. Stop Hands-free listening and active plan
        self.stop_hands_free_listening()
        if self._active_plan_cancellation:
            self._active_plan_cancellation.set()

        # 2. Stop Ambient Overlay
        if self.activation_controller:
            try:
                self.activation_controller.stop()
            except Exception as exc:
                logger.debug("overlay_shutdown_error", error=str(exc))

        # 3. Stop Voice Assistant / Audio streams
        if self.voice_assistant:
            try:
                if self.voice_assistant.wake_detector:
                    self.voice_assistant.wake_detector.close()
            except Exception as exc:
                logger.debug("voice_shutdown_error", error=str(exc))

        # 4. Stop System Tray
        if self.tray_manager:
            try:
                self.tray_manager.stop()
            except Exception as exc:
                logger.debug("tray_shutdown_error", error=str(exc))

        # 5. Stop Async Bridge & Tasks
        try:
            self.async_bridge.stop()
        except Exception as exc:
            logger.debug("async_bridge_stop_error", error=str(exc))

        # 6. Close SQLite memory repository
        if self.memory_service and hasattr(self.memory_service, "repository"):
            try:
                self.memory_service.repository.close()
            except Exception as exc:
                logger.debug("memory_repo_close_error", error=str(exc))

        # 7. Destroy Tk Root
        if self.window:
            try:
                self.window.destroy()
            except Exception as exc:
                logger.debug("window_destroy_error", error=str(exc))
            self.window = None

        logger.info("application_closed")
