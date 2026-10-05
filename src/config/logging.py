"""Structured logging configuration.

Uses ``structlog`` to provide context-rich, structured logging.

- **Development**: pretty-printed colored console output.
- **Production**: JSON lines suitable for log aggregation.

Usage:
    from src.config.logging import setup_logging, get_logger

    setup_logging()  # call once at startup
    log = get_logger("my_component")
    log.info("something happened", user_id=42)
"""

from __future__ import annotations

import logging
import sys

import structlog

_logging_configured = False


def setup_logging(
    level: str = "INFO",
    log_format: str = "console",
) -> None:
    """Initialize the logging subsystem.

    Args:
        level: Log level string (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        log_format: ``"console"`` for human-readable output,
                     ``"json"`` for machine-readable JSON lines.

    This function is idempotent — calling it more than once reconfigures
    logging with the new parameters.
    """
    global _logging_configured  # noqa: PLW0603

    numeric_level = getattr(logging, level.upper(), logging.INFO)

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
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(numeric_level)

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
