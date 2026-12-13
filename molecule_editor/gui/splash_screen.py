from __future__ import annotations

"""Startup splash window helpers.

The splash screen is intentionally self-contained and avoids VTK/numpy imports.
It may be created immediately after QApplication exists, before MainWindow and
VTK widgets are imported or constructed.
"""

import os

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.version import APP_NAME, APP_VERSION_LABEL

_DISABLE_SPLASH_ENV = "MOLEVIA_DISABLE_SPLASH"
_FORCE_SPLASH_ENV = "MOLEVIA_FORCE_SPLASH"
_SPLASH_WIDTH = 560
_SPLASH_HEIGHT = 320
_SPLASH_ICON_SIZE = 96
_DEFAULT_MAIN_WINDOW_WIDTH = 1420
_DEFAULT_MAIN_WINDOW_HEIGHT = 920


def _env_flag_enabled(name: str) -> bool:
    value = os.environ.get(name, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def should_show_startup_splash(app: object | None = None) -> bool:
    """Return True when a real GUI splash should be shown.

    Skip the synchronous QSplashScreen.show() wait on Windows. The splash
    is also skipped in offscreen/headless test runs by default. It can be
    forced for diagnostics with ``MOLEVIA_FORCE_SPLASH=1`` or disabled explicitly
    with ``MOLEVIA_DISABLE_SPLASH=1``.
    """

    if _env_flag_enabled(_DISABLE_SPLASH_ENV):
        return False
    if app is None:
        app = QtWidgets.QApplication.instance()
    if app is None or not hasattr(app, "processEvents"):
        return False

    platform = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
    return _env_flag_enabled(_FORCE_SPLASH_ENV) or not platform.startswith(("offscreen", "windows"))



def default_main_window_start_position(
    *,
    main_window_size: QtCore.QSize | None = None,
    screen: QtGui.QScreen | None = None,
) -> QtCore.QPoint:
    """Return the deterministic startup top-left used for the main window.

    Qt/window-manager default placement is platform dependent.  The splash is
    shown before MainWindow is imported, so both windows use the same lightweight
    precomputed top-left.  This keeps the splash from appearing on a different
    monitor or corner than the main application window.
    """

    instance = getattr(QtWidgets.QApplication, "instance", None)
    app = instance() if callable(instance) else None
    if screen is None and app is not None and hasattr(app, "primaryScreen"):
        screen = app.primaryScreen()
    if screen is None:
        return QtCore.QPoint(80, 80)

    available = screen.availableGeometry()
    size = QtCore.QSize(main_window_size or QtCore.QSize(_DEFAULT_MAIN_WINDOW_WIDTH, _DEFAULT_MAIN_WINDOW_HEIGHT))
    width = min(max(1, size.width()), max(1, available.width()))
    height = min(max(1, size.height()), max(1, available.height()))
    x = available.x() + max(0, (available.width() - width) // 2)
    y = available.y() + max(0, (available.height() - height) // 2)
    return QtCore.QPoint(int(x), int(y))


def move_to_default_main_window_start_position(
    widget: QtWidgets.QWidget | None,
    *,
    main_window_size: QtCore.QSize | None = None,
) -> QtCore.QPoint:
    """Move *widget* to the same startup top-left as the main window."""

    top_left = default_main_window_start_position(main_window_size=main_window_size)
    if widget is not None and hasattr(widget, "move"):
        widget.move(top_left)
    return top_left

def _text_color(palette: QtGui.QPalette) -> QtGui.QColor:
    return palette.color(QtGui.QPalette.ColorRole.WindowText)


def _muted_text_color(palette: QtGui.QPalette) -> QtGui.QColor:
    color = QtGui.QColor(_text_color(palette))
    color.setAlpha(175)
    return color


def _accent_color(palette: QtGui.QPalette) -> QtGui.QColor:
    highlight = palette.color(QtGui.QPalette.ColorRole.Highlight)
    if highlight.isValid():
        return highlight
    return QtGui.QColor(80, 140, 220)




def _load_splash_icon_pixmap(size: int = _SPLASH_ICON_SIZE) -> QtGui.QPixmap:
    """Return the packaged Molevia icon pixmap used on the splash screen."""

    try:
        from molecule_editor.gui.app_icon import load_app_icon

        icon = load_app_icon(QtWidgets.QApplication.instance())
    except Exception:
        icon = QtGui.QIcon()
    if icon.isNull():
        return QtGui.QPixmap()
    pixmap = icon.pixmap(size, size)
    if pixmap.isNull():
        return QtGui.QPixmap()
    return pixmap


def _draw_fallback_molecule_mark(
    painter: QtGui.QPainter,
    center: QtCore.QPointF,
    accent: QtGui.QColor,
) -> None:
    atom_pen = QtGui.QPen(accent, 2.2)
    bond_pen = QtGui.QPen(QtGui.QColor(accent.red(), accent.green(), accent.blue(), 170), 3.0)
    painter.setPen(bond_pen)
    atom_points = [
        center + QtCore.QPointF(-35, -20),
        center + QtCore.QPointF(12, -43),
        center + QtCore.QPointF(45, -3),
        center + QtCore.QPointF(8, 35),
        center + QtCore.QPointF(-42, 26),
    ]
    for start, end in zip(atom_points, atom_points[1:] + atom_points[:1]):
        painter.drawLine(start, end)
    painter.setPen(atom_pen)
    painter.setBrush(QtGui.QBrush(accent))
    for idx, point in enumerate(atom_points):
        radius = 9 if idx else 12
        painter.drawEllipse(point, radius, radius)


def build_splash_pixmap(*, width: int = _SPLASH_WIDTH, height: int = _SPLASH_HEIGHT) -> QtGui.QPixmap:
    """Build the Molevia startup splash pixmap."""

    app = QtWidgets.QApplication.instance()
    palette = app.palette() if app is not None else QtGui.QPalette()
    background = palette.color(QtGui.QPalette.ColorRole.Window)
    foreground = _text_color(palette)
    muted = _muted_text_color(palette)
    accent = _accent_color(palette)

    pixmap = QtGui.QPixmap(width, height)
    pixmap.fill(background)

    painter = QtGui.QPainter(pixmap)
    try:
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing, True)

        # Subtle panel background and accent strip.
        margin = 18
        panel = QtCore.QRectF(margin, margin, width - 2 * margin, height - 2 * margin)
        panel_color = QtGui.QColor(background)
        panel_color = panel_color.lighter(108) if background.lightness() < 128 else panel_color.darker(102)
        painter.setPen(QtGui.QPen(QtGui.QColor(accent.red(), accent.green(), accent.blue(), 90), 1.0))
        painter.setBrush(panel_color)
        painter.drawRoundedRect(panel, 18, 18)

        accent_pen = QtGui.QPen(accent, 5.0, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap)
        painter.setPen(accent_pen)
        painter.drawLine(margin + 20, margin + 30, margin + 20, height - margin - 30)

        # Packaged Molevia application icon.  Fall back to a simple molecule
        # mark if icon assets are unavailable in a source checkout.
        icon_pixmap = _load_splash_icon_pixmap(_SPLASH_ICON_SIZE)
        icon_rect = QtCore.QRectF(margin + 46, margin + 70, _SPLASH_ICON_SIZE, _SPLASH_ICON_SIZE)
        if not icon_pixmap.isNull():
            painter.drawPixmap(icon_rect.toRect(), icon_pixmap)
        else:
            _draw_fallback_molecule_mark(painter, QtCore.QPointF(margin + 86, margin + 118), accent)

        title_font = QtGui.QFont()
        title_font.setPointSize(30)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(foreground)
        painter.drawText(QtCore.QRectF(180, 82, width - 220, 48), QtCore.Qt.AlignmentFlag.AlignLeft, APP_NAME)

        version_font = QtGui.QFont()
        version_font.setPointSize(13)
        painter.setFont(version_font)
        painter.setPen(muted)
        painter.drawText(
            QtCore.QRectF(183, 132, width - 220, 28),
            QtCore.Qt.AlignmentFlag.AlignLeft,
            APP_VERSION_LABEL,
        )

        tagline_font = QtGui.QFont()
        tagline_font.setPointSize(10)
        painter.setFont(tagline_font)
        painter.drawText(
            QtCore.QRectF(183, 178, width - 230, 52),
            QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop,
            "分子・結晶構造エディタ",
        )
    finally:
        painter.end()
    return pixmap


def _current_message_color() -> QtGui.QColor:
    app = QtWidgets.QApplication.instance()
    palette = app.palette() if app is not None else QtGui.QPalette()
    return _text_color(palette)


def create_startup_splash() -> QtWidgets.QSplashScreen:
    """Create a startup splash screen.  The caller decides whether to show it."""

    splash = QtWidgets.QSplashScreen(build_splash_pixmap())
    splash.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
    splash.setWindowFlag(QtCore.Qt.WindowType.FramelessWindowHint, True)
    splash.showMessage(
        "起動中...",
        QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignBottom,
        _current_message_color(),
    )
    return splash


def set_splash_message(splash: QtWidgets.QSplashScreen | None, message: str) -> None:
    """Update a splash message and flush GUI events when possible."""

    if splash is None:
        return
    splash.showMessage(
        message,
        QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignBottom,
        _current_message_color(),
    )
    app = QtWidgets.QApplication.instance()
    if app is not None:
        app.processEvents()


__all__ = [
    "build_splash_pixmap",
    "_load_splash_icon_pixmap",
    "create_startup_splash",
    "set_splash_message",
    "should_show_startup_splash",
    "default_main_window_start_position",
    "move_to_default_main_window_start_position",
]
