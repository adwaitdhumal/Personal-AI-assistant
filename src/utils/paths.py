"""Centralized path resolution and Windows AppData directory management.

Distinguishes between read-only application assets bundled by PyInstaller
(accessed via ``sys._MEIPASS``) and mutable user state (database, logs, models)
stored strictly under ``%LOCALAPPDATA%\\PersonalAI``.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys


def is_frozen() -> bool:
    """Return True if running inside a PyInstaller frozen bundle."""
    return getattr(sys, "frozen", False)


def get_app_root() -> Path:
    """Return the base root directory for application resources and source code.

    In development: Repository root directory.
    In packaged bundle: Temporary extraction root (``sys._MEIPASS``).
    """
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).parent
    # src/utils/paths.py -> src/utils -> src -> repository root
    return Path(__file__).resolve().parent.parent.parent


def get_executable_dir() -> Path:
    """Return the directory containing the running executable or script."""
    if is_frozen():
        return Path(sys.executable).parent
    return get_app_root()


def get_resource_path(relative_path: str | Path) -> Path:
    """Resolve the absolute path to a read-only bundled application resource.

    Args:
        relative_path: Relative path to the asset from the application root
                       (e.g. ``assets/icons/app.ico`` or ``models/hey_addy.onnx``).

    Returns:
        Absolute Path to the resource.
    """
    return get_app_root() / relative_path


def get_app_data_dir() -> Path:
    """Return the user-specific writable root directory under %LOCALAPPDATA%\\PersonalAI."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data)
    else:
        # Cross-platform / fallback for non-standard environments
        base = Path.home() / "AppData" / "Local"
    return base / "PersonalAI"


def get_log_dir() -> Path:
    """Return directory for persistent diagnostic log files."""
    return get_app_data_dir() / "logs"


def get_data_dir() -> Path:
    """Return directory for persistent user SQLite databases."""
    return get_app_data_dir() / "data"


def get_model_dir() -> Path:
    """Return directory for user-provided wake-word or ONNX models."""
    return get_app_data_dir() / "models"


def get_config_dir() -> Path:
    """Return directory for user roaming configurations and preferences."""
    roaming = os.environ.get("APPDATA")
    if roaming:
        return Path(roaming) / "PersonalAI"
    return get_app_data_dir() / "config"


def get_default_database_path() -> Path:
    """Return the canonical path to the user's persistent SQLite memory database."""
    return get_data_dir() / "memory.db"


def get_default_log_path() -> Path:
    """Return the canonical path to the rotating application diagnostic log."""
    return get_log_dir() / "app.log"


def resolve_database_path(db_path: str | Path | None = None) -> Path | str:
    """Resolve database path, directing relative/default paths to AppData when appropriate.

    Args:
        db_path: Explicit path, ``":memory:"``, or None for default.

    Returns:
        Resolved Path object or ``":memory:"`` string.
    """
    if db_path is None or db_path == "":
        return get_default_database_path()

    db_str = str(db_path)
    if db_str == ":memory:":
        return ":memory:"

    p = Path(db_str)
    if p.is_absolute():
        return p

    # When running packaged or in production, relative default paths belong in AppData
    if is_frozen():
        return get_data_dir() / p.name

    return p


def ensure_app_dirs() -> None:
    """Ensure all required user AppData directories exist and are writable."""
    for directory in (
        get_app_data_dir(),
        get_log_dir(),
        get_data_dir(),
        get_model_dir(),
        get_config_dir(),
    ):
        directory.mkdir(parents=True, exist_ok=True)
