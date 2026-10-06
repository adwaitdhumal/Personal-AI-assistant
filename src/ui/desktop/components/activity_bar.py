"""Concise tool & background activity indicator bar."""

from __future__ import annotations

import tkinter as tk

from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_PANEL,
    BG_SURFACE,
    FONT_CAPTION,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class ActivityBar(tk.Frame):
    """Bar displaying concise current activity (web search, screen reading, memory, etc.)."""

    def __init__(self, master: tk.Misc, **kwargs: object) -> None:
        super().__init__(master, bg=BG_PANEL, padx=12, pady=6, **kwargs)
        self._is_active = False

        # Activity dot / spinner placeholder
        self._dot = tk.Canvas(
            self,
            width=8,
            height=8,
            bg=BG_PANEL,
            highlightthickness=0,
        )
        self._dot.pack(side=tk.LEFT, padx=(0, 8))
        self._dot_id = self._dot.create_oval(1, 1, 7, 7, fill=ACCENT_PRIMARY, outline="")

        # Status text
        self._text_var = tk.StringVar(value="")
        self._label = tk.Label(
            self,
            textvariable=self._text_var,
            font=FONT_CAPTION,
            fg=TEXT_PRIMARY,
            bg=BG_PANEL,
            anchor="w",
        )
        self._label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Initially hidden
        self.pack_forget()

    @property
    def is_active(self) -> bool:
        return self._is_active

    @property
    def current_text(self) -> str:
        return self._text_var.get()

    def show_activity(self, text: str) -> None:
        """Display an active progress/status message."""
        self._text_var.set(text)
        self._is_active = True
        self.pack(fill=tk.X, side=tk.BOTTOM, padx=12, pady=(0, 6))

    def clear(self) -> None:
        """Hide the activity bar."""
        self._text_var.set("")
        self._is_active = False
        self.pack_forget()
