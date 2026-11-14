from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule, expand_crystal
from molecule_editor.crystal.raw_symmetry import build_raw_asu_symmetry_packing_molecule


def _cell() -> UnitCell:
    return UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0)


def _identity() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")


def _inversion() -> SymmetryOperation:
    return SymmetryOperation(1, -np.eye(3), np.zeros(3), "-x,-y,-z")


def test_raw_asu_symmetry_applies_symops_without_unit_cell_folding() -> None:
    crystal = CrystalStructure(
        name="raw-p-1",
        path="",
        cell=_cell(),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float))],
        symmetry_ops=[_identity(), _inversion()],
    )

    mol = build_display_molecule(crystal, "asu_symmetry")
    fracs = sorted(tuple(round(float(v), 2) for v in rec["frac"]) for rec in mol.metadata["crystal_instances"])

    assert mol.metadata["crystal_display_mode"] == "asu_symmetry"
    assert mol.metadata["crystal_raw_symmetry_expansion"] is True
    assert fracs == [(-0.1, -0.2, -0.3), (0.1, 0.2, 0.3)]


def test_raw_asu_symmetry_removes_special_position_duplicates() -> None:
    crystal = CrystalStructure(
        name="raw-special",
        path="",
        cell=_cell(),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.0, 0.0, 0.0], dtype=float))],
        symmetry_ops=[_identity(), _inversion()],
    )

    mol = build_display_molecule(crystal, "asu_symmetry")

    assert len(mol.atoms) == 1
    assert len(mol.metadata["crystal_instances"]) == 1
    assert tuple(round(float(v), 2) for v in mol.metadata["crystal_instances"][0]["frac"]) == (0.0, 0.0, 0.0)


def test_raw_asu_symmetry_packing_adds_cell_shifts_without_folding() -> None:
    crystal = CrystalStructure(
        name="raw-pack",
        path="",
        cell=_cell(),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float))],
        symmetry_ops=[_identity()],
    )

    mol = build_raw_asu_symmetry_packing_molecule(crystal, 2, 1, 1)
    fracs = sorted(tuple(round(float(v), 2) for v in rec["frac"]) for rec in mol.metadata["crystal_instances"])
    display_shifts = sorted(tuple(rec["display_cell_shift"]) for rec in mol.metadata["crystal_instances"])

    assert mol.metadata["crystal_display_mode"] == "asu_symmetry_packing_custom"
    assert mol.metadata["crystal_raw_symmetry_expansion"] is True
    assert mol.metadata["crystal_cell_ranges"] == ((0, 2), (0, 1), (0, 1))
    assert fracs == [(0.1, 0.2, 0.3), (1.1, 0.2, 0.3)]
    assert display_shifts == [(0, 0, 0), (1, 0, 0)]


def test_builtin_raw_asu_symmetry_packing_mode_is_available_through_display_service() -> None:
    crystal = CrystalStructure(
        name="raw-built-in-pack",
        path="",
        cell=_cell(),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.2, 0.3], dtype=float))],
        symmetry_ops=[_identity()],
    )

    instances, ranges = expand_crystal(crystal, "asu_symmetry_packing_2x2x2")

    assert len(instances) == 8
    assert ranges == ((0, 2), (0, 2), (0, 2))
    assert max(float(inst.frac[0]) for inst in instances) == pytest.approx(1.1)
