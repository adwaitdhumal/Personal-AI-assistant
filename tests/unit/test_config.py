"""Unit tests for the configuration system."""

from __future__ import annotations

import pytest

from src.config.settings import (
    AppSettings,
    Environment,
    LLMSettings,
    LoggingSettings,
    clear_settings_cache,
    get_settings,
)


class TestLoggingSettings:
    """Tests for LoggingSettings."""

    def test_defaults(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = LoggingSettings()
        assert settings.level == "INFO"
        assert settings.format == "console"

    def test_level_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LOG_LEVEL", "DEBUG")
        settings = LoggingSettings()
        assert settings.level == "DEBUG"

    def test_level_case_insensitive(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LOG_LEVEL", "warning")
        settings = LoggingSettings()
        assert settings.level == "WARNING"

    def test_format_json(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LOG_FORMAT", "json")
        settings = LoggingSettings()
        assert settings.format == "json"

    def test_invalid_level_rejected(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LOG_LEVEL", "VERBOSE")
        with pytest.raises(Exception):  # pydantic ValidationError
            LoggingSettings()

    def test_invalid_format_rejected(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LOG_FORMAT", "xml")
        with pytest.raises(Exception):
            LoggingSettings()

    def test_frozen(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = LoggingSettings()
        with pytest.raises(Exception):  # ValidationError on frozen model
            settings.level = "DEBUG"  # type: ignore[misc]


class TestLLMSettings:
    """Tests for LLMSettings."""

    def test_defaults(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = LLMSettings()
        assert settings.provider == ""
        assert settings.model == ""
        assert settings.api_key == ""
        assert settings.temperature == 0.7
        assert settings.max_tokens == 4096

    def test_temperature_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_TEMPERATURE", "0.3")
        settings = LLMSettings()
        assert settings.temperature == 0.3

    def test_temperature_out_of_range(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_TEMPERATURE", "5.0")
        with pytest.raises(Exception):
            LLMSettings()

    def test_max_tokens_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_MAX_TOKENS", "8192")
        settings = LLMSettings()
        assert settings.max_tokens == 8192

    def test_max_tokens_zero_rejected(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_MAX_TOKENS", "0")
        with pytest.raises(Exception):
            LLMSettings()

    def test_timeout_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_TIMEOUT", "60.0")
        settings = LLMSettings()
        assert settings.timeout == 60.0

    def test_base_url_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
        settings = LLMSettings()
        assert settings.base_url == "https://api.groq.com/openai/v1"

    def test_frozen(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = LLMSettings()
        with pytest.raises(Exception):
            settings.temperature = 1.0  # type: ignore[misc]


class TestAppSettings:
    """Tests for the root AppSettings."""

    def test_defaults(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = AppSettings()
        assert settings.app_name == "PersonalAIAssistant"
        assert settings.app_env == Environment.DEVELOPMENT
        assert settings.app_debug is False

    def test_app_name_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_NAME", "TestAssistant")
        settings = AppSettings()
        assert settings.app_name == "TestAssistant"

    def test_app_env_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_ENV", "production")
        settings = AppSettings()
        assert settings.app_env == Environment.PRODUCTION

    def test_app_env_case_insensitive(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_ENV", "STAGING")
        settings = AppSettings()
        assert settings.app_env == Environment.STAGING

    def test_app_debug_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_DEBUG", "true")
        settings = AppSettings()
        assert settings.app_debug is True

    def test_start_minimized_default(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = AppSettings()
        assert settings.start_minimized is True

    def test_start_minimized_from_env(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_START_MINIMIZED", "false")
        settings = AppSettings()
        assert settings.start_minimized is False

        clean_env.setenv("APP_START_MINIMIZED", "true")
        settings2 = AppSettings()
        assert settings2.start_minimized is True

    def test_start_minimized_explicit_arg(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = AppSettings(start_minimized=False)
        assert settings.start_minimized is False

    def test_invalid_env_rejected(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_ENV", "mars")
        with pytest.raises(Exception):
            AppSettings()

    def test_is_development(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = AppSettings()
        assert settings.is_development is True
        assert settings.is_production is False

    def test_is_production(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("APP_ENV", "production")
        settings = AppSettings()
        assert settings.is_production is True
        assert settings.is_development is False

    def test_nested_logging_settings(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LOG_LEVEL", "ERROR")
        settings = AppSettings()
        assert settings.logging.level == "ERROR"

    def test_nested_llm_settings(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("LLM_PROVIDER", "openai")
        clean_env.setenv("LLM_MODEL", "gpt-4o")
        settings = AppSettings()
        assert settings.llm.provider == "openai"
        assert settings.llm.model == "gpt-4o"

    def test_frozen(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = AppSettings()
        with pytest.raises(Exception):
            settings.app_name = "Hacked"  # type: ignore[misc]

    def test_extra_fields_ignored(self, clean_env: pytest.MonkeyPatch) -> None:
        """Extra env vars should not cause validation errors."""
        clean_env.setenv("SOME_RANDOM_VAR", "hello")
        settings = AppSettings()
        assert settings.app_name == "PersonalAIAssistant"


class TestGetSettings:
    """Tests for the get_settings() caching mechanism."""

    def test_returns_app_settings(self, clean_env: pytest.MonkeyPatch) -> None:
        settings = get_settings()
        assert isinstance(settings, AppSettings)

    def test_caches_result(self, clean_env: pytest.MonkeyPatch) -> None:
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2

    def test_cache_cleared_gives_new_instance(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        s1 = get_settings()
        clear_settings_cache()
        s2 = get_settings()
        assert s1 is not s2

    def test_cache_respects_env_changes(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        s1 = get_settings()
        assert s1.app_name == "PersonalAIAssistant"

        clean_env.setenv("APP_NAME", "Changed")
        clear_settings_cache()
        s2 = get_settings()
        assert s2.app_name == "Changed"
