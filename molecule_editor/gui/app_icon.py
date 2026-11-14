from __future__ import annotations

import sys
from pathlib import Path

from PySide6 import QtGui, QtWidgets


from molecule_editor.gui.windows_taskbar import APP_USER_MODEL_ID

_APP_ID = APP_USER_MODEL_ID
_LIGHT_ICON_NAME = "molevia_icon_light_noframe.ico"


def _assets_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets"


def light_app_icon_path() -> Path:
    """Return the single packaged Molevia application icon path."""
    return _assets_dir() / _LIGHT_ICON_NAME


def dark_app_icon_path() -> Path:
    """Compatibility alias retained after dark-mode removal."""
    return light_app_icon_path()


def app_icon_path(app: QtWidgets.QApplication | None = None) -> Path:
    return light_app_icon_path()


def load_app_icon(app: QtWidgets.QApplication | None = None) -> QtGui.QIcon:
    path = light_app_icon_path()
    return QtGui.QIcon(str(path)) if path.exists() else QtGui.QIcon()


def configure_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_APP_ID)
    except Exception:
        return


def apply_current_app_icon(app: QtWidgets.QApplication | None = None) -> None:
    if app is None:
        app = QtWidgets.QApplication.instance()
    if app is None:
        return
    icon = load_app_icon(app)
    if icon.isNull():
        return
    app.setWindowIcon(icon)
    for widget in app.topLevelWidgets():
        if isinstance(widget, QtWidgets.QWidget):
            widget.setWindowIcon(icon)


def apply_app_icon(widget: QtWidgets.QWidget) -> None:
    icon = load_app_icon(QtWidgets.QApplication.instance())
    if not icon.isNull():
        widget.setWindowIcon(icon)


def install_app_icon_theme_sync(app: QtWidgets.QApplication | None = None) -> None:
    """Compatibility no-op: the application now has one fixed light icon."""
    return
