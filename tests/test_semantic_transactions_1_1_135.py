from __future__ import annotations

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtCore, QtGui, QtWidgets

from tests.qt_event_helpers import make_context_menu_event, make_mouse_event


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


def _mouse_release() -> QtGui.QMouseEvent:
    return make_mouse_event(
        QtCore.QEvent.Type.MouseButtonRelease,
        button=QtCore.Qt.MouseButton.LeftButton,
        buttons=QtCore.Qt.MouseButton.LeftButton,
    )


def test_tab_combo_toggle_use_semantic_transaction_names() -> None:
    _app()
    from molecule_editor.gui.error_reporter import (
        _qt_input_category_for_transaction,
        _qt_input_transaction_type,
        _qt_semantic_subtype,
        _semantic_signal_transaction_type,
    )

    tab = QtWidgets.QTabBar()
    combo = QtWidgets.QComboBox()
    check = QtWidgets.QCheckBox()
    event = _mouse_release()

    # Since 1.1.138, raw mouse events no longer create summary rows for
    # tab/combo/toggle.  The semantic value-change signals are measured instead.
    assert _qt_input_transaction_type(tab, event) == ""
    assert _qt_semantic_subtype(tab, event) == "currentChanged"
    assert _qt_input_category_for_transaction("tab_switch", tab, event) == "discrete"
    assert _semantic_signal_transaction_type(tab, "currentChanged") == "tab_switch"

    assert _qt_input_transaction_type(combo, event) == ""
    assert _qt_semantic_subtype(combo, event) == "currentIndexChanged"
    assert _semantic_signal_transaction_type(combo, "currentIndexChanged") == "tool_combo_change"

    assert _qt_input_transaction_type(check, event) == ""
    assert _qt_semantic_subtype(check, event) == "toggled"
    assert _semantic_signal_transaction_type(check, "toggled") == "tool_toggle_change"


def test_context_menu_and_window_blocked_are_user_wait_transactions() -> None:
    _app()
    from molecule_editor.gui.error_reporter import _qt_input_category_for_transaction, _qt_input_transaction_type, _qt_user_wait_input_type

    widget = QtWidgets.QWidget()
    context_event = make_context_menu_event()
    blocked_event = QtCore.QEvent(QtCore.QEvent.Type.WindowBlocked)

    assert _qt_input_transaction_type(widget, context_event) == "context_menu_user_wait"
    assert _qt_input_category_for_transaction("context_menu_user_wait", widget, context_event) == "user_wait"
    # Since 1.1.136, WindowBlocked/WindowUnblocked are retained intervals
    # rather than one-event transactions.
    assert _qt_input_transaction_type(widget, blocked_event) == ""
    assert _qt_user_wait_input_type(widget, blocked_event) == "modal_dialog_wait"
    assert _qt_input_category_for_transaction("modal_dialog_wait", widget, blocked_event) == "user_wait"
