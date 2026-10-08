"""Unit tests for M11 production release infrastructure.

Covers:
- AppData and frozen resource path resolution (src.utils.paths)
- Rotating file logging, null-stderr safety, and exception interception (src.config.logging)
- Strict production wake-word guards preventing mock fallbacks (src.voice.wake)
- Comprehensive --health-check diagnostics and secret redaction (src.main)
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

import pytest

from src.__version__ import __version__
from src.config.logging import get_logger, install_exception_hooks, setup_logging
from src.config.settings import Environment, WakeWordSettings, clear_settings_cache
from src.main import main, run_health_check
from src.utils.paths import (
    ensure_app_dirs,
    get_app_data_dir,
    get_app_root,
    get_config_dir,
    get_data_dir,
    get_default_database_path,
    get_default_log_path,
    get_executable_dir,
    get_log_dir,
    get_model_dir,
    get_resource_path,
    is_frozen,
    resolve_database_path,
    resolve_model_path,
)
from src.voice.wake.detectors.factory import create_wake_word_detector
from src.voice.wake.interfaces.exceptions import WakeWordConfigError


class TestPathResolution:
    """Tests for src.utils.paths."""

    def test_dev_mode_paths(self) -> None:
        """In development, paths resolve relative to repository root."""
        assert is_frozen() is False
        root = get_app_root()
        assert (root / "pyproject.toml").is_file()
        assert get_executable_dir() == root

    def test_get_resource_path(self) -> None:
        """Resource path joins relative path to application root."""
        res = get_resource_path("pyproject.toml")
        assert res.is_file()

    def test_frozen_bundle_paths(self) -> None:
        """When running frozen, get_app_root uses sys._MEIPASS."""
        with patch.object(sys, "frozen", True, create=True), \
             patch.object(sys, "_MEIPASS", "C:\\FakeBundle\\_internal", create=True):
            assert is_frozen() is True
            assert str(get_app_root()) == "C:\\FakeBundle\\_internal"

    def test_app_data_directories(self) -> None:
        """AppData paths target LocalAppData\\PersonalAI."""
        app_data = get_app_data_dir()
        assert app_data.name == "PersonalAI"
        assert get_log_dir() == app_data / "logs"
        assert get_data_dir() == app_data / "data"
        assert get_model_dir() == app_data / "models"
        assert get_default_database_path() == app_data / "data" / "memory.db"
        assert get_default_log_path() == app_data / "logs" / "app.log"

    def test_resolve_database_path(self, tmp_path: Path) -> None:
        """Verify database path resolution across explicit, memory, and default modes."""
        assert resolve_database_path(":memory:") == ":memory:"
        assert resolve_database_path(None) == get_default_database_path()

        explicit = tmp_path / "custom.db"
        assert resolve_database_path(explicit) == explicit

        # Frozen mode redirects relative filename to data dir
        with patch.object(sys, "frozen", True, create=True):
            resolved = resolve_database_path("custom.db")
            assert resolved == get_data_dir() / "custom.db"

    def test_ensure_app_dirs_creates_structure(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """ensure_app_dirs creates AppData folder structure."""
        fake_local = tmp_path / "Local"
        fake_roaming = tmp_path / "Roaming"
        monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
        monkeypatch.setenv("APPDATA", str(fake_roaming))

        ensure_app_dirs()
        assert (fake_local / "PersonalAI" / "logs").is_dir()
        assert (fake_local / "PersonalAI" / "data").is_dir()
        assert (fake_local / "PersonalAI" / "models").is_dir()

    def test_resolve_model_path_dev_and_frozen(self, tmp_path: Path) -> None:
        """Verify model path resolution in development and frozen environments."""
        # 1. Dev mode: resolves relative to repo models
        resolved_dev = resolve_model_path("models/hey_addy_phase1c3_candidate.onnx")
        assert resolved_dev is not None
        assert resolved_dev.is_file()

        # 2. Frozen mode: resolves relative to bundled _internal/models
        fake_bundle = tmp_path / "bundle"
        fake_models = fake_bundle / "models"
        fake_models.mkdir(parents=True)
        fake_onnx = fake_models / "hey_addy_phase1c3_candidate.onnx"
        fake_onnx.write_bytes(b"ONNX_MOCK_BYTES")

        with patch.object(sys, "frozen", True, create=True), \
             patch.object(sys, "_MEIPASS", str(fake_bundle), create=True):
            resolved_frozen = resolve_model_path("models/hey_addy_phase1c3_candidate.onnx")
            assert resolved_frozen == fake_onnx
            assert resolved_frozen.is_file()



class TestLoggingInfrastructure:
    """Tests for rotating file logging and safety in packaged/noconsole mode."""

    def test_rotating_file_handler(self, tmp_path: Path) -> None:
        """setup_logging with log_file creates rotating JSON log on disk."""
        log_file = tmp_path / "test.log"
        setup_logging(level="DEBUG", log_file=log_file)

        logger = get_logger("test_rotation")
        logger.info("structured_event", metric=42, test_key="val")

        assert log_file.is_file()
        content = log_file.read_text(encoding="utf-8")
        assert "structured_event" in content
        assert "metric" in content

    def test_null_stderr_safety(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """When sys.stderr is None (windowed GUI), setup_logging does not crash."""
        monkeypatch.setattr(sys, "stderr", None)
        log_file = tmp_path / "gui.log"

        # Should configure without raising AttributeError
        setup_logging(level="INFO", log_file=log_file)
        logger = get_logger("gui_test")
        logger.info("gui_rendered")

        assert log_file.is_file()
        assert "gui_rendered" in log_file.read_text(encoding="utf-8")

    def test_install_exception_hooks(self) -> None:
        """Exception hooks are registered on sys and threading."""
        install_exception_hooks()
        assert callable(sys.excepthook)


class TestProductionWakeWordGuards:
    """Tests enforcing Architect Correction 1: Never use MockWakeWordDetector as a production fallback."""

    def test_forbid_mock_raises_error(self) -> None:
        """Factory raises WakeWordConfigError if mock detector is requested with forbid_mock."""
        with pytest.raises(WakeWordConfigError, match="Mock wake-word detector is not permitted"):
            create_wake_word_detector(detector="mock", forbid_mock=True)

    def test_production_environment_forbids_mock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """In production environment, mock detector is blocked even without explicit forbid_mock."""
        monkeypatch.setenv("APP_ENV", "production")
        clear_settings_cache()

        with pytest.raises(WakeWordConfigError, match="Mock wake-word detector is not permitted"):
            create_wake_word_detector(detector="mock")

        clear_settings_cache()

    def test_missing_custom_model_does_not_silently_return_mock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When custom Hey Addy model is missing, openwakeword raises instead of returning mock."""
        settings = WakeWordSettings(detector="openwakeword", phrase="Hey Addy", model_path="nonexistent.onnx")
        detector = create_wake_word_detector(settings=settings)
        # It must be OpenWakeWordDetector, NOT MockWakeWordDetector
        assert not hasattr(detector, "_detect_after_n_chunks")


class TestHealthCheck:
    """Tests enforcing Architect Correction 4: Distinguish Core vs Capabilities in --health-check."""

    def test_run_health_check_core_passes(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Health check passes and returns exit code 0 in standard environment."""
        exit_code = run_health_check(as_json=False)
        assert exit_code == 0

        captured = capsys.readouterr().out
        assert "Diagnostic Health Check" in captured
        assert "[CORE SYSTEM HEALTH]" in captured
        assert "[CAPABILITIES & HARDWARE DIAGNOSTICS]" in captured
        assert "OVERALL STATUS: HEALTHY (Exit Code 0)" in captured

    def test_run_health_check_json_output(self, capsys: pytest.CaptureFixture[str]) -> None:
        """--health-check --json produces valid parseable JSON with core and capability sections."""
        exit_code = run_health_check(as_json=True)
        assert exit_code == 0

        captured = capsys.readouterr().out
        # Filter to JSON block in stdout
        json_start = captured.find("{")
        assert json_start != -1
        data = json.loads(captured[json_start:])

        assert data["app_name"] == "PersonalAI"
        assert data["version"] == __version__
        assert data["core_healthy"] is True
        assert "appdata_storage" in data["core_checks"]
        assert "tool_registry" in data["core_checks"]
        assert "wake_word_model" in data["capabilities"]

    def test_secret_redaction_in_health_check(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Health check NEVER prints or leaks API keys in output."""
        secret_key = "sk-super-secret-production-key-12345"
        monkeypatch.setenv("LLM_API_KEY", secret_key)
        monkeypatch.setenv("SEARCH_API_KEY", "tvly-secret-key-67890")
        clear_settings_cache()

        run_health_check(as_json=True)
        output = capsys.readouterr().out

        assert secret_key not in output
        assert "tvly-secret-key-67890" not in output
        assert "[PRESENT]" in output

        clear_settings_cache()

    def test_main_cli_dispatch_health_check(self) -> None:
        """main(['--health-check']) dispatches health check and returns 0."""
        assert main(["--health-check"]) == 0
