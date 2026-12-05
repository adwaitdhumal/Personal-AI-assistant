"""Unit tests for the application main CLI entrypoint."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

from src.config.settings import AppSettings
from src.main import main


class TestMainCLI:
    """Tests for main() CLI argument parsing and dispatch."""

    def test_main_cli_show_overrides_start_minimized(self) -> None:
        """Verify --show CLI argument overrides start_minimized for current launch only."""
        mock_app = MagicMock()
        with patch("src.main.get_settings") as mock_get_settings, \
             patch("src.utils.single_instance.SingleInstanceManager") as mock_sim, \
             patch("src.ui.desktop.app.DesktopApp", return_value=mock_app) as mock_app_cls, \
             patch("src.main.setup_logging"), \
             patch("src.main.install_exception_hooks"):

            mock_sim.return_value.acquire.return_value = True
            mock_sim.return_value.release.return_value = None
            base_settings = AppSettings(start_minimized=True)
            mock_get_settings.return_value = base_settings

            code = main(["--show", "--headless"])
            assert code == 0
            mock_app_cls.assert_called_once()
            called_settings = mock_app_cls.call_args[1]["settings"]
            assert called_settings.start_minimized is False
            # Ensure the original settings instance in config was not permanently altered
            assert base_settings.start_minimized is True

    def test_main_cli_without_show_preserves_start_minimized(self) -> None:
        """Verify omitting --show preserves the configured start_minimized setting."""
        mock_app = MagicMock()
        with patch("src.main.get_settings") as mock_get_settings, \
             patch("src.utils.single_instance.SingleInstanceManager") as mock_sim, \
             patch("src.ui.desktop.app.DesktopApp", return_value=mock_app) as mock_app_cls, \
             patch("src.main.setup_logging"), \
             patch("src.main.install_exception_hooks"):

            mock_sim.return_value.acquire.return_value = True
            mock_sim.return_value.release.return_value = None
            base_settings = AppSettings(start_minimized=True)
            mock_get_settings.return_value = base_settings

            code = main(["--headless"])
            assert code == 0
            mock_app_cls.assert_called_once()
            called_settings = mock_app_cls.call_args[1]["settings"]
            assert called_settings.start_minimized is True

    def test_main_cli_show_preserves_wake_word_enabled(self) -> None:
        """Verify --show preserves wake_word.enabled when overriding start_minimized."""
        mock_app = MagicMock()
        with patch("src.main.get_settings") as mock_get_settings, \
             patch("src.utils.single_instance.SingleInstanceManager") as mock_sim, \
             patch("src.ui.desktop.app.DesktopApp", return_value=mock_app) as mock_app_cls, \
             patch("src.main.setup_logging"), \
             patch("src.main.install_exception_hooks"):

            mock_sim.return_value.acquire.return_value = True
            mock_sim.return_value.release.return_value = None
            base_settings = AppSettings(start_minimized=True, wake_word={"enabled": True})
            mock_get_settings.return_value = base_settings

            code = main(["--show", "--headless"])
            assert code == 0
            mock_app_cls.assert_called_once()
            called_settings = mock_app_cls.call_args[1]["settings"]
            assert called_settings.start_minimized is False
            assert called_settings.wake_word.enabled is True

