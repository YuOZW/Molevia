from __future__ import annotations

"""Molevia's fixed light appearance.

Dark-mode adaptation was intentionally removed.  These compatibility helpers
remain so external callers do not fail, but they always report the light mode.
"""

from PySide6 import QtGui, QtWidgets


def is_windows_apps_dark_mode() -> bool:
    return False


def is_windows_system_dark_mode() -> bool:
    return False


def is_windows_taskbar_dark() -> bool:
    return False


def is_palette_dark(app: QtWidgets.QApplication | None = None) -> bool:
    return False


def should_use_dark_icon(app: QtWidgets.QApplication | None = None) -> bool:
    return False


def light_application_palette() -> QtGui.QPalette:
    """Return the deterministic light palette used by Molevia."""

    palette = QtGui.QPalette()
    palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(240, 240, 240))
    palette.setColor(QtGui.QPalette.ColorRole.WindowText, QtGui.QColor(0, 0, 0))
    palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor(255, 255, 255))
    palette.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor(247, 247, 247))
    palette.setColor(QtGui.QPalette.ColorRole.ToolTipBase, QtGui.QColor(255, 255, 255))
    palette.setColor(QtGui.QPalette.ColorRole.ToolTipText, QtGui.QColor(0, 0, 0))
    palette.setColor(QtGui.QPalette.ColorRole.Text, QtGui.QColor(0, 0, 0))
    palette.setColor(QtGui.QPalette.ColorRole.Button, QtGui.QColor(240, 240, 240))
    palette.setColor(QtGui.QPalette.ColorRole.ButtonText, QtGui.QColor(0, 0, 0))
    palette.setColor(QtGui.QPalette.ColorRole.BrightText, QtGui.QColor(255, 0, 0))
    palette.setColor(QtGui.QPalette.ColorRole.Link, QtGui.QColor(0, 102, 204))
    palette.setColor(QtGui.QPalette.ColorRole.Highlight, QtGui.QColor(0, 120, 215))
    palette.setColor(QtGui.QPalette.ColorRole.HighlightedText, QtGui.QColor(255, 255, 255))
    placeholder = getattr(QtGui.QPalette.ColorRole, "PlaceholderText", None)
    if placeholder is not None:
        palette.setColor(placeholder, QtGui.QColor(110, 110, 110))
    return palette


def _application_palette_is_light(app: object) -> bool | None:
    """Return whether an application's active palette is already light.

    ``None`` means that the supplied object is a lightweight test double or
    embedder without a readable Qt palette.
    """

    palette_getter = getattr(app, "palette", None)
    if not callable(palette_getter):
        return None
    try:
        palette = palette_getter()
        color_role = QtGui.QPalette.ColorRole.Window
        color = palette.color(color_role)
        return bool(color.lightness() >= 128)
    except Exception:
        return None


def apply_light_application_palette(app: QtWidgets.QApplication | None = None) -> None:
    """Keep the native Qt style while ensuring a light application palette.

    Windows dark-mode adaptation is disabled before ``QApplication`` creation,
    so the normal Windows palette is already light and is left completely
    untouched.  This preserves the pre-1.2.29 native menu and toolbar geometry
    instead of forcing Qt's Fusion style, which added conspicuous frames around
    menu and toolbar icons.

    A deterministic light palette is applied only when the active palette is
    dark or cannot be inspected.  Lightweight startup test doubles may omit
    both palette methods; those objects remain supported.
    """

    if app is None:
        app = QtWidgets.QApplication.instance()
    if app is None:
        return

    if _application_palette_is_light(app) is True:
        return

    set_palette = getattr(app, "setPalette", None)
    if callable(set_palette):
        set_palette(light_application_palette())

