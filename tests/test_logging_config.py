import logging
from pathlib import Path

from molecule_editor.config.logging_config import APP_LOGGER_NAME, configure_logging


def _clear_molevia_logger_handlers() -> logging.Logger:
    logger = logging.getLogger(APP_LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass
    return logger


def test_configure_logging_creates_rotating_file_and_is_idempotent(tmp_path: Path) -> None:
    logger = _clear_molevia_logger_handlers()
    log_path = configure_logging(log_dir=tmp_path, level=logging.DEBUG)
    assert log_path == tmp_path / "molevia.log"

    before = list(logger.handlers)
    logger.debug("diagnostic line")
    for handler in logger.handlers:
        handler.flush()

    assert log_path.exists()
    assert "diagnostic line" in log_path.read_text(encoding="utf-8")

    again = configure_logging(log_dir=tmp_path, level=logging.INFO)
    assert again == log_path
    assert logger.handlers == before


def test_configure_logging_falls_back_to_temp_directory_when_primary_fails(tmp_path: Path, monkeypatch) -> None:
    logger = _clear_molevia_logger_handlers()

    import molecule_editor.config.logging_config as logging_config

    fallback_root = tmp_path / "fallback_temp"
    monkeypatch.setattr(logging_config.tempfile, "gettempdir", lambda: str(fallback_root))

    original_handler = logging_config.RotatingFileHandler
    call_count = {"value": 0}

    def flaky_rotating_file_handler(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_count["value"] += 1
        if call_count["value"] == 1:
            raise PermissionError("blocked for test")
        return original_handler(*args, **kwargs)

    monkeypatch.setattr(logging_config, "RotatingFileHandler", flaky_rotating_file_handler)

    blocked_dir = tmp_path / "blocked"
    log_path = configure_logging(log_dir=blocked_dir, level=logging.INFO)
    expected = fallback_root / "Molevia" / "logs" / "molevia.log"
    assert log_path == expected

    logger.info("fallback diagnostic line")
    for handler in logger.handlers:
        handler.flush()

    assert expected.exists()
    assert "fallback diagnostic line" in expected.read_text(encoding="utf-8")
