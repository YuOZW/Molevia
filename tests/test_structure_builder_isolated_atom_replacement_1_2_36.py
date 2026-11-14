from __future__ import annotations

from dataclasses import dataclass

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder.attachment_legacy import apply_building_block_to_atom


@dataclass(frozen=True)
class FakeBlock:
    source: str
    block_id: str
    name: str
    atoms: tuple[Atom, ...]
    bonds: tuple[Bond, ...]
    central_atom_index: int = 0
    leaving_hydrogen_index: int | None = None


def _methane_block() -> FakeBlock:
    return FakeBlock(
        "periodic_table",
        "xh4_tetrahedral",
        "CH4 tetrahedral",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 0.629, 0.629, 0.629),
            Atom("H", -0.629, -0.629, 0.629),
            Atom("H", -0.629, 0.629, -0.629),
            Atom("H", 0.629, -0.629, -0.629),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)),
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )


def test_isolated_h_replaced_by_methane_keeps_all_four_block_hydrogens() -> None:
    mol = Molecule("isolated H", "", [Atom("H", 0.0, 0.0, 0.0)], [])
    block = _methane_block()

    apply_building_block_to_atom(
        mol,
        0,
        block,
        selected_atom_index=0,
        leaving_hydrogen_index=1,
    )

    assert [atom.symbol for atom in mol.atoms].count("C") == 1
    assert [atom.symbol for atom in mol.atoms].count("H") == 4
    assert len(mol.atoms) == 5
    assert len(mol.bonds) == 4
    assert all(0 in {int(bond.i), int(bond.j)} for bond in mol.bonds)


def test_bonded_h_replaced_by_methane_still_uses_one_block_h_as_leaving_atom() -> None:
    mol = Molecule(
        "C-H",
        "",
        [Atom("C", -1.09, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.0)],
        [Bond(0, 1)],
    )
    block = _methane_block()

    apply_building_block_to_atom(
        mol,
        1,
        block,
        selected_atom_index=0,
        leaving_hydrogen_index=1,
    )

    assert [atom.symbol for atom in mol.atoms].count("C") == 2
    assert [atom.symbol for atom in mol.atoms].count("H") == 3
    assert len(mol.atoms) == 5
    assert len(mol.bonds) == 4
