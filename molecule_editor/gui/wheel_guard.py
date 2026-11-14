from __future__ import annotations

from PySide6 import QtCore, QtWidgets


def widget_ignores_wheel_value_change(widget: QtCore.QObject) -> bool:
    """Return True when a Qt widget should ignore wheel value edits."""

    try:
        if bool(widget.property("molevia_allow_wheel")):
            return False
        if bool(widget.property("molevia_ignore_wheel")):
            return True
    except Exception:
        pass
    return isinstance(widget, (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox, QtWidgets.QSlider))


def allow_wheel_value_change(widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
    """Mark a normally guarded value widget as intentionally wheel-editable."""

    widget.setProperty("molevia_allow_wheel", True)
    return widget


class WheelValueChangeGuard(QtCore.QObject):
    """Application-wide guard against accidental wheel edits.

    Molecular editors commonly place numeric controls next to a scrollable or
    VTK view area.  Without a global guard, any plain ``QComboBox``,
    ``QSpinBox``/``QDoubleSpinBox``, or ``QSlider`` can change value when the
    pointer happens to be over it during mouse-wheel scrolling.  Molevia uses
    this filter in addition to the no-wheel widget subclasses so both existing
    and future controls are protected.
    """

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:  # type: ignore[override]
        if event.type() != QtCore.QEvent.Type.Wheel:
            return False
        if widget_ignores_wheel_value_change(watched):
            event.ignore()
            return True
        return False


def install_wheel_value_change_guard(app: QtWidgets.QApplication) -> WheelValueChangeGuard:
    """Install the global no-wheel-value-change filter exactly once."""

    existing = getattr(app, "_molevia_wheel_value_change_guard", None)
    if isinstance(existing, WheelValueChangeGuard):
        return existing
    guard = WheelValueChangeGuard(app)
    app.installEventFilter(guard)
    setattr(app, "_molevia_wheel_value_change_guard", guard)
    return guard
