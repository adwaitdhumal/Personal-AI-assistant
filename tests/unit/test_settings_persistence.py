"""Unit tests for Settings dialog extraction, persistence, and orchestrator lifecycle."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tkinter as tk
from unittest.mock import MagicMock, patch

import pytest

if sys.platform == "win32":
    for _lib_var in ("TCL_LIBRARY", "TK_LIBRARY"):
        if _lib_var in os.environ:
            os.environ[_lib_var] = os.environ[_lib_var].replace("\\", "/")

from src.config.settings import (
    AppSettings,
    clear_settings_cache,
    get_settings,
    load_user_settings,
    save_user_settings,
)
from src.ui.desktop.app import DesktopApp
from src.ui.desktop.dialogs.settings_dialog import SettingsDialog
from src.utils.paths import get_default_config_path


@pytest.fixture(scope="module")
def _shared_tk_root():
    """Create a single headless Tk root for widget testing across the module."""
    root = tk.Tk()
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass


@pytest.fixture
def tk_root(_shared_tk_root):
    """Provide the module-level Tk root, cleaning up child toplevels after each test."""
    yield _shared_tk_root
    for child in list(_shared_tk_root.winfo_children()):
        try:
            child.destroy()
        except Exception:
            pass
    try:
        _shared_tk_root.update_idletasks()
    except Exception:
        pass



@pytest.fixture(autouse=True)
def _isolate_settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Ensure each test runs with an isolated temporary SETTINGS_FILE and fresh cache."""
    test_settings_path = tmp_path / "settings.json"
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    monkeypatch.setenv("SETTINGS_FILE", str(test_settings_path))
    monkeypatch.setenv("ENV_FILE", str(empty_env))
    clear_settings_cache()
    yield test_settings_path
    clear_settings_cache()


class TestSettingsPersistenceStore:
    """Tests for settings persistence to disk and layered loading."""

    def test_save_and_reload_user_settings(self, _isolate_settings_file: Path) -> None:
        """Verify saving settings to JSON persists values that reload into fresh AppSettings."""
        initial = AppSettings()
        assert initial.llm.provider == ""

        # Update LLM settings
        new_llm = initial.llm.model_copy(
            update={
                "provider": "groq",
                "model": "llama-3.3-70b-versatile",
                "api_key": "gsk_test_key_12345678",
                "temperature": 0.4,
            }
        )
        updated = initial.model_copy(update={"llm": new_llm})

        saved_path = save_user_settings(updated)
        assert saved_path == _isolate_settings_file
        assert saved_path.is_file()

        # Inspect persisted JSON content directly
        raw_data = load_user_settings()
        assert raw_data["llm"]["provider"] == "groq"
        assert raw_data["llm"]["model"] == "llama-3.3-70b-versatile"
        assert raw_data["llm"]["api_key"] == "gsk_test_key_12345678"
        assert raw_data["llm"]["temperature"] == 0.4

        # Reloading AppSettings should pick up JSON values
        reloaded = AppSettings()
        assert reloaded.llm.provider == "groq"
        assert reloaded.llm.model == "llama-3.3-70b-versatile"
        assert reloaded.llm.api_key == "gsk_test_key_12345678"
        assert reloaded.llm.temperature == 0.4

    def test_precedence_order(self, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Verify priority: explicit kwargs > env vars > json config > defaults."""
        # 1. Save to JSON config
        base = AppSettings()
        updated = base.model_copy(
            update={"llm": base.llm.model_copy(update={"model": "json-model", "provider": "groq"})}
        )
        save_user_settings(updated)

        loaded_from_json = AppSettings()
        assert loaded_from_json.llm.model == "json-model"

        # 2. Environment variable overrides JSON config
        monkeypatch.setenv("LLM_MODEL", "env-model")
        loaded_from_env = AppSettings()
        assert loaded_from_env.llm.model == "env-model"
        assert loaded_from_env.llm.provider == "groq"  # Non-overridden key still comes from JSON

        # 3. Explicit kwargs override both env var and JSON config
        loaded_from_kwargs = AppSettings(llm={"model": "kwarg-model", "provider": "openai"})
        assert loaded_from_kwargs.llm.model == "kwarg-model"
        assert loaded_from_kwargs.llm.provider == "openai"

    def test_corrupted_json_config_falls_back_safely(self, _isolate_settings_file: Path) -> None:
        """Verify corrupted JSON config does not crash AppSettings construction."""
        _isolate_settings_file.write_text("{bad json syntax", encoding="utf-8")

        # Must not raise JSONDecodeError; falls back to defaults
        settings = AppSettings()
        assert settings.llm.provider == ""
        assert load_user_settings() == {}

    def test_nonexistent_config_returns_defaults(self, _isolate_settings_file: Path) -> None:
        """Verify missing config file returns empty dict and loads normal defaults."""
        assert not _isolate_settings_file.exists()
        assert load_user_settings() == {}
        settings = AppSettings()
        assert settings.llm.provider == ""

    def test_utf8_bom_settings_file_restores_tts_provider(
        self, _isolate_settings_file: Path
    ) -> None:
        """Verify settings JSON encoded with UTF-8 BOM loads cleanly and restores tts.provider = 'sapi'."""
        bom_bytes = (
            b"\xef\xbb\xbf"
            + json.dumps({
                "tts": {"provider": "sapi"},
                "llm": {"provider": "groq", "model": "llama-3.3-70b-versatile"},
            }).encode("utf-8")
        )
        _isolate_settings_file.write_bytes(bom_bytes)

        # load_user_settings should cleanly parse the UTF-8 BOM file
        raw_data = load_user_settings()
        assert raw_data["tts"]["provider"] == "sapi"
        assert raw_data["llm"]["provider"] == "groq"

        # AppSettings constructor should restore tts.provider without environment variable overrides
        settings = AppSettings()
        assert settings.tts.provider == "sapi"
        assert settings.llm.provider == "groq"
        assert settings.llm.model == "llama-3.3-70b-versatile"

    def test_utf8_bom_corrupted_json_config_falls_back_safely(
        self, _isolate_settings_file: Path
    ) -> None:
        """Verify corrupted JSON with UTF-8 BOM does not crash AppSettings and falls back safely."""
        bom_corrupted_bytes = b"\xef\xbb\xbf{bad json syntax"
        _isolate_settings_file.write_bytes(bom_corrupted_bytes)

        # Must not raise JSONDecodeError; falls back to default empty settings
        settings = AppSettings()
        assert settings.tts.provider == ""
        assert settings.llm.provider == ""
        assert load_user_settings() == {}

    def test_non_dict_json_structure_falls_back_safely(self, _isolate_settings_file: Path) -> None:
        """Verify JSON containing a list instead of a dict falls back safely to defaults."""
        _isolate_settings_file.write_text("[1, 2, 3]", encoding="utf-8")
        settings = AppSettings()
        assert settings.llm.provider == ""
        assert load_user_settings() == {}

    def test_provider_specific_env_key_resolution(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Verify setting provider resolves to corresponding {PROVIDER}_API_KEY if api_key is empty."""
        monkeypatch.setenv("GROQ_API_KEY", "gsk_env_resolved_key")
        settings = AppSettings(llm={"provider": "groq"})
        assert settings.llm.api_key == "gsk_env_resolved_key"

    def test_empty_json_api_key_does_not_shadow_env_key(
        self, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify an empty string for api_key in JSON config does not shadow environment variables."""
        monkeypatch.setenv("GROQ_API_KEY", "gsk_live_env_key")
        _isolate_settings_file.write_text(
            json.dumps({"llm": {"provider": "groq", "api_key": ""}}),
            encoding="utf-8",
        )
        settings = AppSettings()
        assert settings.llm.provider == "groq"
        assert settings.llm.api_key == "gsk_live_env_key"

    def test_groq_api_key_loaded_from_dotenv_when_os_env_unset(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify GROQ_API_KEY from .env is resolved for Groq provider when OS env is unset."""
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        monkeypatch.delenv("LLM_API_KEY", raising=False)

        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text(
            "LLM_PROVIDER=groq\nLLM_MODEL=llama-3.3-70b-versatile\nGROQ_API_KEY=gsk_dotenv_secret_12345\n",
            encoding="utf-8",
        )

        settings = AppSettings(_env_file=str(custom_dotenv))
        assert settings.llm.provider == "groq"
        assert settings.llm.model == "llama-3.3-70b-versatile"
        assert settings.llm.api_key == "gsk_dotenv_secret_12345"

    def test_os_env_takes_precedence_over_dotenv_for_groq(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify Windows OS env var overrides .env value."""
        monkeypatch.setenv("GROQ_API_KEY", "gsk_os_environment_priority")

        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text(
            "LLM_PROVIDER=groq\nGROQ_API_KEY=gsk_dotenv_lower_priority\n",
            encoding="utf-8",
        )

        settings = AppSettings(_env_file=str(custom_dotenv))
        assert settings.llm.provider == "groq"
        assert settings.llm.api_key == "gsk_os_environment_priority"

    def test_stale_json_key_does_not_override_dotenv_or_os_env(
        self, tmp_path: Path, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify stale key in settings.json never overrides .env or OS environment variables."""
        # 1. Write stale key to settings.json
        _isolate_settings_file.write_text(
            json.dumps({"llm": {"provider": "groq", "api_key": "gsk_stale_18_char_key"}}),
            encoding="utf-8",
        )

        # 2. Case A: .env provides fresh key, OS env is unset -> .env wins over stale JSON
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text("LLM_PROVIDER=groq\nGROQ_API_KEY=gsk_fresh_dotenv_key\n", encoding="utf-8")

        settings_dotenv = AppSettings(_env_file=str(custom_dotenv))
        assert settings_dotenv.llm.provider == "groq"
        assert settings_dotenv.llm.api_key == "gsk_fresh_dotenv_key"

        # 3. Case B: OS env provides key -> OS env wins over stale JSON
        monkeypatch.setenv("GROQ_API_KEY", "gsk_fresh_os_key")
        settings_os = AppSettings(_env_file=str(custom_dotenv))
        assert settings_os.llm.provider == "groq"
        assert settings_os.llm.api_key == "gsk_fresh_os_key"

    def test_openai_api_key_supported_symmetrically(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify OPENAI_API_KEY is resolved from .env and OS env symmetrically with GROQ_API_KEY."""
        # A. Resolving from .env
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        custom_dotenv = tmp_path / "custom_openai.env"
        custom_dotenv.write_text("LLM_PROVIDER=openai\nOPENAI_API_KEY=sk-openai-dotenv-key\n", encoding="utf-8")

        settings = AppSettings(_env_file=str(custom_dotenv))
        assert settings.llm.provider == "openai"
        assert settings.llm.api_key == "sk-openai-dotenv-key"

        # B. OS env overriding .env
        monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-os-key")
        settings_override = AppSettings(_env_file=str(custom_dotenv))
        assert settings_override.llm.provider == "openai"
        assert settings_override.llm.api_key == "sk-openai-os-key"

    def test_explicit_kwargs_override_all_layers(
        self, tmp_path: Path, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify constructor kwargs override OS env, .env, and persisted JSON."""
        monkeypatch.setenv("GROQ_API_KEY", "gsk_os_key")
        _isolate_settings_file.write_text(
            json.dumps({"llm": {"provider": "groq", "api_key": "gsk_json_key"}}),
            encoding="utf-8",
        )
        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text("LLM_PROVIDER=groq\nGROQ_API_KEY=gsk_dotenv_key\n", encoding="utf-8")

        settings = AppSettings(
            llm={"provider": "groq", "api_key": "gsk_explicit_constructor_key"},
            _env_file=str(custom_dotenv),
        )
        assert settings.llm.provider == "groq"
        assert settings.llm.api_key == "gsk_explicit_constructor_key"

    def test_saved_unrelated_settings_preserved_with_layered_keys(
        self, tmp_path: Path, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify non-secret user settings (start_minimized, planning, audio) are preserved."""
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        _isolate_settings_file.write_text(
            json.dumps({
                "start_minimized": False,
                "planning": {"enabled": False, "max_steps": 3},
                "audio": {"record_timeout": 15.0},
                "llm": {"provider": "groq", "api_key": "gsk_stale"},
            }),
            encoding="utf-8",
        )
        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text("LLM_PROVIDER=groq\nGROQ_API_KEY=gsk_dotenv_fresh\n", encoding="utf-8")

        settings = AppSettings(_env_file=str(custom_dotenv))
        assert settings.start_minimized is False
        assert settings.planning.enabled is False
        assert settings.planning.max_steps == 3
        assert settings.audio.record_timeout == 15.0
        assert settings.llm.provider == "groq"
        assert settings.llm.api_key == "gsk_dotenv_fresh"

    def test_real_dotenv_resolves_groq_key_when_os_env_unset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify the repository's real .env file resolves the 56-char Groq key when OS env is unset."""
        monkeypatch.delenv("ENV_FILE", raising=False)
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        monkeypatch.delenv("LLM_API_KEY", raising=False)

        clear_settings_cache()
        settings = get_settings()
        assert settings.llm.provider == "groq"
        assert len(settings.llm.api_key) == 56
        assert settings.llm.api_key.startswith("gsk_")

    def test_wake_word_precedence_os_env_overrides_dotenv_and_json(
        self, tmp_path: Path, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify OS env vars take top precedence for wake-word configuration."""
        _isolate_settings_file.write_text(
            json.dumps({"wake_word": {"temporal_verification_frames": 2, "threshold": 0.5}}),
            encoding="utf-8",
        )
        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text(
            "WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES=3\nWAKE_WORD_THRESHOLD=0.60\n",
            encoding="utf-8",
        )
        monkeypatch.setenv("WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES", "5")
        monkeypatch.setenv("WAKE_WORD_THRESHOLD", "0.70")

        settings = AppSettings(_env_file=str(custom_dotenv))
        assert settings.wake_word.temporal_verification_frames == 5
        assert settings.wake_word.threshold == 0.70
        assert settings.wake_word.sensitivity == 0.70

    def test_wake_word_precedence_dotenv_overrides_json(
        self, tmp_path: Path, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify .env values override persisted settings.json."""
        monkeypatch.delenv("WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES", raising=False)
        monkeypatch.delenv("WAKE_WORD_THRESHOLD", raising=False)
        monkeypatch.delenv("WAKE_WORD_SENSITIVITY", raising=False)

        _isolate_settings_file.write_text(
            json.dumps({"wake_word": {"temporal_verification_frames": 2, "threshold": 0.5}}),
            encoding="utf-8",
        )
        custom_dotenv = tmp_path / "custom.env"
        custom_dotenv.write_text(
            "WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES=4\nWAKE_WORD_THRESHOLD=0.55\n",
            encoding="utf-8",
        )

        settings = AppSettings(_env_file=str(custom_dotenv))
        assert settings.wake_word.temporal_verification_frames == 4
        assert settings.wake_word.threshold == 0.55
        assert settings.wake_word.sensitivity == 0.55

    def test_wake_word_legacy_json_upgraded_to_calibrated_baseline(
        self, tmp_path: Path, _isolate_settings_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify uncalibrated legacy values (T=2, threshold=0.5) in JSON upgrade to calibrated T=4, 0.55."""
        monkeypatch.delenv("WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES", raising=False)
        monkeypatch.delenv("WAKE_WORD_THRESHOLD", raising=False)
        monkeypatch.delenv("WAKE_WORD_SENSITIVITY", raising=False)

        _isolate_settings_file.write_text(
            json.dumps({"wake_word": {"temporal_verification_frames": 2, "threshold": 0.5}}),
            encoding="utf-8",
        )
        empty_dotenv = tmp_path / "empty.env"
        empty_dotenv.write_text("", encoding="utf-8")

        settings = AppSettings(_env_file=str(empty_dotenv))
        assert settings.wake_word.temporal_verification_frames == 4
        assert settings.wake_word.threshold == 0.55
        assert settings.wake_word.sensitivity == 0.55



class TestSettingsDialogExtraction:
    """Tests for UI value extraction, validation, and error handling in SettingsDialog."""

    def test_dialog_extracts_and_propagates_all_ai_fields(self, tk_root, _isolate_settings_file: Path) -> None:
        """Verify _handle_save extracts modified fields from self._vars and calls on_saved."""
        initial = AppSettings()
        saved_settings: list[AppSettings] = []

        def _on_saved_cb(s: AppSettings) -> None:
            saved_settings.append(s)

        dialog = SettingsDialog(parent=tk_root, settings=initial, on_saved=_on_saved_cb)

        # Populate AI fields
        dialog._vars["llm_provider"].set("groq")
        dialog._vars["llm_model"].set("llama-3.3-70b-versatile")
        dialog._vars["llm_api_key"].set("gsk_secret_123456")
        dialog._vars["llm_temperature"].set("0.3")

        # Populate other required fields with valid values
        dialog._vars["planning_max_steps"].set("4")
        dialog._vars["planning_timeout_seconds"].set("45.0")
        dialog._vars["wake_word_sensitivity"].set("0.65")
        dialog._vars["memory_max_content_length"].set("500")
        dialog._vars["memory_max_search_results"].set("8")
        dialog._vars["search_max_results"].set("7")

        with patch("tkinter.messagebox.showinfo"):
            dialog._handle_save()

        assert len(saved_settings) == 1
        result = saved_settings[0]

        # Verify AI model fields
        assert result.llm.provider == "groq"
        assert result.llm.model == "llama-3.3-70b-versatile"
        assert result.llm.api_key == "gsk_secret_123456"
        assert result.llm.temperature == 0.3

        # Verify other tab fields
        assert result.planning.max_steps == 4
        assert result.planning.timeout_seconds == 45.0
        assert result.wake_word.sensitivity == 0.65
        assert result.memory.max_content_length == 500
        assert result.memory.max_search_results == 8
        assert result.search.max_results == 7

    def test_validation_rejects_unsupported_provider(self, tk_root) -> None:
        """Verify unsupported provider name shows error and prevents save."""
        dialog = SettingsDialog(parent=tk_root, settings=AppSettings())
        dialog._vars["llm_provider"].set("unsupported-llm")

        with patch("tkinter.messagebox.showerror") as mock_err, patch("tkinter.messagebox.showinfo") as mock_info:
            dialog._handle_save()
            mock_err.assert_called_once()
            assert "Unsupported LLM provider" in mock_err.call_args[0][1]
            mock_info.assert_not_called()

    def test_validation_rejects_missing_api_key(self, tk_root, monkeypatch: pytest.MonkeyPatch) -> None:
        """Verify selecting groq or openai without API key shows error and prevents save."""
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        dialog = SettingsDialog(parent=tk_root, settings=AppSettings())
        dialog._vars["llm_provider"].set("openai")
        dialog._vars["llm_api_key"].set("")

        with patch("tkinter.messagebox.showerror") as mock_err, patch("tkinter.messagebox.showinfo") as mock_info:
            dialog._handle_save()
            mock_err.assert_called_once()
            assert "API key is required" in mock_err.call_args[0][1]
            mock_info.assert_not_called()

    def test_validation_rejects_out_of_bounds_temperature(self, tk_root) -> None:
        """Verify temperature outside [0.0, 2.0] is rejected."""
        dialog = SettingsDialog(parent=tk_root, settings=AppSettings())
        dialog._vars["llm_temperature"].set("2.5")

        with patch("tkinter.messagebox.showerror") as mock_err:
            dialog._handle_save()
            mock_err.assert_called_once()
            assert "temperature" in mock_err.call_args[0][1].lower()

    def test_validation_rejects_out_of_bounds_planning_steps(self, tk_root) -> None:
        """Verify planning max steps outside [1, 10] is rejected."""
        dialog = SettingsDialog(parent=tk_root, settings=AppSettings())
        dialog._vars["planning_max_steps"].set("15")

        with patch("tkinter.messagebox.showerror") as mock_err:
            dialog._handle_save()
            mock_err.assert_called_once()
            assert "Planning Max Steps" in mock_err.call_args[0][1]

    def test_dialog_cancel_preserves_settings(self, tk_root, _isolate_settings_file: Path) -> None:
        """Verify closing/canceling dialog makes no disk or setting changes."""
        initial = AppSettings()
        dialog = SettingsDialog(parent=tk_root, settings=initial)
        dialog._vars["llm_provider"].set("groq")

        # Simulate clicking Cancel (which calls destroy)
        dialog.destroy()

        assert not _isolate_settings_file.exists()
        reloaded = AppSettings()
        assert reloaded.llm.provider == ""

    def test_empty_api_key_preserves_existing_key_for_same_provider(self, tk_root) -> None:
        """Verify empty API-key entry does not accidentally wipe out an existing key."""
        existing = AppSettings(
            llm={"provider": "groq", "model": "test-model", "api_key": "gsk_existing_key_secret"}
        )
        saved: list[AppSettings] = []
        dialog = SettingsDialog(parent=tk_root, settings=existing, on_saved=lambda s: saved.append(s))

        # User clears the API key input (or leaves it blank)
        dialog._vars["llm_api_key"].set("")
        # User changes temperature
        dialog._vars["llm_temperature"].set("1.2")

        with patch("tkinter.messagebox.showinfo"):
            dialog._handle_save()

        assert len(saved) == 1
        assert saved[0].llm.api_key == "gsk_existing_key_secret"
        assert saved[0].llm.temperature == 1.2

    def test_groq_default_model_uses_provider_constant(self, tk_root) -> None:
        """Verify empty model for Groq falls back to GroqProvider.DEFAULT_MODEL."""
        from src.llm.providers.groq_provider import GroqProvider

        saved: list[AppSettings] = []
        dialog = SettingsDialog(parent=tk_root, settings=AppSettings(), on_saved=lambda s: saved.append(s))
        dialog._vars["llm_provider"].set("groq")
        dialog._vars["llm_model"].set("")
        dialog._vars["llm_api_key"].set("gsk_key")

        with patch("tkinter.messagebox.showinfo"):
            dialog._handle_save()

        assert len(saved) == 1
        assert saved[0].llm.model == GroqProvider.DEFAULT_MODEL

    def test_empty_api_key_resolves_env_key_for_new_provider(self, tk_root, monkeypatch: pytest.MonkeyPatch) -> None:
        """Verify user selecting a provider with empty API key resolves from environment without error."""
        monkeypatch.setenv("GROQ_API_KEY", "gsk_auto_detected_env_key")
        saved: list[AppSettings] = []
        dialog = SettingsDialog(parent=tk_root, settings=AppSettings(), on_saved=lambda s: saved.append(s))
        dialog._vars["llm_provider"].set("groq")
        dialog._vars["llm_api_key"].set("")

        with patch("tkinter.messagebox.showinfo"):
            dialog._handle_save()

        assert len(saved) == 1
        assert saved[0].llm.provider == "groq"
        assert saved[0].llm.api_key == "gsk_auto_detected_env_key"


class TestDesktopAppOrchestratorLifecycle:
    """Tests for DesktopApp.apply_updated_settings and orchestrator refresh."""

    def test_apply_updated_settings_initializes_orchestrator(self, _isolate_settings_file: Path) -> None:
        """Verify applying valid settings initializes previously deferred orchestrator and persists."""
        app = DesktopApp(settings=AppSettings(), headless=True)
        assert app.orchestrator is None

        # Build updated settings with Groq provider
        updated = app.settings.model_copy(
            update={
                "llm": app.settings.llm.model_copy(
                    update={
                        "provider": "groq",
                        "model": "llama-3.3-70b-versatile",
                        "api_key": "gsk_valid_key_test_12345",
                    }
                )
            }
        )

        with patch("src.llm.providers.openai_provider.AsyncOpenAI"):
            app.apply_updated_settings(updated, persist=True)

        assert app.orchestrator is not None
        assert app.planner is not None
        assert app.settings.llm.provider == "groq"
        assert _isolate_settings_file.is_file()

        # Check persistence
        raw = load_user_settings()
        assert raw["llm"]["provider"] == "groq"
        assert raw["llm"]["api_key"] == "gsk_valid_key_test_12345"

        app.shutdown()

    def test_apply_updated_settings_updates_existing_voice_assistant(self, _isolate_settings_file: Path) -> None:
        """Verify applying updated settings updates voice assistant's orchestrator reference."""
        app = DesktopApp(settings=AppSettings(), headless=True)
        mock_voice = MagicMock()
        app.voice_assistant = mock_voice

        updated = app.settings.model_copy(
            update={
                "llm": app.settings.llm.model_copy(
                    update={
                        "provider": "groq",
                        "model": "llama-3.3-70b-versatile",
                        "api_key": "gsk_valid_key_test_12345",
                    }
                )
            }
        )

        with patch("src.llm.providers.openai_provider.AsyncOpenAI"):
            app.apply_updated_settings(updated, persist=False)

        assert app.orchestrator is not None
        assert mock_voice.orchestrator == app.orchestrator
        app.shutdown()

    def test_apply_updated_settings_rollback_on_failure(self, _isolate_settings_file: Path) -> None:
        """Verify that if refresh fails, settings roll back to previous state and file is untouched."""
        original = AppSettings()
        app = DesktopApp(settings=original, headless=True)

        bad_settings = original.model_copy(
            update={
                "llm": original.llm.model_copy(
                    update={
                        "provider": "groq",
                        "model": "llama-3.3-70b-versatile",
                        "api_key": "gsk_key",
                    }
                )
            }
        )

        with patch("src.llm.providers.factory.create_llm_provider", side_effect=RuntimeError("Provider init failed")):
            with pytest.raises(RuntimeError, match="Provider init failed"):
                app.apply_updated_settings(bad_settings, persist=True)

        # Settings must roll back to original
        assert app.settings == original
        assert not _isolate_settings_file.exists()
        app.shutdown()

    def test_apply_updated_settings_empty_provider_resets_orchestrator(self) -> None:
        """Verify setting provider to empty resets orchestrator and planner to None."""
        app = DesktopApp(settings=AppSettings(), headless=True)
        app.orchestrator = MagicMock()
        app.planner = MagicMock()

        empty_settings = app.settings.model_copy(
            update={"llm": app.settings.llm.model_copy(update={"provider": ""})}
        )
        app.apply_updated_settings(empty_settings, persist=False)

        assert app.orchestrator is None
        assert app.planner is None
        app.shutdown()

    def test_rollback_on_disk_write_failure(self, _isolate_settings_file: Path) -> None:
        """Verify that if saving to disk fails, orchestrator and settings roll back."""
        original = AppSettings()
        app = DesktopApp(settings=original, headless=True)
        assert app.orchestrator is None

        new_settings = original.model_copy(
            update={
                "llm": original.llm.model_copy(
                    update={
                        "provider": "groq",
                        "model": "test-model",
                        "api_key": "gsk_key",
                    }
                )
            }
        )

        with patch("src.llm.providers.openai_provider.AsyncOpenAI"):
            with patch("src.config.settings.save_user_settings", side_effect=OSError("Disk full")):
                with pytest.raises(OSError, match="Disk full"):
                    app.apply_updated_settings(new_settings, persist=True)

        assert app.settings == original
        assert app.orchestrator is None
        app.shutdown()


class TestSecretMaskingAndLoggingSafety:
    """Tests ensuring API keys and secrets are never leaked into logs."""

    def test_api_keys_not_leaked_in_logs(self, tk_root, _isolate_settings_file: Path) -> None:
        """Verify log records generated during save do not contain the plain secret key."""
        initial = AppSettings()
        dialog = SettingsDialog(parent=tk_root, settings=initial)
        secret_key = "gsk_super_secret_value_xyz999"

        dialog._vars["llm_provider"].set("groq")
        dialog._vars["llm_model"].set("llama-3.3-70b-versatile")
        dialog._vars["llm_api_key"].set(secret_key)

        with patch("tkinter.messagebox.showinfo"):
            with patch("src.ui.desktop.dialogs.settings_dialog.logger.info") as mock_dialog_log:
                dialog._handle_save()

                for call in mock_dialog_log.call_args_list:
                    # Check that secret_key is not in any positional or keyword arg
                    call_str = str(call)
                    assert secret_key not in call_str

    def test_api_key_masked_in_save_error_dialog(self, tk_root) -> None:
        """Verify exception message containing API key is masked in error dialog."""
        secret_key = "gsk_super_secret_key_to_mask"
        dialog = SettingsDialog(
            parent=tk_root,
            settings=AppSettings(),
            on_saved=MagicMock(side_effect=RuntimeError(f"Connection failed with key {secret_key}")),
        )
        dialog._vars["llm_provider"].set("groq")
        dialog._vars["llm_api_key"].set(secret_key)

        with patch("tkinter.messagebox.showerror") as mock_err:
            dialog._handle_save()
            mock_err.assert_called_once()
            dialog_msg = mock_err.call_args[0][1]
            assert secret_key not in dialog_msg
            assert "********" in dialog_msg
