from __future__ import annotations

import pytest

from molecule_editor.core.chem_annotations import get_atom_properties, get_bond_properties
from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.property_editors import AtomPropertyEditModel, BondPropertyEditModel
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol(*, read_only: bool = False) -> Molecule:
    return Molecule(
        "formamide",
        "formamide.mol",
        [Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0), Atom("N", -1.2, 0.0, 0.0)],
        [Bond(0, 1, 2), Bond(0, 2, 1)],
        source_format="mol",
        read_only=read_only,
    )


def test_atom_property_dialog_roundtrips_model(qt_app) -> None:
    from molecule_editor.gui.atom_property_editor import AtomPropertyDialog

    mol = _mol()
    dialog = AtomPropertyDialog(mol, 0)
    try:
        dialog.element_edit.setText("N")
        dialog.formal_charge_spin.setValue(1)
        dialog.isotope_spin.setValue(15)
        dialog.radical_spin.setValue(2)
        dialog.aromatic_box.setChecked(True)
        dialog.frozen_box.setChecked(True)

        model = dialog.to_model()
        assert model.element == "N"
        assert model.formal_charge == 1
        assert model.isotope == 15
        assert model.radical_electrons == 2
        assert model.aromatic is True
        assert model.frozen is True
    finally:
        dialog.close()


def test_bond_property_dialog_roundtrips_model(qt_app) -> None:
    from molecule_editor.gui.bond_property_editor import BondPropertyDialog

    mol = _mol()
    dialog = BondPropertyDialog(mol, 1)
    try:
        dialog.order_combo.setCurrentIndex(dialog.order_combo.findData(3))
        dialog.dative_box.setChecked(True)
        dialog.weak_box.setChecked(True)
        dialog.frozen_box.setChecked(True)

        model = dialog.to_model()
        assert model.order == 3
        assert model.dative is True
        assert model.weak is True
        assert model.frozen is True
    finally:
        dialog.close()


def test_main_window_applies_atom_properties_with_undo_redo(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    mol = _mol()
    try:
        win._add_molecule(mol, activate=True)
        qt_app.processEvents()

        model = AtomPropertyEditModel.from_molecule(mol, 0)
        model.element = "O"
        model.formal_charge = -1
        model.isotope = 18
        model.radical_electrons = 1
        model.frozen = True

        assert win.apply_atom_property_model(model)
        props = get_atom_properties(mol, 0)
        assert mol.atoms[0].symbol == "O"
        assert props.formal_charge == -1
        assert props.isotope == 18
        assert props.radical_electrons == 1
        assert props.frozen is True
        assert mol.atoms[0].charge == -1.0
        assert mol.modified is True

        win.undo()
        props = get_atom_properties(mol, 0)
        assert mol.atoms[0].symbol == "C"
        assert props.formal_charge == 0
        assert props.isotope == 0
        assert props.radical_electrons == 0
        assert props.frozen is False

        win.redo()
        props = get_atom_properties(mol, 0)
        assert mol.atoms[0].symbol == "O"
        assert props.formal_charge == -1
        assert props.isotope == 18
    finally:
        win.close()


def test_main_window_applies_bond_properties_with_undo_redo(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    mol = _mol()
    try:
        win._add_molecule(mol, activate=True)
        qt_app.processEvents()

        model = BondPropertyEditModel.from_molecule(mol, 1)
        model.order = 2
        model.aromatic = False
        model.dative = True
        model.weak = True
        model.frozen = True

        assert win.apply_bond_property_model(model)
        props = get_bond_properties(mol, 1)
        assert mol.bonds[1].order == 2
        assert props.dative is True
        assert props.weak is True
        assert props.frozen is True

        win.undo()
        props = get_bond_properties(mol, 1)
        assert mol.bonds[1].order == 1
        assert props.dative is False
        assert props.weak is False
        assert props.frozen is False

        win.redo()
        props = get_bond_properties(mol, 1)
        assert mol.bonds[1].order == 2
        assert props.dative is True
    finally:
        win.close()


def test_read_only_molecule_rejects_property_commit(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    mol = annotate_document_kind(_mol(read_only=True), DocumentKind.MOLECULE)
    try:
        win._add_molecule(mol, activate=True)
        qt_app.processEvents()
        model = AtomPropertyEditModel.from_molecule(mol, 0)
        model.formal_charge = 1

        assert not win.apply_atom_property_model(model)
        assert get_atom_properties(mol, 0).formal_charge == 0
    finally:
        win.close()
