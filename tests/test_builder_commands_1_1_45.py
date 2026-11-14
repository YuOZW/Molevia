from __future__ import annotations

from molecule_editor.builder.commands import (
    GeometryCommand,
    add_hydrogen_command,
    delete_atoms_command,
    execute_geometry_command,
    remove_hydrogen_command,
)
from molecule_editor.builder.rules import delete_atom_indices, normalized_atom_indices
from molecule_editor.core.models import Atom, Bond, Molecule


def _water_like() -> Molecule:
    return Molecule(
        "waterish",
        "",
        [Atom("O", 0.0, 0.0, 0.0), Atom("H", 1.0, 0.0, 0.0), Atom("H", -1.0, 0.0, 0.0)],
        [Bond(0, 1, 1), Bond(0, 2, 1)],
    )


def test_builder_rules_normalize_indices_and_delete_atoms_without_gui() -> None:
    mol = _water_like()

    assert normalized_atom_indices(mol, [2, 2, 99, -1, 0]) == [0, 2]
    count = delete_atom_indices(mol, [1])

    assert count == 1
    assert [atom.symbol for atom in mol.atoms] == ["O", "H"]
    assert mol.bonds == [Bond(0, 1, 1)]


def test_execute_geometry_command_commits_changed_snapshot_and_marks_modified() -> None:
    mol = _water_like()
    command = delete_atoms_command([1], title="builder delete")

    result = execute_geometry_command(mol, command)

    assert result.ok
    assert result.command.title == "builder delete"
    assert result.before[0][1][0] == "H"
    assert len(result.after[0]) == 2
    assert mol.modified is True


def test_execute_geometry_command_rolls_back_noop_and_error() -> None:
    mol = _water_like()
    original_symbols = [atom.symbol for atom in mol.atoms]

    noop = GeometryCommand("noop", lambda _mol: False)
    noop_result = execute_geometry_command(mol, noop)
    assert not noop_result.ok
    assert [atom.symbol for atom in mol.atoms] == original_symbols
    assert mol.modified is False

    def broken(target: Molecule) -> bool:
        target.atoms.pop()
        raise RuntimeError("boom")

    error_result = execute_geometry_command(mol, GeometryCommand("broken", broken))
    assert not error_result.ok
    assert isinstance(error_result.error, RuntimeError)
    assert [atom.symbol for atom in mol.atoms] == original_symbols
    assert mol.modified is False


def test_builder_hydrogen_commands_capture_counts_without_qt() -> None:
    mol = Molecule("C", "", [Atom("C", 0.0, 0.0, 0.0)], [])

    def add_h(target: Molecule, idx: int) -> object:
        target.atoms.append(Atom("H", target.atoms[idx].x + 1.0, 0.0, 0.0))
        target.bonds.append(Bond(idx, len(target.atoms) - 1, 1))
        return target.atoms[-1]

    add_result = {"count": 0}
    assert execute_geometry_command(mol, add_hydrogen_command([0], add_h, result=add_result)).ok
    assert add_result["count"] == 1
    assert [atom.symbol for atom in mol.atoms] == ["C", "H"]

    def remove_h(target: Molecule, idx: int) -> bool:
        for atom_idx in range(len(target.atoms) - 1, -1, -1):
            if target.atoms[atom_idx].symbol == "H":
                target.atoms.pop(atom_idx)
                target.bonds = [bond for bond in target.bonds if bond.i != atom_idx and bond.j != atom_idx]
                return True
        return False

    remove_result = {"count": 0}
    assert execute_geometry_command(mol, remove_hydrogen_command([0], remove_h, result=remove_result)).ok
    assert remove_result["count"] == 1
    assert [atom.symbol for atom in mol.atoms] == ["C"]
