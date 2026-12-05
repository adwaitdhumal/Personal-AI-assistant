"""Typed application settings with layered configuration.

Loading priority (highest wins):
    1. Environment variables
    2. .env file
    3. Defaults defined here

All settings are frozen (immutable) after construction.
"""

from __future__ import annotations

import json
import os
import sys
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    JsonConfigSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class SafeJsonConfigSettingsSource(JsonConfigSettingsSource):
    """Safely loads settings from a JSON file, ignoring corrupt or missing files.

    Ensures environment variables strictly override persisted JSON settings.
    """

    _SECTION_PREFIXES = {
        "logging": "LOG_",
        "llm": "LLM_",
        "stt": "STT_",
        "tts": "TTS_",
        "audio": "AUDIO_",
        "search": "SEARCH_",
        "wake_word": "WAKE_WORD_",
        "vision": "VISION_",
        "memory": "MEMORY_",
        "planning": "PLANNING_",
    }

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        json_file: Path | None = None,
        json_file_encoding: str | None = "utf-8-sig",
        dotenv_settings: PydanticBaseSettingsSource | None = None,
    ) -> None:
        if isinstance(json_file_encoding, PydanticBaseSettingsSource) and dotenv_settings is None:
            dotenv_settings = json_file_encoding
            json_file_encoding = "utf-8-sig"

        self._dotenv_settings = dotenv_settings
        super().__init__(
            settings_cls,
            json_file=json_file,
            json_file_encoding=json_file_encoding or "utf-8-sig",
        )

    def _read_file(self, file_path: Path) -> dict[str, Any]:
        try:
            data = super()._read_file(file_path)
        except Exception as exc:
            try:
                with file_path.open(encoding="utf-8-sig") as f:
                    data = json.load(f)
            except Exception:
                import structlog

                structlog.get_logger("config").warning(
                    "failed_to_load_json_config",
                    file_path=str(file_path),
                    error=str(exc),
                )
                return {}

        if not isinstance(data, dict):
            import structlog

            structlog.get_logger("config").warning(
                "invalid_json_config_structure",
                file_path=str(file_path),
                type=type(data).__name__,
            )
            return {}

        dotenv_vars = getattr(self._dotenv_settings, "env_vars", {}) or {}

        # Prune keys from JSON data if corresponding environment variables are present,
        # ensuring environment variables always override persisted user settings.
        for section, prefix in self._SECTION_PREFIXES.items():
            if section in data and isinstance(data[section], dict):
                for k in list(data[section].keys()):
                    env_k = f"{prefix}{k.upper()}"
                    nested_k = f"{section.upper()}__{k.upper()}"
                    dotenv_k = f"{prefix.lower()}{k.lower()}"
                    dotenv_nested = f"{section.lower()}__{k.lower()}"
                    dotenv_flat = f"{section.lower()}_{k.lower()}"
                    if (
                        env_k in os.environ
                        or nested_k in os.environ
                        or dotenv_k in dotenv_vars
                        or dotenv_nested in dotenv_vars
                        or dotenv_flat in dotenv_vars
                    ):
                        del data[section][k]
                        continue

                    # For LLM api_key, also check provider-specific env/dotenv vars (e.g. GROQ_API_KEY, OPENAI_API_KEY)
                    if section == "llm" and k == "api_key":
                        # Never let an empty or whitespace string in JSON shadow environment variables
                        if not str(data[section].get(k, "")).strip():
                            del data[section][k]
                            continue

                        provider = data[section].get("provider", "")
                        providers_to_check = {str(provider).strip().lower()} if provider else set()
                        active_provider = os.environ.get("LLM_PROVIDER") or dotenv_vars.get("llm_provider")
                        if active_provider:
                            providers_to_check.add(str(active_provider).strip().lower())

                        prune = False
                        if "llm_api_key" in dotenv_vars or "LLM_API_KEY" in os.environ:
                            prune = True
                        else:
                            for prov in providers_to_check:
                                if not prov:
                                    continue
                                prov_env_k = f"{prov.upper()}_API_KEY"
                                prov_dotenv_k = f"{prov.lower()}_api_key"
                                if prov_env_k in os.environ or prov_dotenv_k in dotenv_vars:
                                    prune = True
                                    break

                        if prune:
                            del data[section][k]
                            continue

        return data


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

    @model_validator(mode="after")
    def _resolve_provider_api_key(self) -> LLMSettings:
        """If api_key is empty and provider is specified, check provider-specific env var."""
        if not self.api_key and self.provider:
            provider_norm = self.provider.strip().lower()
            env_val = os.getenv(f"{provider_norm.upper()}_API_KEY", "") or os.getenv("LLM_API_KEY", "")
            if env_val:
                object.__setattr__(self, "api_key", env_val)
        return self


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
    device: str = "cpu"
    compute_type: str = "int8"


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
        ),
        validation_alias=AliasChoices(
            "WAKE_WORD_DETECTOR", "WAKE_WORD_PROVIDER", "detector", "provider"
        ),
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
            if "temporal_verification_frames" not in data or data["temporal_verification_frames"] is None:
                data["temporal_verification_frames"] = 4
            if getattr(sys, "frozen", False) or os.getenv("APP_ENV", "").lower() == "production":
                det = data.get("detector") or data.get("provider")
                if det == "mock":
                    data["detector"] = "openwakeword"
        return data

    @property
    def provider(self) -> str:
        """Alias for detector provider name."""
        return self.detector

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

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        from src.utils.paths import get_default_config_path

        env_file = getattr(dotenv_settings, "env_file", None)
        env_file_override = os.getenv("ENV_FILE")
        if env_file_override and env_file in (".env", Path(".env")):
            dotenv_settings = DotEnvSettingsSource(
                settings_cls,
                env_file=env_file_override,
                env_file_encoding="utf-8",
            )

        config_path = get_default_config_path()
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            SafeJsonConfigSettingsSource(
                settings_cls,
                json_file=config_path,
                json_file_encoding="utf-8-sig",
                dotenv_settings=dotenv_settings,
            ),
            file_secret_settings,
        )

    @model_validator(mode="before")
    @classmethod
    def _resolve_wake_word_settings(cls, data: Any) -> Any:
        """Resolve wake word settings with strict layered precedence.

        Precedence order:
        1. Explicit constructor args (init_settings, in data['wake_word'])
        2. OS environment variables (os.environ: WAKE_WORD_*)
        3. .env file variables (DotEnvSettingsSource: wake_word_*)
        4. Persisted JSON config (settings.json, with legacy uncalibrated upgrades)
        5. Default calibrated values (T=4, threshold=0.55)
        """
        if not isinstance(data, dict):
            return data

        wake_raw = data.get("wake_word")
        if isinstance(wake_raw, dict):
            wake_dict = dict(wake_raw)
        elif isinstance(wake_raw, BaseSettings):
            wake_dict = wake_raw.model_dump()
        else:
            wake_dict = {}

        # Detector resolution
        os_detector = os.getenv("WAKE_WORD_DETECTOR") or os.getenv("WAKE_WORD_PROVIDER")
        dotenv_detector = (
            data.get("wake_word_detector")
            or data.get("WAKE_WORD_DETECTOR")
            or data.get("wake_word_provider")
            or data.get("WAKE_WORD_PROVIDER")
        )
        if os_detector and os_detector.strip():
            wake_dict["detector"] = os_detector.strip().lower()
        elif dotenv_detector and str(dotenv_detector).strip():
            wake_dict["detector"] = str(dotenv_detector).strip().lower()

        # Model path resolution
        os_model_path = os.getenv("WAKE_WORD_MODEL_PATH")
        dotenv_model_path = data.get("wake_word_model_path") or data.get("WAKE_WORD_MODEL_PATH")
        if os_model_path and os_model_path.strip():
            wake_dict["model_path"] = os_model_path.strip()
        elif dotenv_model_path and str(dotenv_model_path).strip():
            wake_dict["model_path"] = str(dotenv_model_path).strip()

        # Temporal verification frames resolution
        os_temporal = os.getenv("WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES")
        dotenv_temporal = (
            data.get("wake_word_temporal_verification_frames")
            or data.get("WAKE_WORD_TEMPORAL_VERIFICATION_FRAMES")
        )
        if os_temporal is not None and os_temporal.strip():
            wake_dict["temporal_verification_frames"] = int(os_temporal.strip())
        elif dotenv_temporal is not None and str(dotenv_temporal).strip():
            wake_dict["temporal_verification_frames"] = int(str(dotenv_temporal).strip())
        elif "temporal_verification_frames" not in wake_dict or wake_dict["temporal_verification_frames"] < 4:
            wake_dict["temporal_verification_frames"] = 4

        # Threshold / Sensitivity resolution
        os_thresh = os.getenv("WAKE_WORD_THRESHOLD") or os.getenv("WAKE_WORD_SENSITIVITY")
        dotenv_thresh = (
            data.get("wake_word_threshold")
            or data.get("WAKE_WORD_THRESHOLD")
            or data.get("wake_word_sensitivity")
            or data.get("WAKE_WORD_SENSITIVITY")
        )
        if os_thresh is not None and os_thresh.strip():
            val = float(os_thresh.strip())
            wake_dict["threshold"] = val
            wake_dict["sensitivity"] = val
        elif dotenv_thresh is not None and str(dotenv_thresh).strip():
            val = float(str(dotenv_thresh).strip())
            wake_dict["threshold"] = val
            wake_dict["sensitivity"] = val
        elif "threshold" not in wake_dict or wake_dict["threshold"] < 0.55:
            wake_dict["threshold"] = 0.55
            wake_dict["sensitivity"] = 0.55

        data["wake_word"] = wake_dict
        return data

    @model_validator(mode="before")
    @classmethod
    def _resolve_llm_api_key(cls, data: Any) -> Any:
        """Resolve LLM API key with strict layered precedence.

        Precedence order:
        1. Explicit constructor args (init_settings, already in data['llm'])
        2. Windows environment variables (os.environ: {PROVIDER}_API_KEY, LLM_API_KEY)
        3. .env file variables (DotEnvSettingsSource: {provider}_api_key, llm_api_key)
        4. Persisted JSON config (settings.json, already pruned if higher-priority exists)
        5. Default ("")
        """
        if not isinstance(data, dict):
            return data

        llm_raw = data.get("llm")
        if isinstance(llm_raw, dict):
            llm_dict = dict(llm_raw)
        elif isinstance(llm_raw, BaseSettings):
            llm_dict = llm_raw.model_dump()
        else:
            llm_dict = {}

        os_provider = os.getenv("LLM_PROVIDER", "").strip()
        os_model = os.getenv("LLM_MODEL", "").strip()

        if os_provider:
            llm_dict["provider"] = os_provider
        elif not llm_dict.get("provider") and data.get("llm_provider"):
            llm_dict["provider"] = data["llm_provider"]

        if os_model:
            llm_dict["model"] = os_model
        elif not llm_dict.get("model") and data.get("llm_model"):
            llm_dict["model"] = data["llm_model"]

        provider = llm_dict.get("provider", "")
        provider_norm = str(provider).strip().lower()

        existing_key = str(llm_dict.get("api_key", "")).strip()

        # Check Windows environment variables (os.environ)
        os_key = ""
        if provider_norm:
            os_key = os.getenv(f"{provider_norm.upper()}_API_KEY", "").strip()
        if not os_key:
            os_key = os.getenv("LLM_API_KEY", "").strip()

        # Check .env file variables (parsed into data by DotEnvSettingsSource)
        dotenv_key = ""
        if provider_norm:
            dotenv_key = str(
                data.get(f"{provider_norm}_api_key")
                or data.get(f"{provider_norm.upper()}_API_KEY")
                or ""
            ).strip()
        if not dotenv_key:
            dotenv_key = str(
                data.get("llm_api_key")
                or data.get("LLM_API_KEY")
                or ""
            ).strip()

        # If existing_key is empty, resolve from OS env (Priority 1) or .env (Priority 2)
        if not existing_key:
            resolved_key = os_key or dotenv_key
            if resolved_key:
                llm_dict["api_key"] = resolved_key
                data["llm"] = llm_dict
        else:
            llm_dict["api_key"] = existing_key
            data["llm"] = llm_dict

        return data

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


def load_user_settings(path: Path | None = None) -> dict[str, Any]:
    """Load raw settings dictionary from the user's JSON configuration store.

    Returns an empty dict if the file does not exist or cannot be parsed.
    """
    from src.utils.paths import get_default_config_path

    target_path = path or get_default_config_path()
    if not target_path.is_file():
        return {}
    try:
        with open(target_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception as exc:
        import structlog

        structlog.get_logger("config").warning(
            "failed_to_read_user_settings",
            path=str(target_path),
            error=str(exc),
        )
        return {}


def save_user_settings(settings: AppSettings, path: Path | None = None) -> Path:
    """Persist settings to the user's JSON configuration store.

    Performs an atomic write via a temporary file in the target directory.
    Clears the cached settings singleton so subsequent ``get_settings()`` calls
    reflect the newly saved values.
    """
    from src.utils.paths import get_default_config_path

    target_path = path or get_default_config_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    data = settings.model_dump(mode="json")

    tmp_path = target_path.with_name(f"{target_path.name}.tmp.{os.getpid()}")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, target_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    clear_settings_cache()
    return target_path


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
