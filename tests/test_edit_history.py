from molecule_editor.core.edit_history import GeometryEditHistory, make_snapshot, restore_snapshot_data, snapshots_equal
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.structure_editing import translate_atoms


def _water() -> Molecule:
    return Molecule(
        name="water",
        path="",
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.96, 0.0, 0.0), Atom("H", -0.24, 0.93, 0.0)],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1)],
    )


def test_snapshot_restores_atoms_bonds_and_modified_flag() -> None:
    mol = _water()
    original = make_snapshot(mol)

    mol.atoms[0].symbol = "N"
    mol.atoms[1].x = 2.0
    mol.bonds.append(Bond(1, 2, 2))
    mol.modified = True

    restore_snapshot_data(mol, original, mark_modified=False)

    assert snapshots_equal(make_snapshot(mol), original)
    assert mol.atoms[0].symbol == "O"
    assert [(b.i, b.j, b.order) for b in mol.bonds] == [(0, 1, 1), (0, 2, 1)]
    assert mol.modified is False


def test_geometry_edit_history_uses_one_undo_record_per_commit() -> None:
    mol = _water()
    history = GeometryEditHistory()
    before = make_snapshot(mol)

    history.push_undo(mol, before)
    translate_atoms(mol, [1, 2], (1.0, 0.0, 0.0))
    after = make_snapshot(mol)

    undo_snapshot = history.pop_undo(mol)
    assert undo_snapshot == before
    history.push_redo(mol, after)
    restore_snapshot_data(mol, undo_snapshot)
    assert make_snapshot(mol) == before

    redo_snapshot = history.pop_redo(mol)
    assert redo_snapshot == after
    history.push_undo(mol, make_snapshot(mol))
    restore_snapshot_data(mol, redo_snapshot)
    assert make_snapshot(mol) == after
    assert len(history.undo[id(mol)]) == 1
