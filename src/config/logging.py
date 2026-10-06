"""Structured logging configuration.

Uses ``structlog`` to provide context-rich, structured logging.

- **Development**: pretty-printed colored console output.
- **Production**: JSON lines suitable for log aggregation and rotating disk files.
- **Packaged/GUI**: Safe handling when ``sys.stderr`` is None (windowed mode) and
  automatic rotation to ``%LOCALAPPDATA%\\PersonalAI\\logs\\app.log``.

Usage:
    from src.config.logging import setup_logging, get_logger, install_exception_hooks

    setup_logging()  # call once at startup
    install_exception_hooks()
    log = get_logger("my_component")
    log.info("something happened", user_id=42)
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import threading
from typing import Any

import structlog

_logging_configured = False


def setup_logging(
    level: str = "INFO",
    log_format: str = "console",
    log_file: str | Path | None = None,
    max_bytes: int = 10 * 1024 * 1024,
    backup_count: int = 3,
    enable_console: bool = True,
) -> None:
    """Initialize the logging subsystem.

    Args:
        level: Log level string (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        log_format: ``"console"`` for human-readable output,
                     ``"json"`` for machine-readable JSON lines.
        log_file: Optional path to write a rotating diagnostic log file.
        max_bytes: Maximum size in bytes before rotating log file (default 10MB).
        backup_count: Number of rotated backup log files to retain (default 3).
        enable_console: Whether to attach console StreamHandler if stderr is available.

    This function is idempotent — calling it more than once reconfigures
    logging with the new parameters.
    """
    global _logging_configured  # noqa: PLW0603

    numeric_level = getattr(logging, level.upper(), logging.INFO)

    # Detect TTY safely (sys.stderr is None in PyInstaller windowed/noconsole mode)
    is_tty = False
    if sys.stderr is not None and hasattr(sys.stderr, "isatty"):
        try:
            is_tty = sys.stderr.isatty()
        except Exception:
            is_tty = False

    # Shared processors applied to every log entry
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if log_format == "json":
        console_renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        console_renderer = structlog.dev.ConsoleRenderer(colors=is_tty)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(numeric_level)

    # 1. Console handler (only if stderr exists and console is enabled)
    if enable_console and sys.stderr is not None:
        console_formatter = structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                console_renderer,
            ],
            foreign_pre_chain=shared_processors,
        )
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)

    # 2. File handler (if explicitly requested, or if stderr is None to avoid silent failure)
    target_file = log_file
    if target_file is None and sys.stderr is None:
        try:
            from src.utils.paths import get_default_log_path
            target_file = get_default_log_path()
        except Exception:
            target_file = None

    if target_file is not None:
        file_path = Path(target_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)

        file_formatter = structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
            foreign_pre_chain=shared_processors,
        )
        file_handler = RotatingFileHandler(
            str(file_path),
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(file_formatter)
        root_logger.addHandler(file_handler)

    _logging_configured = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a named, context-bound structured logger.

    Args:
        name: Logger name, typically the component or module name.

    Returns:
        A ``structlog.stdlib.BoundLogger`` instance.
    """
    if not _logging_configured:
        setup_logging()
    return structlog.get_logger(name)


def install_exception_hooks() -> None:
    """Install global unhandled exception hooks for system and background threads.

    Ensures that any crash or unhandled exception is permanently recorded in the
    rotating diagnostic log before process termination.
    """
    def _sys_excepthook(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: Any,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        log = structlog.get_logger("system.crash")
        log.critical(
            "unhandled_system_exception",
            exc_info=(exc_type, exc_value, exc_traceback),
        )

    sys.excepthook = _sys_excepthook

    if hasattr(threading, "excepthook"):
        def _threading_excepthook(args: Any) -> None:
            if issubclass(args.exc_type, KeyboardInterrupt):
                return
            log = structlog.get_logger("system.crash")
            log.critical(
                "unhandled_thread_exception",
                thread_name=args.thread.name if args.thread else "unknown",
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            )
        threading.excepthook = _threading_excepthook
