from __future__ import annotations

"""Small, GUI-neutral editing rules used by structure-builder commands.

The legacy builder implementation still lives mostly in
``molecule_editor.gui.structure_builder``.  This module contains the pieces that
can already be shared safely by command objects without importing Qt or VTK.
"""

from typing import Callable, Iterable, List, Set

from molecule_editor.core.models import Bond, Molecule


def normalized_atom_indices(mol: Molecule, indices: Iterable[int]) -> List[int]:
    """Return unique, in-range atom indices preserving ascending order."""

    seen: Set[int] = set()
    result: List[int] = []
    atom_count = len(mol.atoms)
    for raw in indices:
        idx = int(raw)
        if idx in seen or idx < 0 or idx >= atom_count:
            continue
        seen.add(idx)
        result.append(idx)
    return sorted(result)


def delete_atom_indices(mol: Molecule, indices: Iterable[int]) -> int:
    """Delete atoms and incident bonds from ``mol``.

    Returns the number of deleted atoms.  No undo state or rendering side effect
    is performed here; callers are expected to wrap this function in a command.
    """

    selected = normalized_atom_indices(mol, indices)
    if not selected:
        return 0

    selected_set = set(selected)
    old_to_new: dict[int, int] = {}
    new_atoms = []
    for old_idx, atom in enumerate(mol.atoms):
        if old_idx in selected_set:
            continue
        old_to_new[old_idx] = len(new_atoms)
        new_atoms.append(atom)

    new_bonds = []
    for bond in mol.bonds:
        if bond.i in selected_set or bond.j in selected_set:
            continue
        if bond.i in old_to_new and bond.j in old_to_new:
            new_bonds.append(Bond(old_to_new[bond.i], old_to_new[bond.j], bond.order))

    mol.atoms = new_atoms
    mol.bonds = new_bonds
    return len(selected)


def apply_add_hydrogen_rule(
    mol: Molecule,
    indices: Iterable[int],
    add_hydrogen_to_atom: Callable[[Molecule, int], object],
) -> int:
    count = 0
    for idx in normalized_atom_indices(mol, indices):
        if add_hydrogen_to_atom(mol, idx) is not None:
            count += 1
    return count


def apply_remove_hydrogen_rule(
    mol: Molecule,
    indices: Iterable[int],
    remove_hydrogen_from_atom: Callable[[Molecule, int], bool],
) -> int:
    count = 0
    for idx in sorted(normalized_atom_indices(mol, indices), reverse=True):
        if remove_hydrogen_from_atom(mol, idx):
            count += 1
    return count
