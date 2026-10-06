"""User confirmation dialog for permission-gated operations."""

from __future__ import annotations

import asyncio
import json
import tkinter as tk
from typing import Any, Callable, Optional

from src.config.logging import get_logger
from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_MAIN,
    BG_PANEL,
    BG_SURFACE,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_CAPTION,
    FONT_TITLE,
    STATUS_SUCCESS,
    STATUS_WARNING,
    TEXT_MUTED,
    TEXT_PRIMARY,
)

logger = get_logger("ui.desktop.dialogs.permission")


def format_action_description(tool_name: str, arguments: dict[str, Any]) -> str:
    """Format tool call parameters into a clear human-readable explanation."""
    if tool_name == "manage_volume":
        action = arguments.get("action", "")
        level = arguments.get("level")
        if action == "set" and level is not None:
            return f"Change system master volume to {level}%"
        elif action == "mute":
            return "Mute system audio"
        elif action == "unmute":
            return "Unmute system audio"
        return f"Adjust audio volume ({action})"

    if tool_name == "remember":
        key = arguments.get("key", "preference")
        content = arguments.get("content", "")
        return f"Remember note:\n\"{content}\" (key: {key})"

    if tool_name == "delete_memory":
        memory_id = arguments.get("id", "")
        key = arguments.get("key", "")
        return f"Permanently delete stored memory (id: {memory_id or key})"

    if tool_name == "clear_memory":
        category = arguments.get("category", "")
        cat_str = f"in category '{category}'" if category else "all categories"
        return f"Permanently CLEAR ALL saved memories {cat_str}"

    if tool_name == "screen_vision":
        instruction = arguments.get("instruction", "analyze display")
        return f"Capture and analyze your screen display to:\n\"{instruction}\""

    # Default fallback
    args_str = json.dumps(arguments, indent=2) if arguments else "{}"
    return f"Execute privileged action '{tool_name}' with arguments:\n{args_str}"


class PermissionDialog(tk.Toplevel):
    """Modal dialog prompting user confirmation for privileged actions."""

    def __init__(
        self,
        parent: tk.Misc,
        tool_name: str,
        arguments: dict[str, Any],
        on_decision: Callable[[bool], None] | None = None,
        future: Optional[asyncio.Future[bool]] = None,
    ) -> None:
        super().__init__(parent)
        self.tool_name = tool_name
        self.arguments = arguments
        self._on_decision = on_decision
        self._future = future
        self._decision_made = False

        self.title("Permission Required — Addy")
        self.geometry("420x280")
        self.resizable(False, False)
        self.configure(bg=BG_MAIN)
        self.transient(parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent)
        self.grab_set()

        # Center on parent window
        self._center_on_parent(parent)

        logger.info(
            "permission_prompted",
            tool=tool_name,
            arguments=arguments,
        )

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._handle_cancel)

    def _center_on_parent(self, parent: tk.Misc) -> None:
        try:
            parent.update_idletasks()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()

            w = 420
            h = 280
            x = px + (pw - w) // 2
            y = py + (ph - h) // 2
            self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        except Exception:
            self.geometry("420x280")

    def _build_ui(self) -> None:
        # Container with padding
        container = tk.Frame(self, bg=BG_MAIN, padx=20, pady=18)
        container.pack(fill=tk.BOTH, expand=True)

        # Header Title with warning icon
        header_frame = tk.Frame(container, bg=BG_MAIN)
        header_frame.pack(fill=tk.X, side=tk.TOP, pady=(0, 10))

        tk.Label(
            header_frame,
            text="⚠",
            font=("Segoe UI", 16, "bold"),
            fg=STATUS_WARNING,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT, padx=(0, 8))

        tk.Label(
            header_frame,
            text="Permission Required",
            font=FONT_TITLE,
            fg=TEXT_PRIMARY,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)

        # Subtitle
        tk.Label(
            container,
            text="Addy wants to:",
            font=FONT_CAPTION,
            fg=TEXT_MUTED,
            bg=BG_MAIN,
            anchor="w",
        ).pack(fill=tk.X, side=tk.TOP, pady=(0, 6))

        # Action description box
        action_text = format_action_description(self.tool_name, self.arguments)
        card = tk.Frame(container, bg=BG_SURFACE, padx=12, pady=10)
        card.pack(fill=tk.BOTH, expand=True, side=tk.TOP, pady=(0, 16))

        tk.Label(
            card,
            text=action_text,
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            justify=tk.LEFT,
            wraplength=350,
            anchor="w",
        ).pack(fill=tk.BOTH, expand=True)

        # Buttons
        btn_frame = tk.Frame(container, bg=BG_MAIN)
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        cancel_btn = tk.Button(
            btn_frame,
            text="Cancel",
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            relief=tk.FLAT,
            padx=16,
            pady=6,
            command=self._handle_cancel,
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(8, 0))

        allow_btn = tk.Button(
            btn_frame,
            text="Allow",
            font=FONT_BODY_BOLD,
            fg="#000000",
            bg=STATUS_SUCCESS,
            activebackground="#28a745",
            activeforeground="#000000",
            relief=tk.FLAT,
            padx=16,
            pady=6,
            command=self._handle_allow,
        )
        allow_btn.pack(side=tk.RIGHT)

        # Focus Cancel by default (safety first)
        cancel_btn.focus_set()

    def _handle_allow(self) -> None:
        self._resolve(True)

    def _handle_cancel(self) -> None:
        self._resolve(False)

    def _resolve(self, granted: bool) -> None:
        if self._decision_made:
            return
        self._decision_made = True

        logger.info(
            "permission_resolved",
            tool=self.tool_name,
            decision="granted" if granted else "denied",
        )

        if self._on_decision:
            try:
                self._on_decision(granted)
            except Exception as exc:
                logger.debug("on_decision_callback_error", error=str(exc))

        if self._future and not self._future.done():
            loop = self._future.get_loop()
            loop.call_soon_threadsafe(self._future.set_result, granted)

        self.destroy()

