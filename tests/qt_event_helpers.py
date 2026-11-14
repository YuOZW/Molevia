from __future__ import annotations

from PySide6 import QtCore, QtGui


def make_mouse_event(
    event_type: QtCore.QEvent.Type,
    *,
    local_pos: QtCore.QPointF | None = None,
    button: QtCore.Qt.MouseButton = QtCore.Qt.MouseButton.LeftButton,
    buttons: QtCore.Qt.MouseButton | QtCore.Qt.MouseButtons | None = None,
    modifiers: QtCore.Qt.KeyboardModifier | QtCore.Qt.KeyboardModifiers = QtCore.Qt.KeyboardModifier.NoModifier,
) -> QtGui.QMouseEvent:
    """Create a QMouseEvent using the non-deprecated PySide6 overload."""

    pos = local_pos if local_pos is not None else QtCore.QPointF(1, 1)
    pressed = buttons if buttons is not None else button
    return QtGui.QMouseEvent(
        event_type,
        pos,
        pos,
        pos,
        button,
        pressed,
        modifiers,
    )


def make_context_menu_event(
    *,
    reason: QtGui.QContextMenuEvent.Reason = QtGui.QContextMenuEvent.Reason.Mouse,
    pos: QtCore.QPoint | None = None,
    global_pos: QtCore.QPoint | None = None,
    modifiers: QtCore.Qt.KeyboardModifier | QtCore.Qt.KeyboardModifiers = QtCore.Qt.KeyboardModifier.NoModifier,
) -> QtGui.QContextMenuEvent:
    """Create a QContextMenuEvent using the non-deprecated PySide6 overload."""

    local = pos if pos is not None else QtCore.QPoint(1, 1)
    global_point = global_pos if global_pos is not None else QtCore.QPoint(local)
    return QtGui.QContextMenuEvent(reason, local, global_point, modifiers)
