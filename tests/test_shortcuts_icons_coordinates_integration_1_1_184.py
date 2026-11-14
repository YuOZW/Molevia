from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("vtkmodules", reason="VTK is required for label integration coverage")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.rendering.labels import make_label_items

ROOT = Path(__file__).resolve().parents[1]
REQUESTED_ICON_IDS = {
    "edit_mode",
    "structure_builder",
    "atom_delete",
    "valence_up",
    "valence_down",
    "quick_clean",
}


def _make_window():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    os.environ.setdefault("MOLEVIA_DISABLE_SPLASH", "1")
    from molecule_editor.gui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow()
    win.show()
    app.processEvents()
    return app, win


def _shortcut_text(action: QtGui.QAction) -> str:
    return action.shortcut().toString(QtGui.QKeySequence.SequenceFormat.PortableText)


def _menu_action_texts(menu: QtWidgets.QMenu) -> list[str]:
    return [action.text().replace("&", "") for action in menu.actions() if not action.isSeparator()]


def test_shortcut_menu_label_and_icon_changes_coexist_1_1_184() -> None:
    app, win = _make_window()
    try:
        assert _shortcut_text(win.change_bond_action) == "Ctrl+B"
        assert _shortcut_text(win.change_angle_action) == "Ctrl+A"
        assert _shortcut_text(win.change_dihedral_action) == "Ctrl+D"
        assert _shortcut_text(win.select_all_action) == ""

        edit_menu = next(menu for menu in win.menuBar().findChildren(QtWidgets.QMenu) if menu.title().replace("&", "") == "編集")
        edit_action_texts = _menu_action_texts(edit_menu)
        assert "結合長を変更..." not in edit_action_texts
        assert "結合を変更..." in edit_action_texts
        assert "結合角を変更..." in edit_action_texts
        assert "二面角を変更..." in edit_action_texts

        calls = {"angle": 0}

        def _angle_dialog() -> None:
            calls["angle"] += 1

        win.change_angle_action.triggered.disconnect()
        win.change_angle_action.triggered.connect(_angle_dialog)
        edit = QtWidgets.QPlainTextEdit(win)
        edit.setPlainText("alpha\nbeta")
        edit.show()
        edit.setFocus()
        app.processEvents()

        QtTest.QTest.keyClick(edit, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.ControlModifier)
        app.processEvents()

        assert calls["angle"] == 0
        assert edit.textCursor().selectedText().replace("\u2029", "\n") == "alpha\nbeta"

        labels = make_label_items(Molecule("labels", "", [Atom("C", 0, 0, 0), Atom("O", 1.2, 0, 0)]), "element")
        assert [item.mapper.GetInput() for item in labels] == ["C", "O"]

        catalog = json.loads((ROOT / "molecule_editor" / "assets" / "icons" / "catalog.json").read_text(encoding="utf-8"))
        catalog_ids = {entry["icon_id"] for entry in catalog}
        assert REQUESTED_ICON_IDS <= catalog_ids
    finally:
        win.close()
        app.processEvents()
