from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app(tmp_path_factory):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    os.environ.setdefault("MOLEVIA_DISABLE_SPLASH", "1")
    # Keep shortcut tests hermetic: user shortcut overrides from an installed
    # Molevia profile must not change the expected default key bindings.
    prefs = tmp_path_factory.mktemp("edit_shortcuts") / "preferences.json"
    previous = os.environ.get("MOLEVIA_PREFERENCES_PATH")
    os.environ["MOLEVIA_PREFERENCES_PATH"] = str(prefs)
    app = make_qt_app(require_vtk=True, disable_vtk_render=True)
    try:
        yield app
    finally:
        if previous is None:
            os.environ.pop("MOLEVIA_PREFERENCES_PATH", None)
        else:
            os.environ["MOLEVIA_PREFERENCES_PATH"] = previous


def _make_window(qt_app):
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    win.show()
    qt_app.processEvents()
    return win


def _shortcut_text(action: QtGui.QAction) -> str:
    return action.shortcut().toString(QtGui.QKeySequence.SequenceFormat.PortableText)


def test_edit_geometry_shortcuts_are_reassigned_and_select_all_has_no_ctrl_a(qt_app) -> None:
    win = _make_window(qt_app)
    try:
        assert _shortcut_text(win.change_bond_action) == "Ctrl+B"
        assert _shortcut_text(win.change_angle_action) == "Ctrl+A"
        assert _shortcut_text(win.change_dihedral_action) == "Ctrl+D"
        assert _shortcut_text(win.select_all_action) == ""
        assert win.select_all_action.text() == "全原子を選択"
    finally:
        win.close()
        qt_app.processEvents()


def test_ctrl_a_inside_plain_text_edit_keeps_text_select_all(qt_app) -> None:
    win = _make_window(qt_app)
    try:
        calls = {"angle": 0}

        def _angle_dialog() -> None:
            calls["angle"] += 1

        win.change_angle_action.triggered.disconnect()
        win.change_angle_action.triggered.connect(_angle_dialog)
        edit = QtWidgets.QPlainTextEdit(win)
        edit.setPlainText("alpha\nbeta")
        edit.show()
        edit.setFocus()
        qt_app.processEvents()

        QtTest.QTest.keyClick(edit, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.ControlModifier)
        qt_app.processEvents()

        assert calls["angle"] == 0
        assert edit.textCursor().selectedText().replace("\u2029", "\n") == "alpha\nbeta"
    finally:
        win.close()
        qt_app.processEvents()
