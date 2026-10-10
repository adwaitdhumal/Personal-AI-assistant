"""Typed application settings with layered configuration.

Loading priority (highest wins):
    1. Environment variables
    2. .env file
    3. Defaults defined here

All settings are frozen (immutable) after construction.
"""

from __future__ import annotations

import os
import sys
from enum import Enum
from functools import lru_cache
from typing import Any, Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    """Application environment."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class LoggingSettings(BaseSettings):
    """Logging configuration."""

    model_config = SettingsConfigDict(
        env_prefix="LOG_",
        frozen=True,
    )

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    format: Literal["json", "console"] = "console"

    @field_validator("level", mode="before")
    @classmethod
    def _normalize_level(cls, v: str) -> str:
        if isinstance(v, str):
            return v.upper()
        return v


class LLMSettings(BaseSettings):
    """LLM provider configuration.

    These fields are optional in M0 — no provider is implemented yet.
    The structure is established so M1 can populate it without refactoring.
    """

    model_config = SettingsConfigDict(
        env_prefix="LLM_",
        frozen=True,
    )

    provider: str = ""
    model: str = ""
    api_key: str = ""
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=1, le=128_000)
    timeout: float = Field(default=30.0, ge=1.0, le=600.0)
    base_url: str | None = None


class STTSettings(BaseSettings):
    """Speech-to-Text configuration."""

    model_config = SettingsConfigDict(
        env_prefix="STT_",
        frozen=True,
    )

    provider: str = ""
    model: str = "whisper-1"
    api_key: str = ""
    base_url: str | None = None
    timeout: float = Field(default=30.0, ge=1.0, le=600.0)
    language: str | None = None


class TTSSettings(BaseSettings):
    """Text-to-Speech configuration."""

    model_config = SettingsConfigDict(
        env_prefix="TTS_",
        frozen=True,
    )

    provider: str = ""
    model: str = "tts-1"
    voice: str = "alloy"
    api_key: str = ""
    base_url: str | None = None
    timeout: float = Field(default=30.0, ge=1.0, le=600.0)


class AudioSettings(BaseSettings):
    """Audio hardware device and capture configuration."""

    model_config = SettingsConfigDict(
        env_prefix="AUDIO_",
        frozen=True,
    )

    sample_rate: int = Field(default=16000, ge=8000, le=96000)
    channels: int = Field(default=1, ge=1, le=2)
    input_device: int | None = None
    output_device: int | None = None
    record_timeout: float = Field(default=10.0, ge=1.0, le=60.0)
    recovery_initial_delay: float = Field(default=1.0, ge=0.1, le=60.0)
    recovery_multiplier: float = Field(default=2.0, ge=1.0, le=10.0)
    recovery_max_delay: float = Field(default=30.0, ge=1.0, le=300.0)
    recovery_max_consecutive_failures: int = Field(default=5, ge=1, le=50)


class WebSearchSettings(BaseSettings):
    """Web search provider configuration."""

    model_config = SettingsConfigDict(
        env_prefix="SEARCH_",
        frozen=True,
    )

    provider: str = "duckduckgo"
    api_key: str = ""
    max_results: int = Field(default=5, ge=1, le=20)
    timeout: float = Field(default=10.0, ge=1.0, le=60.0)
    base_url: str | None = None


class WakeWordSettings(BaseSettings):
    """Wake-word detector configuration (M6 / M12 Phase 2)."""

    model_config = SettingsConfigDict(
        env_prefix="WAKE_WORD_",
        frozen=True,
    )

    enabled: bool = True
    detector: str = Field(
        default_factory=lambda: (
            "openwakeword"
            if (getattr(sys, "frozen", False) or os.getenv("APP_ENV", "").lower() == "production")
            else "mock"
        )
    )  # "mock", "openwakeword"
    phrase: str = "Hey Addy"
    sensitivity: float = Field(default=0.55, ge=0.0, le=1.0)
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    cooldown_seconds: float = Field(default=1.0, ge=0.0, le=30.0)
    cooldown_frames: int = Field(default=12, ge=1, le=100)
    model_path: str | None = "models/hey_addy_phase1c3_candidate.onnx"
    device_index: int | None = None
    prompt_on_activation: bool = True
    activation_prompt_text: str = "Yes?"
    command_timeout: float = Field(default=5.0, ge=1.0, le=30.0)
    temporal_verification_frames: int = Field(default=4, ge=1, le=10)

    @model_validator(mode="before")
    @classmethod
    def _sync_threshold_and_sensitivity(cls, data: Any) -> Any:
        if isinstance(data, dict):
            thresh = data.get("threshold")
            sens = data.get("sensitivity")
            if thresh is not None and sens is None:
                data["sensitivity"] = float(thresh)
            elif sens is not None and thresh is None:
                data["threshold"] = float(sens)
            elif thresh is None and sens is None:
                data["sensitivity"] = 0.55
                data["threshold"] = 0.55
            if getattr(sys, "frozen", False) or os.getenv("APP_ENV", "").lower() == "production":
                if data.get("detector") == "mock":
                    data["detector"] = "openwakeword"
        return data

    @property
    def effective_threshold(self) -> float:
        """Effective confidence threshold for wake-word detection."""
        return self.threshold if self.threshold is not None else self.sensitivity


class VisionSettings(BaseSettings):
    """Screen vision analysis configuration (M7)."""

    model_config = SettingsConfigDict(
        env_prefix="VISION_",
        frozen=True,
    )

    provider: str = "mock"  # "mock", "openai"
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str | None = None
    timeout: float = Field(default=30.0, ge=1.0, le=300.0)
    max_width: int = Field(default=1920, ge=320, le=7680)
    max_height: int = Field(default=1080, ge=240, le=4320)
    max_image_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    detail: str = "auto"  # "auto", "low", "high"


class MemorySettings(BaseSettings):
    """Persistent user memory configuration (M8)."""

    model_config = SettingsConfigDict(
        env_prefix="MEMORY_",
        frozen=True,
    )

    enabled: bool = True
    database_path: str = "data/memory.db"
    max_content_length: int = Field(default=1000, ge=10, le=10000)
    max_search_results: int = Field(default=10, ge=1, le=50)
    max_context_memories: int = Field(default=5, ge=1, le=20)
    auto_inject: bool = True

    def get_resolved_database_path(self) -> str:
        """Return the resolved database path (redirected to AppData if frozen/production)."""
        from src.utils.paths import resolve_database_path
        return str(resolve_database_path(self.database_path))


class PlanningSettings(BaseSettings):
    """Planning and multi-step execution configuration (M9)."""

    model_config = SettingsConfigDict(
        env_prefix="PLANNING_",
        frozen=True,
    )

    enabled: bool = True
    max_steps: int = Field(default=10, ge=1, le=50)
    max_tool_calls: int = Field(default=15, ge=1, le=100)
    max_retries: int = Field(default=1, ge=0, le=5)
    max_replans: int = Field(default=2, ge=0, le=5)
    timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)


class AppSettings(BaseSettings):
    """Root application settings.

    Aggregates all sub-setting groups. Loaded once via ``get_settings()``
    and cached for the lifetime of the process.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        frozen=True,
        extra="ignore",
    )

    # --- Application ---
    app_name: str = "PersonalAIAssistant"
    app_env: Environment = Field(
        default_factory=lambda: (
            Environment.PRODUCTION
            if getattr(sys, "frozen", False)
            else Environment.DEVELOPMENT
        )
    )
    app_debug: bool = False
    start_minimized: bool = Field(
        default=True,
        validation_alias=AliasChoices("APP_START_MINIMIZED", "start_minimized"),
        description="Start application minimized to system tray.",
    )

    # --- Sub-settings (constructed from their own env prefixes) ---
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    stt: STTSettings = Field(default_factory=STTSettings)
    tts: TTSSettings = Field(default_factory=TTSSettings)
    audio: AudioSettings = Field(default_factory=AudioSettings)
    search: WebSearchSettings = Field(default_factory=WebSearchSettings)
    wake_word: WakeWordSettings = Field(default_factory=WakeWordSettings)
    vision: VisionSettings = Field(default_factory=VisionSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    planning: PlanningSettings = Field(default_factory=PlanningSettings)

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_env(cls, v: str) -> str:
        if isinstance(v, str):
            return v.lower()
        return v

    @model_validator(mode="after")
    def _enforce_frozen_production(self) -> AppSettings:
        """Enforce strict production invariants when running packaged/frozen."""
        if getattr(sys, "frozen", False):
            if self.app_env != Environment.PRODUCTION:
                object.__setattr__(self, "app_env", Environment.PRODUCTION)
            if self.app_debug:
                object.__setattr__(self, "app_debug", False)
        return self

    @property
    def is_development(self) -> bool:
        return self.app_env == Environment.DEVELOPMENT

    @property
    def is_production(self) -> bool:
        return self.app_env == Environment.PRODUCTION


def get_settings() -> AppSettings:
    """Return the cached application settings singleton.

    The settings are constructed once on first call and reused thereafter.
    To reset (primarily for testing), call ``clear_settings_cache()``.
    """
    return _get_settings_cached()


def clear_settings_cache() -> None:
    """Clear the cached settings instance.

    Intended for test teardown so that each test can configure its own
    environment variables and get a fresh ``AppSettings`` instance.
    """
    _get_settings_cached.cache_clear()


@lru_cache(maxsize=1)
def _get_settings_cached() -> AppSettings:
    """Internal cached constructor."""
    return AppSettings()
