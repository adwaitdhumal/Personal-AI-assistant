"""Unit tests for WindowsAppResolver."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from src.tools.windows.app_resolver import (
    AppResolutionResult,
    WindowsAppResolver,
    _parse_lnk_target,
)


class TestWindowsAppResolver:
    """Comprehensive unit tests for WindowsAppResolver discovery and security."""

    def test_canonical_utilities_resolved(self) -> None:
        resolver = WindowsAppResolver()

        # Notepad
        notepad_res = resolver.resolve("notepad")
        assert notepad_res.status in {"executable", "shortcut"}
        assert "notepad" in notepad_res.target.lower()

        # Calculator
        calc_res = resolver.resolve("calculator")
        assert calc_res.status in {"executable", "uri", "shortcut"}

        # File Explorer
        explorer_res = resolver.resolve("file explorer")
        assert explorer_res.status in {"executable", "shortcut"}
        assert "explorer" in explorer_res.target.lower()

    def test_case_insensitivity_and_whitespace(self) -> None:
        resolver = WindowsAppResolver()
        res1 = resolver.resolve("NoTePaD")
        res2 = resolver.resolve("  notepad   ")
        assert res1.status in {"executable", "shortcut"}
        assert res2.status in {"executable", "shortcut"}
        assert res1.target.lower() == res2.target.lower()

    def test_spotify_resolution(self) -> None:
        resolver = WindowsAppResolver()
        res = resolver.resolve("spotify")
        assert res.status in {"executable", "uri", "shortcut"}
        assert "spotify" in res.display_name.lower() or "spotify" in res.target.lower()

    def test_settings_protocol_resolution(self) -> None:
        resolver = WindowsAppResolver()
        res = resolver.resolve("windows settings")
        assert res.status == "uri"
        assert res.target == "ms-settings:"

    def test_dangerous_characters_rejected(self) -> None:
        resolver = WindowsAppResolver()
        dangerous_inputs = [
            "notepad & calc",
            "notepad | whoami",
            "calc; calc",
            "app`rm -rf`",
            "test$variable",
            "test>output.txt",
            "test<input.txt",
            "%APPDATA%\\calc.exe",
        ]
        for query in dangerous_inputs:
            res = resolver.resolve(query)
            assert res.status == "unsafe"
            assert "invalid or dangerous characters" in res.message

    def test_dangerous_extensions_rejected(self) -> None:
        resolver = WindowsAppResolver()
        bad_extensions = [
            "script.bat",
            "payload.cmd",
            "runner.ps1",
            "macro.vbs",
            "evil.js",
            "setup.scr",
        ]
        for query in bad_extensions:
            res = resolver.resolve(query)
            assert res.status == "unsafe"
            assert "unsupported script or executable extension" in res.message

    def test_directory_traversal_rejected(self) -> None:
        resolver = WindowsAppResolver()
        res = resolver.resolve("..\\..\\windows\\system32\\cmd.exe")
        assert res.status == "unsafe"
        assert "traversal" in res.message.lower()

    def test_nonexistent_application_not_found(self) -> None:
        resolver = WindowsAppResolver()
        res = resolver.resolve("nonexistent_ultra_fake_application_xyz123")
        assert res.status == "not_found"
        assert "could not find application" in res.message.lower()

    def test_mock_registry_app_paths(self) -> None:
        resolver = WindowsAppResolver()
        mock_paths = {
            "custombrowser": "C:\\Program Files\\CustomBrowser\\browser.exe",
        }
        with patch.object(resolver, "_scan_registry_app_paths", return_value=mock_paths):
            with patch("os.path.isfile", return_value=True):
                resolver.refresh_index()
                res = resolver.resolve("custombrowser")
                assert res.status == "executable"
                assert res.target == "C:\\Program Files\\CustomBrowser\\browser.exe"

    def test_mock_ambiguous_matches(self) -> None:
        import time

        resolver = WindowsAppResolver()
        # Mock index where a generic query matches multiple apps ambiguously
        resolver._discovered_apps = {
            "app test one": "C:\\Program Files\\AppTest\\one.exe",
            "app test two": "C:\\Program Files\\AppTest\\two.exe",
        }
        resolver._last_scan_time = time.monotonic()
        with patch.object(resolver, "_is_defensible_executable_path", return_value=True):
            res = resolver.resolve("app test")
            assert res.status == "ambiguous"
            assert len(res.candidates) >= 2

    def test_lnk_parser_invalid_header(self, tmp_path: os.PathLike) -> None:
        # File shorter than 0x4C or missing 0x4C magic header
        bad_file = tmp_path / "test.lnk"
        bad_file.write_bytes(b"INVALID_HEADER_DATA")
        target = _parse_lnk_target(str(bad_file))
        assert target is None

    def test_allowed_directory_verification(self) -> None:
        resolver = WindowsAppResolver()
        with patch("os.path.isfile", return_value=True):
            # Allowed standard Windows paths
            win_dir = os.environ.get("SystemRoot", "C:\\Windows")
            assert resolver.is_safe_executable_path(os.path.join(win_dir, "notepad.exe")) is True

            prog_files = os.environ.get("ProgramFiles", "C:\\Program Files")
            assert resolver.is_safe_executable_path(os.path.join(prog_files, "App", "app.exe")) is True

            # Arbitrary temp file or script should fail safe path check
            assert resolver.is_safe_executable_path("C:\\Temp\\untrusted.bat") is False

    def test_bootstrapper_shortcut_prefers_lnk_target(self) -> None:
        """Verify that apps with bootstrapper targets (like Squirrel Update.exe) resolve to .lnk shortcuts."""
        resolver = WindowsAppResolver()
        resolver._start_menu_shortcuts["customapp"] = r"C:\AppData\Start Menu\customapp.lnk"
        resolver._discovered_apps["customapp"] = r"C:\AppData\Local\customapp\Update.exe"

        with patch.object(resolver, "_refresh_discovery_if_needed"):
            with patch("os.path.isfile", return_value=True):
                res = resolver.resolve("customapp")
                assert res.status == "shortcut"
                assert res.target == r"C:\AppData\Start Menu\customapp.lnk"
                assert res.display_name == "Customapp"

    def test_discord_resolves_to_shortcut_on_windows(self) -> None:
        """Verify that Discord on the host system resolves to shortcut rather than bare Update.exe."""
        resolver = WindowsAppResolver()
        res = resolver.resolve("discord")
        if res.status != "not_found":
            assert res.status == "shortcut"
            assert res.target.lower().endswith(".lnk")
            assert not res.target.lower().endswith("update.exe")
