from __future__ import annotations

"""GUI helpers for first-use lazy loads.

Lazy importing shifts some cost from application startup to the first time a
feature is opened.  This context manager makes that cost visible without adding
a hard dependency from core modules back to GUI code.
"""

from contextlib import contextmanager
from typing import Iterator

from PySide6 import QtCore, QtGui, QtWidgets


@contextmanager
def busy_status(widget: QtWidgets.QWidget | None, message: str) -> Iterator[None]:
    app = QtWidgets.QApplication.instance()
    status_bar = None
    old_cursor = None
    try:
        if app is not None:
            old_cursor = app.overrideCursor()
            app.setOverrideCursor(QtGui.QCursor(QtCore.Qt.CursorShape.WaitCursor))
        if widget is not None:
            window = widget.window()
            if isinstance(window, QtWidgets.QMainWindow):
                status_bar = window.statusBar()
                status_bar.showMessage(str(message))
        yield
    finally:
        if status_bar is not None:
            status_bar.clearMessage()
        if app is not None:
            try:
                app.restoreOverrideCursor()
            except Exception:
                if old_cursor is not None:
                    app.setOverrideCursor(old_cursor)
