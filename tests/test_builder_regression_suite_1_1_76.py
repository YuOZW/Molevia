from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind, clone_as_editable_molecule
from molecule_editor.core.edit_history import GeometryEditHistory, make_snapshot
from molecule_editor.core.geometry_cleaner import apply_local_quick_clean
from molecule_editor.core.molecule_io import read_mol, write_mol
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder_controller import BuilderController


def methane(*, read_only: bool = False) -> Molecule:
    return Molecule(
        "methane",
        "methane.xyz",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.09, 0.0, 0.0),
            Atom("H", -0.36, 1.03, 0.0),
            Atom("H", -0.36, -0.52, 0.89),
            Atom("H", -0.36, -0.52, -0.89),
        ],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
        read_only=read_only,
    )


def ethene() -> Molecule:
    return Molecule(
        "ethene",
        "ethene.mol",
        [Atom("C", 0.0, 0.0, 0.0), Atom("C", 1.34, 0.0, 0.0)],
        [Bond(0, 1, 2)],
    )


def distorted_chain() -> Molecule:
    return Molecule(
        "distorted",
        "distorted.xyz",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("C", 0.2, 0.0, 0.0),
            Atom("C", 0.4, 0.0, 0.0),
            Atom("C", 4.5, 0.0, 0.0),
        ],
        [Bond(0, 1), Bond(1, 2), Bond(2, 3)],
    )


def _symbols(mol: Molecule) -> list[str]:
    return [atom.symbol for atom in mol.atoms]


def test_builder_regression_atom_add_replace_bond_order_and_undo_redo() -> None:
    mol = methane()
    history = GeometryEditHistory()
    controller = BuilderController(history)
    original = make_snapshot(mol)

    assert controller.add_atom(mol, "Cl", anchor_atom_index=0, order=1, position=(0.0, 0.0, 1.8))
    assert _symbols(mol)[-1] == "Cl"
    assert any(0 in (bond.i, bond.j) and len(mol.atoms) - 1 in (bond.i, bond.j) for bond in mol.bonds)

    assert controller.change_element(mol, 0, "N")
    assert mol.atoms[0].symbol == "N"

    assert controller.create_or_update_bond(mol, 1, 2, order=2)
    assert any({bond.i, bond.j} == {1, 2} and bond.order == 2 for bond in mol.bonds)
    assert len(history.undo[id(mol)]) == 3

    assert controller.undo(mol)
    assert not any({bond.i, bond.j} == {1, 2} for bond in mol.bonds)
    assert controller.undo(mol)
    assert mol.atoms[0].symbol == "C"
    assert controller.undo(mol)
    assert make_snapshot(mol) == original

    assert controller.redo(mol)
    assert _symbols(mol)[-1] == "Cl"
    assert controller.redo(mol)
    assert mol.atoms[0].symbol == "N"
    assert controller.redo(mol)
    assert any({bond.i, bond.j} == {1, 2} and bond.order == 2 for bond in mol.bonds)


def test_builder_regression_fragment_attachment_h_processing_and_single_undo() -> None:
    mol = methane()
    history = GeometryEditHistory()
    controller = BuilderController(history)
    original = make_snapshot(mol)

    result = controller.attach_fragment_by_id(mol, 0, "hydroxy")

    assert result.changed is True
    assert result.removed_atom_indices == (1,)
    assert "O" in _symbols(mol)
    assert len(history.undo[id(mol)]) == 1
    assert controller.undo(mol)
    assert make_snapshot(mol) == original
    assert controller.redo(mol)
    assert "O" in _symbols(mol)


def test_builder_regression_add_and_remove_hydrogen_are_undo_safe() -> None:
    mol = ethene()
    history = GeometryEditHistory()
    controller = BuilderController(history)
    before = make_snapshot(mol)

    assert controller.add_hydrogen(mol, 0)
    assert mol.atoms[-1].symbol == "H"
    assert controller.remove_hydrogen(mol, 0)
    assert len(history.undo[id(mol)]) == 2

    assert controller.undo(mol)
    assert mol.atoms[-1].symbol == "H"
    assert controller.undo(mol)
    assert make_snapshot(mol) == before


def test_builder_regression_partial_clean_moves_only_selected_region_and_undoes() -> None:
    mol = distorted_chain()
    history = GeometryEditHistory()
    before = np.asarray([atom.pos() for atom in mol.atoms], dtype=float)

    result = apply_local_quick_clean(mol, [1], history=history, bond_shells=1, method="internal", strength="weak", max_iterations=40)
    after = np.asarray([atom.pos() for atom in mol.atoms], dtype=float)

    assert result.changed is True
    assert np.linalg.norm(after[:3] - before[:3]) > 1.0e-4
    assert np.allclose(after[3], before[3])
    assert len(history.undo[id(mol)]) == 1

    controller = BuilderController(history)
    assert controller.undo(mol)
    undone = np.asarray([atom.pos() for atom in mol.atoms], dtype=float)
    assert np.allclose(undone, before)


def test_builder_regression_read_only_rejected_but_editable_copy_can_be_edited() -> None:
    result_view = annotate_document_kind(methane(read_only=True), DocumentKind.CALCULATION)
    controller = BuilderController(GeometryEditHistory())

    with pytest.raises(Exception, match="geometry-editable"):
        controller.add_atom(result_view, "F", anchor_atom_index=0)
    with pytest.raises(Exception, match="geometry-editable"):
        controller.change_element(result_view, 0, "N")

    editable = clone_as_editable_molecule(result_view)
    assert editable.read_only is False
    assert controller.add_atom(editable, "F", anchor_atom_index=0)
    assert _symbols(editable)[-1] == "F"


def test_builder_regression_save_and_reload_roundtrip_after_builder_edits(tmp_path) -> None:
    mol = methane()
    controller = BuilderController(GeometryEditHistory())

    assert controller.change_element(mol, 0, "N")
    assert controller.add_hydrogen(mol, 0)
    assert controller.create_or_update_bond(mol, 1, 2, order=2)
    assert controller.attach_fragment_by_id(mol, 0, "methyl").changed

    out = tmp_path / "builder_roundtrip.mol"
    write_mol(mol, str(out))
    loaded = read_mol(str(out))

    assert len(loaded.atoms) == len(mol.atoms)
    assert len(loaded.bonds) == len(mol.bonds)
    assert loaded.atoms[0].symbol == "N"
    assert any({bond.i, bond.j} == {1, 2} and bond.order == 2 for bond in loaded.bonds)
