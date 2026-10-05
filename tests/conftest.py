"""Shared pytest fixtures and configuration."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from src.config.settings import clear_settings_cache


@pytest.fixture(autouse=True)
def _clean_settings_cache() -> Iterator[None]:
    """Ensure each test gets a fresh settings instance.

    Clears the settings LRU cache before and after every test so that
    environment variable changes made in one test don't leak into another.
    """
    clear_settings_cache()
    yield
    clear_settings_cache()


@pytest.fixture()
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Provide a monkeypatch that has removed all APP_/LOG_/LLM_ env vars.

    Tests that need a pristine environment can use this fixture to ensure
    no leftover variables from the host system interfere.
    """
    for key in list(os.environ):
        if key.startswith(("APP_", "LOG_", "LLM_")):
            monkeypatch.delenv(key, raising=False)
    return monkeypatch
