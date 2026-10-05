"""Configuration system for the Personal AI Assistant.

Provides typed, validated settings loaded from defaults, .env files,
and environment variables (in that priority order, env vars winning).

Usage:
    from src.config import get_settings

    settings = get_settings()
    print(settings.app_name)
    print(settings.logging.level)
"""

from src.config.settings import AppSettings, get_settings, clear_settings_cache

__all__ = ["AppSettings", "get_settings", "clear_settings_cache"]
