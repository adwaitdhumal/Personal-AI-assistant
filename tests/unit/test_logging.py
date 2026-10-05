"""Unit tests for the logging system."""

from __future__ import annotations

import logging

import structlog

from src.config.logging import get_logger, setup_logging


class TestSetupLogging:
    """Tests for setup_logging()."""

    def test_setup_does_not_raise(self) -> None:
        """Basic smoke test — setup should not error."""
        setup_logging(level="INFO", log_format="console")

    def test_setup_json_format(self) -> None:
        """JSON format should configure without error."""
        setup_logging(level="DEBUG", log_format="json")

    def test_sets_root_level(self) -> None:
        setup_logging(level="WARNING", log_format="console")
        root = logging.getLogger()
        assert root.level == logging.WARNING

    def test_sets_debug_level(self) -> None:
        setup_logging(level="DEBUG", log_format="console")
        root = logging.getLogger()
        assert root.level == logging.DEBUG

    def test_reconfigure_is_idempotent(self) -> None:
        """Calling setup twice should not add duplicate handlers."""
        setup_logging(level="INFO", log_format="console")
        setup_logging(level="DEBUG", log_format="json")
        root = logging.getLogger()
        assert len(root.handlers) == 1
        assert root.level == logging.DEBUG

    def test_root_handler_has_formatter(self) -> None:
        setup_logging(level="INFO", log_format="console")
        root = logging.getLogger()
        assert len(root.handlers) == 1
        handler = root.handlers[0]
        assert handler.formatter is not None


class TestGetLogger:
    """Tests for get_logger()."""

    def test_returns_bound_logger(self) -> None:
        setup_logging(level="INFO", log_format="console")
        log = get_logger("test_component")
        assert log is not None

    def test_logger_can_log(self, capsys: object) -> None:
        """Logger should be able to emit a message without raising."""
        setup_logging(level="DEBUG", log_format="console")
        log = get_logger("test_component")
        # These should not raise
        log.debug("debug message", key="value")
        log.info("info message")
        log.warning("warning message")

    def test_auto_setup_on_first_call(self) -> None:
        """get_logger should auto-configure if setup_logging wasn't called."""
        # Reset the flag by calling setup with known state
        import src.config.logging as log_module

        log_module._logging_configured = False
        log = get_logger("auto_setup_test")
        assert log is not None
        assert log_module._logging_configured is True
