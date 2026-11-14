from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.selection_components import component_indices_for_atom


def _mol(bonds: list[tuple[int, int]], *, metadata: dict | None = None) -> Molecule:
    atoms = [Atom("C", float(i), 0.0, 0.0) for i in range(6)]
    return Molecule("parts", "", atoms=atoms, bonds=[Bond(i, j) for i, j in bonds], metadata=metadata or {})


def test_double_click_component_selection_uses_clicked_part_only() -> None:
    mol = _mol([(0, 1), (1, 2), (3, 4)])

    assert component_indices_for_atom(mol, 1) == [0, 1, 2]
    assert component_indices_for_atom(mol, 4) == [3, 4]
    assert component_indices_for_atom(mol, 5) == [5]


def test_crystal_component_metadata_selects_visible_component_only() -> None:
    mol = _mol([], metadata={"crystal_component_ids": [10, 10, 10, 20, 20, 30]})

    assert component_indices_for_atom(mol, 0) == [0, 1, 2]
    assert component_indices_for_atom(mol, 3) == [3, 4]
    assert component_indices_for_atom(mol, 5) == [5]


def test_invalid_component_metadata_falls_back_to_visible_bond_graph() -> None:
    mol = _mol([(0, 1), (1, 2), (3, 4)], metadata={"crystal_component_ids": ["bad"]})

    assert component_indices_for_atom(mol, 2) == [0, 1, 2]
    assert component_indices_for_atom(mol, 3) == [3, 4]


def test_component_selection_never_expands_beyond_displayed_atoms() -> None:
    mol = _mol([(0, 1)], metadata={"crystal_component_ids": [1, 1, 2, 2, 3, 3]})

    selected = component_indices_for_atom(mol, 0)
    assert selected == [0, 1]
    assert all(0 <= idx < len(mol.atoms) for idx in selected)
