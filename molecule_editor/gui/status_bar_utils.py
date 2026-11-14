from __future__ import annotations

"""Helpers for keeping the main-window status bar usable across Qt hosts."""

from PySide6 import QtWidgets


def ensure_qstatus_bar(window: QtWidgets.QWidget) -> QtWidgets.QStatusBar:
    """Return a real QStatusBar, replacing an invalid placeholder if needed."""

    status_bar = None
    status_bar_method = getattr(window, "statusBar", None)
    if callable(status_bar_method):
        try:
            status_bar = status_bar_method()
        except RuntimeError:
            status_bar = None
    if isinstance(status_bar, QtWidgets.QStatusBar):
        status_bar.setParent(window)
        if isinstance(window, QtWidgets.QMainWindow):
            window.setStatusBar(status_bar)
        return status_bar
    if isinstance(window, QtWidgets.QMainWindow):
        status_bar = QtWidgets.QStatusBar(window)
        window.setStatusBar(status_bar)
        return status_bar
    raise TypeError("window does not provide a QStatusBar")
