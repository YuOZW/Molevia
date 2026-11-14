from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")

from PySide6 import QtWidgets

from molecule_editor.core.bond_order_inference import BOND_ORDER_INFERENCE_SUMMARY_KEY
from molecule_editor.core.models import Atom, Bond, Molecule


def _make_window():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    os.environ.setdefault("MOLEVIA_DISABLE_SPLASH", "1")
    os.environ.setdefault("MOLEVIA_SUPPRESS_MODAL_DIALOGS", "1")
    from molecule_editor.gui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow()
    win.show()
    app.processEvents()
    return app, win


def _formaldehyde_single_bond() -> Molecule:
    return Molecule(
        name="formaldehyde",
        path="formaldehyde.xyz",
        source_format="xyz",
        atoms=[
            Atom("C", 0.0, 0.0, 0.0),
            Atom("O", 1.23, 0.0, 0.0),
            Atom("H", -0.60, 0.93, 0.0),
            Atom("H", -0.60, -0.93, 0.0),
        ],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1), Bond(0, 3, 1)],
    )


def test_manual_bond_order_inference_action_updates_current_molecule_and_undo() -> None:
    app, win = _make_window()
    try:
        mol = _formaldehyde_single_bond()
        win._add_molecule(mol, activate=True)
        win.edit_mode_action.setChecked(True)
        app.processEvents()

        win.infer_bond_orders_current_molecule(confirm=False)
        app.processEvents()

        assert [bond.order for bond in mol.bonds] == [2, 1, 1]
        assert mol.modified is True
        assert mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY]["changed_count"] == 1
        assert win.undo_action.isEnabled()

        win.undo()
        app.processEvents()
        assert [bond.order for bond in mol.bonds] == [1, 1, 1]
    finally:
        win.close()
        app.processEvents()


def test_manual_bond_order_inference_action_is_in_edit_menu_and_tool_area() -> None:
    app, win = _make_window()
    try:
        mol = _formaldehyde_single_bond()
        win._add_molecule(mol, activate=True)
        app.processEvents()

        edit_menu = next(menu for menu in win.menuBar().findChildren(QtWidgets.QMenu) if menu.title().replace("&", "") == "編集")
        texts = [action.text().replace("&", "") for action in edit_menu.actions() if not action.isSeparator()]
        assert "結合次数を自動判定..." in texts
        assert texts.index("結合を変更...") < texts.index("結合次数を自動判定...") < texts.index("結合角を変更...")

        buttons = [button.text() for button in win.findChildren(QtWidgets.QPushButton)]
        assert "結合次数を自動判定..." in buttons
    finally:
        win.close()
        app.processEvents()
