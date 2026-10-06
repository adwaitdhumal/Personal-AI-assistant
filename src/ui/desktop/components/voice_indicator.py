"""Voice state indicator widget displayed in the application header."""

from __future__ import annotations

import tkinter as tk
from typing import Optional

from src.ui.desktop.theme import (
    BG_PANEL,
    BG_SURFACE,
    FONT_CAPTION,
    FONT_SMALL,
    STATUS_ERROR,
    STATUS_IDLE,
    STATUS_LISTENING,
    STATUS_PROCESSING,
    STATUS_SPEAKING,
    TEXT_MUTED,
    TEXT_PRIMARY,
)
from src.voice.service.state_machine import VoiceState


class VoiceIndicatorWidget(tk.Frame):
    """Pill-shaped indicator showing current assistant voice/listening state."""

    _COLOR_MAP = {
        VoiceState.IDLE: STATUS_IDLE,
        VoiceState.LISTENING_FOR_WAKE_WORD: STATUS_IDLE,
        VoiceState.WAKE_DETECTED: STATUS_LISTENING,
        VoiceState.LISTENING_FOR_COMMAND: STATUS_LISTENING,
        VoiceState.PROCESSING: STATUS_PROCESSING,
        VoiceState.SPEAKING: STATUS_SPEAKING,
        VoiceState.STOPPING: STATUS_IDLE,
        VoiceState.ERROR: STATUS_ERROR,
    }

    _LABEL_MAP = {
        VoiceState.IDLE: "Idle",
        VoiceState.LISTENING_FOR_WAKE_WORD: "Ready (Wake Word)",
        VoiceState.WAKE_DETECTED: "Wake Detected",
        VoiceState.LISTENING_FOR_COMMAND: "Listening…",
        VoiceState.PROCESSING: "Thinking…",
        VoiceState.SPEAKING: "Speaking…",
        VoiceState.STOPPING: "Stopping…",
        VoiceState.ERROR: "Voice Error",
    }

    def __init__(self, master: tk.Misc, **kwargs: object) -> None:
        super().__init__(master, bg=BG_SURFACE, padx=8, pady=3, **kwargs)
        self._current_state = VoiceState.IDLE

        # Status dot canvas
        self._dot_canvas = tk.Canvas(
            self,
            width=10,
            height=10,
            bg=BG_SURFACE,
            highlightthickness=0,
        )
        self._dot_canvas.pack(side=tk.LEFT, padx=(0, 6))
        self._dot_id = self._dot_canvas.create_oval(1, 1, 9, 9, fill=STATUS_IDLE, outline="")

        # Status text label
        self._label = tk.Label(
            self,
            text=self._LABEL_MAP[VoiceState.IDLE],
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_SURFACE,
        )
        self._label.pack(side=tk.LEFT)

    @property
    def current_state(self) -> VoiceState:
        return self._current_state

    def set_state(self, state: VoiceState) -> None:
        """Update visual state dot color and label."""
        self._current_state = state
        color = self._COLOR_MAP.get(state, STATUS_IDLE)
        label_text = self._LABEL_MAP.get(state, state.name.title())

        self._dot_canvas.itemconfig(self._dot_id, fill=color)
        self._label.config(
            text=label_text,
            fg=TEXT_PRIMARY if state != VoiceState.IDLE else TEXT_MUTED,
        )

