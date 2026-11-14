from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.chem_annotations import AtomProperties, set_atom_properties
from molecule_editor.core.edit_history import GeometryEditHistory, make_snapshot, restore_snapshot_data
from molecule_editor.core.geometry_cleaner import (
    CleaningReport,
    apply_local_quick_clean,
    local_quick_clean_geometry,
    local_quick_clean_plan,
)
from molecule_editor.core.models import Atom, Bond, Molecule


def strained_chain(*, read_only: bool = False) -> Molecule:
    return Molecule(
        "strained butane",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("C", 0.20, 0.0, 0.0),
            Atom("C", 0.40, 0.0, 0.0),
            Atom("C", 4.50, 0.0, 0.0),
        ],
        [Bond(0, 1), Bond(1, 2), Bond(2, 3)],
        read_only=read_only,
    )


def coords(mol: Molecule) -> np.ndarray:
    return np.asarray([atom.pos() for atom in mol.atoms], dtype=float)


def test_local_quick_clean_moves_only_selected_neighborhood() -> None:
    mol = strained_chain()
    before = coords(mol)

    positions, report, plan = local_quick_clean_geometry(
        mol,
        [1],
        bond_shells=1,
        method="internal",
        strength="weak",
        max_iterations=40,
    )

    assert report.success is True
    assert plan.mobile_atom_indices == (0, 1, 2)
    assert plan.fixed_atom_indices == (3,)
    assert np.allclose(positions[3], before[3])
    assert np.max(np.linalg.norm(positions[:3] - before[:3], axis=1)) > 1.0e-4


def test_local_quick_clean_preserves_frozen_atoms() -> None:
    mol = strained_chain()
    set_atom_properties(mol, 1, AtomProperties(frozen=True))
    before = coords(mol)

    positions, report, plan = local_quick_clean_geometry(
        mol,
        [1],
        bond_shells=1,
        method="internal",
        strength="weak",
        max_iterations=40,
    )

    assert report.success is True
    assert 1 in plan.fixed_atom_indices
    assert np.allclose(positions[1], before[1])


def test_local_quick_clean_rejects_read_only_molecule() -> None:
    mol = strained_chain(read_only=True)

    with pytest.raises(PermissionError, match="read-only"):
        apply_local_quick_clean(mol, [1])



def test_apply_local_quick_clean_rolls_back_on_failure() -> None:
    mol = strained_chain()
    history = GeometryEditHistory()
    before = make_snapshot(mol)

    def failing_cleaner(_mol: Molecule, _selected: tuple[int, ...]):
        _mol.atoms[0].set_pos((9.0, 9.0, 9.0))
        raise RuntimeError("synthetic failure")

    with pytest.raises(RuntimeError, match="synthetic failure"):
        apply_local_quick_clean(mol, [1], history=history, cleaner=failing_cleaner)

    assert make_snapshot(mol) == before
    assert history.undo.get(id(mol), []) == []


def test_apply_local_quick_clean_pushes_single_undo_snapshot() -> None:
    mol = strained_chain()
    history = GeometryEditHistory()
    before = make_snapshot(mol)

    result = apply_local_quick_clean(
        mol,
        [1],
        history=history,
        bond_shells=1,
        method="internal",
        strength="weak",
        max_iterations=40,
    )

    assert result.changed is True
    assert len(history.undo[id(mol)]) == 1
    restore_snapshot_data(mol, history.pop_undo(mol))
    assert make_snapshot(mol) == before


def test_plan_uses_explicit_fixed_atoms_and_method_names() -> None:
    mol = strained_chain()
    plan = local_quick_clean_plan(mol, [1], bond_shells=2, fixed_atom_indices=[2])

    assert plan.selected_atom_indices == (1,)
    assert 2 in plan.fixed_atom_indices
    assert 2 not in plan.mobile_atom_indices
    assert plan.mobile_atom_indices == (0, 1)
