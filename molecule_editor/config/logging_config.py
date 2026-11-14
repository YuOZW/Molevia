from __future__ import annotations

"""Application logging helpers for Molevia.

The GUI should keep user-facing errors concise, while this module writes the
full diagnostic context to a rotating log file.  The helper deliberately avoids
Qt imports so it can be used by command-line tools and tests as well.
"""

import logging
import os
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

APP_LOGGER_NAME = "molecule_editor"
_DEFAULT_MAX_BYTES = 2_000_000
_DEFAULT_BACKUP_COUNT = 3


def default_log_dir() -> Path:
    """Return the per-user log directory for the current platform."""

    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        return Path(base or Path.home() / "AppData" / "Local") / "Molevia" / "logs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "Molevia"
    base = os.environ.get("XDG_STATE_HOME")
    return Path(base).expanduser() / "Molevia" / "logs" if base else Path.home() / ".local" / "state" / "Molevia" / "logs"


def _handler_marker(log_file: Path) -> str:
    return f"molevia-log:{log_file.resolve()}"


def _candidate_log_dirs(log_dir: Optional[str | Path]) -> list[Path]:
    primary = Path(log_dir).expanduser() if log_dir is not None else default_log_dir()
    temp_fallback = Path(tempfile.gettempdir()) / "Molevia" / "logs"
    out = [primary]
    if temp_fallback not in out:
        out.append(temp_fallback)
    return out


def _ensure_console_handler(logger: logging.Logger, level: int, formatter: logging.Formatter) -> None:
    marker = "molevia-console"
    for handler in logger.handlers:
        if getattr(handler, "_molevia_marker", None) == marker:
            handler.setLevel(level)
            return
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    console_handler._molevia_marker = marker  # type: ignore[attr-defined]
    logger.addHandler(console_handler)


def _ensure_null_handler(logger: logging.Logger) -> None:
    marker = "molevia-null"
    for handler in logger.handlers:
        if getattr(handler, "_molevia_marker", None) == marker:
            return
    null_handler = logging.NullHandler()
    null_handler._molevia_marker = marker  # type: ignore[attr-defined]
    logger.addHandler(null_handler)


def configure_logging(
    *,
    log_dir: Optional[str | Path] = None,
    level: int = logging.INFO,
    console: bool = False,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    backup_count: int = _DEFAULT_BACKUP_COUNT,
) -> Path:
    """Configure Molevia's package logger and return the active log file.

    The function is idempotent for a given log file.  It does not take ownership
    of the process-wide root logger, which keeps tests and embedded launches
    predictable.
    """

    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    last_error: OSError | None = None
    active_log_file: Path | None = None

    for directory in _candidate_log_dirs(log_dir):
        log_file = directory / "molevia.log"
        marker = _handler_marker(log_file)
        for handler in logger.handlers:
            if getattr(handler, "_molevia_marker", None) == marker:
                handler.setLevel(level)
                if console:
                    _ensure_console_handler(logger, level, formatter)
                return log_file
        try:
            directory.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            file_handler._molevia_marker = marker  # type: ignore[attr-defined]
            logger.addHandler(file_handler)
            active_log_file = log_file
            break
        except OSError as exc:
            last_error = exc
            continue

    if active_log_file is None:
        if console:
            _ensure_console_handler(logger, level, formatter)
        if not logger.handlers:
            _ensure_null_handler(logger)
        fallback_target = _candidate_log_dirs(log_dir)[0] / "molevia.log"
        logger.warning("Logging file handler fallback failed for %s: %r", fallback_target, last_error)
        return fallback_target

    if console:
        _ensure_console_handler(logger, level, formatter)
    logger.info("Logging initialized: %s", active_log_file)
    return active_log_file


def get_logger(name: str) -> logging.Logger:
    """Return a logger under Molevia's package namespace."""

    if name == APP_LOGGER_NAME or name.startswith(APP_LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{APP_LOGGER_NAME}.{name}")
