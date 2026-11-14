import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.crystal_interaction_explorer import CrystalInteractionExplorerDialog


def test_interaction_explorer_filters_and_copies():
    created_app = QtWidgets.QApplication.instance() is None
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    mol = Molecule("m", "", [Atom("O", 0, 0, 0), Atom("H", 1, 0, 0)])
    dlg = CrystalInteractionExplorerDialog(mol, [{"type": "hbond", "atoms": (0, 1), "distance": 1.8, "label": "O-H", "intermolecular": True}])
    try:
        assert dlg.table.rowCount() == 1
        dlg.type_edit.setText("short_contact")
        dlg._apply_filter()
        assert dlg.table.rowCount() == 0
    finally:
        dlg.close()
        if created_app:
            app.quit()
