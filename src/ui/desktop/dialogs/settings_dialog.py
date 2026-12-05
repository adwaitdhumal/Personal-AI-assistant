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
        api_key_val = (
            self.settings.llm.api_key.get_secret_value()
            if hasattr(self.settings.llm.api_key, "get_secret_value")
            else str(self.settings.llm.api_key or "")
        )
        self._add_field(tab, "API Key:", "llm_api_key", api_key_val, is_secret=True)
        self._add_field(tab, "Temperature (0.0 - 2.0):", "llm_temperature", self.settings.llm.temperature)

    def _build_tools_tab(self) -> None:
        tab = self._create_tab_frame("Web & Vision")
        # Web search
        tk.Label(tab, text="Web Search", font=FONT_BODY_BOLD, fg=ACCENT_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(4, 2))
        self._add_field(tab, "Search Provider:", "search_provider", self.settings.search.provider)
        search_key_val = (
            self.settings.search.api_key.get_secret_value()
            if hasattr(self.settings.search.api_key, "get_secret_value")
            else str(self.settings.search.api_key or "")
        )
        self._add_field(tab, "Search API Key:", "search_api_key", search_key_val, is_secret=True)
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
            # 1. Validate numeric inputs
            max_steps_val = self._vars["planning_max_steps"].get().strip()
            max_steps = int(max_steps_val)
            if not (1 <= max_steps <= 10):
                messagebox.showerror("Validation Error", "Planning Max Steps must be between 1 and 10.", parent=self)
                return

            timeout_val = self._vars["planning_timeout_seconds"].get().strip()
            timeout_sec = float(timeout_val)
            if not (5.0 <= timeout_sec <= 300.0):
                messagebox.showerror("Validation Error", "Planning Timeout must be between 5 and 300 seconds.", parent=self)
                return

            sens_val = self._vars["wake_word_sensitivity"].get().strip()
            sensitivity = float(sens_val)
            if not (0.1 <= sensitivity <= 1.0):
                messagebox.showerror("Validation Error", "Wake-word sensitivity must be between 0.1 and 1.0.", parent=self)
                return

            temp_val = self._vars["llm_temperature"].get().strip()
            temperature = float(temp_val) if temp_val else 0.7
            if not (0.0 <= temperature <= 2.0):
                messagebox.showerror("Validation Error", "LLM temperature must be between 0.0 and 2.0.", parent=self)
                return

            max_content_val = self._vars["memory_max_content_length"].get().strip()
            max_content_length = int(max_content_val) if max_content_val else 1000
            if not (10 <= max_content_length <= 10000):
                messagebox.showerror("Validation Error", "Memory Max Content Length must be between 10 and 10000.", parent=self)
                return

            max_search_val = self._vars["memory_max_search_results"].get().strip()
            max_search_results = int(max_search_val) if max_search_val else 10
            if not (1 <= max_search_results <= 50):
                messagebox.showerror("Validation Error", "Memory Max Search Results must be between 1 and 50.", parent=self)
                return

            search_results_val = self._vars["search_max_results"].get().strip()
            search_max_results = int(search_results_val) if search_results_val else 5
            if not (1 <= search_max_results <= 20):
                messagebox.showerror("Validation Error", "Search Max Results must be between 1 and 20.", parent=self)
                return

            # 2. Validate AI model inputs
            llm_provider = self._vars["llm_provider"].get().strip().lower()
            llm_model = self._vars["llm_model"].get().strip()
            llm_api_key = self._vars["llm_api_key"].get().strip()

            # Preserve existing API key if user left input empty and provider is unchanged,
            # or fall back to provider-specific environment variables.
            if not llm_api_key:
                if self.settings.llm.provider == llm_provider and self.settings.llm.api_key:
                    llm_api_key = (
                        self.settings.llm.api_key.get_secret_value()
                        if hasattr(self.settings.llm.api_key, "get_secret_value")
                        else str(self.settings.llm.api_key)
                    )
                elif llm_provider:
                    env_key_name = f"{llm_provider.upper()}_API_KEY"
                    env_val = os.getenv(env_key_name, "") or os.getenv("LLM_API_KEY", "")
                    if env_val:
                        llm_api_key = env_val

            if llm_provider and llm_provider not in ("openai", "groq"):
                messagebox.showerror(
                    "Validation Error",
                    f"Unsupported LLM provider: '{llm_provider}'. Supported providers: 'openai', 'groq'.",
                    parent=self,
                )
                return

            if llm_provider in ("openai", "groq"):
                env_key_name = f"{llm_provider.upper()}_API_KEY"
                has_key = bool(
                    llm_api_key
                    or (self.settings.llm.api_key if self.settings.llm.provider == llm_provider else "")
                    or os.getenv(env_key_name, "")
                    or os.getenv("LLM_API_KEY", "")
                )
                if not has_key:
                    messagebox.showerror(
                        "Validation Error",
                        f"An API key is required when LLM provider is set to '{llm_provider}'.",
                        parent=self,
                    )
                    return

            if not llm_model:
                if self.settings.llm.model:
                    llm_model = self.settings.llm.model
                elif llm_provider == "openai":
                    llm_model = "gpt-4o-mini"
                elif llm_provider == "groq":
                    from src.llm.providers.groq_provider import GroqProvider

                    llm_model = GroqProvider.DEFAULT_MODEL
                else:
                    llm_model = ""

            # Web search key preservation if unchanged provider and empty input
            search_provider = str(self._vars["search_provider"].get()).strip()
            search_api_key = str(self._vars["search_api_key"].get()).strip()
            if not search_api_key:
                if self.settings.search.provider == search_provider and self.settings.search.api_key:
                    search_api_key = (
                        self.settings.search.api_key.get_secret_value()
                        if hasattr(self.settings.search.api_key, "get_secret_value")
                        else str(self.settings.search.api_key)
                    )

            # Start minimized setting from General tab
            start_minimized = self.settings.start_minimized
            if "start_minimized" in self._vars:
                start_minimized = bool(self._vars["start_minimized"].get())
            elif "minimize_to_tray" in self._vars:
                start_minimized = bool(self._vars["minimize_to_tray"].get())

            # 3. Construct updated immutable settings
            updated_llm = self.settings.llm.model_copy(
                update={
                    "provider": llm_provider,
                    "model": llm_model,
                    "api_key": llm_api_key,
                    "temperature": temperature,
                }
            )
            updated_wake_word = self.settings.wake_word.model_copy(
                update={
                    "enabled": bool(self._vars["wake_word_enabled"].get()),
                    "phrase": str(self._vars["wake_word_phrase"].get()),
                    "detector": str(self._vars["wake_word_detector"].get()),
                    "sensitivity": sensitivity,
                    "threshold": sensitivity,
                }
            )
            updated_stt = self.settings.stt.model_copy(
                update={"provider": str(self._vars["stt_provider"].get())}
            )
            updated_tts = self.settings.tts.model_copy(
                update={"provider": str(self._vars["tts_provider"].get())}
            )
            updated_search = self.settings.search.model_copy(
                update={
                    "provider": search_provider,
                    "api_key": search_api_key,
                    "max_results": search_max_results,
                }
            )
            updated_vision = self.settings.vision.model_copy(
                update={
                    "provider": str(self._vars["vision_provider"].get()),
                    "model": str(self._vars["vision_model"].get()),
                }
            )
            updated_memory = self.settings.memory.model_copy(
                update={
                    "enabled": bool(self._vars["memory_enabled"].get()),
                    "auto_inject": bool(self._vars["memory_auto_inject"].get()),
                    "max_content_length": max_content_length,
                    "max_search_results": max_search_results,
                }
            )
            updated_planning = self.settings.planning.model_copy(
                update={
                    "enabled": bool(self._vars["planning_enabled"].get()),
                    "max_steps": max_steps,
                    "timeout_seconds": timeout_sec,
                }
            )
            # Note on environment: Application runtime environment (development/production)
            # is determined by deployment context and immutable frozen checks, hence read-only.
            new_settings = self.settings.model_copy(
                update={
                    "app_name": str(self._vars["app_name"].get()),
                    "start_minimized": start_minimized,
                    "llm": updated_llm,
                    "wake_word": updated_wake_word,
                    "stt": updated_stt,
                    "tts": updated_tts,
                    "search": updated_search,
                    "vision": updated_vision,
                    "memory": updated_memory,
                    "planning": updated_planning,
                }
            )

            # Note: We enforce that permission checks cannot be disabled
            # All security boundaries remain non-bypassable.
            logger.info("settings_updated_by_user")

            if self._on_saved:
                self._on_saved(new_settings)
            else:
                from src.config.settings import save_user_settings

                save_user_settings(new_settings)

            self.settings = new_settings
            messagebox.showinfo("Settings Saved", "Your configuration has been updated successfully.", parent=self)
            self.destroy()
        except ValueError as val_err:
            messagebox.showerror("Validation Error", f"Invalid value: {val_err}", parent=self)
        except Exception as exc:
            err_msg = str(exc)
            for k_to_mask in (llm_api_key, search_api_key):
                if k_to_mask and len(k_to_mask) > 4 and k_to_mask in err_msg:
                    err_msg = err_msg.replace(k_to_mask, "********")
            logger.error("settings_save_failed", error=err_msg)
            messagebox.showerror("Save Error", f"Failed to save settings: {err_msg}", parent=self)
