"""Primary desktop assistant window for Addy."""

from __future__ import annotations

import ctypes
import datetime
import tkinter as tk
from typing import Callable, Optional

from src.config.logging import get_logger
from src.planning.models import Plan, StepStatus
from src.ui.desktop.components.activity_bar import ActivityBar
from src.ui.desktop.components.chat_bubble import ChatMessageWidget
from src.ui.desktop.components.planning_view import PlanningProgressWidget
from src.ui.desktop.components.voice_indicator import VoiceIndicatorWidget
from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    ACCENT_SECONDARY,
    BG_INPUT,
    BG_MAIN,
    BG_PANEL,
    BG_SURFACE,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_HEADER,
    FONT_SMALL,
    STATUS_ERROR,
    STATUS_LISTENING,
    TEXT_MUTED,
    TEXT_PRIMARY,
    WINDOW_DEFAULT_HEIGHT,
    WINDOW_DEFAULT_WIDTH,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
)
from src.voice.service.state_machine import VoiceState

logger = get_logger("ui.desktop.main_window")


def enable_windows_dpi_awareness() -> None:
    """Enable high-DPI scaling on Windows platforms."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # Process_System_DPI_Aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class MainWindow(tk.Tk):
    """Main desktop conversation and controls window."""

    def __init__(
        self,
        on_send_message: Callable[[str], None] | None = None,
        on_mic_toggle: Callable[[], None] | None = None,
        on_open_memory: Callable[[], None] | None = None,
        on_open_settings: Callable[[], None] | None = None,
        on_cancel_plan: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
        headless: bool = False,
    ) -> None:
        if not headless:
            enable_windows_dpi_awareness()

        super().__init__()
        self._on_send_message = on_send_message
        self._on_mic_toggle = on_mic_toggle
        self._on_open_memory = on_open_memory
        self._on_open_settings = on_open_settings
        self._on_cancel_plan = on_cancel_plan
        self._on_close = on_close
        self._headless = headless

        self.title("Addy — Personal AI Assistant")
        self.geometry(f"{WINDOW_DEFAULT_WIDTH}x{WINDOW_DEFAULT_HEIGHT}")
        self.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
        self.configure(bg=BG_MAIN)

        self._active_stream_bubble: Optional[ChatMessageWidget] = None
        self._is_voice_listening = False

        self._build_ui()
        self._bind_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self._handle_window_close)

    def _build_ui(self) -> None:
        # 1. Header Frame
        header = tk.Frame(self, bg=BG_PANEL, padx=16, pady=10)
        header.pack(fill=tk.X, side=tk.TOP)

        # Title / Brand Label
        brand_frame = tk.Frame(header, bg=BG_PANEL)
        brand_frame.pack(side=tk.LEFT)

        tk.Label(
            brand_frame,
            text="✦",
            font=FONT_HEADER,
            fg=ACCENT_PRIMARY,
            bg=BG_PANEL,
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Label(
            brand_frame,
            text="Addy",
            font=FONT_HEADER,
            fg=TEXT_PRIMARY,
            bg=BG_PANEL,
        ).pack(side=tk.LEFT)

        # Voice Status Pill
        self.voice_indicator = VoiceIndicatorWidget(header)
        self.voice_indicator.pack(side=tk.LEFT, padx=(14, 0))

        # Quick Navigation Buttons (Memory, Settings)
        btn_box = tk.Frame(header, bg=BG_PANEL)
        btn_box.pack(side=tk.RIGHT)

        self._mem_btn = tk.Button(
            btn_box,
            text="🧠",
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=ACCENT_PRIMARY,
            relief=tk.FLAT,
            padx=6,
            pady=2,
            command=self._handle_open_memory,
        )
        self._mem_btn.pack(side=tk.LEFT, padx=(0, 6))

        self._set_btn = tk.Button(
            btn_box,
            text="⚙",
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=ACCENT_PRIMARY,
            relief=tk.FLAT,
            padx=6,
            pady=2,
            command=self._handle_open_settings,
        )
        self._set_btn.pack(side=tk.LEFT)

        # 2. Main Conversation Scrollable Area
        chat_container = tk.Frame(self, bg=BG_MAIN)
        chat_container.pack(fill=tk.BOTH, expand=True, side=tk.TOP)

        self._canvas = tk.Canvas(chat_container, bg=BG_MAIN, highlightthickness=0)
        self._scrollbar = tk.Scrollbar(chat_container, orient=tk.VERTICAL, command=self._canvas.yview)
        self._messages_frame = tk.Frame(self._canvas, bg=BG_MAIN)

        self._window_id = self._canvas.create_window((0, 0), window=self._messages_frame, anchor="nw")
        self._canvas.configure(yscrollcommand=self._scrollbar.set)

        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._messages_frame.bind(
            "<Configure>",
            lambda e: self._on_frame_configure(),
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfig(self._window_id, width=e.width),
        )

        # 3. Dynamic Progress / Planning / Activity Area
        self.planning_widget = PlanningProgressWidget(
            self,
            on_cancel=self._handle_cancel_plan,
        )

        self.activity_bar = ActivityBar(self)

        # 4. Input Area (Bottom)
        input_container = tk.Frame(self, bg=BG_PANEL, padx=12, pady=10)
        input_container.pack(fill=tk.X, side=tk.BOTTOM)

        # Mic Button (🎙)
        self._mic_btn = tk.Button(
            input_container,
            text="🎙",
            font=("Segoe UI Emoji", 14),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=ACCENT_PRIMARY,
            relief=tk.FLAT,
            padx=10,
            pady=4,
            command=self._handle_mic_toggle,
        )
        self._mic_btn.pack(side=tk.LEFT, padx=(0, 8))

        # Text Input Box
        self.entry = tk.Entry(
            input_container,
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=ACCENT_PRIMARY,
            relief=tk.FLAT,
        )
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self._handle_send())

        # Send Button
        self._send_btn = tk.Button(
            input_container,
            text="Send",
            font=FONT_BODY_BOLD,
            fg="#000000",
            bg=ACCENT_PRIMARY,
            activebackground="#00b0d8",
            activeforeground="#000000",
            relief=tk.FLAT,
            padx=14,
            pady=6,
            command=self._handle_send,
        )
        self._send_btn.pack(side=tk.RIGHT)

        # Initial Welcome Message
        self.add_message("assistant", "Hello! I'm Addy, your desktop assistant. How can I help you today?")

    def _bind_shortcuts(self) -> None:
        """Bind standard keyboard shortcuts."""
        self.bind("<Control-l>", lambda e: self.entry.focus_set())
        self.bind("<Escape>", lambda e: self.activity_bar.clear())

    def _on_frame_configure(self) -> None:
        """Update canvas scroll region and auto-scroll to bottom."""
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> None:
        self._canvas.yview_moveto(1.0)

    # ------------------ Message Display API ------------------

    def add_message(self, sender: str, text: str) -> ChatMessageWidget:
        """Append a completed message to the conversation."""
        bubble = ChatMessageWidget(
            self._messages_frame,
            sender=sender,
            initial_text=text,
        )
        bubble.pack(fill=tk.X, expand=True, pady=2)
        self._scroll_to_bottom()
        return bubble

    def start_streaming_message(self, sender: str = "assistant") -> ChatMessageWidget:
        """Initialize an empty assistant bubble ready for streaming tokens."""
        bubble = ChatMessageWidget(
            self._messages_frame,
            sender=sender,
            initial_text="",
        )
        bubble.pack(fill=tk.X, expand=True, pady=2)
        self._active_stream_bubble = bubble
        self._scroll_to_bottom()
        return bubble

    def stream_token(self, token: str) -> None:
        """Append a token chunk to the currently streaming bubble."""
        if not self._active_stream_bubble:
            self.start_streaming_message()
        if self._active_stream_bubble:
            self._active_stream_bubble.append_text(token)
            self._scroll_to_bottom()

    def finish_streaming(self) -> None:
        """Finalize the active streaming message."""
        self._active_stream_bubble = None

    def show_error(self, message: str) -> None:
        """Display a user-friendly error message bubble in the conversation."""
        self.activity_bar.clear()
        self.add_message("error", message)

    def set_voice_state(self, state: VoiceState) -> None:
        """Update header voice pill and mic button state."""
        self.voice_indicator.set_state(state)
        is_listening = state in (VoiceState.LISTENING_FOR_COMMAND, VoiceState.WAKE_DETECTED)
        self._is_voice_listening = is_listening

        if is_listening:
            self._mic_btn.config(bg=STATUS_LISTENING, fg="#000000")
        else:
            self._mic_btn.config(bg=BG_SURFACE, fg=TEXT_PRIMARY)

    # ------------------ Handlers ------------------

    def _handle_send(self) -> None:
        text = self.entry.get().strip()
        if not text:
            return

        self.entry.delete(0, tk.END)
        self.add_message("user", text)

        if self._on_send_message:
            self._on_send_message(text)

    def _handle_mic_toggle(self) -> None:
        if self._on_mic_toggle:
            self._on_mic_toggle()

    def _handle_open_memory(self) -> None:
        if self._on_open_memory:
            self._on_open_memory()

    def _handle_open_settings(self) -> None:
        if self._on_open_settings:
            self._on_open_settings()

    def _handle_cancel_plan(self) -> None:
        if self._on_cancel_plan:
            self._on_cancel_plan()

    def _handle_window_close(self) -> None:
        if self._on_close:
            self._on_close()
        else:
            self.destroy()

