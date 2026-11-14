from __future__ import annotations

"""Non-blocking message box helpers for GUI code and offscreen tests.

Qt modal dialogs such as ``QMessageBox.warning`` block indefinitely in
``QT_QPA_PLATFORM=offscreen`` test runs when no user can close them.  Runtime
GUI code should still show normal dialogs, but automatic display-regeneration
paths used by tests must degrade to status-bar/log notifications instead of
opening a modal window.
"""

import os
import sys
from typing import Any

from PySide6 import QtWidgets


def modal_dialogs_suppressed() -> bool:
    """Return True when modal dialogs should not be opened.

    The guard is intentionally conservative for tests and headless/offscreen
    runs.  Normal interactive GUI sessions are unaffected.
    """

    if os.environ.get("MOLEVIA_SUPPRESS_MODAL_DIALOGS"):
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    platform = os.environ.get("QT_QPA_PLATFORM", "").lower()
    if platform in {"offscreen", "minimal"}:
        return True
    app = QtWidgets.QApplication.instance()
    if app is not None:
        try:
            name = str(app.platformName()).lower()
            if name in {"offscreen", "minimal"}:
                return True
        except Exception:
            pass
    return False


def safe_warning(parent: Any, title: str, message: object, *, timeout_ms: int = 5000) -> None:
    """Show a warning dialog only when modal dialogs are safe.

    In tests/headless mode this writes a compact message to stderr and, when a
    QMainWindow-like parent is provided, also posts it to the status bar.  This
    avoids pytest hangs caused by modal QMessageBox calls inside error handlers.
    """

    text = str(message)
    if modal_dialogs_suppressed():
        try:
            status_bar = parent.statusBar() if parent is not None and hasattr(parent, "statusBar") else None
            if status_bar is not None:
                status_bar.showMessage(f"{title}: {text}", timeout_ms)
        except Exception:
            pass
        try:
            print(f"{title}: {text}", file=sys.stderr)
        except Exception:
            pass
        return
    QtWidgets.QMessageBox.warning(parent, title, text)
