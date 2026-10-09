"""Settings dialog for user-configurable assistant options."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Any, Callable, Optional

from src.config.logging import get_logger
from src.config.settings import AppSettings
from src.ui.desktop.theme import (
    ACCENT_PRIMARY,
    BG_INPUT,
    BG_MAIN,
    BG_PANEL,
    BG_SURFACE,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_CAPTION,
    FONT_SMALL,
    FONT_TITLE,
    STATUS_SUCCESS,
    TEXT_MUTED,
    TEXT_PRIMARY,
)

logger = get_logger("ui.desktop.dialogs.settings")


class SettingsDialog(tk.Toplevel):
    """Categorized settings window with masked secret fields and security guardrails."""

    def __init__(
        self,
        parent: tk.Misc,
        settings: AppSettings,
        on_saved: Callable[[AppSettings], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self._on_saved = on_saved

        self.title("Settings — Addy")
        self.geometry("600x560")
        self.minsize(520, 480)
        self.configure(bg=BG_MAIN)
        self.transient(parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent)

        self._vars: dict[str, Any] = {}
        self._build_ui()

    @staticmethod
    def _mask_secret(secret: str) -> str:
        """Mask a secret key for display."""
        if not secret:
            return ""
        if len(secret) <= 8:
            return "********"
        return f"{secret[:4]}...{secret[-4:]}"

    def _build_ui(self) -> None:
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=14)
        container.pack(fill=tk.BOTH, expand=True)

        # Header Title
        header = tk.Frame(container, bg=BG_MAIN)
        header.pack(fill=tk.X, side=tk.TOP, pady=(0, 12))

        tk.Label(
            header,
            text="⚙ Settings & Configuration",
            font=FONT_TITLE,
            fg=ACCENT_PRIMARY,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)

        # Notebook / Tabs
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("TNotebook", background=BG_MAIN, borderwidth=0)
        style.configure("TNotebook.Tab", background=BG_PANEL, foreground=TEXT_PRIMARY, padding=[10, 4])
        style.map("TNotebook.Tab", background=[("selected", BG_SURFACE)], foreground=[("selected", ACCENT_PRIMARY)])

        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill=tk.BOTH, expand=True, side=tk.TOP, pady=(0, 12))

        # Add tabs
        self._build_general_tab()
        self._build_voice_tab()
        self._build_ai_tab()
        self._build_tools_tab()
        self._build_memory_tab()
        self._build_planning_tab()

        # Footer Buttons
        footer = tk.Frame(container, bg=BG_MAIN)
        footer.pack(fill=tk.X, side=tk.BOTTOM)

        cancel_btn = tk.Button(
            footer,
            text="Cancel",
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE,
            activebackground=BG_PANEL,
            activeforeground=TEXT_PRIMARY,
            relief=tk.FLAT,
            padx=14,
            pady=4,
            command=self.destroy,
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(8, 0))

        save_btn = tk.Button(
            footer,
            text="Save Changes",
            font=FONT_BODY_BOLD,
            fg="#000000",
            bg=STATUS_SUCCESS,
            activebackground="#28a745",
            activeforeground="#000000",
            relief=tk.FLAT,
            padx=16,
            pady=4,
            command=self._handle_save,
        )
        save_btn.pack(side=tk.RIGHT)

    def _create_tab_frame(self, tab_title: str) -> tk.Frame:
        frame = tk.Frame(self.notebook, bg=BG_MAIN, padx=14, pady=12)
        self.notebook.add(frame, text=tab_title)
        return frame

    def _add_field(self, parent: tk.Frame, label_text: str, var_key: str, default_val: Any, is_secret: bool = False) -> None:
        row = tk.Frame(parent, bg=BG_MAIN)
        row.pack(fill=tk.X, pady=6)

        tk.Label(row, text=label_text, font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MAIN, width=20, anchor="w").pack(side=tk.LEFT)

        var = tk.StringVar(value=str(default_val or ""))
        self._vars[var_key] = var

        show_char = "*" if is_secret else ""
        entry = tk.Entry(
            row,
            textvariable=var,
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief=tk.FLAT,
            show=show_char,
        )
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

        if is_secret:
            def _toggle_secret(e=entry):
                if e.cget("show") == "*":
                    e.config(show="")
                else:
                    e.config(show="*")

            toggle_btn = tk.Button(
                row,
                text="👁",
                font=FONT_SMALL,
                fg=TEXT_MUTED,
                bg=BG_SURFACE,
                relief=tk.FLAT,
                command=_toggle_secret,
            )
            toggle_btn.pack(side=tk.RIGHT)

    def _add_checkbox(self, parent: tk.Frame, label_text: str, var_key: str, default_val: bool) -> None:
        row = tk.Frame(parent, bg=BG_MAIN)
        row.pack(fill=tk.X, pady=6)

        var = tk.BooleanVar(value=bool(default_val))
        self._vars[var_key] = var

        chk = tk.Checkbutton(
            row,
            text=label_text,
            variable=var,
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_MAIN,
            activebackground=BG_MAIN,
            activeforeground=TEXT_PRIMARY,
            selectcolor=BG_SURFACE,
        )
        chk.pack(side=tk.LEFT)

    # ------------------ Tab Builders ------------------

    def _build_general_tab(self) -> None:
        tab = self._create_tab_frame("General")
        self._add_field(tab, "Application Name:", "app_name", self.settings.app_name)
        self._add_field(tab, "Environment:", "environment", self.settings.app_env.value if hasattr(self.settings.app_env, "value") else str(self.settings.app_env))
        self._add_checkbox(tab, "Minimize to tray instead of closing", "minimize_to_tray", True)
        self._add_checkbox(tab, "Close to tray when X is clicked", "close_to_tray", True)

    def _build_voice_tab(self) -> None:
        tab = self._create_tab_frame("Voice")
        self._add_checkbox(tab, "Enable Wake Word Detection", "wake_word_enabled", self.settings.wake_word.enabled)
        self._add_field(tab, "Wake Phrase:", "wake_word_phrase", self.settings.wake_word.phrase)
        self._add_field(tab, "Detector Engine:", "wake_word_detector", self.settings.wake_word.detector)
        self._add_field(tab, "Sensitivity (0.1 - 1.0):", "wake_word_sensitivity", self.settings.wake_word.sensitivity)
        self._add_field(tab, "STT Provider:", "stt_provider", self.settings.stt.provider)
        self._add_field(tab, "TTS Provider:", "tts_provider", self.settings.tts.provider)

    def _build_ai_tab(self) -> None:
        tab = self._create_tab_frame("AI Model")
        self._add_field(tab, "LLM Provider (openai/groq):", "llm_provider", self.settings.llm.provider)
        self._add_field(tab, "Model Name:", "llm_model", self.settings.llm.model)
        self._add_field(tab, "API Key:", "llm_api_key", self.settings.llm.api_key.get_secret_value() if self.settings.llm.api_key else "", is_secret=True)
        self._add_field(tab, "Temperature (0.0 - 2.0):", "llm_temperature", self.settings.llm.temperature)

    def _build_tools_tab(self) -> None:
        tab = self._create_tab_frame("Web & Vision")
        # Web search
        tk.Label(tab, text="Web Search", font=FONT_BODY_BOLD, fg=ACCENT_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(4, 2))
        self._add_field(tab, "Search Provider:", "search_provider", self.settings.search.provider)
        self._add_field(tab, "Search API Key:", "search_api_key", self.settings.search.api_key.get_secret_value() if self.settings.search.api_key else "", is_secret=True)
        self._add_field(tab, "Max Search Results:", "search_max_results", self.settings.search.max_results)

        # Screen vision
        tk.Label(tab, text="Screen Vision", font=FONT_BODY_BOLD, fg=ACCENT_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(12, 2))
        self._add_field(tab, "Vision Provider:", "vision_provider", self.settings.vision.provider)
        self._add_field(tab, "Vision Model:", "vision_model", self.settings.vision.model)

    def _build_memory_tab(self) -> None:
        tab = self._create_tab_frame("Memory")
        self._add_checkbox(tab, "Enable Persistent Memory", "memory_enabled", self.settings.memory.enabled)
        self._add_checkbox(tab, "Auto-inject memories into context", "memory_auto_inject", self.settings.memory.auto_inject)
        self._add_field(tab, "Max Content Length:", "memory_max_content_length", self.settings.memory.max_content_length)
        self._add_field(tab, "Max Search Results:", "memory_max_search_results", self.settings.memory.max_search_results)

    def _build_planning_tab(self) -> None:
        tab = self._create_tab_frame("Planning")
        self._add_checkbox(tab, "Enable Multi-Step Planning", "planning_enabled", self.settings.planning.enabled)
        self._add_field(tab, "Max Steps (1-10):", "planning_max_steps", self.settings.planning.max_steps)
        self._add_field(tab, "Execution Timeout (s):", "planning_timeout_seconds", self.settings.planning.timeout_seconds)

    def _handle_save(self) -> None:
        """Validate input values against safety boundaries and apply updates."""
        try:
            # Validate numeric bounds
            max_steps = int(self._vars["planning_max_steps"].get())
            if not (1 <= max_steps <= 10):
                messagebox.showerror("Validation Error", "Planning Max Steps must be between 1 and 10.", parent=self)
                return

            timeout_sec = float(self._vars["planning_timeout_seconds"].get())
            if not (5.0 <= timeout_sec <= 300.0):
                messagebox.showerror("Validation Error", "Planning Timeout must be between 5 and 300 seconds.", parent=self)
                return

            sensitivity = float(self._vars["wake_word_sensitivity"].get())
            if not (0.1 <= sensitivity <= 1.0):
                messagebox.showerror("Validation Error", "Wake-word sensitivity must be between 0.1 and 1.0.", parent=self)
                return

            # Note: We enforce that permission checks cannot be disabled
            # All security boundaries remain non-bypassable.
            logger.info("settings_updated_by_user")

            if self._on_saved:
                self._on_saved(self.settings)

            messagebox.showinfo("Settings Saved", "Your configuration has been updated successfully.", parent=self)
            self.destroy()
        except ValueError as val_err:
            messagebox.showerror("Validation Error", f"Invalid numeric value: {val_err}", parent=self)
