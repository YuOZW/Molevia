from __future__ import annotations

from dataclasses import dataclass

import numpy as np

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


def _terminal_ch() -> Molecule:
    return Molecule(
        "terminal C-H",
        "",
        [Atom("C", -1.09, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.0)],
        [Bond(0, 1, 1)],
    )


def _neighbor_unit_vectors(mol: Molecule, center_index: int) -> list[np.ndarray]:
    center = np.asarray(mol.atoms[center_index].pos(), dtype=float)
    neighbors: list[int] = []
    for bond in mol.bonds:
        if int(bond.i) == center_index:
            neighbors.append(int(bond.j))
        elif int(bond.j) == center_index:
            neighbors.append(int(bond.i))
    vectors: list[np.ndarray] = []
    for idx in neighbors:
        vec = np.asarray(mol.atoms[idx].pos(), dtype=float) - center
        vectors.append(vec / np.linalg.norm(vec))
    return vectors


def _pairwise_dots(vectors: list[np.ndarray]) -> list[float]:
    return sorted(round(float(np.dot(vectors[i], vectors[j])), 6) for i in range(len(vectors)) for j in range(i + 1, len(vectors)))


def test_single_atom_replacement_preserves_existing_target_hydrogens() -> None:
    mol = Molecule(
        "methane",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("H", -1.0, 0.0, 0.0),
            Atom("H", 0.0, 1.0, 0.0),
            Atom("H", 0.0, -1.0, 0.0),
        ],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )
    block = FakeBlock(
        "periodic_table",
        "oxygen_atom",
        "O atom",
        (Atom("O", 0.0, 0.0, 0.0),),
        (),
        central_atom_index=0,
        leaving_hydrogen_index=None,
    )

    before_positions = [atom.pos() for atom in mol.atoms]
    apply_building_block_to_atom(mol, 0, block, selected_atom_index=0)

    assert len(mol.atoms) == 5
    assert len(mol.bonds) == 4
    assert mol.atoms[0].symbol == "O"
    assert [atom.symbol for atom in mol.atoms[1:]] == ["H", "H", "H", "H"]
    assert [atom.pos() for atom in mol.atoms] == before_positions


def test_single_atom_replacement_of_terminal_h_keeps_natural_bond_position() -> None:
    mol = _terminal_ch()
    block = FakeBlock(
        "periodic_table",
        "oxygen_atom",
        "O atom",
        (Atom("O", 0.0, 0.0, 0.0),),
        (),
        central_atom_index=0,
        leaving_hydrogen_index=None,
    )

    apply_building_block_to_atom(mol, 1, block, selected_atom_index=0)

    assert [atom.symbol for atom in mol.atoms] == ["C", "O"]
    assert len(mol.bonds) == 1
    distance = float(np.linalg.norm(np.asarray(mol.atoms[1].pos()) - np.asarray(mol.atoms[0].pos())))
    assert distance > 1.09


def test_square_planar_template_remains_square_planar_after_attachment() -> None:
    mol = _terminal_ch()
    block = FakeBlock(
        "periodic_table",
        "pd_xh4_planar",
        "PdH4 square planar",
        (
            Atom("Pd", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("H", 0.0, 1.0, 0.0),
            Atom("H", -1.0, 0.0, 0.0),
            Atom("H", 0.0, -1.0, 0.0),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)),
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )

    apply_building_block_to_atom(mol, 1, block, selected_atom_index=0, leaving_hydrogen_index=1)

    vectors = _neighbor_unit_vectors(mol, 1)
    assert len(vectors) == 4
    assert _pairwise_dots(vectors) == [-1.0, -1.0, 0.0, 0.0, 0.0, 0.0]


def test_square_pyramidal_template_remains_square_pyramidal_after_attachment() -> None:
    mol = _terminal_ch()
    block = FakeBlock(
        "periodic_table",
        "i_xh5_square_pyramidal",
        "IH5 square pyramidal",
        (
            Atom("I", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("H", 0.0, 1.0, 0.0),
            Atom("H", -1.0, 0.0, 0.0),
            Atom("H", 0.0, -1.0, 0.0),
            Atom("H", 0.0, 0.0, 1.1),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4), Bond(0, 5)),
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )

    apply_building_block_to_atom(mol, 1, block, selected_atom_index=0, leaving_hydrogen_index=1)

    vectors = _neighbor_unit_vectors(mol, 1)
    assert len(vectors) == 5
    assert _pairwise_dots(vectors) == [-1.0, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
