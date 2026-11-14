from __future__ import annotations

"""Status-bar helpers mixed into :class:`MainWindow`.

This module keeps status-bar ownership separate from the large MainWindow body.
The behavior is intentionally unchanged: ``statusBar()`` always returns a real
``QStatusBar`` even if a plugin or test accidentally replaced it with a plain
``QWidget``.
"""

from PySide6 import QtWidgets

from molecule_editor.gui.main_window_native_status import MainWindowNativeStatusMixin
from molecule_editor.gui.status_bar_utils import ensure_qstatus_bar


class MainWindowStatusMixin(MainWindowNativeStatusMixin):
    """Status bar lifecycle and ready-state helpers for MainWindow."""

    def statusBar(self) -> QtWidgets.QStatusBar:  # type: ignore[override]
        bar = super().statusBar()
        if isinstance(bar, QtWidgets.QStatusBar):
            return bar
        fallback = getattr(self, "_molevia_status_bar", None)
        if isinstance(fallback, QtWidgets.QStatusBar):
            return fallback
        fallback = QtWidgets.QStatusBar(self)
        super().setStatusBar(fallback)
        self._molevia_status_bar = fallback
        return fallback

    def _initialize_status_bar(self) -> QtWidgets.QStatusBar:
        """Ensure the status bar exists before child widgets are added."""

        return ensure_qstatus_bar(self)

    def _show_ready_status(self) -> None:
        self.statusBar().showMessage("準備完了")
