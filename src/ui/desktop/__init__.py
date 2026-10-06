"""Desktop application package for the Personal AI Assistant."""

from __future__ import annotations

from src.ui.desktop.app import DesktopApp
from src.ui.desktop.async_bridge import AsyncBridge
from src.ui.desktop.dialogs.memory_dialog import MemoryDialog
from src.ui.desktop.dialogs.permission_dialog import PermissionDialog
from src.ui.desktop.dialogs.settings_dialog import SettingsDialog
from src.ui.desktop.errors import format_user_error
from src.ui.desktop.main_window import MainWindow
from src.ui.desktop.tray import SystemTrayManager

__all__ = [
    "AsyncBridge",
    "DesktopApp",
    "MainWindow",
    "MemoryDialog",
    "PermissionDialog",
    "SettingsDialog",
    "SystemTrayManager",
    "format_user_error",
]

