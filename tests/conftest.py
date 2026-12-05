"""Shared pytest fixtures and configuration."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator

if sys.platform == "win32":
    import ctypes

    for _crt in ("ucrtbase", "msvcrt"):
        try:
            getattr(ctypes.cdll, _crt)._setmaxstdio(2048)
        except Exception:
            pass

    base_tcl = os.path.join(sys.base_prefix, "tcl")
    if os.path.isdir(base_tcl):
        tcl_dir = os.path.join(base_tcl, "tcl8.6").replace("\\", "/")
        tk_dir = os.path.join(base_tcl, "tk8.6").replace("\\", "/")
        if os.path.isdir(tcl_dir) and "TCL_LIBRARY" not in os.environ:
            os.environ["TCL_LIBRARY"] = tcl_dir
        if os.path.isdir(tk_dir) and "TK_LIBRARY" not in os.environ:
            os.environ["TK_LIBRARY"] = tk_dir

import pytest

from src.config.settings import clear_settings_cache


@pytest.fixture(autouse=True)
def _clean_settings_cache() -> Iterator[None]:
    """Ensure each test gets a fresh settings instance.

    Clears the settings LRU cache before and after every test so that
    environment variable changes made in one test don't leak into another.
    """
    if sys.platform == "win32":
        base_tcl = os.path.join(sys.base_prefix, "tcl")
        if os.path.isdir(base_tcl):
            tcl_dir = os.path.join(base_tcl, "tcl8.6").replace("\\", "/")
            tk_dir = os.path.join(base_tcl, "tk8.6").replace("\\", "/")
            if os.path.isdir(tcl_dir) and "TCL_LIBRARY" not in os.environ:
                os.environ["TCL_LIBRARY"] = tcl_dir
            if os.path.isdir(tk_dir) and "TK_LIBRARY" not in os.environ:
                os.environ["TK_LIBRARY"] = tk_dir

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
