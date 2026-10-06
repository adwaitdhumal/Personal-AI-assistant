"""Chat message bubble component distinguishing User and Assistant turns."""

from __future__ import annotations

import datetime
import tkinter as tk
from typing import Optional

from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_MAIN,
    BG_SURFACE,
    BUBBLE_ASSISTANT,
    BUBBLE_ASSISTANT_TEXT,
    BUBBLE_USER,
    BUBBLE_USER_TEXT,
    FONT_BODY,
    FONT_CAPTION,
    FONT_SMALL,
    STATUS_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class ChatMessageWidget(tk.Frame):
    """Visual bubble containing a single user or assistant conversation message."""

    def __init__(
        self,
        master: tk.Misc,
        sender: str,  # "user" | "assistant" | "error"
        initial_text: str = "",
        timestamp: Optional[datetime.datetime] = None,
        **kwargs: object,
    ) -> None:
        super().__init__(master, bg=BG_MAIN, padx=12, pady=6, **kwargs)
        self.sender = sender
        self._content = initial_text
        self._timestamp = timestamp or datetime.datetime.now()

        is_user = sender == "user"
        is_error = sender == "error"

        bubble_bg = STATUS_ERROR if is_error else (BUBBLE_USER if is_user else BUBBLE_ASSISTANT)
        text_fg = BUBBLE_USER_TEXT if (is_user or is_error) else BUBBLE_ASSISTANT_TEXT
        align_side = tk.RIGHT if is_user else tk.LEFT

        # Outer alignment wrapper
        outer = tk.Frame(self, bg=BG_MAIN)
        outer.pack(side=align_side, fill=tk.NONE)

        # Header with Sender name and timestamp
        header_frame = tk.Frame(outer, bg=BG_MAIN)
        header_frame.pack(side=tk.TOP, anchor="e" if is_user else "w", pady=(0, 2))

        sender_label = "You" if is_user else ("System Warning" if is_error else "Addy")
        sender_color = ACCENT_PRIMARY if not is_user and not is_error else TEXT_MUTED

        tk.Label(
            header_frame,
            text=sender_label,
            font=FONT_SMALL,
            fg=sender_color,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)

        tk.Label(
            header_frame,
            text=f"  {self._timestamp.strftime('%H:%M')}",
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)

        # Bubble card frame
        self._bubble = tk.Frame(
            outer,
            bg=bubble_bg,
            padx=12,
            pady=8,
            relief=tk.FLAT,
        )
        self._bubble.pack(side=tk.TOP, anchor="e" if is_user else "w")

        # Message Text widget
        self._text_label = tk.Label(
            self._bubble,
            text=initial_text,
            font=FONT_BODY,
            fg=text_fg,
            bg=bubble_bg,
            justify=tk.LEFT,
            wraplength=380,
            anchor="w",
        )
        self._text_label.pack(fill=tk.BOTH, expand=True)

    @property
    def content(self) -> str:
        return self._content

    def append_text(self, text_chunk: str) -> None:
        """Append a streaming text chunk to the bubble content."""
        self._content += text_chunk
        self._text_label.config(text=self._content)

    def set_text(self, new_text: str) -> None:
        """Replace the bubble text content."""
        self._content = new_text
        self._text_label.config(text=self._content)

