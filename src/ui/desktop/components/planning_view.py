"""Multi-step planning progress widget.

Displays bounded step progress, statuses, and cancel controls during
compound plan execution without revealing hidden chain-of-thought.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from src.planning.models import Plan, StepStatus
from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_PANEL,
    BG_SURFACE,
    FONT_BODY,
    FONT_CAPTION,
    FONT_SMALL,
    FONT_TITLE,
    STATUS_ERROR,
    STATUS_IDLE,
    STATUS_PROCESSING,
    STATUS_SUCCESS,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


class PlanningProgressWidget(tk.Frame):
    """Widget rendering active multi-step plan progress."""

    _STATUS_ICONS = {
        StepStatus.PENDING: ("○", STATUS_IDLE),
        StepStatus.RUNNING: ("●", ACCENT_PRIMARY),
        StepStatus.COMPLETED: ("✓", STATUS_SUCCESS),
        StepStatus.FAILED: ("✗", STATUS_ERROR),
        StepStatus.SKIPPED: ("-", TEXT_MUTED),
        StepStatus.CANCELLED: ("⊘", STATUS_ERROR),
    }

    def __init__(
        self,
        master: tk.Misc,
        on_cancel: Callable[[], None] | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(master, bg=BG_PANEL, padx=14, pady=10, **kwargs)
        self._on_cancel = on_cancel

        # Header: Title + Cancel Button
        header = tk.Frame(self, bg=BG_PANEL)
        header.pack(fill=tk.X, side=tk.TOP, pady=(0, 6))

        self._title_label = tk.Label(
            header,
            text="Working on your request",
            font=FONT_TITLE,
            fg=ACCENT_PRIMARY,
            bg=BG_PANEL,
        )
        self._title_label.pack(side=tk.LEFT)

        self._cancel_btn = tk.Button(
            header,
            text="Cancel Plan",
            font=FONT_SMALL,
            fg=STATUS_ERROR,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=STATUS_ERROR,
            relief=tk.FLAT,
            padx=6,
            pady=2,
            command=self._handle_cancel,
        )
        self._cancel_btn.pack(side=tk.RIGHT)

        # Objective label
        self._objective_label = tk.Label(
            self,
            text="",
            font=FONT_CAPTION,
            fg=TEXT_MUTED,
            bg=BG_PANEL,
            anchor="w",
            wraplength=380,
        )
        self._objective_label.pack(fill=tk.X, side=tk.TOP, pady=(0, 8))

        # Steps Container
        self._steps_container = tk.Frame(self, bg=BG_PANEL)
        self._steps_container.pack(fill=tk.X, side=tk.TOP)

        self._step_labels: dict[str, tuple[tk.Label, tk.Label]] = {}
        self.pack_forget()

    @property
    def is_visible(self) -> bool:
        """True if the widget is currently packed and visible."""
        return bool(self.winfo_ismapped())

    def _handle_cancel(self) -> None:
        if self._on_cancel:
            self._on_cancel()
        self._cancel_btn.config(state=tk.DISABLED, text="Cancelling…")

    def show_plan(self, plan: Plan) -> None:
        """Populate and display the plan steps."""
        self._objective_label.config(text=f"Objective: {plan.objective}")
        self._cancel_btn.config(state=tk.NORMAL, text="Cancel Plan")

        # Clear existing step widgets
        for widget in self._steps_container.winfo_children():
            widget.destroy()
        self._step_labels.clear()

        # Render each step row
        for step in plan.steps:
            row = tk.Frame(self._steps_container, bg=BG_PANEL)
            row.pack(fill=tk.X, side=tk.TOP, pady=2)

            icon, color = self._STATUS_ICONS.get(step.status, ("○", STATUS_IDLE))

            icon_lbl = tk.Label(
                row,
                text=icon,
                font=FONT_BODY,
                fg=color,
                bg=BG_PANEL,
                width=2,
            )
            icon_lbl.pack(side=tk.LEFT, padx=(0, 6))

            desc_lbl = tk.Label(
                row,
                text=step.description,
                font=FONT_CAPTION,
                fg=TEXT_PRIMARY if step.status == StepStatus.RUNNING else TEXT_MUTED,
                bg=BG_PANEL,
                anchor="w",
            )
            desc_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

            self._step_labels[step.step_id] = (icon_lbl, desc_lbl)

        self.pack(fill=tk.X, side=tk.BOTTOM, padx=12, pady=6)

    def update_step_status(self, step_id: str, status: StepStatus) -> None:
        """Update the visual status icon and text color of a specific step."""
        if step_id in self._step_labels:
            icon_lbl, desc_lbl = self._step_labels[step_id]
            icon, color = self._STATUS_ICONS.get(status, ("○", STATUS_IDLE))
            icon_lbl.config(text=icon, fg=color)
            desc_lbl.config(fg=TEXT_PRIMARY if status == StepStatus.RUNNING else TEXT_MUTED)

    update_step = update_step_status

    def dismiss(self) -> None:
        """Hide the plan widget."""
        self.pack_forget()
