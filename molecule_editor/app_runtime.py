from __future__ import annotations

"""Qt application runtime helpers kept out of ``app.py``.

These functions do not change startup behavior; they isolate platform tweaks,
Qt message filtering, and QApplication construction for the MainWindow
refactoring series.
"""

import os
import sys
from collections.abc import Callable
from typing import Any

from PySide6 import QtCore, QtWidgets

from molecule_editor.config.logging_config import get_logger
from molecule_editor.gui.error_reporter import MoleviaApplication

_PREVIOUS_QT_MESSAGE_HANDLER = None
_LOG = get_logger(__name__)


def force_stable_windows_qt_darkmode() -> None:
    """Avoid unstable native Windows dark-frame updates in Qt."""

    if sys.platform != "win32":
        return
    key = "QT_QPA_PLATFORM"
    value = os.environ.get(key, "").strip()
    if value and not value.lower().startswith("windows"):
        return

    if not value:
        os.environ[key] = "windows:darkmode=0"
        return

    plugin, _sep, options = value.partition(":")
    opts = [part.strip() for part in options.split(",") if part.strip()]
    replaced = False
    normalized = []
    for opt in opts:
        if opt.lower().startswith("darkmode="):
            normalized.append("darkmode=0")
            replaced = True
        else:
            normalized.append(opt)
    if not replaced:
        normalized.insert(0, "darkmode=0")
    os.environ[key] = f"{plugin}:{','.join(normalized)}" if normalized else f"{plugin}:darkmode=0"


def sanitize_windows_platform_args(argv: list[str]) -> None:
    """Normalize explicit ``-platform windows:...`` arguments in-place."""

    if sys.platform != "win32":
        return
    try:
        idx = argv.index("-platform")
    except ValueError:
        return
    if idx + 1 >= len(argv):
        return
    value = argv[idx + 1]
    if not value.lower().startswith("windows"):
        return
    plugin, _sep, options = value.partition(":")
    opts = [part.strip() for part in options.split(",") if part.strip()]
    normalized = []
    replaced = False
    for opt in opts:
        if opt.lower().startswith("darkmode="):
            normalized.append("darkmode=0")
            replaced = True
        else:
            normalized.append(opt)
    if not replaced:
        normalized.insert(0, "darkmode=0")
    argv[idx + 1] = f"{plugin}:{','.join(normalized)}"


def install_qt_message_filter() -> None:
    """Suppress only the known harmless Windows dark-border warning."""

    global _PREVIOUS_QT_MESSAGE_HANDLER

    def handler(mode: QtCore.QtMsgType, context: QtCore.QMessageLogContext, message: str) -> None:
        if "QWindowsWindow::setDarkBorderToWindow: Unable to set" in message:
            return
        if _PREVIOUS_QT_MESSAGE_HANDLER is not None:
            _PREVIOUS_QT_MESSAGE_HANDLER(mode, context, message)
            return
        print(message, file=sys.stderr)
        _LOG.warning("Qt message: %s", message)

    _PREVIOUS_QT_MESSAGE_HANDLER = QtCore.qInstallMessageHandler(handler)


def create_application(argv: list[str], app_cls: type | None = None) -> QtWidgets.QApplication:
    """Return the active Qt application or create Molevia's QApplication."""

    qt_app_cls: type = app_cls or QtWidgets.QApplication
    instance = None
    instance_func: Callable[[], Any] | None = getattr(qt_app_cls, "instance", None)
    if callable(instance_func):
        try:
            instance = instance_func()
        except Exception:
            instance = None
    if instance is not None:
        return instance

    if getattr(qt_app_cls, "__name__", "") == "QApplication":
        return MoleviaApplication(argv)
    return qt_app_cls(argv)
