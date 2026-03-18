"""Structured JSON logging configuration for ARIA."""

import logging
import os
import sys

from pythonjsonlogger import jsonlogger

from core.config import get_settings


def _build_handler() -> logging.StreamHandler:
    handler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
    )
    handler.setFormatter(formatter)
    return handler


def configure_logging() -> None:
    """Configure root logging once with JSON output."""
    root = logging.getLogger()
    if root.handlers:
        return

    try:
        settings = get_settings()
        level_name = settings.LOG_LEVEL.upper()
    except Exception:  # noqa: BLE001
        level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    root.setLevel(level)
    root.addHandler(_build_handler())


def get_logger(name: str) -> logging.Logger:
    """Return a logger with shared JSON configuration."""
    configure_logging()
    return logging.getLogger(name)
